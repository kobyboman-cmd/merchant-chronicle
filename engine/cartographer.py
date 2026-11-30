"""
Subjective Medieval Cartography & Itinerary Parchment Map Generator.
Strictly obeys epistemic isolation / fog of war: renders ONLY what is recorded
in PlayerKnowledge (itinerary nodes, road intel, subjective revisions, and tavern whispers).
"""

from __future__ import annotations
import json
import math
import os
import time
from typing import Dict, List, Optional, Tuple, Any
from .models import (
    SettlementTier,
    RoadTerrain,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    MappedNode,
    MappedRoad,
    MappedLead,
    Commodity,
)
from .player import Player


def _get_player_day(player: Player) -> int:
    """Extracts current day from journey log or attributes without accessing WorldGraph."""
    if hasattr(player, "current_day") and player.current_day:
        return int(player.current_day)
    if player.journey_log:
        return max(entry.day for entry in player.journey_log)
    return 1


def render_ascii_itinerary_map(player: Player, current_day: Optional[int] = None) -> str:
    """
    Renders a compact, schematic ASCII itinerary map for the terminal console,
    reflecting the player's subjective knowledge, current location, road hazards, and frontier leads.
    """
    if not player.knowledge:
        return "No cartographic knowledge recorded in merchant's memory."

    day = current_day if current_day is not None else _get_player_day(player)
    curr_cid = player.current_city
    curr_rid = player.current_road

    lines = []
    lines.append("=" * 78)
    lines.append(f"          ITINERARIUM MERCATORIS — SCHEMATIC ITINERARY MAP")
    lines.append(f"               Day {day:02d} • Merchant: {player.name}")
    lines.append("=" * 78)

    nodes = player.knowledge.map_nodes
    roads = player.knowledge.map_roads
    leads = player.knowledge.map_leads
    foreign_realms = getattr(player.knowledge, "map_foreign_realms", {})

    # Active Visas & Tax-Farm Leases summary
    visas = getattr(player, "realm_visas", {})
    if visas:
        visa_parts = []
        for v in visas.values():
            rem = v.days_remaining(day)
            tag = f"{v.realm_name}: {rem}d left" if rem >= 0 else f"{v.realm_name}: EXPIRED ({abs(rem)}d overdue!)"
            visa_parts.append(tag)
        lines.append(f"  Salvus Conductus Visas: " + " | ".join(visa_parts))

    leases = [l for l in getattr(player, "active_tax_leases", []) if getattr(l, "status", "ACTIVE") == "ACTIVE"]
    if leases:
        lease_parts = [
            f"{l.tax_title}@{l.city_name} ({max(0, l.expiry_day - day)}d left, Net {l.net_profit:+.0f}g)"
            for l in leases
        ]
        lines.append(f"  Tax-Farm Leases: " + " | ".join(lease_parts))

    # Group roads by city
    roads_by_city: Dict[str, List[MappedRoad]] = {}
    for r in roads.values():
        roads_by_city.setdefault(r.city_a, []).append(r)
        roads_by_city.setdefault(r.city_b, []).append(r)

    # Sort nodes so current city is first, then grouped by Realm
    ordered_cids = sorted(
        nodes.keys(),
        key=lambda cid: (0 if cid == curr_cid else 1, nodes[cid].realm_name or "", nodes[cid].name)
    )

    for cid in ordered_cids:
        node = nodes[cid]
        tier_str = node.mapped_tier.value if hasattr(node.mapped_tier, "value") else str(node.mapped_tier)
        if node.previous_mapped_tier:
            prev_str = node.previous_mapped_tier.value if hasattr(node.previous_mapped_tier, "value") else str(node.previous_mapped_tier)
            tier_display = f"~~{prev_str}~~ -> {tier_str} (Day {node.last_mapped_day})"
        else:
            tier_display = tier_str

        realm_tag = f" | {node.realm_name}" if getattr(node, "realm_name", "") else ""
        loc_marker = " [★ YOU ARE HERE]" if cid == curr_cid else ""
        lines.append(f"\n[{node.name.upper()}] ({tier_display}{realm_tag}){loc_marker}")

        # Border Gate target realm intel
        if tier_str == "Border Gate" and getattr(node, "border_to_realm_id", None):
            finfo = foreign_realms.get(node.border_to_realm_id, {})
            if finfo.get("crossed") or getattr(node, "border_crossed", False):
                lines.append(f"  Border Passage: OPEN -> {finfo.get('realm_name', node.border_to_realm_name or 'Foreign Realm')}")
            elif finfo.get("intel_discovered"):
                bans = ", ".join(finfo.get("contraband_goods", [])) or "None"
                lines.append(
                    f"  Foreign Frontier: {finfo.get('realm_name')} "
                    f"({finfo.get('size', '')} / {finfo.get('wealth_tier', '')} / {finfo.get('ethos', '')}) "
                    f"| Visa: {finfo.get('entry_visa_cost', 0):.0f}g | Contraband: {bans}"
                )
            else:
                lines.append("  Foreign Frontier: [TERRA INCOGNITA — Visit Border Inn for Entry Rules]")

        # Subordinate relationship & rural processing facility
        rel_str = getattr(node, "subordinate_relation", None)
        fac_str = getattr(node, "facility_type", None)
        if rel_str or (fac_str and fac_str != "None"):
            meta_bits = []
            if rel_str:
                if rel_str == "Debt-Bound Satellite":
                    meta_bits.append(f"{rel_str} (Cash Injected: {getattr(node, 'cash_injected_by_player', 0.0):.0f}/300g)")
                else:
                    meta_bits.append(rel_str)
            if fac_str and fac_str != "None":
                meta_bits.append(f"Facility: {fac_str}")
            lines.append("  Rural Status: " + " | ".join(meta_bits))

        # Known civic traits
        if node.known_civic_traits:
            traits_str = ", ".join(node.known_civic_traits)
            lines.append(f"  Civic Order: [{traits_str}]")

        # Believed prices summary (oldest/newest staleness)
        if cid in player.knowledge.believed_prices:
            price_snippets = []
            for comm, belief in player.knowledge.believed_prices[cid].items():
                price_snippets.append(f"{comm[:4]}:{belief.believed_price:.0f}g({belief.age_in_days}d)")
            lines.append(f"  Market Memory: " + " | ".join(price_snippets))

        # Roads leading out
        conn_roads = roads_by_city.get(cid, [])
        for r in conn_roads:
            other_cid = r.city_b if r.city_a == cid else r.city_a
            other_name = nodes[other_cid].name if other_cid in nodes else other_cid
            terrain_val = r.mapped_terrain.value if hasattr(r.mapped_terrain, "value") else str(r.mapped_terrain)
            pontage_val = r.mapped_pontage.value if hasattr(r.mapped_pontage, "value") else str(r.mapped_pontage)

            crossing_desc = "Open Road"
            if r.mapped_crossing_type == CrossingType.DEEP_RIVER or str(r.mapped_crossing_type) == "Deep River":
                if r.mapped_bridge_status == BridgeStatus.DESTROYED or str(r.mapped_bridge_status) == "Destroyed":
                    crossing_desc = "River: [X BRIDGE DESTROYED!]"
                elif r.mapped_bridge_status == BridgeStatus.PRIMITIVE_FERRY or str(r.mapped_bridge_status) == "Primitive Ferry":
                    crossing_desc = "River: (Primitive Ferry)"
                else:
                    crossing_desc = f"River: (Bridge, Pontage: {pontage_val})"

            spur_tag = " [Rural Spur]" if getattr(r, "is_rural_spur", False) else ""
            road_active = " [► TRAVELING]" if r.road_id == curr_rid else ""
            lines.append(
                f"  ├──> Route to {other_name} ({r.distance_days:.1f}d, {terrain_val}, {crossing_desc}){spur_tag}{road_active}"
            )

        # Uncharted rural leads out of this city
        city_leads = [l for l in leads.values() if l.origin_city_id == cid]
        for l in city_leads:
            scout_tag = " [✦ SCOUT EN ROUTE]" if l.is_being_scouted else f" [Hire Scout: {l.scout_cost:.0f}g]"
            fac_hint = f", Mill: {l.rumored_facility}" if getattr(l, "rumored_facility", None) else ""
            lines.append(
                f"  └──? Rural Lead to {l.rumored_name} ({l.direction}, {l.target_biome}{fac_hint}){scout_tag}"
            )

    lines.append("\n" + "=" * 78)
    return "\n".join(lines)


def render_parchment_map(
    player: Player,
    output_path: str = "merchant_map.html",
    current_day: Optional[int] = None,
) -> str:
    """
    Generates a standalone, medieval parchment SVG and interactive HTML map (`merchant_map.html`).
    Strictly uses PlayerKnowledge (fog of war).
    Also writes companion `map_sync_state.json` to enable smooth real-time auto-reloading
    while preserving pan/zoom and inspector selection.
    """
    if not player.knowledge:
        return ""

    day = current_day if current_day is not None else _get_player_day(player)
    sync_state_path = os.path.join(os.path.dirname(output_path) or ".", "map_sync_state.json")

    nodes = player.knowledge.map_nodes
    roads = player.knowledge.map_roads
    leads = player.knowledge.map_leads

    # Write companion map_sync_state.json for auto-polling
    sync_data = {
        "version": time.time(),
        "day": day,
        "current_city": player.current_city,
        "current_road": player.current_road,
        "nodes_count": len(nodes),
        "roads_count": len(roads),
        "leads_count": len(leads),
        "missions_count": len(getattr(player, "active_scout_missions", [])),
    }
    try:
        with open(sync_state_path, "w", encoding="utf-8") as f:
            json.dump(sync_data, f, indent=2)
    except Exception:
        pass

    # 1. Coordinate Bounding Box & Screen Transformation
    foreign_realms = getattr(player.knowledge, "map_foreign_realms", {})
    all_xs = [n.estimated_x for n in nodes.values()] + [l.target_x for l in leads.values()]
    all_ys = [n.estimated_y for n in nodes.values()] + [l.target_y for l in leads.values()]
    for fr in foreign_realms.values():
        if not fr.get("crossed", False):
            all_xs.append(fr.get("anchor_x", fr.get("gate_x", 0.0)))
            all_ys.append(fr.get("anchor_y", fr.get("gate_y", 0.0)))

    min_x = min(all_xs) if all_xs else 0.0
    max_x = max(all_xs) if all_xs else 2.0
    min_y = min(all_ys) if all_ys else 0.0
    max_y = max(all_ys) if all_ys else 3.0

    # Add margins in world units
    p_min_x = min_x - 0.6
    p_max_x = max_x + 0.6
    p_min_y = min_y - 0.6
    p_max_y = max_y + 0.6

    span_x = max(1.5, p_max_x - p_min_x)
    span_y = max(1.5, p_max_y - p_min_y)

    svg_w = 1350
    svg_h = 880
    margin_x = 130
    margin_y = 110
    inner_w = svg_w - 2 * margin_x
    inner_h = svg_h - 2 * margin_y

    def to_screen(x: float, y: float) -> Tuple[float, float]:
        sx = margin_x + ((x - p_min_x) / span_x) * inner_w
        sy = (svg_h - margin_y) - ((y - p_min_y) / span_y) * inner_h
        return round(sx, 1), round(sy, 1)

    # Prepare node screen coordinates
    node_coords: Dict[str, Tuple[float, float]] = {}
    for cid, node in nodes.items():
        node_coords[cid] = to_screen(node.estimated_x, node.estimated_y)

    # 2. Build SVG Elements
    svg_elements = []

    # Filter definitions: Hand-drawn quill ink & parchment texture
    svg_elements.append("""
    <defs>
      <!-- Hand-drawn wobbly quill ink filter -->
      <filter id="hand-drawn" x="-10%" y="-10%" width="120%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency="0.04" numOctaves="3" result="noise" />
        <feDisplacementMap in="SourceGraphic" in2="noise" scale="2.2" xChannelSelector="R" yChannelSelector="G" />
      </filter>
      
      <!-- Faint paper grain -->
      <filter id="paper-grain" x="0" y="0" width="100%" height="100%">
        <feTurbulence type="fractalNoise" baseFrequency="0.015" numOctaves="4" result="grain" />
        <feColorMatrix type="matrix" values="0 0 0 0 0.94  0 0 0 0 0.88  0 0 0 0 0.77  0 0 0 0.25 0" />
        <feBlend mode="multiply" in="SourceGraphic" result="blend" />
      </filter>

      <!-- Gradients -->
      <radialGradient id="vignette" cx="50%" cy="50%" r="65%">
        <stop offset="60%" stop-color="#000" stop-opacity="0" />
        <stop offset="95%" stop-color="#2a1e12" stop-opacity="0.35" />
        <stop offset="100%" stop-color="#19110a" stop-opacity="0.65" />
      </radialGradient>

      <radialGradient id="fog-of-war-veil" cx="50%" cy="50%" r="55%">
        <stop offset="0%" stop-color="#cbb894" stop-opacity="0.92" />
        <stop offset="70%" stop-color="#b8a17a" stop-opacity="0.72" />
        <stop offset="100%" stop-color="#e4d4b3" stop-opacity="0.0" />
      </radialGradient>

      <linearGradient id="parchment-base" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#f5eee0" />
        <stop offset="35%" stop-color="#ede1c7" />
        <stop offset="70%" stop-color="#e4d4b3" />
        <stop offset="100%" stop-color="#dac49e" />
      </linearGradient>

      <!-- Markers -->
      <marker id="arrow" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 8 5 L 0 9 z" fill="#5c4033" />
      </marker>
    </defs>
    """)

    # Background Parchment Sheet with double border
    svg_elements.append(f"""
    <!-- Parchment Surface -->
    <rect width="{svg_w}" height="{svg_h}" fill="url(#parchment-base)" />
    <rect width="{svg_w}" height="{svg_h}" fill="url(#vignette)" pointer-events="none" />
    
    <!-- Medieval Cartographic Border Frames -->
    <rect x="25" y="25" width="{svg_w - 50}" height="{svg_h - 50}" fill="none" stroke="#5c4033" stroke-width="3" stroke-dasharray="14,4" filter="url(#hand-drawn)" />
    <rect x="35" y="35" width="{svg_w - 70}" height="{svg_h - 70}" fill="none" stroke="#2c241e" stroke-width="1.5" />
    """)

    # Compass Rose (Top Right)
    compass_x = svg_w - 120
    compass_y = 110
    svg_elements.append(f"""
    <!-- Compass Rose -->
    <g transform="translate({compass_x}, {compass_y})" opacity="0.85" filter="url(#hand-drawn)">
      <circle r="42" fill="none" stroke="#5c4033" stroke-width="1.5" stroke-dasharray="4,3"/>
      <circle r="36" fill="none" stroke="#8c6d46" stroke-width="0.8"/>
      <!-- Cardinal Points -->
      <polygon points="0,-48 7,-12 0,0 -7,-12" fill="#8c2218" />
      <polygon points="0,-48 0,0 -7,-12" fill="#5c160e" />
      <polygon points="48,0 12,7 0,0 12,-7" fill="#2c241e" />
      <polygon points="0,48 7,12 0,0 -7,12" fill="#2c241e" />
      <polygon points="-48,0 -12,7 0,0 -12,-7" fill="#2c241e" />
      <!-- Diagonal Points -->
      <polygon points="30,-30 8,-2 0,0 2,-8" fill="#8c6d46" />
      <polygon points="30,30 2,8 0,0 8,2" fill="#8c6d46" />
      <polygon points="-30,30 -8,2 0,0 -2,8" fill="#8c6d46" />
      <polygon points="-30,-30 -2,-8 0,0 -8,-2" fill="#8c6d46" />
      <!-- Labels -->
      <text x="0" y="-53" text-anchor="middle" font-family="'Cinzel Decorative', 'MedievalSharp', serif" font-size="12" font-weight="bold" fill="#8c2218">SEPTENTRIO (N)</text>
      <text x="56" y="4" font-family="'Cinzel Decorative', 'MedievalSharp', serif" font-size="10" fill="#2c241e">ORIENS (E)</text>
      <text x="0" y="60" text-anchor="middle" font-family="'Cinzel Decorative', 'MedievalSharp', serif" font-size="10" fill="#2c241e">MERIDIES (S)</text>
      <text x="-56" y="4" text-anchor="end" font-family="'Cinzel Decorative', 'MedievalSharp', serif" font-size="10" fill="#2c241e">OCCIDENS (W)</text>
    </g>
    """)

    # Title Cartouche (Top Center)
    svg_elements.append(f"""
    <!-- Cartouche Banner -->
    <g transform="translate({svg_w // 2}, 65)" filter="url(#hand-drawn)">
      <rect x="-260" y="-30" width="520" height="52" rx="6" fill="#f4ecd8" stroke="#2c241e" stroke-width="2.5" />
      <rect x="-254" y="-24" width="508" height="40" fill="none" stroke="#8c6d46" stroke-width="1" />
      <text x="0" y="-6" text-anchor="middle" font-family="'Cinzel Decorative', 'MedievalSharp', serif" font-size="18" font-weight="bold" fill="#1e1711" letter-spacing="2">
        ITINERARIUM MERCATORIS
      </text>
      <text x="0" y="12" text-anchor="middle" font-family="'IM Fell English', 'Garamond', serif" font-size="12" font-style="italic" fill="#5c4033">
        Subjective Travel Map of {player.name.upper()} • World Epoch: Day {day:02d}
      </text>
    </g>
    """)

    # 2b. Draw Regional / Sovereign Realm Watermarks (for clusters/realms with >= 2 mapped nodes)
    svg_elements.append("<!-- Regional Province & Realm Watermarks -->")
    regions_nodes: Dict[str, List[Tuple[float, float]]] = {}
    for node in nodes.values():
        tier_val = node.mapped_tier.value if hasattr(node.mapped_tier, "value") else str(node.mapped_tier)
        if tier_val == "Border Gate":
            continue
        r_name = getattr(node, "region_name", "").strip() or getattr(node, "realm_name", "").strip()
        if r_name and node.city_id in node_coords:
            regions_nodes.setdefault(r_name, []).append(node_coords[node.city_id])

    for r_name, coords in regions_nodes.items():
        if len(coords) >= 2:
            centroid_x = sum(pt[0] for pt in coords) / len(coords)
            centroid_y = sum(pt[1] for pt in coords) / len(coords)
            centroid_y -= 25.0
            svg_elements.append(f"""
            <g class="region-watermark" filter="url(#hand-drawn)" pointer-events="none">
              <text x="{centroid_x}" y="{centroid_y}" text-anchor="middle"
                    font-family="'Cinzel Decorative', 'MedievalSharp', serif"
                    font-size="26" font-style="italic" font-weight="bold"
                    fill="#8c6d46" opacity="0.22" letter-spacing="4">
                ~ {r_name.upper()} ~
              </text>
            </g>
            """)

    # 2c. Draw Thick Dashed Sovereign Realm Border Lines & Veiled Foreign Territories (Fog of War)
    svg_elements.append("<!-- Sovereign Realm Border Lines & Foreign Territory Fog of War -->")
    for fr_id, fr in foreign_realms.items():
        gate_cid = fr.get("gate_city_id", "")
        if gate_cid in node_coords:
            gx, gy = node_coords[gate_cid]
        else:
            gx, gy = to_screen(fr.get("gate_x", 0.0), fr.get("gate_y", 0.0))
        ax, ay = to_screen(fr.get("anchor_x", 0.0), fr.get("anchor_y", 0.0))

        vx = ax - gx
        vy = ay - gy
        vlen = math.hypot(vx, vy) or 1.0
        # Perpendicular vector for the frontier border wall line passing through the BORDER_GATE
        px = -vy / vlen
        py = vx / vlen
        half_span = 145.0
        bx1, by1 = round(gx - px * half_span, 1), round(gy - py * half_span, 1)
        bx2, by2 = round(gx + px * half_span, 1), round(gy + py * half_span, 1)

        svg_elements.append(f"""
        <g class="realm-border-line" data-realm-id="{fr_id}" filter="url(#hand-drawn)" pointer-events="none">
          <line x1="{bx1}" y1="{by1}" x2="{bx2}" y2="{by2}" stroke="#7a1c14" stroke-width="5" stroke-dasharray="14,8" opacity="0.68" />
          <line x1="{bx1}" y1="{by1}" x2="{bx2}" y2="{by2}" stroke="#f4ecd8" stroke-width="1.2" stroke-dasharray="14,8" opacity="0.55" />
        </g>
        """)

        if not fr.get("crossed", False):
            # Unentered Foreign Country veiled in parchment fog-of-war
            fx = round(gx + (vx / vlen) * min(135.0, max(95.0, vlen * 0.65)), 1)
            fy = round(gy + (vy / vlen) * min(115.0, max(75.0, vlen * 0.65)), 1)
            if fr.get("intel_discovered", False):
                f_title = fr.get("realm_name", "FOREIGN REALM").upper()
                f_sub = f"{fr.get('size', '')} • {fr.get('wealth_tier', '')} • {fr.get('ethos', '')}"
                banned = fr.get("contraband_goods", [])
                f_rule = f"Visa: ~{fr.get('entry_visa_cost', 45):.0f}g" + (f" | Ban: {', '.join(banned)}" if banned else "")
            else:
                f_title = "TERRA INCOGNITA"
                f_sub = "Unmapped Foreign Country Beyond Border Wall"
                f_rule = f"Visit {fr.get('gate_name', 'Border Gate')} Inn for Papers & Intel"

            svg_elements.append(f"""
            <g class="foreign-realm-fog" data-realm-id="{fr_id}" transform="translate({fx}, {fy})" filter="url(#hand-drawn)" pointer-events="none">
              <ellipse cx="0" cy="0" rx="132" ry="62" fill="url(#fog-of-war-veil)" stroke="#8a7254" stroke-width="1.6" stroke-dasharray="6,6" opacity="0.92" />
              <text x="0" y="-12" text-anchor="middle" font-family="'Cinzel Decorative', serif" font-size="13" font-weight="bold" fill="#4a2c1d" letter-spacing="1.5">
                {f_title}
              </text>
              <text x="0" y="6" text-anchor="middle" font-family="'IM Fell English', serif" font-size="11" font-style="italic" fill="#5c4033">
                {f_sub}
              </text>
              <text x="0" y="23" text-anchor="middle" font-family="'IM Fell English', serif" font-size="10" font-weight="bold" fill="#7a1c14">
                {f_rule}
              </text>
            </g>
            """)

    # 3. Draw Uncharted Rural Satellite Leads (Delicate Dotted Twigs)
    svg_elements.append("<!-- Rural Countryside Whispers (Mapped Leads) -->")
    for lead_id, lead in leads.items():
        if lead.origin_city_id not in node_coords:
            continue
        ox, oy = node_coords[lead.origin_city_id]
        tx, ty = to_screen(lead.target_x, lead.target_y)

        # Meandering curve for lead
        cmx = (ox + tx) / 2.0 - 14
        cmy = (oy + ty) / 2.0 - 10

        fac_hint = f" • {lead.rumored_facility}" if getattr(lead, "rumored_facility", "") else ""
        scout_status = "✦ OUTRIDER EN ROUTE" if lead.is_being_scouted else f"Scout Rural Lead ({lead.scout_cost:.0f}g)"
        scout_pulse = """<animate attributeName="r" values="6;10;6" dur="2s" repeatCount="indefinite" />""" if lead.is_being_scouted else ""

        svg_elements.append(f"""
        <g class="lead-trail" data-lead-id="{lead_id}" filter="url(#hand-drawn)">
          <!-- Dotted rural twig path -->
          <path d="M {ox} {oy} Q {cmx} {cmy} {tx} {ty}" fill="none" stroke="#8a7b6b" stroke-width="1.7" stroke-dasharray="4,5" opacity="0.78" />
          
          <!-- Target node whisper circle -->
          <circle cx="{tx}" cy="{ty}" r="8" fill="#f4ecd8" stroke="#8a7b6b" stroke-width="1.6" stroke-dasharray="3,2" />
          <text x="{tx}" y="{ty + 4}" text-anchor="middle" font-family="'Cinzel Decorative', serif" font-size="10" font-weight="bold" fill="#5c4033">?</text>
          
          {f'<circle cx="{tx}" cy="{ty}" r="7" fill="#d97706" opacity="0.6">{scout_pulse}</circle>' if lead.is_being_scouted else ''}

          <!-- Lead Label -->
          <text x="{tx}" y="{ty - 14}" text-anchor="middle" font-family="'IM Fell English', serif" font-size="12" font-style="italic" font-weight="bold" fill="#4a3b32">
            ~ {lead.rumored_name}{fac_hint} ~
          </text>
          <text x="{tx}" y="{ty + 21}" text-anchor="middle" font-family="'IM Fell English', serif" font-size="10" fill="#716253">
            {scout_status}
          </text>
        </g>
        """)

    # 4. Draw Roads (Imperial Highways, Rural Satellite Twigs, River Crossings, Bridges, Terrain Doodles)
    svg_elements.append("<!-- Subjective Trade Routes (Mapped Roads) -->")
    for road_id, road in roads.items():
        if road.city_a not in node_coords or road.city_b not in node_coords:
            continue
        x1, y1 = node_coords[road.city_a]
        x2, y2 = node_coords[road.city_b]

        node_a = nodes.get(road.city_a)
        node_b = nodes.get(road.city_b)
        is_rural_twig = bool(
            getattr(road, "is_rural_spur", False)
            or (node_a and getattr(node_a, "parent_town_id", None) == road.city_b)
            or (node_b and getattr(node_b, "parent_town_id", None) == road.city_a)
        )

        # Meandering curve control point
        dx = x2 - x1
        dy = y2 - y1
        dist = math.hypot(dx, dy)
        if dist > 0:
            nx = -dy / dist
            ny = dx / dist
        else:
            nx, ny = 0, 1

        curve_offset = 14.0 if is_rural_twig else 24.0
        cx = (x1 + x2) / 2.0 + nx * curve_offset
        cy = (y1 + y2) / 2.0 + ny * curve_offset

        # Road path style
        is_active_road = (player.current_road == road_id)
        road_stroke = "#8c2218" if is_active_road else ("#6d563c" if is_rural_twig else "#2c241e")
        road_width = 3.5 if is_active_road else 2.5

        if is_rural_twig:
            # Small Offshoot Rural Satellite Twig Lane
            svg_elements.append(f"""
            <g class="road-path rural-twig-road" id="road-{road_id}" data-road-id="{road_id}" style="cursor: pointer;">
              <!-- Offshoot rural lane -->
              <path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" stroke="{road_stroke}" stroke-width="1.8" stroke-dasharray="4,3" opacity="0.88" filter="url(#hand-drawn)"/>
            """)
        elif road.mapped_quality >= 0.50:
            # Established Highway: Double parallel lines (casing + interior corridor)
            svg_elements.append(f"""
            <g class="road-path" id="road-{road_id}" data-road-id="{road_id}" style="cursor: pointer;">
              <!-- Outer highway casing border -->
              <path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" stroke="{road_stroke}" stroke-width="{road_width + 2.5}" opacity="0.85" filter="url(#hand-drawn)"/>
              <!-- Inner road bed (creates double parallel lines) -->
              <path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" stroke="#f4ecd8" stroke-width="{road_width - 0.5}" filter="url(#hand-drawn)"/>
            """)
        else:
            # Rough Frontier Trail: Single dashed line
            svg_elements.append(f"""
            <g class="road-path" id="road-{road_id}" data-road-id="{road_id}" style="cursor: pointer;">
              <!-- Road Underline / casing -->
              <path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" stroke="#e4d4b3" stroke-width="4" opacity="0.5" filter="url(#hand-drawn)"/>
              <!-- Single dashed rough trail -->
              <path d="M {x1} {y1} Q {cx} {cy} {x2} {y2}" fill="none" stroke="{road_stroke}" stroke-width="2.2" stroke-dasharray="6,4" filter="url(#hand-drawn)"/>
            """)

        # Terrain Doodles along the trail
        t1x = 0.65 * x1 + 0.35 * cx
        t1y = 0.65 * y1 + 0.35 * cy
        t2x = 0.35 * cx + 0.65 * x2
        t2y = 0.35 * cy + 0.65 * y2

        terrain_val = road.mapped_terrain.value if hasattr(road.mapped_terrain, "value") else str(road.mapped_terrain)
        if "Crag" in terrain_val or "Mountain" in terrain_val:
            # Rocky peaks
            svg_elements.append(f"""
            <g transform="translate({t1x + nx*14}, {t1y + ny*14})" filter="url(#hand-drawn)" opacity="0.85">
              <polygon points="-9,6 0,-8 9,6" fill="#dfd0b5" stroke="#4a3b32" stroke-width="1.2" />
              <polygon points="3,6 11,-4 19,6" fill="#dfd0b5" stroke="#4a3b32" stroke-width="1.2" />
            </g>
            """)
        elif "Fen" in terrain_val or "Marsh" in terrain_val or "Swamp" in terrain_val:
            # Reeds and ripples
            svg_elements.append(f"""
            <g transform="translate({t1x + nx*12}, {t1y + ny*12})" filter="url(#hand-drawn)" opacity="0.8">
              <line x1="-6" y1="6" x2="-6" y2="-6" stroke="#4a5d32" stroke-width="1.5" />
              <line x1="-3" y1="6" x2="0" y2="-8" stroke="#4a5d32" stroke-width="1.5" />
              <line x1="3" y1="6" x2="5" y2="-5" stroke="#4a5d32" stroke-width="1.5" />
              <line x1="-10" y1="7" x2="10" y2="7" stroke="#5d7d8e" stroke-width="1" />
            </g>
            """)
        elif "Timber" in terrain_val or "Forest" in terrain_val:
            # Pine trees
            svg_elements.append(f"""
            <g transform="translate({t1x + nx*12}, {t1y + ny*12})" filter="url(#hand-drawn)" opacity="0.8">
              <polygon points="0,-10 -6,0 6,0" fill="#3d5236" stroke="#2a3825" stroke-width="1" />
              <polygon points="0,-4 -8,6 8,6" fill="#3d5236" stroke="#2a3825" stroke-width="1" />
              <line x1="0" y1="6" x2="0" y2="9" stroke="#4a3b32" stroke-width="1.5" />
            </g>
            """)

        # River Crossing at Midpoint
        if road.mapped_crossing_type == CrossingType.DEEP_RIVER or str(road.mapped_crossing_type) == "Deep River":
            # Undulating river ribbon crossing perpendicularly
            rx1 = cx - nx * 38 - ny * 18
            ry1 = cy - ny * 38 + nx * 18
            rx2 = cx + nx * 38 + ny * 18
            ry2 = cy + ny * 38 - nx * 18

            svg_elements.append(f"""
            <!-- River Ribbon -->
            <path d="M {rx1} {ry1} Q {cx} {cy} {rx2} {ry2}" fill="none" stroke="#688a9e" stroke-width="8" opacity="0.75" filter="url(#hand-drawn)"/>
            <path d="M {rx1} {ry1} Q {cx} {cy} {rx2} {ry2}" fill="none" stroke="#3b5869" stroke-width="1.5" stroke-dasharray="10,5" filter="url(#hand-drawn)"/>
            """)

            # Bridge / Ferry / Destroyed Stamp
            if road.mapped_bridge_status == BridgeStatus.DESTROYED or str(road.mapped_bridge_status) == "Destroyed":
                # Big Red Stamped 'X' & Warning Pill
                svg_elements.append(f"""
                <g transform="translate({cx}, {cy})" filter="url(#hand-drawn)">
                  <circle r="14" fill="#8c2218" opacity="0.9" />
                  <line x1="-8" y1="-8" x2="8" y2="8" stroke="#fff" stroke-width="3" />
                  <line x1="8" y1="-8" x2="-8" y2="8" stroke="#fff" stroke-width="3" />
                  <!-- Red Warning Tag -->
                  <rect x="-70" y="-32" width="140" height="20" rx="3" fill="#8c2218" stroke="#2c241e" stroke-width="1.2" />
                  <text x="0" y="-18" text-anchor="middle" font-family="'Cinzel Decorative', serif" font-size="10" font-weight="bold" fill="#fff" letter-spacing="0.5">
                    X — BRIDGE DESTROYED!
                  </text>
                </g>
                """)
            elif road.mapped_bridge_status == BridgeStatus.PRIMITIVE_FERRY or str(road.mapped_bridge_status) == "Primitive Ferry":
                # Raft / Ferry Symbol
                svg_elements.append(f"""
                <g transform="translate({cx}, {cy})" filter="url(#hand-drawn)">
                  <rect x="-14" y="-8" width="28" height="16" rx="2" fill="#5c4033" stroke="#2c241e" stroke-width="1.5" />
                  <line x1="-10" y1="0" x2="10" y2="0" stroke="#f4ecd8" stroke-width="1" />
                  <rect x="-55" y="-28" width="110" height="18" rx="3" fill="#f4ecd8" stroke="#5c4033" stroke-width="1" />
                  <text x="0" y="-15" text-anchor="middle" font-family="'IM Fell English', serif" font-size="10" font-weight="bold" fill="#5c4033">
                    Primitive Ferry (Delay)
                  </text>
                </g>
                """)
            else:
                # Intact Bridge Symbol
                pontage_str = ""
                if road.mapped_pontage == PontageStatus.PLAYER_LEASED or str(road.mapped_pontage) == "Player Leased":
                    pontage_str = " (Your Pontage Tollgate!)"
                elif road.mapped_pontage == PontageStatus.EMBEZZLED or str(road.mapped_pontage) == "Embezzled":
                    pontage_str = " (Extortionate Toll!)"

                svg_elements.append(f"""
                <g transform="translate({cx}, {cy})" filter="url(#hand-drawn)">
                  <!-- Arch Bridge Icon -->
                  <rect x="-14" y="-7" width="28" height="14" fill="#dfd0b5" stroke="#2c241e" stroke-width="2" />
                  <path d="M -8 7 A 8 8 0 0 1 8 7 Z" fill="#688a9e" />
                  <rect x="-50" y="-26" width="100" height="17" rx="3" fill="#f4ecd8" stroke="#2c241e" stroke-width="1" />
                  <text x="0" y="-14" text-anchor="middle" font-family="'IM Fell English', serif" font-size="10" font-style="italic" fill="#2c241e">
                    Intact Bridge{pontage_str}
                  </text>
                </g>
                """)

        # Distance Days Pill along road
        svg_elements.append(f"""
          <g transform="translate({cx + nx*18}, {cy + ny*18})">
            <rect x="-32" y="-10" width="64" height="20" rx="4" fill="#f4ecd8" stroke="#5c4033" stroke-width="1" opacity="0.95" />
            <text x="0" y="4" text-anchor="middle" font-family="'Cinzel Decorative', 'IM Fell English', serif" font-size="11" font-weight="bold" fill="#2c241e">
              {road.distance_days:.1f} Days
            </text>
          </g>
        </g>
        """)

    # 5. Draw Settlement Nodes (Medieval Architectural Doodles, Strikethroughs, and Traits)
    svg_elements.append("<!-- Subjective Settlements (Mapped Nodes) -->")
    for cid, node in nodes.items():
        sx, sy = node_coords[cid]
        tier_val = node.mapped_tier.value if hasattr(node.mapped_tier, "value") else str(node.mapped_tier)
        is_here = (player.current_city == cid)

        svg_elements.append(f"""
        <g class="settlement-node" id="node-{cid}" data-node-id="{cid}" transform="translate({sx}, {sy})" style="cursor: pointer;">
        """)

        # Architectural Sketches based on subjective mapped_tier
        if tier_val == "Outpost":
            # Watchtower sketch
            svg_elements.append("""
            <g filter="url(#hand-drawn)">
              <rect x="-10" y="-18" width="20" height="26" fill="#ede1c7" stroke="#2c241e" stroke-width="2" />
              <polygon points="0,-28 -14,-16 14,-16" fill="#8c6d46" stroke="#2c241e" stroke-width="1.8" />
              <line x1="-5" y1="-8" x2="5" y2="-8" stroke="#2c241e" stroke-width="1.5" />
              <line x1="0" y1="-14" x2="0" y2="8" stroke="#2c241e" stroke-width="1.2" />
            </g>
            """)
        elif tier_val == "Village":
            # Cluster of thatched cottages with chimney smoke
            svg_elements.append("""
            <g filter="url(#hand-drawn)">
              <!-- Cottage 1 -->
              <rect x="-18" y="-10" width="20" height="18" fill="#ede1c7" stroke="#2c241e" stroke-width="1.8" />
              <polygon points="-8,-20 -21,-8 5,-8" fill="#c4a46a" stroke="#2c241e" stroke-width="1.5" />
              <!-- Cottage 2 -->
              <rect x="0" y="-6" width="18" height="14" fill="#ede1c7" stroke="#2c241e" stroke-width="1.8" />
              <polygon points="9,-16 -2,-4 20,-4" fill="#c4a46a" stroke="#2c241e" stroke-width="1.5" />
              <!-- Door -->
              <rect x="-11" y="-1" width="6" height="9" fill="#5c4033" />
            </g>
            """)
        elif tier_val == "Town":
            # Walled town gatehouse with stone towers and pennants
            svg_elements.append("""
            <g filter="url(#hand-drawn)">
              <!-- Left Tower -->
              <rect x="-24" y="-22" width="14" height="30" fill="#ede1c7" stroke="#2c241e" stroke-width="2" />
              <polygon points="-17,-30 -26,-22 -8,-22" fill="#8c2218" stroke="#2c241e" stroke-width="1.5" />
              <!-- Right Tower -->
              <rect x="10" y="-22" width="14" height="30" fill="#ede1c7" stroke="#2c241e" stroke-width="2" />
              <polygon points="17,-30 8,-22 26,-22" fill="#8c2218" stroke="#2c241e" stroke-width="1.5" />
              <!-- Center Gate Curtain Wall -->
              <rect x="-10" y="-12" width="20" height="20" fill="#ede1c7" stroke="#2c241e" stroke-width="2" />
              <!-- Arch Gate & Portcullis -->
              <path d="M -6 8 L -6 -2 A 6 6 0 0 1 6 -2 L 6 8 Z" fill="#2c241e" />
              <!-- Pennants -->
              <line x1="-17" y1="-30" x2="-17" y2="-36" stroke="#2c241e" stroke-width="1.5" />
              <polygon points="-17,-36 -7,-33 -17,-30" fill="#8c2218" />
              <line x1="17" y1="-30" x2="17" y2="-36" stroke="#2c241e" stroke-width="1.5" />
              <polygon points="17,-36 27,-33 17,-30" fill="#8c2218" />
            </g>
            """)
        elif tier_val == "Metropolis":
            # Grand Citadel & Cathedral Spire
            svg_elements.append("""
            <g filter="url(#hand-drawn)">
              <rect x="-30" y="-16" width="60" height="24" fill="#ede1c7" stroke="#2c241e" stroke-width="2.5" />
              <!-- Cathedral Spire -->
              <polygon points="0,-40 -10,-16 10,-16" fill="#8c2218" stroke="#2c241e" stroke-width="2" />
              <polygon points="-22,-28 -28,-16 -16,-16" fill="#5c4033" stroke="#2c241e" stroke-width="1.5" />
              <polygon points="22,-28 16,-16 28,-16" fill="#5c4033" stroke="#2c241e" stroke-width="1.5" />
              <!-- Rose Window -->
              <circle cx="0" cy="-6" r="5" fill="#f4ecd8" stroke="#2c241e" stroke-width="1.5" />
            </g>
            """)
        elif tier_val == "Border Gate":
            # Fortified Crenellated Border Gatehouse Keep with Iron Portcullis
            svg_elements.append("""
            <g class="border-gate-icon" filter="url(#hand-drawn)">
              <!-- Outer Flanking Curtain Walls -->
              <rect x="-32" y="-10" width="64" height="18" fill="#d9cbb1" stroke="#2c241e" stroke-width="2" />
              <!-- Central Crenellated Keep Battlements -->
              <path d="M -22 8 L -22 -24 L -16 -24 L -16 -18 L -10 -18 L -10 -24 L -4 -24 L -4 -18 L 4 -18 L 4 -24 L 10 -24 L 10 -18 L 16 -18 L 16 -24 L 22 -24 L 22 8 Z" fill="#e5d7be" stroke="#2c241e" stroke-width="2.2" />
              <!-- Iron Portcullis Archway -->
              <path d="M -9 8 L -9 -5 A 9 9 0 0 1 9 -5 L 9 8 Z" fill="#2c241e" />
              <line x1="-5" y1="-11" x2="-5" y2="8" stroke="#c4a46a" stroke-width="1.2" />
              <line x1="0" y1="-13" x2="0" y2="8" stroke="#c4a46a" stroke-width="1.2" />
              <line x1="5" y1="-11" x2="5" y2="8" stroke="#c4a46a" stroke-width="1.2" />
              <line x1="-9" y1="-2" x2="9" y2="-2" stroke="#c4a46a" stroke-width="1.1" />
              <line x1="-9" y1="3" x2="9" y2="3" stroke="#c4a46a" stroke-width="1.1" />
              <!-- Frontier Banner Standard -->
              <line x1="0" y1="-18" x2="0" y2="-33" stroke="#2c241e" stroke-width="1.8" />
              <polygon points="0,-33 14,-29 0,-25" fill="#7c2d12" stroke="#2c241e" stroke-width="1" />
            </g>
            """)
        else:  # Abandoned Ruin
            svg_elements.append("""
            <g filter="url(#hand-drawn)">
              <path d="M -16 8 L -16 -4 L -8 2 L 0 -12 L 8 -2 L 14 -8 L 16 8 Z" fill="#716253" stroke="#2c241e" stroke-width="2" />
              <text x="0" y="2" text-anchor="middle" font-family="'Cinzel Decorative', serif" font-size="11" fill="#fff">☠</text>
            </g>
            """)

        # Tiny Rural Processing Facility Icon (Waterwheel / Anvil / Sawpit)
        fac_val = getattr(node, "facility_type", None)
        if fac_val and fac_val != "None":
            if fac_val == "Watermill":
                svg_elements.append("""
                <g class="rural-mill-icon" data-facility="Watermill" transform="translate(27, -4)" filter="url(#hand-drawn)">
                  <title>Rural Watermill (Grinds Grain -> Fine Flour)</title>
                  <circle cx="0" cy="0" r="9" fill="#f4ecd8" stroke="#2d5a7b" stroke-width="1.8" />
                  <circle cx="0" cy="0" r="2.5" fill="#5c4033" />
                  <line x1="-9" y1="0" x2="9" y2="0" stroke="#5c4033" stroke-width="1.3" />
                  <line x1="0" y1="-9" x2="0" y2="9" stroke="#5c4033" stroke-width="1.3" />
                  <line x1="-6" y1="-6" x2="6" y2="6" stroke="#5c4033" stroke-width="1.1" />
                  <line x1="6" y1="-6" x2="-6" y2="6" stroke="#5c4033" stroke-width="1.1" />
                  <path d="M -9 11 Q -3 9 3 11 T 11 10" fill="none" stroke="#3b6e8c" stroke-width="1.5" />
                </g>
                """)
            elif fac_val == "Charcoal Bloomery":
                svg_elements.append("""
                <g class="rural-mill-icon" data-facility="Charcoal Bloomery" transform="translate(27, -4)" filter="url(#hand-drawn)">
                  <title>Rural Charcoal Bloomery (Smelts Iron Ore -> Wrought Iron Bars)</title>
                  <circle cx="0" cy="0" r="9.5" fill="#f4ecd8" stroke="#7c2d12" stroke-width="1.5" />
                  <!-- Anvil silhouette -->
                  <path d="M -6 -2 L 6 -2 L 4 1 L 2 1 L 3 5 L -4 5 L -3 1 L -6 -2 Z" fill="#2c241e" />
                  <!-- Ember glow -->
                  <circle cx="4" cy="-5" r="2.3" fill="#c2410c" />
                </g>
                """)
            elif fac_val == "Sawpit":
                svg_elements.append("""
                <g class="rural-mill-icon" data-facility="Sawpit" transform="translate(27, -4)" filter="url(#hand-drawn)">
                  <title>Rural Sawpit (Dresses Timber -> Seasoned Planks)</title>
                  <circle cx="0" cy="0" r="9.5" fill="#f4ecd8" stroke="#6b4f35" stroke-width="1.5" />
                  <line x1="-6" y1="-4" x2="6" y2="4" stroke="#6b4f35" stroke-width="2.4" stroke-linecap="round" />
                  <line x1="-6" y1="4" x2="6" y2="-4" stroke="#8c6d46" stroke-width="2.4" stroke-linecap="round" />
                </g>
                """)

        # Settlement Name Banner
        svg_elements.append(f"""
        <text x="0" y="-36" text-anchor="middle" font-family="'Cinzel Decorative', 'MedievalSharp', serif" font-size="15" font-weight="bold" fill="#1e1711" letter-spacing="1">
          {node.name.upper()}
        </text>
        """)

        # Subjective Tier & Handwritten Strikethroughs
        if node.previous_mapped_tier:
            prev_tier_val = node.previous_mapped_tier.value if hasattr(node.previous_mapped_tier, "value") else str(node.previous_mapped_tier)
            svg_elements.append(f"""
            <!-- Handwritten Strikethrough & Revision -->
            <g transform="translate(0, 24)" filter="url(#hand-drawn)">
              <!-- Old Tier with Red Quill Slash -->
              <text x="-35" y="0" text-anchor="middle" font-family="'IM Fell English', serif" font-size="12" font-style="italic" fill="#716253">
                {prev_tier_val}
              </text>
              <line x1="-58" y1="-3" x2="-12" y2="-3" stroke="#8c2218" stroke-width="2.2" stroke-linecap="round" />
              <!-- Revised New Tier -->
              <text x="25" y="0" text-anchor="middle" font-family="'IM Fell English', serif" font-size="12" font-weight="bold" fill="#8c2218">
                ➔ {tier_val} (Day {node.last_mapped_day})
              </text>
            </g>
            """)
        else:
            svg_elements.append(f"""
            <text x="0" y="22" text-anchor="middle" font-family="'IM Fell English', serif" font-size="12" font-style="italic" fill="#5c4033">
              {tier_val}
            </text>
            """)

        # Subordinate Relation / Border Status / Known Civic Traits badge
        badge_y = 38
        rel_val = getattr(node, "subordinate_relation", None)
        if tier_val == "Border Gate" and getattr(node, "border_to_realm_id", None):
            finfo = foreign_realms.get(node.border_to_realm_id, {})
            if finfo.get("crossed") or getattr(node, "border_crossed", False):
                gate_badge = f"Border Open • {finfo.get('realm_name', node.border_to_realm_name or 'Foreign')}"
                badge_stroke = "#166534"
                badge_fill = "#14532d"
            elif finfo.get("intel_discovered"):
                gate_badge = f"Border Checkpoint • {finfo.get('realm_name', 'Foreign')}"
                badge_stroke = "#7c2d12"
                badge_fill = "#7c2d12"
            else:
                gate_badge = "Fortified Border Checkpoint"
                badge_stroke = "#7c2d12"
                badge_fill = "#7c2d12"
            svg_elements.append(f"""
            <g transform="translate(0, {badge_y})">
              <rect x="-88" y="-9" width="176" height="17" rx="3" fill="#f4ecd8" stroke="{badge_stroke}" stroke-width="1" opacity="0.94" />
              <text x="0" y="3" text-anchor="middle" font-family="'IM Fell English', serif" font-size="9.5" font-weight="bold" fill="{badge_fill}">
                [{gate_badge}]
              </text>
            </g>
            """)
            badge_y += 18
        elif rel_val:
            if rel_val == "Debt-Bound Satellite":
                rel_label = f"Debt-Bound • {getattr(node, 'cash_injected_by_player', 0.0):.0f}/300g"
                rel_color = "#8c2218"
            elif rel_val == "Fixed-Treaty Village":
                rel_label = "Fixed-Treaty Compact"
                rel_color = "#2d5a7b"
            else:
                rel_label = "Emancipated Village"
                rel_color = "#166534"
            svg_elements.append(f"""
            <g transform="translate(0, {badge_y})">
              <rect x="-78" y="-9" width="156" height="17" rx="3" fill="#f4ecd8" stroke="{rel_color}" stroke-width="0.9" opacity="0.94" />
              <text x="0" y="3" text-anchor="middle" font-family="'IM Fell English', serif" font-size="9.5" font-weight="bold" fill="{rel_color}">
                [{rel_label}]
              </text>
            </g>
            """)
            badge_y += 18
        elif node.known_civic_traits:
            first_trait = node.known_civic_traits[0]
            short_trait = first_trait.split("/")[0].strip()
            svg_elements.append(f"""
            <g transform="translate(0, {badge_y})">
              <rect x="-65" y="-9" width="130" height="17" rx="3" fill="#f4ecd8" stroke="#8c6d46" stroke-width="0.8" opacity="0.9" />
              <text x="0" y="3" text-anchor="middle" font-family="'IM Fell English', serif" font-size="10" fill="#4a3b32">
                [{short_trait}]
              </text>
            </g>
            """)
            badge_y += 18

        # Merchant's Custom Handwritten Quill Note (from localStorage or node.margin_note)
        default_note = node.margin_note or ""
        svg_elements.append(f"""
        <text id="map-note-{cid}" x="0" y="{badge_y + 2}" text-anchor="middle" font-family="'Fondamento', 'Brush Script MT', cursive" font-size="13" font-style="italic" fill="#8c2218">
          {default_note}
        </text>
        """)

        # Player Location Wax Seal Marker
        if is_here:
            svg_elements.append(f"""
            <!-- YOU ARE HERE Sealing Wax Stamp -->
            <g transform="translate(0, -62)" filter="url(#hand-drawn)">
              <!-- Red Sealing Wax Medal -->
              <circle cx="0" cy="0" r="15" fill="#8c2218" stroke="#5c160e" stroke-width="2" />
              <circle cx="0" cy="0" r="11" fill="none" stroke="#f4ecd8" stroke-width="1" stroke-dasharray="3,2" />
              <text x="0" y="5" text-anchor="middle" font-size="13" fill="#f4ecd8">⚑</text>
              <!-- Ribbon Banner -->
              <rect x="-56" y="-28" width="112" height="18" rx="3" fill="#1e1711" stroke="#c4a46a" stroke-width="1.2" />
              <text x="0" y="-15" text-anchor="middle" font-family="'Cinzel Decorative', serif" font-size="10" font-weight="bold" fill="#f4ecd8" letter-spacing="1">
                YOU ARE HERE
              </text>
            </g>
            """)

        svg_elements.append("</g>")

    # Scale of Leagues / Days (Bottom Left)
    svg_elements.append(f"""
    <!-- Scale of Leagues -->
    <g transform="translate(60, {svg_h - 45})" filter="url(#hand-drawn)" opacity="0.85">
      <rect x="0" y="0" width="120" height="6" fill="#2c241e" />
      <rect x="0" y="0" width="40" height="6" fill="#f4ecd8" stroke="#2c241e" stroke-width="0.8" />
      <rect x="80" y="0" width="40" height="6" fill="#f4ecd8" stroke="#2c241e" stroke-width="0.8" />
      <line x1="0" y1="-4" x2="0" y2="10" stroke="#2c241e" stroke-width="1.5" />
      <line x1="40" y1="-4" x2="40" y2="10" stroke="#2c241e" stroke-width="1.5" />
      <line x1="80" y1="-4" x2="80" y2="10" stroke="#2c241e" stroke-width="1.5" />
      <line x1="120" y1="-4" x2="120" y2="10" stroke="#2c241e" stroke-width="1.5" />
      <text x="0" y="-7" font-family="'Cinzel Decorative', serif" font-size="9" fill="#2c241e">0</text>
      <text x="40" y="-7" font-family="'Cinzel Decorative', serif" font-size="9" fill="#2c241e">1d</text>
      <text x="80" y="-7" font-family="'Cinzel Decorative', serif" font-size="9" fill="#2c241e">2d</text>
      <text x="120" y="-7" font-family="'Cinzel Decorative', serif" font-size="9" fill="#2c241e">3 Days Travel</text>
      <text x="60" y="22" text-anchor="middle" font-family="'IM Fell English', serif" font-size="10" font-style="italic" fill="#5c4033">
        Scale of Merchant Wagon Marches
      </text>
    </g>
    """)

    svg_content = "\n".join(svg_elements)

    # 6. Prepare Interactive Knowledge Data for Inspector Drawer (JSON embedded)
    knowledge_payload: Dict[str, Any] = {
        "nodes": {},
        "roads": {},
        "foreign_realms": foreign_realms,
        "realm_visas": {
            rid: {
                "realm_id": v.realm_id,
                "realm_name": v.realm_name,
                "issued_day": v.issued_day,
                "expiry_day": v.expiry_day,
                "days_remaining": v.days_remaining(day),
                "is_expired": v.is_expired(day),
            }
            for rid, v in getattr(player, "realm_visas", {}).items()
        },
        "active_tax_leases": [
            {
                "tax_title": l.tax_title,
                "city_name": l.city_name,
                "days_remaining": max(0, l.expiry_day - day),
                "total_collected": round(l.total_collected, 1),
                "upfront_bid": round(l.upfront_bid, 1),
                "net_profit": round(l.net_profit, 1),
            }
            for l in getattr(player, "active_tax_leases", [])
            if getattr(l, "status", "ACTIVE") == "ACTIVE"
        ],
        "current_city": player.current_city,
        "current_road": player.current_road,
        "day": day,
    }

    for cid, node in nodes.items():
        beliefs_dict = {}
        if cid in player.knowledge.believed_prices:
            for comm, belief in player.knowledge.believed_prices[cid].items():
                beliefs_dict[comm] = {
                    "believed_price": round(belief.believed_price, 1),
                    "age_in_days": belief.age_in_days,
                    "credibility": round(belief.credibility, 2),
                    "source": belief.source,
                }
        market_meta = player.known_market_data.get(cid, {})
        knowledge_payload["nodes"][cid] = {
            "node": node.to_dict(),
            "believed_prices": beliefs_dict,
            "customs_posture": market_meta.get("known_customs_posture", "Unknown"),
            "customs_intel_day": market_meta.get("customs_intel_day", 0),
            "customs_intel_source": market_meta.get("customs_intel_source", "Unreported"),
        }

    for rid, road in roads.items():
        knowledge_payload["roads"][rid] = road.to_dict()

    knowledge_json = json.dumps(knowledge_payload)

    # 7. Tavern Marginalia Content
    whisper_items = []
    # Active & Expired Salvus Conductus Visas
    for v in getattr(player, "realm_visas", {}).values():
        rem = v.days_remaining(day)
        if rem < 0:
            whisper_items.append(
                f"<li><strong style='color:#8c2218;'>EXPIRED VISA:</strong> {v.realm_name} Salvus Conductus expired {abs(rem)}d ago! Renew before gate checks!</li>"
            )
        else:
            whisper_items.append(
                f"<li><strong>Salvus Conductus:</strong> {v.realm_name} — valid {rem}d (Expires Day {v.expiry_day:02d})</li>"
            )

    # Active Municipal Tax-Farm Leases
    for l in getattr(player, "active_tax_leases", []):
        if getattr(l, "status", "ACTIVE") == "ACTIVE":
            whisper_items.append(
                f"<li><strong>Tax-Farm Lease:</strong> {l.tax_title} ({l.city_name}) — {max(0, l.expiry_day - day)}d left, Collected {l.total_collected:.0f}g / Bid {l.upfront_bid:.0f}g</li>"
            )

    # Active scout missions
    for m in getattr(player, "active_scout_missions", []):
        if m.status in ("EN_ROUTE", "REPORT_WAITING"):
            status_text = "REPORT AWAITING COLLECTION!" if m.status == "REPORT_WAITING" else f"En Route (Returns Day {m.return_day:02d})"
            whisper_items.append(
                f"<li><strong>Outrider Scout:</strong> Surveying rural {m.target_name} ({m.target_biome}) — <em>{status_text}</em></li>"
            )

    # Tavern rumors
    for r in getattr(player.knowledge, "rumors", [])[-4:]:
        whisper_items.append(
            f"<li><strong>Tavern Rumor:</strong> \"{r.text}\" <span class='sub-src'>({r.source_npc}, Day {r.day_heard})</span></li>"
        )

    # Promissory Loan
    if getattr(player, "active_loan", None):
        loan = player.active_loan
        due_amt = getattr(loan, "total_due", getattr(loan, "principal_due", 0.0))
        whisper_items.append(
            f"<li><strong>Counting-House Debt:</strong> {due_amt:.0f}g due on Day {loan.due_day:02d} ({loan.guild_id})</li>"
        )

    if not whisper_items:
        whisper_items.append("<li><em>No pressing whispers or scout dispatches recorded at this hour.</em></li>")

    marginalia_html = "".join(whisper_items)

    # 8. Assemble Full HTML Document with Pan/Zoom, Inspector Drawer, and Auto-Sync
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Itinerarium Mercatoris — Merchant's Parchment Map</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Cinzel+Decorative:wght@700&family=Fondamento:ital@0;1&family=IM+Fell+English:ital@0;1&family=MedievalSharp&display=swap" rel="stylesheet">
  <style>
    :root {{
      --parchment-bg: #1e1711;
      --panel-bg: rgba(244, 236, 216, 0.95);
      --panel-border: #5c4033;
      --ink-dark: #1e1711;
      --ink-red: #8c2218;
      --ink-gold: #c4a46a;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: #140e0a;
      color: #ede1c7;
      font-family: 'IM Fell English', Georgia, serif;
      overflow: hidden;
      height: 100vh;
      display: flex;
      flex-direction: column;
      user-select: none;
    }}

    /* Top Bar */
    header {{
      background: #1e1711;
      border-bottom: 2px solid #5c4033;
      padding: 10px 24px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      z-index: 100;
      box-shadow: 0 4px 16px rgba(0,0,0,0.6);
    }}
    header h1 {{
      font-family: 'Cinzel Decorative', serif;
      font-size: 1.15rem;
      color: #e4d4b3;
      letter-spacing: 1px;
    }}
    .header-meta {{
      font-size: 0.9rem;
      color: #c4a46a;
    }}
    .sync-status {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 0.8rem;
      color: #8c6d46;
      background: #120b07;
      padding: 4px 10px;
      border-radius: 12px;
      border: 1px solid #3d2a1f;
    }}
    .sync-pulse {{
      width: 7px;
      height: 7px;
      background: #22c55e;
      border-radius: 50%;
      animation: pulse 2s infinite;
    }}
    @keyframes pulse {{
      0% {{ opacity: 0.4; }}
      50% {{ opacity: 1; }}
      100% {{ opacity: 0.4; }}
    }}

    /* Controls Bar */
    .controls {{
      display: flex;
      gap: 8px;
    }}
    .btn {{
      background: #2c2016;
      color: #e4d4b3;
      border: 1px solid #5c4033;
      padding: 5px 12px;
      border-radius: 4px;
      cursor: pointer;
      font-family: 'Cinzel Decorative', serif;
      font-size: 0.75rem;
      transition: all 0.15s ease;
    }}
    .btn:hover {{
      background: #8c2218;
      border-color: #c4a46a;
      color: #fff;
    }}

    /* Viewport & Canvas */
    #viewport {{
      flex: 1;
      position: relative;
      overflow: hidden;
      background: radial-gradient(circle at center, #261b13 0%, #100b08 100%);
      cursor: grab;
    }}
    #viewport.dragging {{
      cursor: grabbing;
    }}
    #map-svg {{
      position: absolute;
      top: 0;
      left: 0;
      width: {svg_w}px;
      height: {svg_h}px;
      transform-origin: 0 0;
      box-shadow: 0 0 50px rgba(0,0,0,0.8);
    }}

    /* Hover effects on interactive nodes */
    .settlement-node:hover rect,
    .settlement-node:hover polygon {{
      filter: drop-shadow(0 0 8px #c4a46a);
    }}
    .road-path:hover path {{
      stroke: #8c2218 !important;
      stroke-width: 4.5px !important;
    }}

    /* Inspector Side Flap Drawer */
    #inspector {{
      position: absolute;
      top: 16px;
      right: 16px;
      width: 360px;
      max-height: calc(100vh - 120px);
      background: var(--panel-bg);
      color: var(--ink-dark);
      border: 2px solid var(--panel-border);
      border-radius: 6px;
      box-shadow: -4px 6px 25px rgba(0,0,0,0.7);
      padding: 18px;
      overflow-y: auto;
      transform: translateX(400px);
      transition: transform 0.25s cubic-bezier(0.16, 1, 0.3, 1);
      z-index: 1000;
    }}
    #inspector.open {{
      transform: translateX(0);
    }}
    #inspector h2 {{
      font-family: 'Cinzel Decorative', serif;
      font-size: 1.25rem;
      color: var(--ink-red);
      border-bottom: 2px solid var(--panel-border);
      padding-bottom: 6px;
      margin-bottom: 8px;
    }}
    .close-btn {{
      float: right;
      cursor: pointer;
      font-weight: bold;
      font-size: 1.2rem;
      color: var(--ink-dark);
    }}
    .inspector-section {{
      margin-top: 14px;
      font-size: 0.92rem;
    }}
    .inspector-section h3 {{
      font-family: 'Cinzel Decorative', serif;
      font-size: 0.85rem;
      color: var(--panel-border);
      text-transform: uppercase;
      margin-bottom: 6px;
      border-bottom: 1px dashed #8c6d46;
    }}
    .price-table {{
      width: 100%;
      border-collapse: collapse;
      margin-top: 6px;
      font-size: 0.85rem;
    }}
    .price-table th, .price-table td {{
      padding: 4px 6px;
      text-align: left;
      border-bottom: 1px solid #d4c4a5;
    }}
    .price-table th {{
      background: rgba(92, 64, 51, 0.1);
      font-family: 'Cinzel Decorative', serif;
      font-size: 0.72rem;
    }}
    .custom-note-box {{
      width: 100%;
      min-height: 70px;
      margin-top: 6px;
      background: #fff8eb;
      border: 1px solid #8c6d46;
      border-radius: 4px;
      padding: 8px;
      font-family: 'Fondamento', 'Brush Script MT', cursive;
      font-size: 1.05rem;
      color: var(--ink-red);
      resize: vertical;
    }}

    /* Tavern Marginalia Box (Bottom Corner Drawer) */
    #marginalia {{
      position: absolute;
      bottom: 16px;
      left: 16px;
      width: 440px;
      max-height: 180px;
      background: rgba(30, 23, 17, 0.92);
      color: #ede1c7;
      border: 1px solid #5c4033;
      border-radius: 6px;
      padding: 12px 16px;
      overflow-y: auto;
      box-shadow: 0 4px 20px rgba(0,0,0,0.6);
      z-index: 500;
    }}
    #marginalia h3 {{
      font-family: 'Cinzel Decorative', serif;
      font-size: 0.8rem;
      color: #c4a46a;
      letter-spacing: 1px;
      margin-bottom: 6px;
      border-bottom: 1px solid #3d2a1f;
      padding-bottom: 3px;
    }}
    #marginalia ul {{
      list-style-type: none;
      font-size: 0.85rem;
    }}
    #marginalia li {{
      margin-bottom: 6px;
      line-height: 1.3;
    }}
    .sub-src {{
      font-size: 0.75rem;
      color: #8c6d46;
    }}
  </style>
</head>
<body>

  <header>
    <div>
      <h1>Tabula Itineraria Mercatoris</h1>
      <span class="header-meta">Travels of {player.name} • Epoch: Day {day:02d}</span>
    </div>
    <div class="sync-status">
      <span class="sync-pulse"></span>
      <span id="sync-text">Auto-Sync Active (1.5s)</span>
    </div>
    <div class="controls">
      <button class="btn" onclick="zoomIn()">Zoom +</button>
      <button class="btn" onclick="zoomOut()">Zoom −</button>
      <button class="btn" onclick="resetView()">Center Map</button>
    </div>
  </header>

  <div id="viewport">
    <div id="map-svg-container">
      <svg id="map-svg" viewBox="0 0 {svg_w} {svg_h}">
        {svg_content}
      </svg>
    </div>

    <!-- Inspector Flap -->
    <div id="inspector">
      <span class="close-btn" onclick="closeInspector()">&times;</span>
      <h2 id="ins-title">Settlement Intel</h2>
      <div id="ins-content">Select a town or road on the parchment to inspect notes.</div>
      
      <div class="inspector-section" id="ins-note-section">
        <h3>Merchant's Margin Scribble</h3>
        <textarea id="custom-merchant-note" class="custom-note-box" placeholder="Scratch personal notes onto this map node with your quill..."></textarea>
      </div>
    </div>

    <!-- Tavern Marginalia Cartouche -->
    <div id="marginalia">
      <h3>Taberna Marginalia • Unverified Whispers</h3>
      <ul>
        {marginalia_html}
      </ul>
    </div>
  </div>

  <script>
    // Embedded Knowledge Data from PlayerKnowledge (Fog of War)
    const knowledgeData = {knowledge_json};
    let selectedElementId = null;

    // Pan & Zoom Implementation with state persistence
    let panX = 0, panY = 0, scale = 0.85;
    let isDragging = false, startX = 0, startY = 0;
    const viewport = document.getElementById('viewport');
    const svgElem = document.getElementById('map-svg');

    function applyTransform() {{
      svgElem.style.transform = `translate(${{panX}}px, ${{panY}}px) scale(${{scale}})`;
      sessionStorage.setItem('map_panX', panX);
      sessionStorage.setItem('map_panY', panY);
      sessionStorage.setItem('map_scale', scale);
    }}

    function loadSavedView() {{
      const savedX = sessionStorage.getItem('map_panX');
      const savedY = sessionStorage.getItem('map_panY');
      const savedScale = sessionStorage.getItem('map_scale');
      if (savedX !== null) {{
        panX = parseFloat(savedX);
        panY = parseFloat(savedY);
        scale = parseFloat(savedScale);
      }} else {{
        // Center initial view
        panX = (viewport.clientWidth - {svg_w} * scale) / 2;
        panY = (viewport.clientHeight - {svg_h} * scale) / 2;
      }}
      applyTransform();
    }}

    function zoomIn() {{
      scale = Math.min(2.5, scale * 1.2);
      applyTransform();
    }}
    function zoomOut() {{
      scale = Math.max(0.4, scale / 1.2);
      applyTransform();
    }}
    function resetView() {{
      scale = 0.85;
      panX = (viewport.clientWidth - {svg_w} * scale) / 2;
      panY = (viewport.clientHeight - {svg_h} * scale) / 2;
      applyTransform();
    }}

    viewport.addEventListener('mousedown', (e) => {{
      if (e.target.closest('#inspector') || e.target.closest('#marginalia') || e.target.closest('.controls')) return;
      isDragging = true;
      viewport.classList.add('dragging');
      startX = e.clientX - panX;
      startY = e.clientY - panY;
    }});

    window.addEventListener('mousemove', (e) => {{
      if (!isDragging) return;
      panX = e.clientX - startX;
      panY = e.clientY - startY;
      applyTransform();
    }});

    window.addEventListener('mouseup', () => {{
      isDragging = false;
      viewport.classList.remove('dragging');
    }});

    viewport.addEventListener('wheel', (e) => {{
      e.preventDefault();
      const zoomFactor = e.deltaY < 0 ? 1.1 : 0.9;
      scale = Math.min(2.5, Math.max(0.4, scale * zoomFactor));
      applyTransform();
    }}, {{ passive: false }});

    // Inspector Flap Implementation
    function inspectNode(cid) {{
      selectedElementId = cid;
      sessionStorage.setItem('ins_selected_id', cid);
      const data = knowledgeData.nodes[cid];
      if (!data) return;

      document.getElementById('ins-title').innerText = data.node.name.toUpperCase();
      
      let html = `<p><strong>Tier:</strong> ${{data.node.mapped_tier}}`;
      if (data.node.previous_mapped_tier) {{
        html += ` <span style="color:#8c2218; font-style:italic;">(Revised from ${{data.node.previous_mapped_tier}})</span>`;
      }}
      html += `</p>`;
      if (data.node.realm_name) {{
        html += `<p><strong>Realm:</strong> ${{data.node.realm_name}}</p>`;
      }}
      if (data.node.region_name) {{
        html += `<p><strong>Province:</strong> ${{data.node.region_name}}</p>`;
      }}
      html += `<p><strong>Last Visited:</strong> Day ${{data.node.last_mapped_day}}</p>`;

      if (data.node.mapped_tier === 'Border Gate' && data.node.border_to_realm_id) {{
        const fr = (knowledgeData.foreign_realms || {{}})[data.node.border_to_realm_id];
        html += `<div class="inspector-section"><h3>Frontier Checkpoint Dossier</h3>`;
        if (fr && fr.intel_discovered) {{
          const bans = (fr.contraband_goods && fr.contraband_goods.length > 0) ? fr.contraband_goods.join(", ") : "None";
          const shorts = (fr.rumored_shortages && fr.rumored_shortages.length > 0) ? fr.rumored_shortages.join(", ") : "Unknown";
          html += `<p><strong>Foreign Realm:</strong> ${{fr.realm_name}}</p>`;
          html += `<p><strong>Scale & Wealth:</strong> ${{fr.size}} • ${{fr.wealth_tier}}</p>`;
          html += `<p><strong>Political Ethos:</strong> ${{fr.ethos}}</p>`;
          html += `<p><strong>Salvus Conductus Visa:</strong> ${{fr.entry_visa_cost}}g (25 Days)</p>`;
          html += `<p><strong>Guild Surety Required:</strong> ${{fr.requires_guild_surety ? 'Yes (or ' + fr.surety_bond_amount + 'g Bond)' : 'No'}}</p>`;
          html += `<p><strong>Contraband Bans:</strong> <span style="color:#8c2218; font-weight:bold;">${{bans}}</span></p>`;
          html += `<p><strong>Rumored Shortages:</strong> ${{shorts}}</p>`;
          html += `<p><strong>Border Status:</strong> ${{fr.crossed ? 'OPEN (Crossed)' : 'CLOSED (Requires Inspection)'}}</p>`;
        }} else {{
          html += `<p><em>Unmapped foreign territory lies beyond the curtain wall. Visit the Border Inn to question foreign carters about paperwork and contraband rules.</em></p>`;
        }}
        html += `</div>`;
      }} else {{
        html += `<p><strong>Customs Posture:</strong> ${{data.customs_posture}} <span style="font-size:0.8rem; color:#716253;">(Day ${{data.customs_intel_day}}, ${{data.customs_intel_source}})</span></p>`;
      }}

      if (data.node.subordinate_relation) {{
        html += `<div class="inspector-section"><h3>Rural Vassalage</h3>`;
        html += `<p><strong>Compact:</strong> ${{data.node.subordinate_relation}}</p>`;
        if (data.node.subordinate_relation === 'Debt-Bound Satellite') {{
          html += `<p><strong>Hard-Coin Injected:</strong> ${{Math.round(data.node.cash_injected_by_player || 0)}}g / 300g <span style="font-size:0.8rem; color:#8c2218;">(35%–50% Cash Discount)</span></p>`;
        }}
        html += `</div>`;
      }}

      if (data.node.facility_type && data.node.facility_type !== 'None') {{
        html += `<div class="inspector-section"><h3>Processing Facility</h3><p><strong>${{data.node.facility_type}}</strong> — Value-added refinement reduces cargo weight and raises urban resale prices.</p></div>`;
      }}

      if (data.node.known_civic_traits && data.node.known_civic_traits.length > 0) {{
        html += `<div class="inspector-section"><h3>Known Civic Traits</h3><p>${{data.node.known_civic_traits.join(", ")}}</p></div>`;
      }}

      // Believed Prices Table
      html += `<div class="inspector-section"><h3>Subjective Price Ledger</h3>`;
      html += `<table class="price-table"><tr><th>Commodity</th><th>Believed</th><th>Staleness</th><th>Credibility</th></tr>`;
      for (const [comm, belief] of Object.entries(data.believed_prices)) {{
        html += `<tr>
          <td><strong>${{comm}}</strong></td>
          <td>${{belief.believed_price}}g</td>
          <td>${{belief.age_in_days}}d old</td>
          <td>${{Math.round(belief.credibility * 100)}}%</td>
        </tr>`;
      }}
      html += `</table></div>`;

      document.getElementById('ins-content').innerHTML = html;
      document.getElementById('ins-note-section').style.display = 'block';

      // Load custom note from localStorage
      const savedNote = localStorage.getItem('merchant_note_' + cid) || data.node.margin_note || '';
      document.getElementById('custom-merchant-note').value = savedNote;

      document.getElementById('inspector').classList.add('open');
    }}

    function inspectRoad(rid) {{
      selectedElementId = rid;
      sessionStorage.setItem('ins_selected_id', rid);
      const road = knowledgeData.roads[rid];
      if (!road) return;

      const nodeA = knowledgeData.nodes[road.city_a]?.node.name || road.city_a;
      const nodeB = knowledgeData.nodes[road.city_b]?.node.name || road.city_b;

      document.getElementById('ins-title').innerText = `${{nodeA}} ➔ ${{nodeB}}`;
      
      let html = `<p><strong>Road Class:</strong> ${{road.is_rural_spur ? 'Off-Road Rural Satellite Spur' : 'Established Royal Highway'}}</p>`;
      html += `<p><strong>Distance:</strong> ${{road.distance_days}} Days Travel</p>`;
      html += `<p><strong>Terrain:</strong> ${{road.mapped_terrain}}</p>`;
      html += `<p><strong>Trail Quality:</strong> ${{Math.round(road.mapped_quality * 100)}}% Condition</p>`;
      html += `<p><strong>Crossing:</strong> ${{road.mapped_crossing_type}}</p>`;
      html += `<p><strong>Bridge Status:</strong> <span style="font-weight:bold; color:${{road.mapped_bridge_status === 'Destroyed' ? '#8c2218' : '#2c241e'}}">${{road.mapped_bridge_status}}</span></p>`;
      html += `<p><strong>Pontage Toll:</strong> ${{road.mapped_pontage}}</p>`;
      html += `<p><strong>Intel Recorded:</strong> Day ${{road.last_mapped_day}}</p>`;

      document.getElementById('ins-content').innerHTML = html;
      document.getElementById('ins-note-section').style.display = 'none';
      document.getElementById('inspector').classList.add('open');
    }}

    function closeInspector() {{
      document.getElementById('inspector').classList.remove('open');
      sessionStorage.removeItem('ins_selected_id');
      selectedElementId = null;
    }}

    // Note Input Listener
    document.getElementById('custom-merchant-note').addEventListener('input', (e) => {{
      if (!selectedElementId) return;
      const text = e.target.value;
      localStorage.setItem('merchant_note_' + selectedElementId, text);
      const mapNoteElem = document.getElementById('map-note-' + selectedElementId);
      if (mapNoteElem) {{
        mapNoteElem.textContent = text;
      }}
    }});

    // Restore saved notes on map on startup
    function restoreAllMapNotes() {{
      for (const cid of Object.keys(knowledgeData.nodes)) {{
        const saved = localStorage.getItem('merchant_note_' + cid);
        if (saved) {{
          const mapNoteElem = document.getElementById('map-note-' + cid);
          if (mapNoteElem) mapNoteElem.textContent = saved;
        }}
      }}
    }}

    // Attach click events to nodes and roads
    document.querySelectorAll('.settlement-node').forEach(node => {{
      node.addEventListener('click', (e) => {{
        e.stopPropagation();
        const cid = node.getAttribute('data-node-id');
        inspectNode(cid);
      }});
    }});

    document.querySelectorAll('.road-path').forEach(road => {{
      road.addEventListener('click', (e) => {{
        e.stopPropagation();
        const rid = road.getAttribute('data-road-id');
        inspectRoad(rid);
      }});
    }});

    // Auto-Sync Poller
    let lastSyncVersion = null;
    async function checkAutoSync() {{
      try {{
        const res = await fetch('map_sync_state.json?nocache=' + Date.now());
        if (res.ok) {{
          const sync = await res.json();
          if (lastSyncVersion === null) {{
            lastSyncVersion = sync.version;
          }} else if (sync.version !== lastSyncVersion) {{
            console.log("Parchment map update detected from terminal clock! Reloading view...");
            location.reload();
          }}
        }}
      }} catch (err) {{
        // Network / file access quiet ignore
      }}
    }}
    setInterval(checkAutoSync, 1500);

    // Initial Startup
    loadSavedView();
    restoreAllMapNotes();
    const prevSel = sessionStorage.getItem('ins_selected_id');
    if (prevSel) {{
      if (knowledgeData.nodes[prevSel]) inspectNode(prevSel);
      else if (knowledgeData.roads[prevSel]) inspectRoad(prevSel);
    }}
  </script>
</body>
</html>
"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    return output_path
