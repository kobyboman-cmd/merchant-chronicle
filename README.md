# Merchant Chronicle - Core Simulation Engine (Phase 1)

> **Forensic Economics & Causal Provenance Engine**  
> Inspired by *Dwarf Fortress* (Legends / Kruggsmash storytelling) and *Spice and Wolf* (forensic arbitrage, information asymmetry, and merchant survival).

---

## 1. Vision & Core Philosophy

In traditional economic games, prices fluctuate randomly or via simple noise functions. In **Merchant Chronicle**, **no market price changes, famine begins, or army demobilizes without a traceable, multi-step "Why".**

Every non-routine event in the world is committed to a **Causal Provenance Graph (Directed Acyclic Graph)**. If swords in a border garrison suddenly crash by 70%, that crash is strictly connected back to a sequence of events:
1. **Root Shock**: An iron mine shaft collapses in a distant mountain citadel.
2. **Political Shift**: The citadel council signs an emergency truce with northern clans to conserve arms.
3. **Demand Crash**: The border fortress stands down 200 mercenaries and slashes weapons procurement.
4. **Rival Dump & Crash**: An AI rival merchant arrives loaded with swords, discovers closed garrison gates, and panic-dumps 55 blades onto the public market.

Furthermore, following the principle of **information asymmetry**, the player only discovers the links they physically encounter or forensically investigate in taverns and guildhalls. Anything upstream that remains undiscovered is categorized as an **Unresolved Mystery**, giving downstream Narrative LLMs strict grounding rules to avoid hallucinations.

---

## 2. Architecture

```mermaid
graph TD
    subgraph World Graph
        O[Oakhaven: Agricultural River Town]
        K[Kraghold: Iron-Mining Citadel]
        D[Dunmere: Border Fortress]
        V[Vaelis: Maritime Trade Hub]
        R1[Road: Foothill Byway]
        R2[Road: Iron Pass]
        R3[Road: Eastern March]
        R4[Road: King's River Way]
        R5[Road: Wild Moor Trail]
    end

    subgraph Causal Provenance Graph (DAG)
        EV1[Root Shock: Mine Collapse] --> EV2[Political Shift: Truce Signed]
        EV2 --> EV3[Demand Crash: Garrison Demobilizes]
        EV3 --> EV4[Rival Dump: Alden Dumps Weapons]
        EV4 --> EV5[Market Crash: Dunmere Weapons -72%]
    end

    subgraph Agents & Protagonist
        AI[Rival Caravans: State Machine & Arbitrage]
        P[Player Protagonist: Lawrence]
        PK[Player Knowledge: Believed Prices & Rumors]
        INV[Forensic Tavern Investigation]
    end

    subgraph Chronicler Exporter (Day 30)
        EXP[chronicler_exporter.py]
        EXP --> JL[1. Player Journey Log]
        EXP --> VC[2. Verified Causal Chains]
        EXP --> UM[3. Unresolved Mysteries for LLM]
    end

    O <--> R1 <--> K
    K <--> R2 <--> D
    D <--> R3 <--> V
    O <--> R4 <--> V
    O <--> R5 <--> D

    EV4 -. Price Impact > 15% .-> AI
    INV --> PK
    INV --> EV4
    EXP --> JSON[month_1_chronicle_payload.json]
```

---

## 3. Directory Layout

```
merchant_chronicle/
├── engine/
│   ├── __init__.py            # Module exports
│   ├── models.py              # Commodity, CausalEvent, City, Road, PriceBelief, Rumor, JourneyEntry
│   ├── world.py               # WorldGraph: 4 cities, 5 trade routes, traffic & degradation dynamics
│   ├── ledger.py              # CausalLedger: DAG storage, trace_provenance(), investigation, mysteries
│   ├── economy.py             # Supply/demand elasticity formulas, daily production/consumption
│   ├── agents.py              # RivalCaravan: AI arbitrage, travel progress, guard hiring, market dumping
│   ├── player.py              # Player: Journey log, price belief aging, travel, tavern investigations
│   └── simulation.py          # SimulationEngine: 30-day clock coordination & scheduled world shocks
├── chronicler_exporter.py     # Day 30 LLM payload generator (month_1_chronicle_payload.json)
├── sim_test.py                # 30-Day simulation test harness with multi-step causal cascade
├── tests/
│   └── test_simulation.py    # Unit tests for DAG, economy, world, and exporter
├── month_1_chronicle_payload.json # Generated end-of-month structured LLM payload
└── README.md                  # System overview and documentation
```

---

## 4. Key Systems

### 4.1 The Causal Provenance Graph (`CausalLedger`)
- Every non-routine world shift generates a `CausalEvent`:
  - `event_id`: Unique identifier
  - `day`: Simulation tick
  - `parent_event_id`: Upstream cause (`None` for root shocks)
  - `location_id`: City or Road ID
  - `event_type`: `ROOT_SHOCK`, `POLITICAL_SHIFT`, `DEMAND_CRASH`, `RIVAL_DUMP`, etc.
  - `mechanical_delta`: Exact math changes (`{"Weapons_price_delta_pct": -0.718, "dumped_quantity": 55}`)
  - `truth_summary`: Factual 1-sentence description
  - `discovered_by_player`: Epistemic visibility flag
- `trace_provenance(event_id)`: Traverses backward along `parent_event_id` to root cause and returns the ordered chronological sequence.

### 4.2 Economic Formula & Scarcity Curves
Prices adapt nonlinearly based on inventory relative to civic target inventory:
$$\text{Price} = P_{\text{base}} \times \left( \frac{I_{\text{target}}}{\max(1.0, I)} \right)^{\gamma}$$
- $\gamma$ represents local commodity elasticity (e.g. 1.6 for Weapons at a fortress, 0.8 for Grain).
- Bounded within $[0.20 \times P_{\text{base}}, 5.00 \times P_{\text{base}}]$.

### 4.3 Road Dynamics
- Road traversal by caravans and players clears paths and suppresses threats:
  - `road_quality = min(1.0, road_quality + 0.02)`
  - `danger_level = max(0.05, danger_level - 0.03)`
- Unused roads decay each day from weather and neglect:
  - `road_quality = max(0.10, road_quality - 0.004)`
  - `danger_level = min(0.95, danger_level + 0.006)`

### 4.4 Information Asymmetry & Forensic Investigation
- The player does NOT have omniscient knowledge. Price beliefs in unvisited cities age daily and lose credibility.
- `investigate_local_market(city_id, depth)`: The player spends gold and time in taverns and guildhalls to flip `discovered_by_player = True` on local events and trace backwards up the DAG up to `depth` levels.
- Partial investigations leave the deepest upstream causes hidden, generating **Unresolved Mysteries**.

### 4.5 The Chronicler Exporter (`month_1_chronicle_payload.json`)
The exported payload strictly partitions data into three categories to feed a future Narrative LLM without hallucination:
1. `player_journey_log`: Direct eyewitness account (trades, costs, arrivals, ambushes).
2. `verified_causal_chains`: Chains where every link from root shock to local symptom was verified by the player.
3. `unresolved_mysteries`: Observed symptoms whose upstream causes remain undiscovered. The payload explicitly instructs the LLM:
   > *"The player observed the symptom at Dunmere and knows the garrison demobilized, but the upstream root cause remains hidden. DO NOT reveal the hidden root cause or invent an explanation. Frame this as an unresolved economic mystery or a topic of heated merchant speculation."*

### 4.6 Interactive Terminal Game & Information Asymmetry (`play_game.py`)
In Phase 2, the engine is fully playable via a terminal TUI powered by `rich`:
- **True Information Asymmetry**: Distant city markets NEVER display live prices. Instead, `player.known_market_data` tracks stale believed prices, age in days, and sources (`"Personal Visit"`, `"Tavern Rumor"`, `"Merchant Guild Registry"`). Standing in a city updates its market to live (0 days old).
- **Tavern Mechanics**:
  - *Gather Road Gossip (5g)*: Buys tankards of ale for passing teamsters, updating believed prices for 1–2 distant cities with authentic rumor distortion.
  - *Forensic Market Inquiry (Tier 1: 15g / Tier 2: 40g)*: Investigates local price anomalies via `ledger.investigate(city, depth=1 or 2)`, uncovering causal links and logging them to the Traveling Ledger.
- **Named Mercenary Retainers (`engine/mercenaries.py`)**:
  - Replace raw guard counts with persistent retainers featuring traits: `Greedy`, `Stoic`, `Superstitious`, and `Veteran`.
  - Daily wages and rations are automatically deducted each day. If wages are unpaid (payroll default), Greedy retainers seize cargo or desert, Stoics endure morale penalties, and superstitious retainers mutiny.
- **Interactive Road Crises (`engine/crises.py`)**:
  - Traversal pauses when danger checks trigger procedural hazards: *Bandit Checkpoint*, *Washed-Out Mire*, or *Moor Stalker*.
  - Presents non-combat executive merchant decisions: e.g. ordering a mercenary shield wall (checks combat skill; Greedy retainers demand hazard bonuses), paying tolls in coin, or jettisoning bulk cargo to cross mud bogs.
- **End-of-Month Counting-House Reckoning (Day 30)**:
  - Closes the books on Day 30, tallies net profits, exports `month_1_chronicle_payload.json`, and invokes `chronicler_narrator.py` to draft the monthly *Spice and Wolf* / *Kruggsmash* chapter.

---

## 5. Running the Game, Simulation & Tests

### Play Interactive Terminal Game
```bash
python play_game.py
```

### Run Automated Headless Demo (Non-Interactive)
```bash
python play_game.py --demo
```

### Execute the 30-Day Cascade Simulation Harness
```bash
python sim_test.py
```

### Run Unit Tests
```bash
# Targeted Phase 1 & 2 test runner
python test_engine.py

# Full test discovery suite
python -m unittest discover tests
```

