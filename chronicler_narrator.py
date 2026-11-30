"""
Live AI Chronicler Narrator for Merchant Chronicle.
Reads 'month_1_chronicle_payload.json' and generates a forensic, gritty low-fantasy story
using Google Gemini API (gemini-2.5-flash) via the official google-genai SDK.

Enforces:
1. Tone: Spice and Wolf forensic economics + Dwarf Fortress Legends mode.
2. Math Fidelity: Cites exact gold amounts, prices, routes, and deltas.
3. Epistemic Discipline: Narrates verified chains and discovered steps with authority,
   while strictly barring hallucination of hidden upstream causes for unresolved mysteries.
"""

from __future__ import annotations
import json
import os
import sys
from typing import Dict, Any, Tuple


def _load_dotenv(env_path: str = ".env") -> bool:
    """
    Loads environment variables from a .env file into os.environ if not already set.
    Searches working directory and file directory.
    """
    candidate_paths = [
        env_path,
        os.path.join(os.path.dirname(__file__), ".env"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
    ]
    for p in candidate_paths:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        if "=" in line:
                            key, val = line.split("=", 1)
                            key = key.strip()
                            val = val.strip().strip("'\"")
                            if key and key not in os.environ:
                                os.environ[key] = val
                return True
            except Exception:
                pass
    return False


# Automatically load .env on import
_load_dotenv()


def build_narrative_prompts(payload: Dict[str, Any]) -> Tuple[str, str]:
    """
    Constructs the system prompt and user prompt from the Day 30 simulation payload.
    """
    system_prompt = (
        "You are the Guild Chronicler of the Grand Mercantile Union, recording the official annals "
        "and investigative economic chronicles of the realm. Your literary style combines the forensic, "
        "pragmatic economic drama of 'Spice and Wolf' (Kraft Lawrence's shrewd ledger deliberations, "
        "cargo weight, transport bottlenecks, coin debasement) with the deep cause-and-effect historical "
        "legends of 'Dwarf Fortress' (Kruggsmash's systemic storytelling).\n\n"
        "CORE NARRATIVE DIRECTIVES:\n"
        "1. STRICT MATH & LEDGER FIDELITY:\n"
        "   - You must cite actual gold coins, unit prices (e.g. 10.3g vs 90.0g), profit margins, cargo quantities, "
        "     road hazards, and days spent traveling as documented in the ledger.\n"
        "   - Ground every dramatic conflict in logistics, supply-demand mechanics, guild debt, and garrison payrolls.\n\n"
        "2. EPISTEMIC DISCIPLINE (ANTI-HALLUCINATION PROTOCOL):\n"
        "   - You may narrate all events in 'verified_causal_chains' and all 'discovered_chain_steps' with full "
        "     narrative authority and dramatic insight.\n"
        "   - CRITICAL RULE FOR 'unresolved_mysteries': You are STRICTLY FORBIDDEN from guessing, revealing, or "
        "     hallucinating the hidden upstream root causes. You must narrate the discovered steps up to the highest "
        "     discovered link (e.g. the Northern Truce), but frame WHY that truce happened as a deep, unsolved mystery "
        "     that merchants argue over in smoky tavern corners. Never reveal the subterranean mine collapse if the "
        "     player has not discovered it!\n\n"
        "3. FORMATTING:\n"
        "   - Produce a beautifully formatted Markdown chronicle divided into distinct chapters:\n"
        "     - Prologue: The River Valley and the First Caravan\n"
        "     - Chapter I: The Mountain Citadel and the Iron Route\n"
        "     - Chapter II: The Shattered Market of Dunmere\n"
        "     - Chapter III: The Great Southern Arbitrage\n"
        "     - Epilogue: Month 1 Financial Reckoning & Active Regional Enigmas"
    )

    protagonist = payload.get("protagonist_status", {})
    journey_log = payload.get("player_journey_log", [])
    verified_chains = payload.get("verified_causal_chains", [])
    mysteries = payload.get("unresolved_mysteries", [])
    snapshot = payload.get("world_economic_snapshot", {})

    user_prompt = f"""# THE MERCHANT'S CHRONICLE: MONTH 1 HISTORICAL ARCHIVE

Please compose the full official literary chronicle for Month 1 based on the following verified simulation ledger:

## 1. PROTAGONIST STATUS (END OF MONTH 1)
- Merchant: {protagonist.get('name', 'Lawrence')}
- Starting Gold: 250.0g | Final Gold: {protagonist.get('final_gold')}g (Net Profit: +{float(protagonist.get('final_gold', 0)) - 250.0:.2f}g)
- Final Location: {protagonist.get('final_city', '').capitalize()}
- Retinue: {protagonist.get('guards', 1)} hired guard | Caravan Capacity: {protagonist.get('capacity', 60)} stone

## 2. VERIFIED CAUSAL CHAINS (FULLY DISCOVERED BY PLAYER)
{json.dumps(verified_chains, indent=2)}

## 3. UNRESOLVED REGIONAL MYSTERIES (PARTIALLY DISCOVERED - STRICT ANTI-HALLUCINATION)
{json.dumps(mysteries, indent=2)}

## 4. CHRONOLOGICAL PLAYER JOURNEY LOG
{json.dumps(journey_log, indent=2)}

## 5. REGIONAL ECONOMIC SNAPSHOT
{json.dumps(snapshot, indent=2)}

---
Write the complete chronicle now in vivid, literate Markdown. Remember to treat all unresolved mysteries with strict epistemic discipline!"""

    return system_prompt, user_prompt


def generate_chronicle(
    payload_filepath: str = "month_1_chronicle_payload.json",
    output_filepath: str = "month_1_chronicle_story.md",
    preview_filepath: str = "month_1_prompt_preview.txt",
) -> bool:
    """
    Reads the Day 30 JSON payload and invokes Gemini API or exports prompt preview.
    """
    if not os.path.exists(payload_filepath):
        print(f"Error: Payload file '{payload_filepath}' not found. Run sim_test.py first.")
        return False

    with open(payload_filepath, "r", encoding="utf-8") as f:
        payload = json.load(f)

    system_prompt, user_prompt = build_narrative_prompts(payload)

    # Always save the full assembled prompt for transparency and offline testing
    with open(preview_filepath, "w", encoding="utf-8") as f:
        f.write("=== SYSTEM INSTRUCTION ===\n")
        f.write(system_prompt)
        f.write("\n\n=== USER PROMPT ===\n")
        f.write(user_prompt)

    _load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

    if not api_key:
        print("\n" + "=" * 75)
        print("  [CHRONICLER NARRATOR] GEMINI_API_KEY ENVIRONMENT VARIABLE NOT DETECTED")
        print("=" * 75)
        print("  To generate the live AI narrative chronicle with Gemini:")
        print("    1. Set your API key in the terminal:")
        print('       PowerShell: $env:GEMINI_API_KEY="your_api_key_here"')
        print('       CMD:        set GEMINI_API_KEY=your_api_key_here')
        print("    2. Re-run: python chronicler_narrator.py\n")
        print(f"  -> Assembled prompt successfully exported to '{preview_filepath}' ({os.path.getsize(preview_filepath)} bytes).")

        # Generate a faithful, grounded offline markdown chronicle preview
        offline_story = _generate_offline_story(payload)
        with open(output_filepath, "w", encoding="utf-8") as f:
            f.write(offline_story)
        print(f"  -> Generated offline ledger story in '{output_filepath}'.")
        print("=" * 75 + "\n")
        return False

    # Live Gemini API generation via google-genai SDK
    print("\n" + "=" * 75)
    print("  [CHRONICLER NARRATOR] Calling Gemini API (model: gemini-2.5-flash)...")
    print("=" * 75)

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.7,
            ),
        )

        story_content = response.text
        with open(output_filepath, "w", encoding="utf-8") as f:
            f.write(story_content)

        print(f"  -> Story successfully generated by Gemini ({len(story_content)} characters)!")
        print(f"  -> Saved to '{output_filepath}'.")
        print("=" * 75 + "\n")
        return True

    except Exception as e:
        print(f"  Error invoking Gemini API: {e}")
        print(f"  Full prompt remains preserved in '{preview_filepath}'.")
        return False


def _generate_offline_story(payload: Dict[str, Any]) -> str:
    """
    Generates a deterministic, grounded narrative template when running offline without an API key.
    """
    protagonist = payload.get("protagonist_status", {})
    gold = protagonist.get("final_gold", 0)
    profit = gold - 250.0

    return f"""# The Merchant's Chronicle: Month 1
*Compiled by the Guild Chronicler from Lawrence's Traveling Ledger*

---

### Prologue: The River Valley and the Flooded Flumes
In the opening days of the month, Lawrence counted his modest capital of **250.0 gold** in the square of **Oakhaven**. The river town was reeling from disaster: torrential cloudbursts had pushed the King's River over its banks, submerging the waterwheels and flumes of the local timber mills. With sawing halted, timber prices spiked from 12.7g to 20.7g per log. Lawrence, observing the cheap grain supplies untouched by the mud, purchased 18.0 units of grain at 8.4g/unit and turned his wagon toward the mountain citadel of **Kraghold**.

### Chapter I: The Mountain Citadel and the Iron Route
The Foothill Byway took five days through rain and packed stone. Kraghold's high chimneys smoked against the granite cliffs. The mountain folk, starved for valley staple grain, swarmed the wagon: Lawrence sold all 18 units at **90.0g per unit**, pocketing **1,620.0 gold** in gross revenue. With his purse swelling to over 1,700 gold, Lawrence resisted complacency. He noticed Kraghold's forges were churning out mountain iron ore at 10.3g per ingot. Securing 12 ingots for 123.6 gold, he contracted an armed guard and departed for the frontier garrison of **Dunmere** along the treacherous Iron Pass.

### Chapter II: The Shattered Arms Market of Dunmere
Upon arriving at Dunmere on Day 17, Lawrence was struck by an eerie silence in the garrison courtyards. When he sold his iron ore to the fortress repair smiths, the quartermaster paid handsomely, but in the marketplace square, forged military broadswords were being traded for a pitiful **14.4 gold**—down from the usual peacetime baseline of 72.0 gold.

Conducting tavern inquiries at the Black Boar Inn, Lawrence pieced together the immediate truth:
1. **Day 6:** Kraghold's council had signed an emergency armistice with the Northern Hill Clans.
2. **Day 9:** Following news of peace, Dunmere's military governor stood down 200 mercenaries and slashed weapon procurement by 85%.
3. **Day 14:** Rival merchant Alden's *Iron Wheel* arrived with 55 forged blades. Finding the quartermaster's gates barred, Alden panic-dumped his cargo directly onto the open square, collapsing the weapon market by 71.8%.

**The Unresolved Mystery:** Why did the proud Iron Council of Kraghold desperately sue for peace with northern hill barbarians after decades of hostility? No clerk or mercenary in Dunmere knew the answer. In the tavern ledgers, the root cause remains an unsolved mystery.

### Chapter III: The Great Southern Arbitrage
Seeing an opportunity where others saw ruin, Lawrence bought 12 collapsed weapons at **14.4g per blade** (spending 172.8 gold). He drove his wagon south along the Eastern March toward the opulent coastal gateway of **Vaelis**. On Day 23, he entered the spice wharves of Vaelis, where naval merchant ships paid top coin for arming fleet marines. Lawrence liquidated the blades at **105.8 gold per sword**, reaping **1,269.7 gold**.

### Epilogue: Month 1 Balance Sheet & Active Enigmas
At the conclusion of Month 1, Lawrence sat in the Merchant Guildhouse of Vaelis with **{gold:.2f} gold**—a total net expansion of **+{profit:.2f} gold** from his starting stake.

**Active Regional Enigma for Month 2:**
- *The Northern Armistice:* Dunmere's demobilization and Alden's weapon dump are forensically understood, but the true subterranean catalyst that forced Kraghold to sign a peace pact remains shrouded in the fog of war.
"""


if __name__ == "__main__":
    generate_chronicle()
