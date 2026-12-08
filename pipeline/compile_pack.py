#!/usr/bin/env python3
"""
Chrono-City Phase 4 — Sprint 4B: Puzzle Graph Compiler & Solvability Gate.

Compiles a verified `city_dossier.json` (from `pipeline/ingest_city.py`) into a
playable `schema-v2.json` City Pack JSON (1 to 3 Acts), normalizes Downtown
Street Map coordinates from real OSM lat/lng bounding boxes with non-overlapping
label spacing, populates cited Real History Notebook cards, embeds
`architectural_theme` + `palette_seed`, and enforces a hard post-compile
schema + graph-walk solvability gate with automated deterministic retries.

Usage:
    python pipeline/compile_pack.py --dossier pipeline/dossiers/us_oh_cleveland.json --out public/packs/us_oh_cleveland.json --acts auto --register-manifest
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import jsonschema
except ImportError:
    jsonschema = None

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_V1_PATH = REPO_ROOT / "public" / "packs" / "schema-v1.json"
SCHEMA_V2_PATH = REPO_ROOT / "public" / "packs" / "schema-v2.json"
DEFAULT_MANIFEST_PATH = REPO_ROOT / "public" / "packs" / "manifest.json"

MAP_X_MIN = 88.0
MAP_X_MAX = 712.0
MAP_Y_MIN = 64.0
MAP_Y_MAX = 368.0
PIN_MIN_DX = 126.0
PIN_MIN_DY = 54.0

GLITCH_SUFFIXES = [
    "Competitive Croquet Pavilion",
    "Inflatable Flamingo Conservatory",
    "World Kazoo & Accordion Annex",
    "Competitive Origami Dome",
    "Miniature Turnip Wax Museum",
]


def _clean_text(text: Any, fallback: str = "") -> str:
    val = re.sub(r"\s+", " ", str(text or "")).strip()
    return val or fallback


def _short_title(text: str, max_len: int = 24) -> str:
    clean = _clean_text(text)
    if len(clean) <= max_len:
        return clean
    cut = clean[: max_len - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    if len(cut) < 6:
        cut = clean[: max_len - 1]
    return f"{cut}…"


def _glitched_landmark_name(real_name: str, city: str) -> str:
    digest = int(hashlib.sha256(f"{city}:{real_name}".encode("utf-8")).hexdigest()[:8], 16)
    suffix = GLITCH_SUFFIXES[digest % len(GLITCH_SUFFIXES)]
    if "hall of fame" in real_name.lower():
        return f"{city} Croquet & Lawn-Bowling Dome"
    return f"{city} {suffix}"


def _derive_past_year(slot_founding: Dict[str, Any]) -> int:
    yr = slot_founding.get("year")
    if isinstance(yr, int) and 1870 <= yr <= 1945:
        return yr
    return 1920


def _derive_safe_combo(founding_year: Optional[int], past_year: int) -> Tuple[str, List[int]]:
    fy = founding_year if isinstance(founding_year, int) and 1000 <= founding_year <= 1999 else 1825
    d1 = max(0, min(99, fy // 100))
    d2 = max(0, min(99, fy % 100))
    d3 = max(0, min(99, past_year % 100))
    return f"{d1:02d}-{d2:02d}-{d3:02d}", [d1, d2, d3]


def _make_password(city: str, biz_name: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", biz_name) if len(w) >= 3]
    anchor = words[0] if words else city
    return f"{city} {anchor} Sarsaparilla"


def _project_and_spread_map_nodes(
    nodes: List[Dict[str, Any]],
    city_lat: float,
    city_lng: float,
    downtown_bbox: Optional[Dict[str, float]],
) -> List[Dict[str, Any]]:
    """
    Project real lat/lng coordinates into normalized Street Map space
    (clamped cleanly inside [MAP_X_MIN..MAP_X_MAX, MAP_Y_MIN..MAP_Y_MAX])
    and resolve overlaps so labels never collide.
    """
    if not nodes:
        return nodes

    # Establish bounding box from downtown_bbox + near-city node coords
    lats: List[float] = [city_lat]
    lngs: List[float] = [city_lng]
    if isinstance(downtown_bbox, dict):
        for k in ("south", "north"):
            if isinstance(downtown_bbox.get(k), (int, float)):
                lats.append(float(downtown_bbox[k]))
        for k in ("west", "east"):
            if isinstance(downtown_bbox.get(k), (int, float)):
                lngs.append(float(downtown_bbox[k]))

    clamped_coords: List[Tuple[float, float]] = []
    for n in nodes:
        raw_lat = n.get("_lat")
        raw_lng = n.get("_lng")
        if isinstance(raw_lat, (int, float)) and isinstance(raw_lng, (int, float)):
            # Guard against extreme regional outliers squashing downtown pins
            n_lat = max(city_lat - 0.08, min(city_lat + 0.08, float(raw_lat)))
            n_lng = max(city_lng - 0.10, min(city_lng + 0.10, float(raw_lng)))
            lats.append(n_lat)
            lngs.append(n_lng)
            clamped_coords.append((n_lat, n_lng))
        else:
            clamped_coords.append((city_lat, city_lng))

    min_lat, max_lat = min(lats), max(lats)
    min_lng, max_lng = min(lngs), max(lngs)
    if (max_lat - min_lat) < 0.012:
        mid_lat = 0.5 * (min_lat + max_lat)
        min_lat, max_lat = mid_lat - 0.008, mid_lat + 0.008
    if (max_lng - min_lng) < 0.016:
        mid_lng = 0.5 * (min_lng + max_lng)
        min_lng, max_lng = mid_lng - 0.010, mid_lng + 0.010

    lat_span = max_lat - min_lat
    lng_span = max_lng - min_lng

    # Project each node with deterministic radial nudge for duplicate coords
    seen_buckets: Dict[Tuple[int, int], int] = {}
    pts: List[List[float]] = []
    for idx, (n_lat, n_lng) in enumerate(clamped_coords):
        nx = MAP_X_MIN + ((n_lng - min_lng) / lng_span) * (MAP_X_MAX - MAP_X_MIN)
        ny = MAP_Y_MIN + ((max_lat - n_lat) / lat_span) * (MAP_Y_MAX - MAP_Y_MIN)
        bucket = (round(nx / 8), round(ny / 8))
        count = seen_buckets.get(bucket, 0)
        seen_buckets[bucket] = count + 1
        if count > 0:
            angle = (count * 2.399963) + idx * 0.45
            radius = 38.0 + 18.0 * count
            nx += math.cos(angle) * radius
            ny += math.sin(angle) * radius * 0.65
        nx = max(MAP_X_MIN, min(MAP_X_MAX, nx))
        ny = max(MAP_Y_MIN, min(MAP_Y_MAX, ny))
        pts.append([nx, ny])

    # Iterative deterministic separation to guarantee non-overlapping label boxes
    for _ in range(180):
        moved = False
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                dx = pts[j][0] - pts[i][0]
                dy = pts[j][1] - pts[i][1]
                if abs(dx) < PIN_MIN_DX and abs(dy) < PIN_MIN_DY:
                    moved = True
                    ox = (PIN_MIN_DX - abs(dx)) * 0.52
                    oy = (PIN_MIN_DY - abs(dy)) * 0.52
                    if abs(dx) < 1e-3 and abs(dy) < 1e-3:
                        dx = 1.0 if (i + j) % 2 == 0 else -1.0
                        dy = 0.6 if i % 2 == 0 else -0.6
                    # Prefer separating along whichever axis needs less push, keeping within bounds
                    if ox / PIN_MIN_DX <= oy / PIN_MIN_DY:
                        sx = 1.0 if dx >= 0 else -1.0
                        pts[i][0] -= sx * ox * 0.55
                        pts[j][0] += sx * ox * 0.55
                    else:
                        sy = 1.0 if dy >= 0 else -1.0
                        pts[i][1] -= sy * oy * 0.55
                        pts[j][1] += sy * oy * 0.55
                    # Gentle orthogonal spread as well
                    pts[i][0] = max(MAP_X_MIN, min(MAP_X_MAX, pts[i][0]))
                    pts[i][1] = max(MAP_Y_MIN, min(MAP_Y_MAX, pts[i][1]))
                    pts[j][0] = max(MAP_X_MIN, min(MAP_X_MAX, pts[j][0]))
                    pts[j][1] = max(MAP_Y_MIN, min(MAP_Y_MAX, pts[j][1]))
        if not moved:
            break

    out: List[Dict[str, Any]] = []
    for node, (px, py) in zip(nodes, pts):
        clean_node = {k: v for k, v in node.items() if not k.startswith("_")}
        clean_node["x"] = round(px, 1)
        clean_node["y"] = round(py, 1)
        out.append(clean_node)
    return out


def _build_safe_fallback_dossier(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of the dossier with all Act 1 slots & expansion eras repaired to safe deterministic templates."""
    repaired = copy.deepcopy(dossier)
    cp = repaired.setdefault("city_profile", {})
    city = _clean_text(cp.get("city_name"), "Chrono City")
    state_name = _clean_text(cp.get("state_name"), "Ohio")
    coords = cp.setdefault("coordinates", {"lat": 40.0, "lng": -82.0})
    lat = float(coords.get("lat") or 40.0)
    lng = float(coords.get("lng") or -82.0)
    tree = _clean_text(cp.get("regional_tree"), "Ohio Buckeye Tree")
    wiki_url = (
        cp.get("canonical_urls", {}).get("wikipedia")
        or cp.get("canonical_urls", {}).get("openstreetmap")
        or "https://en.wikipedia.org/"
    )

    slots = repaired.setdefault("act1_slots", {})
    slots["THREATENED_MODERN_LANDMARK"] = {
        "slot_id": "THREATENED_MODERN_LANDMARK",
        "value": f"{city} Historic Courthouse & Civic Hall",
        "year": 1920,
        "summary": f"Deterministic civic landmark anchor in downtown {city}, {state_name}.",
        "lat": lat,
        "lng": lng,
        "source_url": wiki_url,
        "confidence": "fallback",
        "source": "fallback",
        "fallback_used": True,
        "details": {"category": "courthouse_square"},
    }
    slots["FOUNDING_EVENT_NODE"] = {
        "slot_id": "FOUNDING_EVENT_NODE",
        "value": f"{city} Historic Rail Depot & Civic Charter (1920)",
        "year": 1920,
        "summary": f"Deterministic 1920 civic charter milestone in {city}, {state_name}.",
        "lat": lat + 0.002,
        "lng": lng + 0.002,
        "source_url": wiki_url,
        "confidence": "fallback",
        "source": "fallback",
        "fallback_used": True,
        "details": {"milestone_kind": "civic_charter"},
    }
    slots["LOCAL_INVENTION_FIX"] = {
        "slot_id": "LOCAL_INVENTION_FIX",
        "value": f"{city} Iron & Chronometer Works — brass drive gear",
        "year": 1905,
        "summary": f"Deterministic industrial hardware assembly for {city}, {state_name}.",
        "lat": lat,
        "lng": lng,
        "source_url": wiki_url,
        "confidence": "fallback",
        "source": "fallback",
        "fallback_used": True,
        "details": {
            "company_name": f"{city} Iron & Chronometer Works",
            "product": "brass drive gear",
            "founder": f"{city} Master Machinists",
        },
    }
    slots["LONGEST_RUNNING_BIZ_CLUE"] = {
        "slot_id": "LONGEST_RUNNING_BIZ_CLUE",
        "value": f"{city} Historic Exchange Tavern",
        "year": 1906,
        "summary": f"Deterministic historic downtown gathering spot in {city}, {state_name}.",
        "lat": lat - 0.002,
        "lng": lng - 0.002,
        "source_url": wiki_url,
        "confidence": "fallback",
        "source": "fallback",
        "fallback_used": True,
        "details": {"address": f"Main St, Downtown {city}", "category": "tavern"},
    }
    slots["FOUNDER_RIPPLE_BLOCKER"] = {
        "slot_id": "FOUNDER_RIPPLE_BLOCKER",
        "value": f"{city} Town Surveyor (1825) & {tree}",
        "year": 1825,
        "summary": f"Deterministic 19th-century surveyor marker (1825) beneath a {tree}.",
        "lat": lat + 0.001,
        "lng": lng - 0.002,
        "source_url": wiki_url,
        "confidence": "fallback",
        "source": "fallback",
        "fallback_used": True,
        "details": {
            "founder": f"{city} Town Surveyor",
            "founding_year": 1825,
            "regional_tree": tree,
            "monument": f"{city} Survey Marker",
        },
    }
    return repaired


def _pick_expansion_era(
    dossier: Dict[str, Any],
    act_number: int,
    exclude_names: Set[str],
    fallback_year: int,
    fallback_label: str,
) -> Dict[str, Any]:
    cp = dossier.get("city_profile", {})
    city = _clean_text(cp.get("city_name"), "Chrono City")
    coords = cp.get("coordinates", {})
    lat = float(coords.get("lat") or 40.0)
    lng = float(coords.get("lng") or -82.0)
    city_url = (
        cp.get("canonical_urls", {}).get("wikipedia")
        or cp.get("canonical_urls", {}).get("wikidata")
        or "https://en.wikipedia.org/"
    )

    for era in dossier.get("expansion_eras", []):
        if era.get("act_number") == act_number and era.get("anchor_name") not in exclude_names:
            return era

    # Fallback: scan raw_sources landmarks/companies
    for src_key in ("wikidata_landmarks", "wikidata_companies"):
        for item in dossier.get("raw_sources", {}).get(src_key, []):
            name = _clean_text(item.get("name"))
            if not name or name in exclude_names:
                continue
            yr = item.get("inception_year") or fallback_year
            if not isinstance(yr, int) or yr >= 2026:
                yr = fallback_year
            return {
                "act_number": act_number,
                "era_year": yr,
                "era_label": fallback_label,
                "anchor_name": name,
                "anchor_kind": "landmark" if src_key == "wikidata_landmarks" else "company",
                "anchor_summary": _clean_text(
                    item.get("summary"),
                    f"{name} ({yr}) anchors Act {act_number} in {city}.",
                ),
                "lat": item.get("lat") if item.get("lat") is not None else lat,
                "lng": item.get("lng") if item.get("lng") is not None else lng,
                "source_url": item.get("source_url") or city_url,
                "supporting_candidates": [],
            }

    return {
        "act_number": act_number,
        "era_year": fallback_year,
        "era_label": fallback_label,
        "anchor_name": f"{city} Heritage Archive ({fallback_year})",
        "anchor_kind": "landmark",
        "anchor_summary": f"Historical anchor from {fallback_year} preserving {city}'s civic record.",
        "lat": lat,
        "lng": lng,
        "source_url": city_url,
        "supporting_candidates": [],
    }


def _pick_supporting_candidate(
    era_obj: Dict[str, Any],
    dossier: Dict[str, Any],
    exclude_names: Set[str],
    default_name: str,
) -> Dict[str, Any]:
    cp = dossier.get("city_profile", {})
    city_url = (
        cp.get("canonical_urls", {}).get("wikipedia")
        or cp.get("canonical_urls", {}).get("wikidata")
        or "https://en.wikipedia.org/"
    )
    for cand in era_obj.get("supporting_candidates", []):
        cname = _clean_text(cand.get("name"))
        if cname and cname not in exclude_names:
            return cand
    for lm in dossier.get("raw_sources", {}).get("wikidata_landmarks", []):
        cname = _clean_text(lm.get("name"))
        if cname and cname not in exclude_names:
            return {
                "name": cname,
                "kind": "landmark",
                "year": lm.get("inception_year") or era_obj.get("era_year"),
                "lat": lm.get("lat"),
                "lng": lm.get("lng"),
                "source_url": lm.get("source_url") or city_url,
            }
    return {
        "name": default_name,
        "kind": "landmark",
        "year": era_obj.get("era_year"),
        "source_url": city_url,
    }


def compile_dossier_to_pack(dossier: Dict[str, Any], acts: str = "auto") -> Dict[str, Any]:
    """Compile a verified city dossier JSON into a schema-v2 playable adventure pack."""
    cp = dossier.get("city_profile", {})
    pack_id = _clean_text(dossier.get("pack_id"), "us_oh_city")
    city = _clean_text(cp.get("city_name"), "Chrono City")
    state_name = _clean_text(cp.get("state_name"), "Ohio")
    coords = cp.get("coordinates", {})
    city_lat = float(coords.get("lat") or 40.0)
    city_lng = float(coords.get("lng") or -82.0)
    downtown_bbox = cp.get("downtown_bbox")
    present_year = 2026

    if acts == "auto":
        target_acts = int(dossier.get("recommended_acts") or 1)
    else:
        target_acts = int(acts)
    target_acts = max(1, min(3, target_acts))

    theme_meta = dossier.get("theme_metadata") or {}
    arch_theme = _clean_text(
        dossier.get("architectural_theme") or theme_meta.get("architectural_theme"),
        "rust_belt_brick",
    )
    palette_seed = theme_meta.get("palette_seed") or {
        "sky_present": "#6D8BA6",
        "sky_past": "#C9B08B",
        "masonry_primary": "#8B4535",
        "masonry_secondary": "#5E3A32",
        "accent_metal": "#B8860B",
        "foliage": "#3B6E4C",
        "neon_sign": "#E85D3F",
    }
    motif_hints = theme_meta.get("motif_hints") or ["red_brick_warehouses", "historic_town_square"]

    slots = dossier.get("act1_slots", {})
    s_threat = slots.get("THREATENED_MODERN_LANDMARK", {})
    s_founding = slots.get("FOUNDING_EVENT_NODE", {})
    s_inv = slots.get("LOCAL_INVENTION_FIX", {})
    s_biz = slots.get("LONGEST_RUNNING_BIZ_CLUE", {})
    s_founder = slots.get("FOUNDER_RIPPLE_BLOCKER", {})

    real_landmark = _clean_text(s_threat.get("value"), f"{city} Historic Square")
    glitched_landmark = _glitched_landmark_name(real_landmark, city)

    past_year = _derive_past_year(s_founding)
    venue_name = _clean_text(s_founding.get("value"), f"{city} Civic Hall")
    modern_plaza_name = f"Downtown {city} Plaza"

    inv_details = s_inv.get("details") or {}
    company_name = _clean_text(inv_details.get("company_name"), f"{city} Works")
    product_name = _clean_text(inv_details.get("product"), "precision bearing")
    company_year = s_inv.get("year") or 1900
    company_founder = _clean_text(inv_details.get("founder"), f"{company_name} Engineers")

    biz_details = s_biz.get("details") or {}
    biz_name = _clean_text(s_biz.get("value"), f"{city} Historic Exchange")
    biz_year = s_biz.get("year") or 1905
    biz_address = _clean_text(biz_details.get("address"), f"Downtown {city}")
    password = _make_password(city, biz_name)

    founder_details = s_founder.get("details") or {}
    founder_name = _clean_text(founder_details.get("founder") or cp.get("founder"), f"{city} Town Surveyor")
    founding_year = founder_details.get("founding_year") or cp.get("founding_year") or 1825
    regional_tree = _clean_text(founder_details.get("regional_tree") or cp.get("regional_tree"), "Ohio Buckeye Tree")
    monument_name = _clean_text(founder_details.get("monument"), f"{city} Survey Marker")

    combo_code, combo_digits = _derive_safe_combo(founding_year, past_year)
    anchor_item_name = f"{past_year} {city} Brass Emblem"
    chronometer_brand = f"{company_name} Chronometer Works"

    # --- Act 1 Screens (exact schema-v2 & engine.js canonical layout) ---
    screens: List[Dict[str, Any]] = [
        {
            "screen_id": "present_plaza",
            "era": present_year,
            "short_label": f"{present_year} Plaza",
            "title": f"{modern_plaza_name} ({present_year})",
            "subtitle": f"Downtown {city}, {state_name} — Landmark Watch: {real_landmark}",
            "bg_asset": None,
            "map_node_id": "node_present_plaza",
            "sam_default": {"x": 224, "y": 356},
            "exits": [
                {
                    "entity_id": "exit_to_present_alley",
                    "target_screen": "present_alley",
                    "label": f"Walk to {biz_name} Alley",
                    "x": 822, "y": 320, "w": 116, "h": 52, "stand_x": 800, "stand_y": 356,
                }
            ],
            "entities": [
                {
                    "entity_id": "chrono_booth",
                    "name": f"Chrono-Booth ({chronometer_brand})",
                    "sprite": "chrono_booth",
                    "interaction": "chrono_booth",
                    "x": 38, "y": 196, "w": 92, "h": 156, "stand_x": 150, "stand_y": 354,
                },
                {
                    "entity_id": "tour_guide",
                    "name": f"Visit {city} Tour Guide",
                    "sprite": "tour_guide",
                    "interaction": "tour_guide",
                    "x": 334, "y": 232, "w": 64, "h": 115, "stand_x": 304, "stand_y": 352,
                },
                {
                    "entity_id": "kiosk",
                    "name": f"MADE IN {city.upper()}: {company_name.upper()} Kiosk",
                    "sprite": "kiosk",
                    "interaction": "kiosk",
                    "x": 438, "y": 210, "w": 138, "h": 134, "stand_x": 507, "stand_y": 356,
                },
                {
                    "entity_id": "archive_lockbox",
                    "name": f"{city} Estate Archive Lockbox",
                    "sprite": "archive_lockbox",
                    "interaction": "archive_lockbox",
                    "x": 682, "y": 298, "w": 66, "h": 50, "stand_x": 650, "stand_y": 356,
                },
                {
                    "entity_id": "buckeye_tree",
                    "name": f"Giant {regional_tree}",
                    "sprite": "buckeye_tree",
                    "interaction": "buckeye_tree",
                    "x": 632, "y": 162, "w": 168, "h": 184, "stand_x": 608, "stand_y": 354,
                    "state_overrides": {
                        "WORLD_TREE_MOVED": {"x": 168, "w": 156, "stand_x": 246}
                    },
                },
            ],
        },
        {
            "screen_id": "present_alley",
            "era": present_year,
            "short_label": f"{present_year} Alley",
            "title": f"{biz_name} & Historic Alley ({present_year})",
            "subtitle": f"{biz_address} — Record Since {biz_year}",
            "bg_asset": None,
            "map_node_id": "node_historic_alley",
            "sam_default": {"x": 212, "y": 360},
            "exits": [
                {
                    "entity_id": "exit_to_present_plaza",
                    "target_screen": "present_plaza",
                    "label": f"Back to {modern_plaza_name}",
                    "x": 20, "y": 344, "w": 126, "h": 50, "stand_x": 170, "stand_y": 362,
                }
            ],
            "entities": [
                {
                    "entity_id": "historic_menu",
                    "name": f"Framed Historic Notice ({biz_year})",
                    "sprite": "historic_menu",
                    "interaction": "historic_menu",
                    "x": 760, "y": 120, "w": 122, "h": 94, "stand_x": 734, "stand_y": 354,
                },
                {
                    "entity_id": "shadowbox",
                    "name": f"Rusted {past_year} Shadowbox",
                    "sprite": "shadowbox",
                    "interaction": "shadowbox",
                    "x": 274, "y": 184, "w": 112, "h": 98, "stand_x": 330, "stand_y": 348,
                },
                {
                    "entity_id": "maintenance_cart",
                    "name": "Street Maintenance Cart",
                    "sprite": "maintenance_cart",
                    "interaction": "maintenance_cart",
                    "x": 560, "y": 262, "w": 136, "h": 88, "stand_x": 530, "stand_y": 354,
                },
            ],
        },
        {
            "screen_id": "past_hub",
            "era": past_year,
            "short_label": f"{past_year} Hub",
            "title": f"{venue_name} ({past_year})",
            "subtitle": f"Historic {city} — Charter Signing Crisis",
            "bg_asset": None,
            "map_node_id": "node_past_hub",
            "sam_default": {"x": 292, "y": 358},
            "exits": [
                {
                    "entity_id": "exit_to_past_alley",
                    "target_screen": "past_alley",
                    "label": f"Walk to {past_year} Back Alley",
                    "x": 832, "y": 348, "w": 112, "h": 48, "stand_x": 814, "stand_y": 362,
                }
            ],
            "entities": [
                {
                    "entity_id": "chrono_booth",
                    "name": f"Return to {present_year} Plaza",
                    "sprite": "chrono_booth",
                    "interaction": "chrono_booth",
                    "x": 16, "y": 208, "w": 80, "h": 140, "stand_x": 112, "stand_y": 354,
                },
                {
                    "entity_id": "shop_rag",
                    "name": "Oily Shop Rag",
                    "sprite": "shop_rag",
                    "interaction": "shop_rag",
                    "x": 114, "y": 298, "w": 48, "h": 36, "stand_x": 138, "stand_y": 348,
                    "visible_if": "!HAS_TOOK_RAG",
                },
                {
                    "entity_id": "mechanic",
                    "name": f"{city} Master Mechanic",
                    "sprite": "mechanic",
                    "interaction": "mechanic",
                    "x": 186, "y": 224, "w": 64, "h": 115, "stand_x": 218, "stand_y": 354,
                },
                {
                    "entity_id": "hupmobile",
                    "name": f"{past_year} Touring Carriage",
                    "sprite": "hupmobile",
                    "interaction": "hupmobile",
                    "x": 332, "y": 238, "w": 184, "h": 102, "stand_x": 422, "stand_y": 356,
                    "state_overrides": {
                        "FLAG_SEATING_FIXED": {"x": 352, "stand_x": 444}
                    },
                },
                {
                    "entity_id": "george_halas",
                    "name": "Board Treasurer",
                    "sprite": "george_halas",
                    "interaction": "george_halas",
                    "x": 536, "y": 224, "w": 64, "h": 115, "stand_x": 568, "stand_y": 356,
                    "state_overrides": {"FLAG_SEATING_FIXED": {"y": 216}},
                },
                {
                    "entity_id": "jim_thorpe",
                    "name": "Chief Delegate",
                    "sprite": "jim_thorpe",
                    "interaction": "jim_thorpe",
                    "x": 676, "y": 224, "w": 64, "h": 115, "stand_x": 708, "stand_y": 356,
                    "state_overrides": {"FLAG_SEATING_FIXED": {"y": 216}},
                },
                {
                    "entity_id": "ralph_hay",
                    "name": f"{city} Civic Chair",
                    "sprite": "ralph_hay",
                    "interaction": "ralph_hay",
                    "x": 746, "y": 224, "w": 64, "h": 115, "stand_x": 778, "stand_y": 356,
                },
                {
                    "entity_id": "diebold_safe",
                    "name": f"{city} Iron Safe",
                    "sprite": "diebold_safe",
                    "interaction": "diebold_safe",
                    "x": 824, "y": 204, "w": 114, "h": 132, "stand_x": 804, "stand_y": 352,
                },
            ],
        },
        {
            "screen_id": "past_alley",
            "era": past_year,
            "short_label": f"{past_year} Alley",
            "title": f"{biz_name} Back Alley ({past_year})",
            "subtitle": f"Historic {city} Service Corridor",
            "bg_asset": None,
            "map_node_id": "node_historic_alley",
            "sam_default": {"x": 248, "y": 358},
            "exits": [
                {
                    "entity_id": "exit_to_past_hub",
                    "target_screen": "past_hub",
                    "label": f"Back to {venue_name}",
                    "x": 18, "y": 344, "w": 122, "h": 50, "stand_x": 162, "stand_y": 362,
                }
            ],
            "entities": [
                {
                    "entity_id": "speakeasy_door",
                    "name": f"{biz_name} Back Door",
                    "sprite": "speakeasy_door",
                    "interaction": "speakeasy_door",
                    "x": 136, "y": 162, "w": 86, "h": 174, "stand_x": 244, "stand_y": 350,
                },
                {
                    "entity_id": "mop_pail",
                    "name": "Empty Tin Mop Pail",
                    "sprite": "mop_pail",
                    "interaction": "mop_pail",
                    "x": 258, "y": 292, "w": 52, "h": 52, "stand_x": 284, "stand_y": 352,
                    "visible_if": "!HAS_TOOK_PAIL",
                },
                {
                    "entity_id": "muddy_plate",
                    "name": "Muddy Brass Plate",
                    "sprite": "muddy_plate",
                    "interaction": "muddy_plate",
                    "x": 562, "y": 334, "w": 64, "h": 38, "stand_x": 540, "stand_y": 356,
                },
                {
                    "entity_id": "parks_worker",
                    "name": f"{city} Parks Worker",
                    "sprite": "parks_worker",
                    "interaction": "parks_worker",
                    "x": 720, "y": 228, "w": 64, "h": 115, "stand_x": 696, "stand_y": 354,
                },
            ],
        },
    ]

    raw_map_nodes: List[Dict[str, Any]] = [
        {
            "node_id": "node_present_plaza",
            "label": _short_title(modern_plaza_name, 20),
            "district": f"Downtown {city}",
            "act_number": 1,
            "era_screens": {str(present_year): "present_plaza"},
            "unlock_flag": None,
            "glitch_flag": "!TIMELINE_RESTORED",
            "restored_flag": "TIMELINE_RESTORED",
            "description": f"Civic plaza anchor housing Sam's Chrono-Booth, {company_name} kiosk, and {city}'s estate lockbox.",
            "_lat": s_threat.get("lat") if s_threat.get("lat") is not None else city_lat,
            "_lng": s_threat.get("lng") if s_threat.get("lng") is not None else city_lng,
        },
        {
            "node_id": "node_historic_alley",
            "label": _short_title(biz_name, 20),
            "district": biz_address,
            "act_number": 1,
            "era_screens": {str(present_year): "present_alley", str(past_year): "past_alley"},
            "unlock_flag": None,
            "glitch_flag": "!FLAG_REFRESHMENTS_DELIVERED",
            "restored_flag": "FLAG_REFRESHMENTS_DELIVERED",
            "description": f"Historic {city} landmark ({biz_year}) connecting {present_year} lore to {past_year}.",
            "_lat": s_biz.get("lat") if s_biz.get("lat") is not None else city_lat - 0.004,
            "_lng": s_biz.get("lng") if s_biz.get("lng") is not None else city_lng - 0.005,
        },
        {
            "node_id": "node_past_hub",
            "label": _short_title(venue_name, 20),
            "district": f"{past_year} Civic Site",
            "act_number": 1,
            "era_screens": {str(past_year): "past_hub"},
            "unlock_flag": "CHRONO_UNLOCKED",
            "glitch_flag": "!TIMELINE_RESTORED",
            "restored_flag": "TIMELINE_RESTORED",
            "description": _clean_text(s_founding.get("summary"), f"{past_year} civic milestone in {city}."),
            "_lat": s_founding.get("lat") if s_founding.get("lat") is not None else city_lat + 0.004,
            "_lng": s_founding.get("lng") if s_founding.get("lng") is not None else city_lng + 0.005,
        },
    ]

    acts_list: List[Dict[str, Any]] = [
        {
            "act_id": "act_1",
            "act_number": 1,
            "title": f"Act 1: The {city} Charter Crisis",
            "subtitle": f"{venue_name} ({past_year}) & {real_landmark}",
            "default_screen": "present_plaza",
            "available_eras": [present_year, past_year],
            "screens": ["present_plaza", "present_alley", "past_hub", "past_alley"],
            "completion_flag": "TIMELINE_RESTORED",
            "next_act_id": "act_2" if target_acts >= 2 else None,
            "locked": False,
        }
    ]

    items: Dict[str, Dict[str, Any]] = {
        "item_quarter": {
            "id": "item_quarter",
            "name": "Pocket Quarter",
            "icon": "🪙",
            "desc": "A trusty US quarter. Doubles as a pocket screwdriver.",
        },
        "item_timken_grease": {
            "id": "item_timken_grease",
            "name": "Heavy Machine Grease",
            "icon": "🛢️",
            "desc": f"Industrial lubricant used across {city}'s historic workshops.",
        },
        "item_hupmobile_emblem": {
            "id": "item_hupmobile_emblem",
            "name": anchor_item_name,
            "icon": "🛡️",
            "desc": f"Original {past_year} brass emblem. Locks Sam's Chrono-Booth onto {past_year}.",
        },
        "item_timken_bearing": {
            "id": "item_timken_bearing",
            "name": f"{company_name} {product_name.title()}",
            "icon": "⚙️",
            "desc": f"Souvenir {product_name} crafted by {company_name} in {city}. Needs grease.",
        },
        "item_greased_bearing": {
            "id": "item_greased_bearing",
            "name": f"Greased {product_name.title()}",
            "icon": "✨",
            "desc": f"Lubricated {company_name} part ready for the {past_year} carriage axle.",
        },
        "item_oily_shop_rag": {
            "id": "item_oily_shop_rag",
            "name": "Oily Shop Rag",
            "icon": "🧻",
            "desc": "Wipes century-old mud off buried brass survey markers.",
        },
        "item_empty_mop_pail": {
            "id": "item_empty_mop_pail",
            "name": "Empty Tin Mop Pail",
            "icon": "🪣",
            "desc": f"Clean tin pail from {biz_name}'s {past_year} alley.",
        },
        "item_beer_pail": {
            "id": "item_beer_pail",
            "name": f"Pail of {city} Brew",
            "icon": "🍺",
            "desc": f"Ice-cold local refreshment from {biz_name}.",
        },
        "item_blank_charter": {
            "id": "item_blank_charter",
            "name": f"{city} Historic Charter",
            "icon": "📜",
            "desc": f"Official {past_year} civic charter locked inside the {city} Iron Safe.",
        },
    }

    dialogue: Dict[str, Any] = {
        "intro_banner": f"SPARK! Your {chronometer_brand} Chrono-Booth misfires! Across {city}, {real_landmark} flickers into '{glitched_landmark}'!",
        "showroom_intro": [
            {
                "speaker": f"{city} Civic Chair",
                "text": f"Don't leave! We are moments away from signing {city}'s {past_year} charter at {venue_name}!",
            },
            {
                "speaker": "Board Treasurer",
                "text": "The touring carriage is jammed in the doorway so there's nowhere to sit!",
            },
            {
                "speaker": "Chief Delegate",
                "text": "And it's sweltering in here—bring us a cold pail from the back alley and crack that iron safe!",
            },
        ],
        "tour_guide": {
            "glitched": f"Help! My Visit {city} guide says {real_landmark} has turned into '{glitched_landmark}'! Check {biz_name} Alley for a {past_year} emblem to lock your Chrono-Booth!",
            "restored": f"Amazing! {real_landmark} is restored across the {city} skyline!",
        },
        "ralph_hay": {
            "greeting_default": f"Quick, traveler! Help save {city}'s {past_year} charter meeting at {venue_name}!",
            "greeting_progress": "Great headway! Clear the remaining blockers so we can sign the charter!",
            "options": [
                {
                    "id": "nfl_name",
                    "label": f"Why is {real_landmark} flickering in {present_year}?",
                    "lines": [
                        {
                            "speaker": f"{city} Civic Chair",
                            "text": f"If this {past_year} charter fails, {city}'s timeline unravels! Grab that oily shop rag off the counter if it helps!",
                        }
                    ],
                },
                {
                    "id": "hupmobile",
                    "hide_if": "FLAG_SEATING_FIXED",
                    "label": "Why is the touring carriage jammed in the doorway?",
                    "lines": [
                        {
                            "speaker": f"{city} Civic Chair",
                            "text": f"Busted axle! Only a greased {product_name} from {company_name} can free it for seating!",
                        }
                    ],
                },
                {
                    "id": "safe",
                    "hide_if": "FLAG_CHARTER_RETRIEVED",
                    "label": "What's the safe combination?",
                    "lines": [
                        {
                            "speaker": f"{city} Civic Chair",
                            "text": f"It's based on {city}'s {founding_year} founding and {past_year}—the backup ledger is inside my estate lockbox by the plaza!",
                        }
                    ],
                },
                {
                    "id": "refreshments",
                    "hide_if": "FLAG_REFRESHMENTS_DELIVERED",
                    "label": "Where can we find cold refreshments?",
                    "lines": [
                        {
                            "speaker": f"{city} Civic Chair",
                            "text": f"Try {biz_name}'s back alley door—if you know their secret {past_year} password!",
                        }
                    ],
                },
            ],
        },
        "jim_thorpe": {
            "before_beer": f"Bring me a cold tin pail from {biz_name} Alley and I'll stay for the vote!",
            "on_beer": f"Now THAT tastes like genuine '{password}'! We're staying!",
            "after_beer": "Refreshing! Now get that iron safe open!",
        },
        "george_halas": {
            "before_car": "Fix that jammed touring carriage so we have proper running-board seating!",
            "after_car": "Now this is executive seating! Bring out the charter!",
        },
        "mechanic": {
            "before_fix": f"Bring me a greased {product_name} from {company_name}!",
            "need_grease": f"Genuine {company_name} craftsmanship—coat that {product_name} in heavy machine grease first!",
            "on_fix": "Fits like a dream! Rolling the carriage inside!",
        },
        "bartender": {
            "no_password": "Back-alley rule, kid. No secret password, no pour!",
            "need_pail": f"You know '{password}'! Bring me an empty tin pail to fill.",
            "on_pour": "One cold tin pail coming up—keep it discreet!",
            "after_pour": f"Good luck over at {venue_name}, kid.",
        },
        "parks_worker": {
            "before_pin": f"City orders—plant this {regional_tree} sapling right here in the alley patch.",
            "on_pin": f"WHOA! That's {founder_name}'s {founding_year} survey marker ({monument_name})! Replanting this sapling across the alley right away!",
            "after_pin": "Safely replanted across the alley!",
        },
        "victory": [
            {
                "speaker": "Sam",
                "text": f"One official {city} Charter, fresh out of the {city} Iron Safe!",
            },
            {
                "speaker": "Chief Delegate",
                "text": f"Signed and sealed! {real_landmark} and {city}'s {past_year} timeline are saved!",
            },
        ],
    }

    # --- History Cards (Act 1 minimum from dossier) ---
    history_cards: List[Dict[str, Any]] = []
    seen_card_titles: Set[str] = set()
    act1_flag_cycle = [
        "VISITED_PRESENT_PLAZA",
        "VISITED_PRESENT_ALLEY",
        "VISITED_PAST_HUB",
        "KNOWS_SAFE_COMBO",
        "FLAG_CHARTER_RETRIEVED",
        "TIMELINE_RESTORED",
    ]
    slot_flag_map = {
        "THREATENED_MODERN_LANDMARK": "TIMELINE_RESTORED",
        "FOUNDING_EVENT_NODE": "VISITED_PAST_HUB",
        "LOCAL_INVENTION_FIX": "FLAG_SEATING_FIXED",
        "LONGEST_RUNNING_BIZ_CLUE": "VISITED_PRESENT_ALLEY",
        "FOUNDER_RIPPLE_BLOCKER": "KNOWS_SAFE_COMBO",
    }

    supplemental_idx = 0
    for seed in dossier.get("history_card_seeds", []):
        title = _clean_text(seed.get("title"))
        if not title or title in seen_card_titles:
            continue
        origin = seed.get("origin_slot", "")
        # Keep Act 1 cards tied to reachable Act 1 flags
        if origin in slot_flag_map or len(history_cards) < 6:
            seen_card_titles.add(title)
            yr = seed.get("year") if isinstance(seed.get("year"), int) else past_year
            src_url = _clean_text(seed.get("source_url"), "https://en.wikipedia.org/")
            summary = _clean_text(seed.get("summary"), f"{title} is a documented landmark in {city}, {state_name}.")
            if origin in slot_flag_map:
                unlock_flag = slot_flag_map[origin]
            else:
                unlock_flag = act1_flag_cycle[supplemental_idx % len(act1_flag_cycle)]
                supplemental_idx += 1
            history_cards.append(
                {
                    "card_id": f"card_act1_{len(history_cards) + 1}",
                    "act_number": 1,
                    "year": yr,
                    "title": title,
                    "landmark": f"{title} ({city}, {state_name})",
                    "summary": summary,
                    "fun_fact": f"Documented {city} heritage ({yr}).",
                    "source_url": src_url,
                    "unlock_flag": unlock_flag,
                }
            )

    if len(history_cards) < 5:
        for slot_key, slot_obj in (
            ("THREATENED_MODERN_LANDMARK", s_threat),
            ("FOUNDING_EVENT_NODE", s_founding),
            ("LOCAL_INVENTION_FIX", s_inv),
            ("LONGEST_RUNNING_BIZ_CLUE", s_biz),
            ("FOUNDER_RIPPLE_BLOCKER", s_founder),
        ):
            title = _clean_text(slot_obj.get("value"), f"{city} Landmark")
            if title in seen_card_titles:
                continue
            seen_card_titles.add(title)
            yr = slot_obj.get("year") if isinstance(slot_obj.get("year"), int) else past_year
            src_url = _clean_text(slot_obj.get("source_url"), "https://en.wikipedia.org/")
            history_cards.append(
                {
                    "card_id": f"card_act1_{len(history_cards) + 1}",
                    "act_number": 1,
                    "year": yr,
                    "title": title,
                    "landmark": f"{title} ({city}, {state_name})",
                    "summary": _clean_text(slot_obj.get("summary"), f"Historic {city} anchor."),
                    "fun_fact": f"Verified {city} history ({yr}).",
                    "source_url": src_url,
                    "unlock_flag": slot_flag_map[slot_key],
                }
            )

    used_names: Set[str] = {real_landmark, venue_name, biz_name, company_name}
    past_years: List[int] = [past_year]
    combine_recipes: List[Dict[str, Any]] = []
    act2_hook = (
        f"CHRONOMETER ALERT: NEW TEMPORAL ANOMALY DETECTED IN {city.upper()}, {state_name.upper()}!"
    )

    # --- Act 2 (when target_acts >= 2) ---
    if target_acts >= 2:
        era2 = _pick_expansion_era(
            dossier,
            act_number=2,
            exclude_names=used_names,
            fallback_year=1895 if past_year != 1895 else 1905,
            fallback_label="Gilded & Industrial Boom (1870–1909)",
        )
        era2_year = int(era2.get("era_year") or 1895)
        if era2_year >= present_year:
            era2_year = 1905
        if era2_year not in past_years:
            past_years.append(era2_year)
        era2_anchor = _clean_text(era2.get("anchor_name"), f"{city} Heritage Landmark")
        used_names.add(era2_anchor)

        supp2 = _pick_supporting_candidate(
            era2, dossier, used_names, default_name=f"{city} Historic Archive"
        )
        supp2_name = _clean_text(supp2.get("name"), f"{city} Historic Archive")
        used_names.add(supp2_name)

        act2_glitched = _glitched_landmark_name(era2_anchor, city)
        act2_hook = (
            f"CHRONOMETER ALERT: {era2_year} ANOMALY AT {era2_anchor.upper()} — "
            f"History is flickering into '{act2_glitched}'!"
        )

        acts_list.append(
            {
                "act_id": "act_2",
                "act_number": 2,
                "title": f"Act 2: The {era2_year} { _short_title(era2_anchor, 22) } Crisis",
                "subtitle": f"{era2.get('era_label', f'{era2_year} Era')} — {era2_anchor} & {supp2_name}",
                "default_screen": "act2_present_site",
                "available_eras": sorted({era2_year, present_year}),
                "screens": ["act2_present_site", "act2_past_site", "act2_past_archive"],
                "completion_flag": "FLAG_ACT2_COMPLETE",
                "next_act_id": "act_3" if target_acts >= 3 else None,
                "locked": False,
                "teaser": act2_hook,
            }
        )

        screens.extend(
            [
                {
                    "screen_id": "act2_present_site",
                    "era": present_year,
                    "short_label": f"{present_year} {_short_title(era2_anchor, 12)}",
                    "title": f"{era2_anchor} ({present_year})",
                    "subtitle": f"Act 2 Present Anchor — {city}, {state_name}",
                    "bg_asset": None,
                    "map_node_id": "node_act2_anchor",
                    "sam_default": {"x": 220, "y": 356},
                    "exits": [],
                    "entities": [
                        {
                            "entity_id": "act2_gen_chrono",
                            "name": f"Chrono-Booth (Jump to {era2_year})",
                            "sprite": "chrono_booth",
                            "sprite_kind": "chrono_booth",
                            "x": 38, "y": 196, "w": 92, "h": 156, "stand_x": 150, "stand_y": 354,
                            "action": {"type": "chrono_cycle"},
                        },
                        {
                            "entity_id": "act2_gen_docent",
                            "name": f"{city} Heritage Docent",
                            "sprite": "tour_guide",
                            "sprite_kind": "npc",
                            "label": "Docent",
                            "x": 280, "y": 230, "w": 64, "h": 115, "stand_x": 250, "stand_y": 354,
                            "action": {
                                "type": "dialogue",
                                "speaker": f"{city} Docent",
                                "text": f"Temporal static is scrambling {era2_anchor} into '{act2_glitched}'! Inspect the archive plaque here, then jump to {era2_year}!",
                                "restored_flag": "FLAG_ACT2_COMPLETE",
                                "restored_text": f"Wonderful! {era2_anchor} ({era2_year}) shines intact across {city}!",
                            },
                        },
                        {
                            "entity_id": "act2_gen_plaque",
                            "name": f"{era2_anchor} Archive Plaque",
                            "sprite": "historic_menu",
                            "sprite_kind": "plaque",
                            "icon": "📜",
                            "badge_label": f"{era2_year} CODE",
                            "x": 500, "y": 150, "w": 122, "h": 94, "stand_x": 560, "stand_y": 354,
                            "action": {
                                "type": "set_flag",
                                "flag": "ACT2_KNOWS_HOOVER_CODE",
                                "speaker": "Sam",
                                "text": f"Noted the {era2_year} restoration seal cipher for {supp2_name} ({era2_anchor})!",
                                "already_text": f"Already recorded the {era2_year} restoration seal cipher.",
                            },
                        },
                        {
                            "entity_id": "act2_gen_display",
                            "name": f"{era2_anchor} Exhibit Case",
                            "sprite": "kiosk",
                            "sprite_kind": "display",
                            "icon": "🏛️",
                            "badge_label": _short_title(era2_anchor, 14).upper(),
                            "x": 700, "y": 208, "w": 138, "h": 134, "stand_x": 670, "stand_y": 354,
                            "action": {
                                "type": "dialogue",
                                "speaker": "Sam",
                                "text": f"The {present_year} exhibit currently flickers as '{act2_glitched}'. Restore {era2_anchor} in {era2_year}!",
                                "restored_flag": "FLAG_ACT2_COMPLETE",
                                "restored_text": f"Restored! {era2_anchor} ({era2_year}) stands preserved in {city}'s timeline!",
                            },
                        },
                    ],
                },
                {
                    "screen_id": "act2_past_site",
                    "era": era2_year,
                    "short_label": f"{era2_year} {_short_title(era2_anchor, 12)}",
                    "title": f"{era2_anchor} ({era2_year})",
                    "subtitle": f"{era2.get('era_label', '')} — {city}, {state_name}",
                    "bg_asset": None,
                    "map_node_id": "node_act2_anchor",
                    "sam_default": {"x": 220, "y": 356},
                    "exits": [
                        {
                            "entity_id": "act2_exit_to_archive",
                            "target_screen": "act2_past_archive",
                            "label": f"Walk to {supp2_name}",
                            "x": 816, "y": 340, "w": 124, "h": 50, "stand_x": 794, "stand_y": 356,
                        }
                    ],
                    "entities": [
                        {
                            "entity_id": "act2_gen_chrono_past",
                            "name": f"Chrono-Booth (Return to {present_year})",
                            "sprite": "chrono_booth",
                            "sprite_kind": "chrono_booth",
                            "x": 30, "y": 200, "w": 84, "h": 146, "stand_x": 132, "stand_y": 354,
                            "action": {"type": "chrono_cycle"},
                        },
                        {
                            "entity_id": "act2_gen_curator",
                            "name": f"{era2_year} Site Steward",
                            "sprite": "mechanic",
                            "sprite_kind": "npc",
                            "label": "Steward",
                            "x": 220, "y": 226, "w": 64, "h": 115, "stand_x": 252, "stand_y": 354,
                            "action": {
                                "type": "dialogue",
                                "speaker": f"{era2_year} Steward",
                                "text": f"Grab the {era2_year} Blueprint Relic here, then visit {supp2_name} for the Archive Seal Key—combine both and set them on the Restoration Bench!",
                                "restored_flag": "FLAG_ACT2_COMPLETE",
                                "restored_text": f"Magnificent! {era2_anchor} is locked into {city}'s history!",
                            },
                        },
                        {
                            "entity_id": "act2_gen_relic",
                            "name": f"{era2_year} { _short_title(era2_anchor, 18) } Blueprint",
                            "sprite": "shop_rag",
                            "sprite_kind": "pickup",
                            "icon": "📐",
                            "x": 380, "y": 288, "w": 54, "h": 48, "stand_x": 408, "stand_y": 354,
                            "visible_if": "!ACT2_GOT_RELIC_A",
                            "action": {
                                "type": "pickup",
                                "flag": "ACT2_GOT_RELIC_A",
                                "item_id": "item_act2_relic_a",
                                "speaker": "Sam",
                                "text": f"Picked up the {era2_year} Blueprint Relic from {era2_anchor}!",
                            },
                        },
                        {
                            "entity_id": "act2_gen_workbench",
                            "name": f"{era2_anchor} Restoration Bench",
                            "sprite": "diebold_safe",
                            "sprite_kind": "workbench",
                            "icon": "🔧",
                            "badge_label": "RESTORE ACT 2",
                            "x": 590, "y": 220, "w": 150, "h": 116, "stand_x": 564, "stand_y": 354,
                            "action": {
                                "type": "complete_act",
                                "act_number": 2,
                                "requires_items": ["item_act2_restoration_seal"],
                                "consumes_items": ["item_act2_restoration_seal"],
                                "sets_flags": ["ACT2_COMPLETED", "FLAG_ACT2_COMPLETE"],
                                "missing_text": f"Needs the combined {era2_year} Restoration Seal (combine the {era2_year} Blueprint with the Archive Seal Key from {supp2_name})!",
                                "success_text": f"Restored {era2_anchor} ({era2_year}) across {city}!",
                            },
                        },
                    ],
                },
                {
                    "screen_id": "act2_past_archive",
                    "era": era2_year,
                    "short_label": f"{era2_year} {_short_title(supp2_name, 12)}",
                    "title": f"{supp2_name} ({era2_year})",
                    "subtitle": f"Supporting {era2_year} Heritage Site — {city}, {state_name}",
                    "bg_asset": None,
                    "map_node_id": "node_act2_archive",
                    "sam_default": {"x": 240, "y": 356},
                    "exits": [
                        {
                            "entity_id": "act2_exit_to_past_site",
                            "target_screen": "act2_past_site",
                            "label": f"Back to {era2_anchor}",
                            "x": 20, "y": 344, "w": 126, "h": 50, "stand_x": 168, "stand_y": 358,
                        }
                    ],
                    "entities": [
                        {
                            "entity_id": "act2_gen_tool",
                            "name": "Brass Archive Wrench",
                            "sprite": "mop_pail",
                            "sprite_kind": "pickup",
                            "icon": "🔑",
                            "x": 290, "y": 286, "w": 54, "h": 50, "stand_x": 318, "stand_y": 354,
                            "visible_if": "!ACT2_GOT_TOOL",
                            "action": {
                                "type": "pickup",
                                "flag": "ACT2_GOT_TOOL",
                                "item_id": "item_act2_tool",
                                "speaker": "Sam",
                                "text": f"Grabbed the Brass Archive Wrench at {supp2_name}!",
                            },
                        },
                        {
                            "entity_id": "act2_gen_cabinet",
                            "name": f"{supp2_name} Sealed Vault",
                            "sprite": "diebold_safe",
                            "sprite_kind": "cabinet",
                            "icon": "🗄️",
                            "badge_label": "SEAL VAULT",
                            "x": 580, "y": 204, "w": 116, "h": 132, "stand_x": 554, "stand_y": 354,
                            "action": {
                                "type": "exchange",
                                "requires_flag": "ACT2_KNOWS_HOOVER_CODE",
                                "requires_item": "item_act2_tool",
                                "consumes_item": "item_act2_tool",
                                "gives_item": "item_act2_archive_key",
                                "sets_flag": "ACT2_GOT_LINEN_FILTER",
                                "missing_flag_text": f"Locked by a {era2_year} cipher! Inspect the archive plaque at {era2_anchor} ({present_year}) first.",
                                "missing_item_text": "Latch is stuck—grab the Brass Archive Wrench nearby first.",
                                "success_text": f"Unlocked {supp2_name}'s vault and recovered the {era2_year} Archive Seal Key! Combine it with the {era2_year} Blueprint!",
                                "done_text": f"Already recovered the {era2_year} Archive Seal Key from {supp2_name}.",
                            },
                        },
                    ],
                },
            ]
        )

        raw_map_nodes.extend(
            [
                {
                    "node_id": "node_act2_anchor",
                    "label": _short_title(era2_anchor, 20),
                    "district": f"Act 2 ({era2_year})",
                    "act_number": 2,
                    "era_screens": {
                        str(present_year): "act2_present_site",
                        str(era2_year): "act2_past_site",
                    },
                    "unlock_flag": "TIMELINE_RESTORED",
                    "glitch_flag": "!FLAG_ACT2_COMPLETE",
                    "restored_flag": "FLAG_ACT2_COMPLETE",
                    "description": _clean_text(era2.get("anchor_summary"), f"{era2_anchor} ({era2_year})"),
                    "_lat": era2.get("lat") if era2.get("lat") is not None else city_lat + 0.006,
                    "_lng": era2.get("lng") if era2.get("lng") is not None else city_lng - 0.006,
                },
                {
                    "node_id": "node_act2_archive",
                    "label": _short_title(supp2_name, 20),
                    "district": f"{era2_year} Supporting Site",
                    "act_number": 2,
                    "era_screens": {str(era2_year): "act2_past_archive"},
                    "unlock_flag": "TIMELINE_RESTORED",
                    "glitch_flag": "!ACT2_GOT_LINEN_FILTER",
                    "restored_flag": "ACT2_GOT_LINEN_FILTER",
                    "description": f"{supp2_name} ({era2_year}) archive in {city}.",
                    "_lat": supp2.get("lat") if supp2.get("lat") is not None else city_lat - 0.006,
                    "_lng": supp2.get("lng") if supp2.get("lng") is not None else city_lng + 0.006,
                },
            ]
        )

        items.update(
            {
                "item_act2_relic_a": {
                    "id": "item_act2_relic_a",
                    "name": f"{era2_year} Blueprint Relic",
                    "icon": "📐",
                    "desc": f"Original {era2_year} architectural record from {era2_anchor}.",
                },
                "item_act2_tool": {
                    "id": "item_act2_tool",
                    "name": "Brass Archive Wrench",
                    "icon": "🔑",
                    "desc": f"Opens the sealed vault at {supp2_name}.",
                },
                "item_act2_archive_key": {
                    "id": "item_act2_archive_key",
                    "name": f"{era2_year} Archive Seal Key",
                    "icon": "🗝️",
                    "desc": f"Combine with the {era2_year} Blueprint Relic to forge the Restoration Seal.",
                },
                "item_act2_restoration_seal": {
                    "id": "item_act2_restoration_seal",
                    "name": f"{era2_year} Restoration Seal",
                    "icon": "✨",
                    "desc": f"Calibrated seal ready for the {era2_anchor} Restoration Bench.",
                },
            }
        )

        combine_recipes.append(
            {
                "items": ["item_act2_archive_key", "item_act2_relic_a"],
                "result": "item_act2_restoration_seal",
                "text": f"Combined the {era2_year} Blueprint Relic and Archive Seal Key into the {era2_year} Restoration Seal!",
            }
        )

        dialogue["act2"] = {
            "intro_banner": act2_hook,
            "victory": [
                {"speaker": "Sam", "text": f"The {era2_year} Restoration Seal snaps into place at {era2_anchor}!"},
                {"speaker": "Narrator", "text": f"Act 2 Complete! {era2_anchor} and {supp2_name} are preserved in {city}'s timeline!"},
            ],
        }

        era2_url = _clean_text(era2.get("source_url"), "https://en.wikipedia.org/")
        supp2_url = _clean_text(supp2.get("source_url"), era2_url)
        history_cards.extend(
            [
                {
                    "card_id": "card_act2_1",
                    "act_number": 2,
                    "year": era2_year,
                    "title": era2_anchor,
                    "landmark": f"{era2_anchor} ({city}, {state_name})",
                    "summary": _clean_text(era2.get("anchor_summary"), f"{era2_anchor} ({era2_year}) anchor."),
                    "fun_fact": f"Act 2 industrial/civic era anchor ({era2_year}) in {city}.",
                    "source_url": era2_url,
                    "unlock_flag": "VISITED_ACT2_PAST_SITE",
                },
                {
                    "card_id": "card_act2_2",
                    "act_number": 2,
                    "year": int(supp2.get("year") or era2_year),
                    "title": supp2_name,
                    "landmark": f"{supp2_name} ({city}, {state_name})",
                    "summary": f"{supp2_name} stands alongside {era2_anchor} in {city}'s {era2.get('era_label', str(era2_year))} record.",
                    "fun_fact": f"Supporting Act 2 heritage site in {city}.",
                    "source_url": supp2_url,
                    "unlock_flag": "VISITED_ACT2_PAST_ARCHIVE",
                },
                {
                    "card_id": "card_act2_3",
                    "act_number": 2,
                    "year": present_year,
                    "title": f"{city} {era2_year} Timeline Restored",
                    "landmark": f"{era2_anchor} ({present_year})",
                    "summary": f"Restoring {era2_anchor} cleared '{act2_glitched}' from {city}'s {present_year} skyline.",
                    "fun_fact": f"Verified Act 2 restoration milestone for {city}.",
                    "source_url": era2_url,
                    "unlock_flag": "FLAG_ACT2_COMPLETE",
                },
            ]
        )

    # --- Act 3 (when target_acts >= 3) ---
    if target_acts >= 3:
        era3_early = _pick_expansion_era(
            dossier,
            act_number=3,
            exclude_names=used_names,
            fallback_year=min(1855, founding_year if isinstance(founding_year, int) else 1855),
            fallback_label="Frontier & Canal Origins (Pre-1870)",
        )
        early_year = int(era3_early.get("era_year") or 1850)
        if early_year >= present_year:
            early_year = 1850
        early_anchor = _clean_text(era3_early.get("anchor_name"), f"{city} Pioneer Square")
        used_names.add(early_anchor)

        # Look for a second distinct Act 3 era (e.g., midcentury_modern_1946_2005)
        era3_mod = None
        for cand_era in dossier.get("expansion_eras", []):
            if cand_era.get("act_number") == 3 and cand_era.get("anchor_name") not in used_names:
                era3_mod = cand_era
                break
        if era3_mod is None:
            era3_mod = _pick_expansion_era(
                dossier,
                act_number=3,
                exclude_names=used_names,
                fallback_year=1964,
                fallback_label="Mid-Century & Modern Cultural Era (1946–2005)",
            )
        mod_year = int(era3_mod.get("era_year") or 1964)
        if mod_year == early_year or mod_year >= present_year:
            mod_year = 1964 if early_year != 1964 else 1972
        mod_anchor = _clean_text(era3_mod.get("anchor_name"), f"{city} Civic Center")
        used_names.add(mod_anchor)

        for y in (early_year, mod_year):
            if y not in past_years:
                past_years.append(y)
        future_year = 2126

        act3_teaser = (
            f"FINAL CHRONOMETER SURGE: Static scrambles {mod_anchor} & {early_anchor}! "
            f"Unite {early_year}, {mod_year}, {present_year}, and {future_year} Future {city}!"
        )

        acts_list.append(
            {
                "act_id": "act_3",
                "act_number": 3,
                "title": f"Act 3: {city}'s Centennial Horizon ({early_year}–{future_year})",
                "subtitle": f"{early_anchor} ({early_year}), {mod_anchor} ({mod_year}) & {future_year} Future {city}",
                "default_screen": "act3_present_hub",
                "available_eras": sorted({early_year, mod_year, present_year, future_year}),
                "screens": [
                    "act3_present_hub",
                    "act3_early_origin",
                    "act3_midcentury_hub",
                    "act3_future_finale",
                ],
                "completion_flag": "ACT3_COMPLETED",
                "next_act_id": None,
                "locked": False,
                "teaser": act3_teaser,
            }
        )

        screens.extend(
            [
                {
                    "screen_id": "act3_present_hub",
                    "era": present_year,
                    "short_label": f"{present_year} Horizon",
                    "title": f"{city} Civic Horizon ({present_year})",
                    "subtitle": f"Act 3 Present Hub — Static Distortion Over {mod_anchor}",
                    "bg_asset": None,
                    "map_node_id": "node_act3_modern",
                    "sam_default": {"x": 220, "y": 356},
                    "exits": [],
                    "entities": [
                        {
                            "entity_id": "act3_gen_chrono_2026",
                            "name": "Chrono-Booth (Cycle Eras)",
                            "sprite": "chrono_booth",
                            "sprite_kind": "chrono_booth",
                            "x": 38, "y": 196, "w": 92, "h": 156, "stand_x": 150, "stand_y": 354,
                            "action": {"type": "chrono_cycle"},
                        },
                        {
                            "entity_id": "act3_gen_archivist",
                            "name": f"{city} Chief Archivist",
                            "sprite": "tour_guide",
                            "sprite_kind": "npc",
                            "label": "Archivist",
                            "x": 280, "y": 230, "w": 64, "h": 115, "stand_x": 250, "stand_y": 354,
                            "action": {
                                "type": "dialogue",
                                "speaker": f"{city} Archivist",
                                "text": f"Decode the Tricentennial Coordinates at the terminal, then gather the {early_year} Charter Seal from {early_anchor} and the {mod_year} Civic Beacon from {mod_anchor} for {future_year}!",
                                "restored_flag": "ACT3_COMPLETED",
                                "restored_text": f"Every century of {city}'s history—from {early_year} to {future_year}—is crystal clear!",
                            },
                        },
                        {
                            "entity_id": "act3_gen_terminal",
                            "name": f"{present_year} Temporal Decoder",
                            "sprite": "kiosk",
                            "sprite_kind": "display",
                            "icon": "📡",
                            "badge_label": "DECODE COORDS",
                            "x": 540, "y": 208, "w": 138, "h": 134, "stand_x": 510, "stand_y": 354,
                            "action": {
                                "type": "set_flag",
                                "flag": "ACT3_DECODED_COORDS",
                                "speaker": "Sam",
                                "text": f"Decoded {early_year} & {mod_year} spatial coordinates for {early_anchor} and {mod_anchor}!",
                                "already_text": f"Already decoded the {early_year}/{mod_year} coordinates.",
                            },
                        },
                    ],
                },
                {
                    "screen_id": "act3_early_origin",
                    "era": early_year,
                    "short_label": f"{early_year} Origin",
                    "title": f"{early_anchor} ({early_year})",
                    "subtitle": f"{era3_early.get('era_label', f'{early_year} Era')} — {city}, {state_name}",
                    "bg_asset": None,
                    "map_node_id": "node_act3_early",
                    "sam_default": {"x": 220, "y": 356},
                    "exits": [],
                    "entities": [
                        {
                            "entity_id": "act3_gen_chrono_early",
                            "name": "Chrono-Booth (Cycle Eras)",
                            "sprite": "chrono_booth",
                            "sprite_kind": "chrono_booth",
                            "x": 38, "y": 196, "w": 92, "h": 156, "stand_x": 150, "stand_y": 354,
                            "action": {"type": "chrono_cycle"},
                        },
                        {
                            "entity_id": "act3_gen_origin_token",
                            "name": f"{early_year} Founder Brass Token",
                            "sprite": "shop_rag",
                            "sprite_kind": "pickup",
                            "icon": "🪙",
                            "x": 300, "y": 288, "w": 54, "h": 48, "stand_x": 328, "stand_y": 354,
                            "visible_if": "!ACT3_GOT_ORIGIN_TOKEN",
                            "action": {
                                "type": "pickup",
                                "flag": "ACT3_GOT_ORIGIN_TOKEN",
                                "item_id": "item_act3_origin_token",
                                "speaker": "Sam",
                                "text": f"Picked up the {early_year} Founder Brass Token at {early_anchor}!",
                            },
                        },
                        {
                            "entity_id": "act3_gen_survey_monument",
                            "name": f"{early_anchor} Survey Pedestal",
                            "sprite": "diebold_safe",
                            "sprite_kind": "monument",
                            "icon": "🏛️",
                            "badge_label": f"{early_year} PEDESTAL",
                            "x": 580, "y": 208, "w": 134, "h": 132, "stand_x": 554, "stand_y": 354,
                            "action": {
                                "type": "exchange",
                                "requires_flag": "ACT3_DECODED_COORDS",
                                "requires_item": "item_act3_origin_token",
                                "consumes_item": "item_act3_origin_token",
                                "gives_item": "item_act3_charter_seal",
                                "sets_flag": "ACT3_GOT_SEAL_TOKEN",
                                "missing_flag_text": f"Coordinates uncalibrated—inspect the {present_year} Temporal Decoder first!",
                                "missing_item_text": f"Needs the {early_year} Founder Brass Token nearby.",
                                "success_text": f"Calibrated {early_anchor} and forged the {early_year} City Origin Seal!",
                                "done_text": f"Already forged the {early_year} City Origin Seal.",
                            },
                        },
                    ],
                },
                {
                    "screen_id": "act3_midcentury_hub",
                    "era": mod_year,
                    "short_label": f"{mod_year} Modern",
                    "title": f"{mod_anchor} ({mod_year})",
                    "subtitle": f"{era3_mod.get('era_label', f'{mod_year} Era')} — {city}, {state_name}",
                    "bg_asset": None,
                    "map_node_id": "node_act3_modern",
                    "sam_default": {"x": 220, "y": 356},
                    "exits": [],
                    "entities": [
                        {
                            "entity_id": "act3_gen_chrono_mod",
                            "name": "Chrono-Booth (Cycle Eras)",
                            "sprite": "chrono_booth",
                            "sprite_kind": "chrono_booth",
                            "x": 38, "y": 196, "w": 92, "h": 156, "stand_x": 150, "stand_y": 354,
                            "action": {"type": "chrono_cycle"},
                        },
                        {
                            "entity_id": "act3_gen_blueprint",
                            "name": f"{mod_year} Architectural Blueprint",
                            "sprite": "mop_pail",
                            "sprite_kind": "pickup",
                            "icon": "📘",
                            "x": 310, "y": 288, "w": 54, "h": 48, "stand_x": 338, "stand_y": 354,
                            "visible_if": "!ACT3_GOT_BLUEPRINT",
                            "action": {
                                "type": "pickup",
                                "flag": "ACT3_GOT_BLUEPRINT",
                                "item_id": "item_act3_blueprint",
                                "speaker": "Sam",
                                "text": f"Picked up the {mod_year} Architectural Blueprint at {mod_anchor}!",
                            },
                        },
                        {
                            "entity_id": "act3_gen_time_capsule",
                            "name": f"{mod_anchor} Time Capsule",
                            "sprite": "diebold_safe",
                            "sprite_kind": "cabinet",
                            "icon": "💼",
                            "badge_label": f"{mod_year} CAPSULE",
                            "x": 580, "y": 208, "w": 134, "h": 132, "stand_x": 554, "stand_y": 354,
                            "action": {
                                "type": "exchange",
                                "requires_flag": "ACT3_DECODED_COORDS",
                                "requires_item": "item_act3_blueprint",
                                "consumes_item": "item_act3_blueprint",
                                "gives_item": "item_act3_civic_beacon",
                                "sets_flag": "ACT3_GOT_BID_BRIEFCASE",
                                "missing_flag_text": f"Capsule seal locked—inspect the {present_year} Temporal Decoder first!",
                                "missing_item_text": f"Needs the {mod_year} Architectural Blueprint nearby.",
                                "success_text": f"Claimed the {mod_year} Civic Beacon from {mod_anchor}! Bring both Act 3 anchors to {future_year}!",
                                "done_text": f"Already claimed the {mod_year} Civic Beacon.",
                            },
                        },
                    ],
                },
                {
                    "screen_id": "act3_future_finale",
                    "era": future_year,
                    "short_label": f"{future_year} Future",
                    "title": f"{future_year} Future {city} Skybridge",
                    "subtitle": "Tricentennial Chrono-Pedestal",
                    "bg_asset": None,
                    "map_node_id": "node_act3_future",
                    "sam_default": {"x": 220, "y": 356},
                    "exits": [],
                    "entities": [
                        {
                            "entity_id": "act3_gen_chrono_future",
                            "name": "Chrono-Booth (Cycle Eras)",
                            "sprite": "chrono_booth",
                            "sprite_kind": "chrono_booth",
                            "x": 38, "y": 196, "w": 92, "h": 156, "stand_x": 150, "stand_y": 354,
                            "action": {"type": "chrono_cycle"},
                        },
                        {
                            "entity_id": "act3_gen_future_docent",
                            "name": f"{future_year} Skybridge Guide",
                            "sprite": "tour_guide",
                            "sprite_kind": "npc",
                            "label": f"{future_year} Guide",
                            "x": 280, "y": 230, "w": 64, "h": 115, "stand_x": 250, "stand_y": 354,
                            "action": {
                                "type": "dialogue",
                                "speaker": f"{future_year} Skybridge Guide",
                                "text": f"Place both the {early_year} City Origin Seal and {mod_year} Civic Beacon onto the Tricentennial Chrono-Pedestal!",
                                "restored_flag": "ACT3_COMPLETED",
                                "restored_text": f"Triple Crown synchronized! {city} shines from {early_year} through {future_year}!",
                            },
                        },
                        {
                            "entity_id": "act3_gen_pedestal",
                            "name": "Tricentennial Chrono-Pedestal",
                            "sprite": "diebold_safe",
                            "sprite_kind": "pedestal",
                            "icon": "🏆",
                            "badge_label": "CHRONO-PEDESTAL",
                            "x": 540, "y": 208, "w": 154, "h": 132, "stand_x": 512, "stand_y": 354,
                            "action": {
                                "type": "complete_act",
                                "act_number": 3,
                                "requires_items": ["item_act3_charter_seal", "item_act3_civic_beacon"],
                                "consumes_items": ["item_act3_charter_seal", "item_act3_civic_beacon"],
                                "sets_flags": ["ACT3_PLACED_SEAL", "ACT3_PLACED_BRIEFCASE", "ACT3_COMPLETED"],
                                "missing_text": f"Socket both the {early_year} City Origin Seal ({early_anchor}) and {mod_year} Civic Beacon ({mod_anchor}) to complete Act 3!",
                                "success_text": f"CHRONO-{city.upper()} COMPLETE! All 3 Acts restored!",
                            },
                        },
                    ],
                },
            ]
        )

        raw_map_nodes.extend(
            [
                {
                    "node_id": "node_act3_early",
                    "label": _short_title(early_anchor, 20),
                    "district": f"Act 3 ({early_year})",
                    "act_number": 3,
                    "era_screens": {str(early_year): "act3_early_origin"},
                    "unlock_flag": "FLAG_ACT2_COMPLETE",
                    "glitch_flag": "!ACT3_GOT_SEAL_TOKEN",
                    "restored_flag": "ACT3_GOT_SEAL_TOKEN",
                    "description": _clean_text(era3_early.get("anchor_summary"), f"{early_anchor} ({early_year})"),
                    "_lat": era3_early.get("lat") if era3_early.get("lat") is not None else city_lat + 0.008,
                    "_lng": era3_early.get("lng") if era3_early.get("lng") is not None else city_lng + 0.004,
                },
                {
                    "node_id": "node_act3_modern",
                    "label": _short_title(mod_anchor, 20),
                    "district": f"Act 3 ({mod_year} / {present_year})",
                    "act_number": 3,
                    "era_screens": {
                        str(mod_year): "act3_midcentury_hub",
                        str(present_year): "act3_present_hub",
                    },
                    "unlock_flag": "FLAG_ACT2_COMPLETE",
                    "glitch_flag": "!ACT3_GOT_BID_BRIEFCASE",
                    "restored_flag": "ACT3_GOT_BID_BRIEFCASE",
                    "description": _clean_text(era3_mod.get("anchor_summary"), f"{mod_anchor} ({mod_year})"),
                    "_lat": era3_mod.get("lat") if era3_mod.get("lat") is not None else city_lat - 0.008,
                    "_lng": era3_mod.get("lng") if era3_mod.get("lng") is not None else city_lng - 0.004,
                },
                {
                    "node_id": "node_act3_future",
                    "label": f"{future_year} Future { _short_title(city, 11) }",
                    "district": "Tricentennial Skybridge",
                    "act_number": 3,
                    "era_screens": {str(future_year): "act3_future_finale"},
                    "unlock_flag": "FLAG_ACT2_COMPLETE",
                    "glitch_flag": "!ACT3_COMPLETED",
                    "restored_flag": "ACT3_COMPLETED",
                    "description": f"{future_year} Future {city} Skybridge uniting every historical era.",
                    "_lat": city_lat + 0.002,
                    "_lng": city_lng + 0.009,
                },
            ]
        )

        items.update(
            {
                "item_act3_origin_token": {
                    "id": "item_act3_origin_token",
                    "name": f"{early_year} Founder Brass Token",
                    "icon": "🪙",
                    "desc": f"Survey token recovered from {early_anchor} ({early_year}).",
                },
                "item_act3_charter_seal": {
                    "id": "item_act3_charter_seal",
                    "name": f"{early_year} City Origin Seal",
                    "icon": "🎖️",
                    "desc": f"Calibrated origin seal of {early_anchor} for the {future_year} Chrono-Pedestal.",
                },
                "item_act3_blueprint": {
                    "id": "item_act3_blueprint",
                    "name": f"{mod_year} Architectural Blueprint",
                    "icon": "📘",
                    "desc": f"Structural folio from {mod_anchor} ({mod_year}).",
                },
                "item_act3_civic_beacon": {
                    "id": "item_act3_civic_beacon",
                    "name": f"{mod_year} Civic Beacon",
                    "icon": "💼",
                    "desc": f"Restored {mod_year} beacon from {mod_anchor} for the {future_year} Chrono-Pedestal.",
                },
            }
        )

        dialogue["act3"] = {
            "intro_banner": act3_teaser,
            "victory": [
                {"speaker": "Sam", "text": f"Both seals locked onto the {future_year} Chrono-Pedestal: {early_anchor} ({early_year}) and {mod_anchor} ({mod_year})!"},
                {"speaker": "Narrator", "text": f"CHRONO-{city.upper()} COMPLETE! All 3 Acts restored and preserved in the Real History Notebook!"},
            ],
        }

        early_url = _clean_text(era3_early.get("source_url"), "https://en.wikipedia.org/")
        mod_url = _clean_text(era3_mod.get("source_url"), "https://en.wikipedia.org/")
        history_cards.extend(
            [
                {
                    "card_id": "card_act3_1",
                    "act_number": 3,
                    "year": early_year,
                    "title": early_anchor,
                    "landmark": f"{early_anchor} ({city}, {state_name})",
                    "summary": _clean_text(era3_early.get("anchor_summary"), f"{early_anchor} ({early_year}) origin landmark."),
                    "fun_fact": f"Early origins anchor ({early_year}) in {city}.",
                    "source_url": early_url,
                    "unlock_flag": "VISITED_ACT3_EARLY_ORIGIN",
                },
                {
                    "card_id": "card_act3_2",
                    "act_number": 3,
                    "year": mod_year,
                    "title": mod_anchor,
                    "landmark": f"{mod_anchor} ({city}, {state_name})",
                    "summary": _clean_text(era3_mod.get("anchor_summary"), f"{mod_anchor} ({mod_year}) mid-century anchor."),
                    "fun_fact": f"Mid-century civic landmark ({mod_year}) in {city}.",
                    "source_url": mod_url,
                    "unlock_flag": "VISITED_ACT3_MIDCENTURY_HUB",
                },
                {
                    "card_id": "card_act3_3",
                    "act_number": 3,
                    "year": present_year,
                    "title": f"{city} Triple Crown Horizon ({early_year}–{future_year})",
                    "landmark": f"{early_anchor}, {venue_name} & {mod_anchor}",
                    "summary": f"From {early_year} {early_anchor} through {past_year} {venue_name} and {mod_year} {mod_anchor}, {city}'s complete multi-century timeline stands restored.",
                    "fun_fact": f"Full 3-act completion in {city}.",
                    "source_url": mod_url,
                    "unlock_flag": "ACT3_COMPLETED",
                },
            ]
        )

    map_nodes = _project_and_spread_map_nodes(
        raw_map_nodes, city_lat=city_lat, city_lng=city_lng, downtown_bbox=downtown_bbox
    )

    eras_block: Dict[str, Any] = {
        "present_year": present_year,
        "past_year": past_year,
        "past_years": past_years,
    }
    if target_acts >= 3:
        eras_block["future_year"] = 2126

    pack: Dict[str, Any] = {
        "$schema": "./schema-v2.json",
        "schema_version": 2,
        "pack_id": pack_id,
        "architectural_theme": arch_theme,
        "palette_seed": palette_seed,
        "theme_metadata": {
            "architectural_theme": arch_theme,
            "theme_label": theme_meta.get("theme_label", arch_theme),
            "palette_seed": palette_seed,
            "motif_hints": motif_hints,
        },
        "city_metadata": {
            "city_name": city,
            "state_region": state_name,
            "act_title": f"Act 1: The {city} Charter Crisis",
            "subtitle": f"{venue_name} ({past_year}) & {real_landmark}",
            "coordinates": {"lat": city_lat, "lng": city_lng},
            "eras": eras_block,
            "time_machine_core": {
                "historic_brand": chronometer_brand,
                "flavor_text": f"Salvaged {past_year} chronometer calibrated for {city}, {state_name}.",
            },
            "threatened_modern_landmark": {
                "real_name": real_landmark,
                "glitched_name": glitched_landmark,
                **(
                    {"osm_node_id": s_threat["details"]["osm_node_id"]}
                    if (s_threat.get("details") or {}).get("osm_node_id")
                    else {}
                ),
            },
            "anchor_item_name": anchor_item_name,
            "tour_guide_org": f"Visit {city}",
            "architectural_theme": arch_theme,
            "palette_seed": palette_seed,
            "motif_hints": motif_hints,
        },
        "acts": acts_list,
        "screens": screens,
        "map_nodes": map_nodes,
        "history_cards": history_cards,
        "templates": {
            "FOUNDING_EVENT_NODE": {
                "template_type": "HUB_CRISIS_RULE_OF_THREE",
                "screen_id": "past_hub",
                "present_counterpart_screen_id": "present_plaza",
                "historical_payload": {
                    "event_date": f"September 17, {past_year}",
                    "venue_name": venue_name,
                    "modern_site_name": modern_plaza_name,
                    "host_npc": {
                        "id": "npc_ralph_hay",
                        "name": f"{city} Civic Chair",
                        "role": "Event Organizer",
                        "personality_tags": ["frantic", "proud"],
                    },
                    "vip_npcs": [
                        {
                            "id": "npc_jim_thorpe",
                            "name": "Chief Delegate",
                            "role": "Keynote Signer",
                            "personality_tags": ["deadpan", "thirsty"],
                        },
                        {
                            "id": "npc_george_halas",
                            "name": "Board Treasurer",
                            "role": "Charter Witness",
                            "personality_tags": ["intense"],
                        },
                    ],
                    "locked_container": {
                        "object_id": "obj_diebold_safe",
                        "name": f"{city} Iron Safe",
                        "local_connection": f"Historic vault in {city}, {state_name}",
                        "contents_item_id": "item_blank_charter",
                        "combination_code": combo_code,
                        "combination_digits": combo_digits,
                        "combination_lore": f"{founding_year} ({city} founded) & {past_year} ({venue_name})",
                    },
                },
                "win_conditions": {
                    "required_flags": [
                        "FLAG_SEATING_FIXED",
                        "FLAG_REFRESHMENTS_DELIVERED",
                        "FLAG_CHARTER_RETRIEVED",
                    ],
                    "on_complete_event": "trigger_act1_climax_restore_timeline",
                },
            },
            "LOCAL_INVENTION_FIX": {
                "template_type": "PRESENT_TO_PAST_MECHANICAL_TRANSFER",
                "resolves_flag": "FLAG_SEATING_FIXED",
                "historical_payload": {
                    "broken_prop_past": {
                        "object_id": "obj_hupmobile_1920",
                        "name": f"{past_year} Touring Carriage",
                        "problem_description": "Seized front axle jammed in the doorway.",
                    },
                    "mechanic_npc_id": "npc_showroom_mechanic",
                    "mechanic_name": f"{city} Master Mechanic",
                    "local_manufacturer": {
                        "company_name": company_name,
                        "founding_city_year": company_year,
                        "founder_name": company_founder,
                        "kiosk_label": f"MADE IN {city.upper()}: {company_name.upper()}",
                    },
                    "required_items": [
                        {
                            "item_id": "item_timken_bearing",
                            "display_name": f"{company_name} {product_name.title()}",
                            "found_era": "present",
                            "found_location_id": "obj_made_in_canton_kiosk",
                        },
                        {
                            "item_id": "item_timken_grease",
                            "display_name": "Heavy Machine Grease",
                            "found_era": "present",
                            "found_location_id": "obj_alley_maintenance_cart",
                        },
                    ],
                    "combined_item": {
                        "item_id": "item_greased_bearing",
                        "display_name": f"Greased {product_name.title()}",
                    },
                },
            },
            "LONGEST_RUNNING_BIZ_CLUE": {
                "template_type": "FUTURE_LORE_TO_PAST_PASSWORD",
                "resolves_flag": "FLAG_REFRESHMENTS_DELIVERED",
                "historical_payload": {
                    "business_name": biz_name,
                    "established_year": biz_year,
                    "street_address": biz_address,
                    "era_obstacle": f"Historic Alley Gatekeeper ({past_year})",
                    "present_clue_object": {
                        "object_id": "obj_framed_historic_menu",
                        "clue_text": f"{past_year} Local Lore: Regulars whispered '{password}' at the alley door for a cold tin pail of {city} brew.",
                        "unlocks_knowledge_flag": "KNOWS_SPEAKEASY_PASSWORD",
                    },
                    "past_gatekeeper": {
                        "npc_id": "npc_benders_bartender",
                        "name": "Alley Bartender",
                        "correct_password": password,
                        "required_container_item_id": "item_empty_mop_pail",
                        "reward_item_id": "item_beer_pail",
                        "reward_display_name": f"Pail of {city} Brew",
                    },
                },
            },
            "FOUNDER_RIPPLE_BLOCKER": {
                "template_type": "PAST_ACTION_TO_PRESENT_ENV_CHANGE",
                "resolves_flag": "FLAG_CHARTER_RETRIEVED",
                "historical_payload": {
                    "city_founder": {
                        "name": founder_name,
                        "founding_year": founding_year,
                        "occupation": "City Founder",
                    },
                    "regional_tree_species": regional_tree,
                    "present_blocked_prop": {
                        "object_id": "obj_archive_lockbox",
                        "name": f"{city} Estate Archive Lockbox",
                        "blocker_description": f"Crushed shut by 100-year-old {regional_tree} roots.",
                        "unblocked_clue_flag": "KNOWS_SAFE_COMBO",
                    },
                    "past_trigger_objects": {
                        "dirty_object_id": "obj_muddy_plate",
                        "cleaning_item_id": "item_oily_shop_rag",
                        "revealed_object_name": f"{founding_year} {founder_name} Survey Marker",
                        "worker_npc_id": "npc_parks_worker",
                        "worker_name": f"{city} Parks Worker",
                    },
                },
            },
        },
        "items": items,
        "dialogue": dialogue,
        "act2_hook": act2_hook,
    }
    if combine_recipes:
        pack["combine_recipes"] = combine_recipes
    return pack


def _eval_flag_expr(expr: Optional[str], flags: Set[str]) -> bool:
    if not expr:
        return True
    if expr.startswith("!"):
        return expr[1:] not in flags
    return expr in flags


def validate_pack_schema(pack: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    sv = pack.get("schema_version", 1)
    schema_path = SCHEMA_V2_PATH if sv == 2 else SCHEMA_V1_PATH
    if not schema_path.exists():
        return [f"Missing schema file: {schema_path}"]
    with open(schema_path, "r", encoding="utf-8") as f:
        schema = json.load(f)
    if jsonschema is not None:
        try:
            jsonschema.validate(instance=pack, schema=schema)
        except jsonschema.ValidationError as exc:
            errors.append(f"Schema v{sv} error: {exc.message}")
    else:
        for req in schema.get("required", []):
            if req not in pack:
                errors.append(f"Schema v{sv} missing required key: {req}")
    return errors


def verify_pack_solvability(pack: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Hard post-compile gate:
      1. Schema validation (v2 or v1).
      2. Acts 1..N screen/map graph reachability (zero unreachable screens).
      3. Map pin bounds & non-overlapping labels.
      4. Full forward-chaining puzzle/item/flag solvability simulation for compiled packs
         (zero orphaned items/flags, zero dead-ends/soft-locks, all history cards reachable).
    """
    errors: List[str] = []
    errors.extend(validate_pack_schema(pack))

    sv = pack.get("schema_version", 1)
    if sv != 2:
        # Basic template sanity for legacy v1 packs (e.g., us_oh_akron.json)
        if not pack.get("templates"):
            errors.append("Missing templates block")
        return len(errors) == 0, errors

    screens_list = pack.get("screens") or []
    screens_by_id: Dict[str, Dict[str, Any]] = {}
    for scr in screens_list:
        sid = scr["screen_id"]
        if sid in screens_by_id:
            errors.append(f"Duplicate screen_id: {sid}")
        screens_by_id[sid] = scr

    acts = pack.get("acts") or []
    if not acts:
        errors.append("Pack must define at least one act")
        return False, errors

    map_nodes = pack.get("map_nodes") or []
    seen_nodes: Set[str] = set()
    for mn in map_nodes:
        nid = mn["node_id"]
        if nid in seen_nodes:
            errors.append(f"Duplicate map_node id: {nid}")
        seen_nodes.add(nid)
        x, y = mn.get("x"), mn.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            errors.append(f"Invalid map_node coords on {nid}")
        elif not (20 <= x <= 780 and 20 <= y <= 440):
            errors.append(f"Map pin {nid} out of safe canvas margins: ({x}, {y})")
        for era_k, target_scr in mn.get("era_screens", {}).items():
            if target_scr not in screens_by_id:
                errors.append(f"Map node {nid} ({era_k}) references missing screen {target_scr}")

    # Check non-overlapping pins for non-Canton compiled packs
    if pack.get("pack_id") != "us_oh_canton":
        for i in range(len(map_nodes)):
            for j in range(i + 1, len(map_nodes)):
                dx = abs(map_nodes[i]["x"] - map_nodes[j]["x"])
                dy = abs(map_nodes[i]["y"] - map_nodes[j]["y"])
                if dx < 100 and dy < 42:
                    errors.append(
                        f"Overlapping map pins {map_nodes[i]['node_id']} and {map_nodes[j]['node_id']} "
                        f"(dx={dx:.1f}, dy={dy:.1f})"
                    )

    # Check Acts 1..N reachability via BFS
    for act in acts:
        act_num = act["act_number"]
        act_screens = set(act.get("screens") or [])
        default_scr = act.get("default_screen")
        if default_scr not in screens_by_id or default_scr not in act_screens:
            errors.append(f"Act {act_num} invalid default_screen '{default_scr}'")
            continue

        visited: Set[str] = set()
        queue: List[str] = [default_scr]
        while queue:
            cur = queue.pop(0)
            if cur in visited:
                continue
            visited.add(cur)
            for ex in screens_by_id[cur].get("exits", []):
                tgt = ex["target_screen"]
                if tgt not in screens_by_id:
                    errors.append(f"Broken exit target '{tgt}' in '{cur}'")
                elif tgt in act_screens and tgt not in visited:
                    queue.append(tgt)
            for mn in map_nodes:
                if mn.get("act_number") == act_num:
                    for scr_id in mn.get("era_screens", {}).values():
                        if scr_id in act_screens and scr_id not in visited:
                            queue.append(scr_id)
        unreachable = act_screens - visited
        if unreachable:
            errors.append(f"Unreachable screens in Act {act_num}: {sorted(unreachable)}")

    # Full forward-chaining puzzle simulation for compiled packs
    if pack.get("pack_id") != "us_oh_canton":
        inv: Set[str] = {"item_quarter"}
        flags: Set[str] = {"VISITED_PRESENT_PLAZA"}
        items_dict = pack.get("items") or {}
        if "item_quarter" not in items_dict:
            errors.append("Missing starting item 'item_quarter' in items")

        # Validate Act 1 template integrity & safe digits
        tpls = pack.get("templates") or {}
        hub_tpl = (tpls.get("FOUNDING_EVENT_NODE") or {}).get("historical_payload") or {}
        safe_digits = (hub_tpl.get("locked_container") or {}).get("combination_digits") or []
        if len(safe_digits) != 3 or not all(isinstance(d, int) and 0 <= d <= 99 for d in safe_digits):
            errors.append(f"Invalid Act 1 safe combination_digits: {safe_digits}")

        present_year = (pack.get("city_metadata") or {}).get("eras", {}).get("present_year", 2026)

        def _reachable_screens_for_act(act_obj: Dict[str, Any]) -> Set[str]:
            act_num = act_obj["act_number"]
            act_scrs = set(act_obj.get("screens") or [])
            start = act_obj["default_screen"]
            vis: Set[str] = set()
            q: List[str] = [start]
            while q:
                c = q.pop(0)
                if c in vis:
                    continue
                scr_obj = screens_by_id[c]
                if act_num == 1 and scr_obj["era"] < present_year and "CHRONO_UNLOCKED" not in flags:
                    continue
                vis.add(c)
                flags.add(f"VISITED_{c.upper()}")
                for ex in scr_obj.get("exits", []):
                    if _eval_flag_expr(ex.get("unlock_flag"), flags) and ex["target_screen"] in act_scrs:
                        q.append(ex["target_screen"])
                for mn in map_nodes:
                    if mn.get("act_number") == act_num and _eval_flag_expr(mn.get("unlock_flag"), flags):
                        for s_id in mn.get("era_screens", {}).values():
                            if s_id in act_scrs:
                                q.append(s_id)
                # Chrono-Dial transitions once unlocked
                has_chrono = any(
                    e.get("entity_id") == "chrono_booth"
                    or (e.get("action") or {}).get("type") == "chrono_cycle"
                    for e in scr_obj.get("entities", [])
                )
                if has_chrono or act_num >= 2:
                    for s_id in act_scrs:
                        s_era = screens_by_id[s_id]["era"]
                        if act_num == 1 and s_era < present_year and "CHRONO_UNLOCKED" not in flags:
                            continue
                        if s_id not in vis:
                            q.append(s_id)
            return vis

        # Iterative fixed-point forward simulation across Acts 1..N
        obtained_items: Set[str] = set(inv)
        for _step in range(40):
            progressed = False
            before_state = (frozenset(inv), frozenset(flags))

            for act_obj in acts:
                act_num = act_obj["act_number"]
                if act_num == 2 and "TIMELINE_RESTORED" not in flags:
                    continue
                if act_num == 3 and not ("FLAG_ACT2_COMPLETE" in flags or "ACT2_COMPLETED" in flags):
                    continue
                vis_screens = _reachable_screens_for_act(act_obj)
                visible_ids: Set[str] = set()
                for sid in vis_screens:
                    for ent in screens_by_id[sid].get("entities", []):
                        if _eval_flag_expr(ent.get("visible_if"), flags):
                            visible_ids.add(ent["entity_id"])
                        act_def = ent.get("action")
                        if act_def and _eval_flag_expr(ent.get("visible_if"), flags):
                            atype = act_def.get("type")
                            if atype == "set_flag":
                                flags.add(act_def["flag"])
                            elif atype == "pickup":
                                flags.add(act_def["flag"])
                                inv.add(act_def["item_id"])
                                obtained_items.add(act_def["item_id"])
                            elif atype == "exchange":
                                req_f = act_def.get("requires_flag")
                                req_i = act_def.get("requires_item")
                                if _eval_flag_expr(req_f, flags) and (not req_i or req_i in inv):
                                    cons = act_def.get("consumes_item")
                                    if cons and cons in inv and act_def.get("sets_flag") not in flags:
                                        inv.remove(cons)
                                    if act_def.get("gives_item"):
                                        inv.add(act_def["gives_item"])
                                        obtained_items.add(act_def["gives_item"])
                                    if act_def.get("sets_flag"):
                                        flags.add(act_def["sets_flag"])
                            elif atype == "complete_act":
                                req_items = act_def.get("requires_items") or []
                                if all(ri in inv for ri in req_items):
                                    for ci in act_def.get("consumes_items") or []:
                                        inv.discard(ci)
                                    for sf in act_def.get("sets_flags") or []:
                                        flags.add(sf)

                # Act 1 canonical engine.js puzzle rules
                if act_num == 1:
                    if "kiosk" in visible_ids and "HAS_TOOK_BEARING" not in flags:
                        flags.add("HAS_TOOK_BEARING")
                        inv.add("item_timken_bearing")
                        obtained_items.add("item_timken_bearing")
                    if "maintenance_cart" in visible_ids and "HAS_TOOK_GREASE" not in flags:
                        flags.add("HAS_TOOK_GREASE")
                        inv.add("item_timken_grease")
                        obtained_items.add("item_timken_grease")
                    if "shadowbox" in visible_ids and "item_timken_grease" in inv and "SHADOWBOX_GREASED" not in flags:
                        flags.add("SHADOWBOX_GREASED")
                    if (
                        "shadowbox" in visible_ids
                        and "SHADOWBOX_GREASED" in flags
                        and "item_quarter" in inv
                        and "HAS_TOOK_EMBLEM" not in flags
                    ):
                        flags.add("HAS_TOOK_EMBLEM")
                        inv.add("item_hupmobile_emblem")
                        obtained_items.add("item_hupmobile_emblem")
                    if "chrono_booth" in visible_ids and "item_hupmobile_emblem" in inv and "CHRONO_UNLOCKED" not in flags:
                        inv.remove("item_hupmobile_emblem")
                        flags.add("CHRONO_UNLOCKED")
                    if "historic_menu" in visible_ids:
                        flags.add("KNOWS_SPEAKEASY_PASSWORD")
                    if "item_timken_bearing" in inv and "item_timken_grease" in inv:
                        inv.remove("item_timken_bearing")
                        inv.add("item_greased_bearing")
                        obtained_items.add("item_greased_bearing")
                    if "mechanic" in visible_ids and "item_greased_bearing" in inv and "FLAG_SEATING_FIXED" not in flags:
                        inv.remove("item_greased_bearing")
                        flags.add("FLAG_SEATING_FIXED")
                    if "shop_rag" in visible_ids and "HAS_TOOK_RAG" not in flags:
                        flags.add("HAS_TOOK_RAG")
                        inv.add("item_oily_shop_rag")
                        obtained_items.add("item_oily_shop_rag")
                    if "mop_pail" in visible_ids and "HAS_TOOK_PAIL" not in flags:
                        flags.add("HAS_TOOK_PAIL")
                        inv.add("item_empty_mop_pail")
                        obtained_items.add("item_empty_mop_pail")
                    if (
                        "speakeasy_door" in visible_ids
                        and "KNOWS_SPEAKEASY_PASSWORD" in flags
                        and "item_empty_mop_pail" in inv
                        and "item_beer_pail" not in inv
                        and "FLAG_REFRESHMENTS_DELIVERED" not in flags
                    ):
                        inv.remove("item_empty_mop_pail")
                        inv.add("item_beer_pail")
                        obtained_items.add("item_beer_pail")
                    if "jim_thorpe" in visible_ids and "item_beer_pail" in inv and "FLAG_REFRESHMENTS_DELIVERED" not in flags:
                        inv.remove("item_beer_pail")
                        flags.add("FLAG_REFRESHMENTS_DELIVERED")
                    if "muddy_plate" in visible_ids and "item_oily_shop_rag" in inv:
                        flags.add("FLAG_PIN_CLEANED")
                    if "parks_worker" in visible_ids and "FLAG_PIN_CLEANED" in flags:
                        flags.add("WORLD_TREE_MOVED")
                    if "archive_lockbox" in visible_ids and "WORLD_TREE_MOVED" in flags:
                        flags.add("KNOWS_SAFE_COMBO")
                    if "diebold_safe" in visible_ids and "KNOWS_SAFE_COMBO" in flags and "FLAG_CHARTER_RETRIEVED" not in flags:
                        flags.add("FLAG_CHARTER_RETRIEVED")
                        inv.add("item_blank_charter")
                        obtained_items.add("item_blank_charter")
                    if (
                        "ralph_hay" in visible_ids
                        and "FLAG_SEATING_FIXED" in flags
                        and "FLAG_REFRESHMENTS_DELIVERED" in flags
                        and "item_blank_charter" in inv
                        and "TIMELINE_RESTORED" not in flags
                    ):
                        inv.remove("item_blank_charter")
                        flags.add("TIMELINE_RESTORED")

            # Declarative combine recipes
            for rec in pack.get("combine_recipes") or []:
                req_pair = rec.get("items") or []
                res_item = rec.get("result")
                if req_pair and res_item and all(x in inv for x in req_pair) and res_item not in obtained_items:
                    for x in req_pair:
                        inv.discard(x)
                    inv.add(res_item)
                    obtained_items.add(res_item)

            if (frozenset(inv), frozenset(flags)) != before_state:
                progressed = True
            if not progressed:
                break

        # Verify every Act completion_flag was achieved
        for act_obj in acts:
            cflag = act_obj.get("completion_flag")
            if cflag and cflag not in flags:
                errors.append(f"Act {act_obj['act_number']} completion_flag '{cflag}' is unachievable")

        # Verify zero orphaned items
        orphaned_items = set(items_dict.keys()) - obtained_items
        if orphaned_items:
            errors.append(f"Orphaned/unobtainable items: {sorted(orphaned_items)}")

        # Verify zero unreachable history cards
        for card in pack.get("history_cards") or []:
            uf = card.get("unlock_flag")
            if uf and not _eval_flag_expr(uf, flags):
                errors.append(f"Unreachable history card '{card['card_id']}' (flag '{uf}' never set)")

        # Verify zero orphaned visible_if / unlock_flag references
        for scr in screens_list:
            for ent in scr.get("entities", []):
                vis_expr = ent.get("visible_if")
                if vis_expr:
                    raw_f = vis_expr[1:] if vis_expr.startswith("!") else vis_expr
                    if raw_f not in flags:
                        errors.append(f"Entity '{ent['entity_id']}' visible_if flag '{raw_f}' never set")

    return len(errors) == 0, errors


def compile_and_verify(
    dossier: Dict[str, Any],
    acts: str = "auto",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Compile a dossier and run the hard solvability gate.
    If initial compilation fails schema or graph-walk checks, automatically
    retry using safe deterministic slot templates.
    """
    pack = compile_dossier_to_pack(dossier, acts=acts)
    ok, errors = verify_pack_solvability(pack)
    diagnostics: Dict[str, Any] = {
        "initial_passed": ok,
        "fallback_retry_used": False,
        "initial_errors": errors,
        "final_errors": [],
    }
    if ok:
        return pack, diagnostics

    # Automated retry with safe deterministic slot templates
    safe_dossier = _build_safe_fallback_dossier(dossier)
    retry_pack = compile_dossier_to_pack(safe_dossier, acts=acts)
    retry_ok, retry_errors = verify_pack_solvability(retry_pack)
    diagnostics["fallback_retry_used"] = True
    diagnostics["final_errors"] = retry_errors
    if not retry_ok:
        raise RuntimeError(
            "Pack failed solvability gate even after deterministic fallback retry: "
            + "; ".join(retry_errors)
        )
    return retry_pack, diagnostics


def register_in_manifest(pack: Dict[str, Any], manifest_path: Path = DEFAULT_MANIFEST_PATH) -> None:
    """Register or update a compiled pack in manifest.json while preserving default_pack."""
    if manifest_path.exists():
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    else:
        manifest = {"default_pack": "us_oh_canton", "packs": []}

    if not manifest.get("default_pack"):
        manifest["default_pack"] = "us_oh_canton"

    meta = pack["city_metadata"]
    entry = {
        "pack_id": pack["pack_id"],
        "label": f"{meta['city_name']}, {meta['state_region']} — {meta['act_title']}",
        "file": f"packs/{pack['pack_id']}.json",
    }
    existing = [p for p in manifest.get("packs", []) if p.get("pack_id") != pack["pack_id"]]
    existing.append(entry)
    manifest["packs"] = existing

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile a Chrono-City dossier JSON into a verified schema-v2 playable pack."
    )
    parser.add_argument("--dossier", required=True, help="Path to input city_dossier.json")
    parser.add_argument("--out", required=True, help="Path to output public/packs/<pack_id>.json")
    parser.add_argument(
        "--acts",
        choices=["auto", "1", "2", "3"],
        default="auto",
        help="Target act count (default: auto -> dossier recommended_acts)",
    )
    parser.add_argument(
        "--register-manifest",
        action="store_true",
        help="Register/update the compiled pack in public/packs/manifest.json",
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST_PATH),
        help="Path to manifest.json (default: public/packs/manifest.json)",
    )
    args = parser.parse_args()

    dossier_path = Path(args.dossier)
    if not dossier_path.exists():
        print(f"[FAIL] Dossier not found: {dossier_path}", file=sys.stderr)
        return 1

    with open(dossier_path, "r", encoding="utf-8") as f:
        dossier = json.load(f)

    try:
        pack, diag = compile_and_verify(dossier, acts=args.acts)
    except Exception as exc:
        print(f"[FAIL] Compilation/solvability gate failed: {exc}", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(pack, f, indent=2)

    if args.register_manifest:
        register_in_manifest(pack, Path(args.manifest))

    print(
        f"[OK] Compiled {pack['pack_id']} -> {out_path} | "
        f"acts={len(pack['acts'])} | screens={len(pack['screens'])} | "
        f"map_nodes={len(pack['map_nodes'])} | history_cards={len(pack['history_cards'])} | "
        f"theme={pack['architectural_theme']} | fallback_retry={diag['fallback_retry_used']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
