"""
Verification tests for the Medieval-Anime Interactive Web Client (`engine/web_server.py`,
`templates/merchant_game.html`, and `static/cartographer.js`).
"""

import json
import re
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from engine.speculation import TownFeverManager, TOWN_FEVER_REGISTRY
from engine.web_server import GameWebSession, PROJECT_ROOT, create_web_server


class TestWebClient(unittest.TestCase):
    def test_json_serialization_of_map_and_state(self):
        session = GameWebSession(seed=42)
        state = session.serialize_state()

        # Full payload must be cleanly JSON-serializable
        encoded = json.dumps(state)
        self.assertIsInstance(encoded, str)
        decoded = json.loads(encoded)

        self.assertIn("meta", decoded)
        self.assertIn("player", decoded)
        self.assertIn("map", decoded)
        self.assertIn("venues", decoded)
        self.assertIn("known_ledger", decoded)

        # DraftAnimal fields present
        da = decoded["player"]["draft_animal"]
        self.assertIn("name", da)
        self.assertIn("stamina", da)
        self.assertIn("shoe_condition", da)

        # MappedNode, MappedRoad, MappedLead serialization
        map_data = decoded["map"]
        self.assertGreater(len(map_data["nodes"]), 0)
        self.assertGreater(len(map_data["roads"]), 0)
        node0 = map_data["nodes"][0]
        for key in ("city_id", "name", "estimated_x", "estimated_y", "mapped_tier", "previous_mapped_tier"):
            self.assertIn(key, node0)
        road0 = map_data["roads"][0]
        for key in ("road_id", "city_a", "city_b", "distance_days", "mapped_terrain", "mapped_crossing_type"):
            self.assertIn(key, road0)

    def test_fog_of_war_epistemic_isolation(self):
        session = GameWebSession(seed=42)
        world = session.world
        known_ids = set(session.player.knowledge.map_nodes.keys())

        # Ensure undiscovered nodes exist in the full world (e.g. foreign realm or frontier)
        undiscovered_ids = [cid for cid in world.cities if cid not in known_ids]
        state = session.serialize_state()

        exposed_node_ids = {n["city_id"] for n in state["map"]["nodes"]}
        for uid in undiscovered_ids:
            self.assertNotIn(uid, exposed_node_ids)

        # Mutate live price of a remote known city (not current_city) and verify known_ledger stays stale
        remote_id = next(
            cid
            for cid in state["known_ledger"]
            for cid in [cid["city_id"]]
            if cid != session.player.current_city
        )
        remote_city = world.get_city(remote_id)
        remote_city.current_prices["Grain"] = 999.99

        after = session.serialize_state()
        remote_entry = next(r for r in after["known_ledger"] if r["city_id"] == remote_id)
        self.assertNotAlmostEqual(remote_entry["prices"]["Grain"], 999.99)

    def test_live_http_endpoints_and_market_actions(self):
        server, session = create_web_server("127.0.0.1", 0, seed=42)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            base_url = f"http://127.0.0.1:{port}"

            # GET /
            with urllib.request.urlopen(f"{base_url}/") as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("The Merchant Chronicle", html)

            # GET /static/cartographer.js
            with urllib.request.urlopen(f"{base_url}/static/cartographer.js") as resp:
                self.assertEqual(resp.status, 200)
                js = resp.read().decode("utf-8")
                self.assertIn("renderMap", js)

            # Path traversal rejected
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{base_url}/static/../../play_game.py")
            self.assertIn(ctx.exception.code, (403, 404))
            ctx.exception.close()

            # GET /api/state
            with urllib.request.urlopen(f"{base_url}/api/state") as resp:
                self.assertEqual(resp.status, 200)
                st = json.loads(resp.read().decode("utf-8"))
                start_gold = st["player"]["gold"]

            # POST /api/action -> market_buy & market_sell
            req_buy = urllib.request.Request(
                f"{base_url}/api/action",
                data=json.dumps({"action": "market_buy", "payload": {"commodity": "Grain", "quantity": 2}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_buy) as resp:
                buy_res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(buy_res["ok"])
                self.assertLess(buy_res["state"]["player"]["gold"], start_gold)
                grain_inv = next(i for i in buy_res["state"]["player"]["inventory"] if i["commodity"] == "Grain")
                self.assertGreaterEqual(grain_inv["quantity"], 2.0)

            req_sell = urllib.request.Request(
                f"{base_url}/api/action",
                data=json.dumps({"action": "market_sell", "payload": {"commodity": "Grain", "quantity": 2}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req_sell) as resp:
                sell_res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(sell_res["ok"])
                grain_left = [i for i in sell_res["state"]["player"]["inventory"] if i["commodity"] == "Grain"]
                self.assertEqual(len(grain_left), 0)
        finally:
            server.shutdown()
            server.server_close()
            th.join(timeout=2.0)

    def test_async_dropoff_and_layover_tick(self):
        session = GameWebSession(seed=42)
        res = session.handle_action("start_livery_order", {"package": "hay"})
        self.assertTrue(res["ok"])
        self.assertTrue(res["state"]["player"]["departure_locked"])
        self.assertIsNotNone(res["state"]["player"]["work_orders"]["livery"])

        # Departure should be blocked while stabled
        dep = session.handle_action(
            "depart_road",
            {"target_city_id": res["state"]["current_city"]["neighbors"][0]["city_id"]},
        )
        self.assertFalse(dep["ok"])

        # Kill 1 day in town -> completes 1-day hay order & unlocks departure
        tick = session.handle_action("layover_wait", {})
        self.assertTrue(tick["ok"])
        self.assertFalse(tick["state"]["player"]["departure_locked"])
        self.assertIsNone(tick["state"]["player"]["work_orders"]["livery"])

    def test_travel_crisis_and_arrival_modal_resolution(self):
        session = GameWebSession(seed=42)
        session.handle_action("market_buy", {"commodity": "Grain", "quantity": 3})
        nbs = session.serialize_state()["current_city"]["neighbors"]
        # Pick a nearby domestic Town/Village neighbor
        target = next((n for n in nbs if not n["is_foreign_border_road"]), nbs[0])

        dep = session.handle_action("depart_road", {"target_city_id": target["city_id"], "pace": "Steady Pace"})
        self.assertTrue(dep["ok"])
        self.assertTrue(dep["state"]["meta"]["is_traveling"])

        arrived = False
        for _ in range(25):
            st = session.serialize_state()
            modal = st["modal"]
            if modal:
                mtype = modal["type"]
                if mtype == "crisis":
                    session.handle_action("resolve_crisis", {"option_id": modal["options"][0]["option_id"]})
                elif mtype == "road_encounter":
                    session.handle_action("resolve_road_encounter", {"choice": "RIDE_ON"})
                elif mtype == "breakdown":
                    session.handle_action("resolve_breakdown", {"choice": "jettison"})
                elif mtype == "arrival":
                    arrived = True
                    break
            step = session.handle_action("travel_step_day", {})
            self.assertTrue(step["ok"])
            if step["state"]["modal"] and step["state"]["modal"]["type"] == "arrival":
                arrived = True
                break

        self.assertTrue(arrived)
        modal = session.serialize_state()["modal"]
        self.assertEqual(modal["type"], "arrival")

        # Resolve arrival modal cleanly (e.g. 100% honest gatehouse, coin at reeve, or enter outpost)
        subtype = modal["subtype"]
        choice = "100" if subtype == "gatehouse" else ("coin" if subtype == "reeve" else "enter")
        res = session.handle_action("resolve_arrival", {"choice": choice})
        self.assertTrue(res["ok"])
        self.assertIsNone(res["state"]["modal"])
        self.assertEqual(res["state"]["current_city"]["city_id"], target["city_id"])

    def test_town_fever_serialization_and_action(self):
        session = GameWebSession(seed=42)
        curr_city = session.world.get_city(session.player.current_city)
        # Force spawn Pyrite Mania cleanly in current city
        fever_cls = TOWN_FEVER_REGISTRY["PYRITE_TULIP_MANIA"]
        fever = fever_cls.create_instance(curr_city, session.world, session.engine.current_day, session.engine._rng)
        session.engine.fever_manager.active_fevers[curr_city.city_id] = fever

        state = session.serialize_state()
        tf = state["venues"]["town_fever"]
        self.assertIsNotNone(tf)
        self.assertEqual(tf["fever_type"], "PYRITE_TULIP_MANIA")
        self.assertGreater(len(tf["actions"]), 0)
        # Secrets must never leak
        raw_json = json.dumps(tf)
        self.assertNotIn("peak_day", raw_json)
        self.assertNotIn("true_decree", raw_json)

        first_enabled = next(a for a in tf["actions"] if a["enabled"])
        act_res = session.handle_action(
            "fever_action",
            {"action_id": first_enabled["action_id"], "amount": first_enabled.get("min_amount", 1.0)},
        )
        self.assertIsInstance(act_res["ok"], bool)

    def test_html_template_offline_self_contained_and_svg_assets(self):
        html_path = PROJECT_ROOT / "templates" / "merchant_game.html"
        self.assertTrue(html_path.is_file())
        html = html_path.read_text(encoding="utf-8")

        # 100% offline: no http:// or https:// external asset links
        self.assertNotRegex(html, re.compile(r"https?://", re.IGNORECASE))

        # Hand-drawn SVG filters & inline storybook symbols
        for token in (
            'id="hand-drawn"',
            "<feTurbulence",
            "<feDisplacementMap",
            'id="stamp-outpost"',
            'id="stamp-village"',
            'id="stamp-town"',
            'id="stamp-metropolis"',
            'id="stamp-ruin"',
            'id="stamp-border-gate"',
            'id="icon-caravan"',
            'id="icon-bridge"',
            'id="icon-ferry"',
            'class="frame-scrollwork"',
        ):
            self.assertIn(token, html)

        js_path = PROJECT_ROOT / "static" / "cartographer.js"
        js_src = js_path.read_text(encoding="utf-8")
        self.assertRegex(js_src, re.compile(r"function\s+quadPoint\b[\s\S]*?\bsx:\s*[\s\S]*?\bsy:", re.MULTILINE))
        self.assertIn("switchViewedRealm", js_src)
        self.assertIn("frontier-portal", js_src)

    def test_per_realm_map_partitioning_and_portals(self):
        session = GameWebSession(seed=42)
        state = session.serialize_state()
        map_data = state["map"]

        self.assertEqual(map_data["current_realm_id"], "realm_oakhaven")
        self.assertEqual(len(map_data["realms"]), 1)

        home_map = map_data["realms"][0]
        self.assertEqual(home_map["realm_id"], "realm_oakhaven")
        self.assertIn("oakhaven", home_map["node_ids"])
        self.assertIn("gate_river_chain", home_map["node_ids"])

        # Before crossing or tavern intel, foreign realm names stay veiled
        for portal in home_map["portals"]:
            self.assertFalse(portal["crossed"])
            self.assertFalse(portal["intel_discovered"])
            self.assertEqual(portal["target_realm_name"], "Unmapped Foreign Realm")

        # Generate and unveil foreign realm beyond The River-Chain Crossing
        gate = session.world.get_city("gate_river_chain")
        res = session.world.generate_foreign_realm(gate.city_id, session.ledger, 1)
        foreign_realm = res[0]
        session.player.unveil_realm_network(foreign_realm, gate, session.world, 1)

        after = session.serialize_state()
        realms_by_id = {r["realm_id"]: r for r in after["map"]["realms"]}
        self.assertIn("realm_oakhaven", realms_by_id)
        self.assertIn(foreign_realm.realm_id, realms_by_id)

        oakhaven_map = realms_by_id["realm_oakhaven"]
        foreign_map = realms_by_id[foreign_realm.realm_id]

        # Disjoint interior cities, shared border gate
        self.assertIn("gate_river_chain", oakhaven_map["node_ids"])
        self.assertIn("gate_river_chain", foreign_map["node_ids"])
        for fc_id in foreign_realm.city_ids:
            self.assertNotIn(fc_id, oakhaven_map["node_ids"])
            self.assertIn(fc_id, foreign_map["node_ids"])

        # Crossed East portal on Oakhaven -> Foreign Realm
        east_portal = next(
            p for p in oakhaven_map["portals"] if p["gate_city_id"] == "gate_river_chain"
        )
        self.assertTrue(east_portal["crossed"])
        self.assertEqual(east_portal["target_realm_id"], foreign_realm.realm_id)
        self.assertEqual(east_portal["target_realm_name"], foreign_realm.name)

        # Return West portal on Foreign Realm -> Oakhaven
        return_portal = next(
            p for p in foreign_map["portals"] if p["is_return"] and p["gate_city_id"] == "gate_river_chain"
        )
        self.assertTrue(return_portal["crossed"])
        self.assertEqual(return_portal["target_realm_id"], "realm_oakhaven")
        self.assertEqual(return_portal["direction"], "West")


if __name__ == "__main__":
    unittest.main()
