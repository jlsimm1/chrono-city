#!/usr/bin/env python3
"""
Chrono-City Procedural Pack Generator
Queries OpenStreetMap Nominatim, Wikidata SPARQL, Overpass API, and Wikipedia
to auto-generate a playable City Pack JSON conforming to public/packs/schema-v1.json.

Usage:
    python pipeline/generate_city.py --city "Pittsburgh" --state "Pennsylvania" --tree "Eastern Hemlock"
"""

import argparse
import json
import os
import re
from typing import Dict, Any
import requests

HEADERS = {"User-Agent": "ChronoCityAdventureGenerator/1.0 (https://github.com/chrono-city)"}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def get_city_geo(city_name: str, state: str) -> Dict[str, Any]:
    url = "https://nominatim.openstreetmap.org/search"
    params = {
        "city": city_name,
        "state": state,
        "country": "USA",
        "format": "json",
        "extratags": 1,
        "limit": 1,
    }
    resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if not data:
        raise ValueError(f"City not found via Nominatim: {city_name}, {state}")
    top = data[0]
    return {
        "lat": float(top["lat"]),
        "lng": float(top["lon"]),
        "wikidata_qid": top.get("extratags", {}).get("wikidata"),
    }


def query_wikidata_city_facts(qid: str) -> Dict[str, Any]:
    sparql = f"""
    SELECT ?founderLabel ?inception ?companyLabel ?productLabel ?landmarkLabel WHERE {{
      OPTIONAL {{ wd:{qid} wdt:P112 ?founder. }}
      OPTIONAL {{ wd:{qid} wdt:P571 ?inception. }}
      OPTIONAL {{
        ?company wdt:P159 wd:{qid};
                 wdt:P31/wdt:P279* wd:Q4830453.
        OPTIONAL {{ ?company wdt:P1056 ?product. }}
      }}
      OPTIONAL {{
        ?landmark wdt:P131 wd:{qid};
                  wdt:P1435 ?heritageStatus.
      }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }}
    LIMIT 20
    """
    url = "https://query.wikidata.org/sparql"
    resp = requests.get(
        url,
        params={"query": sparql, "format": "json"},
        headers={**HEADERS, "Accept": "application/sparql-results+json"},
        timeout=25,
    )
    resp.raise_for_status()
    rows = resp.json()["results"]["bindings"]
    facts = {"founder": None, "founding_year": None, "companies": [], "landmarks": []}
    for r in rows:
        if not facts["founder"] and "founderLabel" in r:
            facts["founder"] = r["founderLabel"]["value"]
        if not facts["founding_year"] and "inception" in r:
            try:
                facts["founding_year"] = int(r["inception"]["value"][:4])
            except ValueError:
                pass
        if "companyLabel" in r:
            entry = {
                "name": r["companyLabel"]["value"],
                "product": r.get("productLabel", {}).get("value", "precision gear"),
            }
            if entry not in facts["companies"]:
                facts["companies"].append(entry)
        if "landmarkLabel" in r:
            lm = r["landmarkLabel"]["value"]
            if lm not in facts["landmarks"]:
                facts["landmarks"].append(lm)
    return facts


def find_oldest_local_venue(lat: float, lng: float, radius_m: int = 6000) -> Dict[str, str]:
    query = f"""
    [out:json][timeout:15];
    (
      node["amenity"~"pub|restaurant|bar|theatre"]["start_date"](around:{radius_m},{lat},{lng});
      way["amenity"~"pub|restaurant|bar|theatre"]["start_date"](around:{radius_m},{lat},{lng});
    );
    out center 10;
    """
    try:
        resp = requests.post(
            "https://overpass-api.de/api/interpreter",
            data={"data": query},
            headers=HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        candidates = []
        for el in resp.json().get("elements", []):
            tags = el.get("tags", {})
            if "name" in tags and "start_date" in tags:
                candidates.append({
                    "name": tags["name"],
                    "start_date": tags["start_date"][:4],
                    "address": tags.get("addr:street", "Main Street"),
                })
        candidates.sort(key=lambda x: x["start_date"])
        if candidates:
            return candidates[0]
    except Exception:
        pass
    return {"name": "Downtown Historic Tavern", "start_date": "1905", "address": "Main Street"}


def build_city_pack(city_name: str, state: str, state_tree: str = "Oak Tree") -> Dict[str, Any]:
    geo = get_city_geo(city_name, state)
    wd = query_wikidata_city_facts(geo["wikidata_qid"]) if geo.get("wikidata_qid") else {}
    venue = find_oldest_local_venue(geo["lat"], geo["lng"])

    founder = wd.get("founder") or f"{city_name} Town Surveyor"
    founding_year = wd.get("founding_year") or 1820
    company = wd["companies"][0] if wd.get("companies") else {
        "name": f"{city_name} Iron Works",
        "product": "industrial bearing",
    }
    landmark = wd["landmarks"][0] if wd.get("landmarks") else f"{city_name} Historic Hall"

    fy_str = str(founding_year).zfill(4)
    d1, d2, d3 = int(fy_str[:2]), int(fy_str[2:]), 20
    combo_code = f"{d1:02d}-{d2:02d}-{d3:02d}"
    pack_id = f"us_{slugify(state)[:2]}_{slugify(city_name)}"
    password = f"{city_name} Special Sarsaparilla"

    return {
        "$schema": "./schema-v1.json",
        "pack_id": pack_id,
        "city_metadata": {
            "city_name": city_name,
            "state_region": state,
            "act_title": f"Act 1: The {city_name} Charter Crisis",
            "subtitle": f"Auto-Generated Historical Adventure for {city_name}, {state}",
            "coordinates": {"lat": geo["lat"], "lng": geo["lng"]},
            "eras": {"present_year": 2026, "past_year": 1920},
            "time_machine_core": {
                "historic_brand": f"{city_name} Chronometer Works",
                "flavor_text": f"Salvaged 1920s railway timing gear from {city_name}.",
            },
            "threatened_modern_landmark": {
                "real_name": landmark,
                "glitched_name": f"{city_name} Competitive Croquet Dome",
            },
            "anchor_item_name": f"1920 {city_name} Brass Emblem",
            "tour_guide_org": f"Visit {city_name}",
        },
        "screens": {
            "present_plaza": {
                "title": f"Downtown {city_name} Plaza (2026)",
                "subtitle": f"{city_name}, {state}",
            },
            "present_alley": {
                "title": f"{venue['name']} & Alley (2026)",
                "subtitle": f"{venue['address']} — Operating Since {venue['start_date']}",
            },
            "past_hub": {
                "title": f"{landmark} Civic Meeting (Sept 17, 1920)",
                "subtitle": f"Historic Downtown {city_name}",
            },
            "past_alley": {
                "title": f"{venue['name']} Back Alley (Sept 17, 1920)",
                "subtitle": "Early Prohibition Era",
            },
        },
        "templates": {
            "FOUNDING_EVENT_NODE": {
                "template_type": "HUB_CRISIS_RULE_OF_THREE",
                "screen_id": "past_hub",
                "present_counterpart_screen_id": "present_plaza",
                "historical_payload": {
                    "event_date": "September 17, 1920",
                    "venue_name": f"{landmark} Hall",
                    "modern_site_name": f"Downtown {city_name} Plaza",
                    "host_npc": {
                        "id": "npc_ralph_hay",
                        "name": f"{city_name} Civic Chair",
                        "role": "Event Organizer",
                        "personality_tags": ["frantic", "proud"],
                    },
                    "vip_npcs": [
                        {"id": "npc_jim_thorpe", "name": "Chief Delegate", "role": "Keynote Signer", "personality_tags": ["deadpan", "thirsty"]},
                        {"id": "npc_george_halas", "name": "Board Treasurer", "role": "Charter Witness", "personality_tags": ["intense"]},
                    ],
                    "locked_container": {
                        "object_id": "obj_diebold_safe",
                        "name": f"{city_name} Iron Safe",
                        "local_connection": f"Historic vault in {city_name}, {state}",
                        "contents_item_id": "item_blank_charter",
                        "combination_code": combo_code,
                        "combination_digits": [d1, d2, d3],
                        "combination_lore": f"{founding_year} ({city_name} founded) & 1920",
                    },
                },
                "win_conditions": {
                    "required_flags": ["FLAG_SEATING_FIXED", "FLAG_REFRESHMENTS_DELIVERED", "FLAG_CHARTER_RETRIEVED"],
                    "on_complete_event": "trigger_act1_climax_restore_timeline",
                },
            },
            "LOCAL_INVENTION_FIX": {
                "template_type": "PRESENT_TO_PAST_MECHANICAL_TRANSFER",
                "resolves_flag": "FLAG_SEATING_FIXED",
                "historical_payload": {
                    "broken_prop_past": {
                        "object_id": "obj_hupmobile_1920",
                        "name": "1920 Touring Car",
                        "problem_description": "Seized front axle jammed in the doorway.",
                    },
                    "mechanic_npc_id": "npc_showroom_mechanic",
                    "mechanic_name": "Local Mechanic",
                    "local_manufacturer": {
                        "company_name": company["name"],
                        "founding_city_year": 1900,
                        "founder_name": f"{company['name']} Engineers",
                        "kiosk_label": f"MADE IN {city_name.upper()}: {company['name'].upper()}",
                    },
                    "required_items": [
                        {"item_id": "item_timken_bearing", "display_name": f"Souvenir {company['product'].title()}", "found_era": "present"},
                        {"item_id": "item_timken_grease", "display_name": "Heavy Machine Grease", "found_era": "present"},
                    ],
                    "combined_item": {"item_id": "item_greased_bearing", "display_name": f"Greased {company['product'].title()}"},
                },
            },
            "LONGEST_RUNNING_BIZ_CLUE": {
                "template_type": "FUTURE_LORE_TO_PAST_PASSWORD",
                "resolves_flag": "FLAG_REFRESHMENTS_DELIVERED",
                "historical_payload": {
                    "business_name": venue["name"],
                    "established_year": venue["start_date"],
                    "street_address": venue["address"],
                    "era_obstacle": "Prohibition (Enacted January 1920)",
                    "present_clue_object": {
                        "object_id": "obj_framed_historic_menu",
                        "clue_text": f"1920 Speakeasy Lore: Regulars whispered '{password}' at the alley door for a cold tin pail of local brew.",
                        "unlocks_knowledge_flag": "KNOWS_SPEAKEASY_PASSWORD",
                    },
                    "past_gatekeeper": {
                        "npc_id": "npc_benders_bartender",
                        "name": "Alley Bartender",
                        "correct_password": password,
                        "required_container_item_id": "item_empty_mop_pail",
                        "reward_item_id": "item_beer_pail",
                        "reward_display_name": f"Pail of {city_name} Brew",
                    },
                },
            },
            "FOUNDER_RIPPLE_BLOCKER": {
                "template_type": "PAST_ACTION_TO_PRESENT_ENV_CHANGE",
                "resolves_flag": "FLAG_CHARTER_RETRIEVED",
                "historical_payload": {
                    "city_founder": {"name": founder, "founding_year": founding_year, "occupation": "City Founder"},
                    "regional_tree_species": state_tree,
                    "present_blocked_prop": {
                        "object_id": "obj_archive_lockbox",
                        "name": f"{city_name} Estate Lockbox",
                        "blocker_description": f"Crushed shut by 100-year-old {state_tree} roots.",
                        "unblocked_clue_flag": "KNOWS_SAFE_COMBO",
                    },
                    "past_trigger_objects": {
                        "dirty_object_id": "obj_muddy_plate",
                        "cleaning_item_id": "item_oily_shop_rag",
                        "revealed_object_name": f"{founding_year} {founder} Survey Pin",
                        "worker_npc_id": "npc_parks_worker",
                        "worker_name": f"{city_name} Parks Worker",
                    },
                },
            },
        },
        "items": {
            "item_quarter": {"id": "item_quarter", "name": "Pocket Quarter", "icon": "🪙", "desc": "Handy makeshift screwdriver."},
            "item_timken_grease": {"id": "item_timken_grease", "name": "Heavy Machine Grease", "icon": "🛢️", "desc": "Industrial lubricant."},
            "item_hupmobile_emblem": {"id": "item_hupmobile_emblem", "name": f"1920 {city_name} Emblem", "icon": "🛡️", "desc": "Temporal anchor for 1920."},
            "item_timken_bearing": {"id": "item_timken_bearing", "name": f"Souvenir {company['product'].title()}", "icon": "⚙️", "desc": f"Made by {company['name']}. Needs grease."},
            "item_greased_bearing": {"id": "item_greased_bearing", "name": f"Greased {company['product'].title()}", "icon": "✨", "desc": "Lubricated and ready to install."},
            "item_oily_shop_rag": {"id": "item_oily_shop_rag", "name": "Oily Shop Rag", "icon": "🧻", "desc": "Cleans mud off buried brass markers."},
            "item_empty_mop_pail": {"id": "item_empty_mop_pail", "name": "Empty Tin Mop Pail", "icon": "🪣", "desc": "Ready for a Prohibition fill-up."},
            "item_beer_pail": {"id": "item_beer_pail", "name": f"Pail of {city_name} Brew", "icon": "🍺", "desc": "Ice-cold local refreshment."},
            "item_blank_charter": {"id": "item_blank_charter", "name": f"{city_name} Historic Charter", "icon": "📜", "desc": "Official 1920 founding charter."},
        },
        "dialogue": {
            "intro_banner": f"SPARK! Your Chrono-Booth misfires! Across {city_name}, {landmark} flickers into the '{city_name} Competitive Croquet Dome'!",
            "showroom_intro": [
                {"speaker": f"{city_name} Civic Chair", "text": f"Don't walk out! We are moments from signing the historic 1920 {city_name} charter!"},
                {"speaker": "Board Treasurer", "text": "There's nowhere to sit and the car is jammed in the doorway!"},
                {"speaker": "Chief Delegate", "text": "And it's boiling hot in here. Get us a cold drink and open that iron safe!"},
            ],
            "tour_guide": {
                "glitched": f"Help! My Visit {city_name} guide says {landmark} is now a Croquet Dome! Find a 1920 brass emblem in {venue['name']} Alley to lock your Chrono-Booth!",
                "restored": f"Amazing! {landmark} is back on the {city_name} skyline!",
            },
            "ralph_hay": {
                "greeting_default": f"Quick, kid! Help me save {city_name}'s 1920 charter meeting!",
                "greeting_progress": "Looking much better! Finish the remaining blockers so we can sign!",
                "options": [
                    {"id": "nfl_name", "label": f"Why is {landmark} disappearing in 2026?", "lines": [{"speaker": f"{city_name} Civic Chair", "text": "Because nobody will sign this charter! Grab that oily shop rag off my desk if it helps!"}]},
                    {"id": "hupmobile", "hide_if": "FLAG_SEATING_FIXED", "label": "Why is the car stuck in the doorway?", "lines": [{"speaker": f"{city_name} Civic Chair", "text": f"Busted axle! Only a greased {company['product']} from {company['name']} can fix it!"}]},
                    {"id": "safe", "hide_if": "FLAG_CHARTER_RETRIEVED", "label": "What's the safe combination?", "lines": [{"speaker": f"{city_name} Civic Chair", "text": f"Based on {founding_year} and 1920—backup written in my estate lockbox by the plaza!"}]},
                    {"id": "refreshments", "hide_if": "FLAG_REFRESHMENTS_DELIVERED", "label": "Where can we get a cold drink?", "lines": [{"speaker": f"{city_name} Civic Chair", "text": f"Check {venue['name']}'s back alley door—if you know their secret 1920 password!"}]},
                ],
            },
            "jim_thorpe": {
                "before_beer": "Bring me a cold tin pail from the alley speakeasy and I'll stay!",
                "on_beer": f"Now THAT tastes like genuine '{password}'! We're staying!",
                "after_beer": "Refreshing! Now crack that safe open!",
            },
            "george_halas": {
                "before_car": "Fix that jammed car so we have proper running-board seating!",
                "after_car": "Now this is executive seating! Bring out the charter!",
            },
            "mechanic": {
                "before_fix": f"Bring me a greased {company['product']} from {company['name']}!",
                "need_grease": "Great part—coat it in heavy machine grease first!",
                "on_fix": "Fits like a dream! Rolling the car right inside!",
            },
            "bartender": {
                "no_password": "Prohibition, kid. No password, no pour!",
                "need_pail": f"You know '{password}'! Bring me an empty tin pail.",
                "on_pour": "One cold tin pail—keep it away from the revenuers!",
                "after_pour": "Good luck at the meeting, kid.",
            },
            "parks_worker": {
                "before_pin": f"City orders—plant this {state_tree} sapling right in this alley patch.",
                "on_pin": f"WHOA! That's {founder}'s {founding_year} survey marker! Moving this sapling across the alley immediately!",
                "after_pin": "Safely replanted across the alley!",
            },
            "victory": [
                {"speaker": "Sam", "text": f"One official {city_name} Charter, fresh out of the safe!"},
                {"speaker": "Chief Delegate", "text": f"Signed and sealed! History is safe in {city_name}!"},
            ],
        },
        "act2_hook": f"CHRONOMETER ALERT: NEW ANOMALY DETECTED IN {city_name.upper()}, {state.upper()}!",
    }


def register_in_manifest(pack: Dict[str, Any], manifest_path: str) -> None:
    if os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    else:
        manifest = {"default_pack": pack["pack_id"], "packs": []}

    entry = {
        "pack_id": pack["pack_id"],
        "label": f"{pack['city_metadata']['city_name']}, {pack['city_metadata']['state_region']} — {pack['city_metadata']['act_title']}",
        "file": f"packs/{pack['pack_id']}.json",
    }
    manifest["packs"] = [p for p in manifest["packs"] if p["pack_id"] != pack["pack_id"]]
    manifest["packs"].append(entry)

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)


def main():
    parser = argparse.ArgumentParser(description="Generate a Chrono-City JSON pack from public APIs.")
    parser.add_argument("--city", required=True, help="City name, e.g. Pittsburgh")
    parser.add_argument("--state", required=True, help="US State name, e.g. Pennsylvania")
    parser.add_argument("--tree", default="Oak Tree", help="State or regional tree species")
    parser.add_argument("--out-dir", default="public/packs", help="Output directory for JSON pack")
    args = parser.parse_args()

    pack = build_city_pack(args.city, args.state, args.tree)
    os.makedirs(args.out_dir, exist_ok=True)
    out_file = os.path.join(args.out_dir, f"{pack['pack_id']}.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(pack, f, indent=2)

    register_in_manifest(pack, os.path.join(args.out_dir, "manifest.json"))
    print(f"Generated {out_file} and updated manifest.json")


if __name__ == "__main__":
    main()
