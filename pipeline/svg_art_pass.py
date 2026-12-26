#!/usr/bin/env python3
"""
Chrono-City Offline Batch SVG Backdrop Generator (`svg_art_pass.py`)
=====================================================================
Generates bespoke 960x430 1990s LucasArts-style cartoon SVG backdrops for
City Pack screens via Anthropic Message Batches (or offline template SVG
fallback), enforces strict XML + security sanitization, writes passing SVGs
to `public/assets/packs/<pack_id>/bg_<screen_id>.svg`, and updates `bg_asset`
in `public/packs/<pack_id>.json`.

Never modifies `us_oh_canton.json` or Canton assets.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from anthropic_provider import (  # noqa: E402
    ANTHROPIC_API_BASE,
    DEFAULT_MAX_BUDGET_USD,
    DEFAULT_MODEL,
    AnthropicProvider,
    check_budget_guard,
    estimate_cost_usd,
    estimate_tokens,
)

DEFAULT_PACKS_DIR = REPO_ROOT / "public" / "packs"
DEFAULT_PUBLIC_DIR = REPO_ROOT / "public"

PROTECTED_PACK_IDS = frozenset({"us_oh_canton"})

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
SVG_WIDTH = 960
SVG_HEIGHT = 430
EXPECTED_VIEWBOX = "0 0 960 430"

DEFAULT_SVG_MAX_TOKENS = 8192
MIN_SVG_MAX_TOKENS = 8192
ESTIMATED_OUTPUT_TOKENS_PER_SCREEN = 4200
MAX_SVG_BYTES = 100 * 1024
MIN_PRIMITIVE_COUNT = 15

PRIMITIVE_TAGS = frozenset(
    {"path", "rect", "polygon", "circle", "ellipse", "polyline"}
)

SAFE_SVG_TAGS = frozenset(
    {
        "svg",
        "g",
        "defs",
        "lineargradient",
        "radialgradient",
        "stop",
        "pattern",
        "clippath",
        "mask",
        "filter",
        "fegaussianblur",
        "feoffset",
        "feblend",
        "fecolormatrix",
        "femerge",
        "femergenode",
        "fedropshadow",
        "path",
        "rect",
        "polygon",
        "polyline",
        "circle",
        "ellipse",
        "line",
        "text",
        "tspan",
        "title",
        "desc",
        "use",
        "symbol",
        "style",
    }
)

UNSAFE_SVG_TAGS = frozenset(
    {
        "script",
        "foreignobject",
        "iframe",
        "object",
        "embed",
        "image",
        "feimage",
        "audio",
        "video",
        "canvas",
        "frame",
        "frameset",
        "link",
        "meta",
        "base",
        "form",
        "input",
        "button",
        "textarea",
        "select",
        "a",
        "animate",
        "animatemotion",
        "animatetransform",
        "set",
        "handler",
        "listener",
    }
)

ALLOWED_NAMESPACES = frozenset(
    {
        "",
        SVG_NS,
        XLINK_NS,
        "http://www.w3.org/XML/1998/namespace",
    }
)

EXTERNAL_URL_RE = re.compile(r"(?:https?://|//|ftp://)", re.IGNORECASE)
UNSAFE_SCHEME_RE = re.compile(
    r"(?:javascript|vbscript|livescript|mocha)\s*:", re.IGNORECASE
)
DATA_URI_RE = re.compile(r"data\s*:", re.IGNORECASE)
CSS_DANGER_RE = re.compile(
    r"(?:@import|expression\s*\(|behavior\s*:|-moz-binding)", re.IGNORECASE
)
DTD_OR_ENTITY_RE = re.compile(
    r"<!\s*(?:DOCTYPE|ENTITY)|<\?xml-stylesheet", re.IGNORECASE
)

# Bespoke landmark & architectural notes for Ohio Wave cities
CITY_LANDMARK_HINTS: Dict[str, str] = {
    "us_oh_massillon": (
        "Massillon, Ohio: Ohio & Erie Canal stone lock & towpath heritage, "
        "Paul Brown Tiger football town spirit (subtle pennants/stadium lights), "
        "Spring Hill Historic Home white clapboard/porch, St. Mary's Gothic stone church spire, "
        "and red-brick Stark County storefronts with riveted steel trusses."
    ),
    "us_oh_alliance": (
        "Alliance, Ohio ('The Carnation City'): vibrant scarlet carnation flower boxes & banners, "
        "Glamorgan Castle (1904 Tudor-Gothic stone castle turret, crenellations, arched entry), "
        "Eagles Building-Strand Theater vintage marquee, and Alliance brick rail-junction depot."
    ),
    "us_oh_wooster": (
        "Wooster, Ohio: Wayne County Courthouse (1879 Second Empire limestone clocktower & mansard dome), "
        "College of Wooster collegiate Gothic stone archway (Kauke Hall silhouette), "
        "Gertenslager Carriage & Wagon brick factory bays, and shady gazebo town square."
    ),
    "us_oh_youngstown": (
        "Youngstown, Ohio: Mahoning River valley steel mills & riveted Pratt truss bridges, "
        "blast furnace/smokestack skyline, Mahoning County Courthouse (1908 Beaux-Arts columns & dome), "
        "Arms Family Museum Greystone Arts-and-Crafts manor, and The Vindicator brick press building."
    ),
    "us_oh_dayton": (
        "Dayton, Ohio ('Birthplace of Aviation'): playful Wright Flyer biplane silhouette in the sky, "
        "Wright Cycle Shop brick gable, Deeds Carillon (1942 tall limestone bell tower), "
        "Victoria Theatre ornate historic marquee, and Great Miami River stone-arch bridge."
    ),
    "us_oh_cincinnati": (
        "Cincinnati, Ohio: iconic blue John A. Roebling Suspension Bridge towers over the Ohio River, "
        "Over-the-Rhine Italianate red-brick rowhouses with ornate brackets & tall arched windows, "
        "Carew Tower stepped Art Deco skyscraper, and 1933 Union Terminal Art Deco half-dome."
    ),
    "us_oh_cleveland": (
        "Cleveland, Ohio: Terminal Tower Art Deco limestone spire on Public Square, "
        "1931 Cleveland Municipal Stadium lakefront facade, Cuyahoga River steel lift bridges, "
        "West Side Market yellow-brick clocktower & Guastavino vault, and Cleveland Museum of Art classical Ionic portico."
    ),
    "us_oh_columbus": (
        "Columbus, Ohio: Ohio Statehouse Greek Revival limestone rotunda & dome on Capitol Square, "
        "1922 Ohio Stadium ('The Horseshoe') monumental arched concrete facade, "
        "LeVeque Tower Art Deco setback skyscraper along the Scioto Riverfront, and Thurber/Short North brick arches."
    ),
    "us_oh_akron": (
        "Akron, Ohio ('Rubber Capital of the World'): colossal parabolic steel-arch Goodyear Airdock hangar, "
        "Goodyear Plant #1 brick smokestacks & Wingfoot crest, Lock 3 Ohio & Erie Canal stone lock walls, "
        "and vintage lighter-than-air dirigible silhouette drifting high in the sky."
    ),
    "us_oh_north_canton": (
        "North Canton, Ohio: historic Hoover Company red-brick factory & clocktower campus, "
        "Price Park shady creekside pavilion & wooden footbridge, "
        "Main Street early-1900s Stark County brick storefronts, and vintage tin-front hardware awnings."
    ),
    "us_oh_marietta": (
        "Marietta, Ohio ('Pioneer City' at Ohio & Muskingum Rivers confluence): Campus Martius historic timber blockhouse, "
        "sternwheel steamboat & brick riverfront levee on the Ohio River, "
        "Lafayette Hotel & Putnam Street Federal/Victorian red-brick storefronts, and stone frontier monument."
    ),
}


def _load_manifest_landmark_hints() -> Dict[str, str]:
    hints: Dict[str, str] = {}
    manifest_dir = SCRIPT_DIR / "manifests"
    if manifest_dir.is_dir():
        for mpath in sorted(manifest_dir.glob("*.json")):
            try:
                mdata = json.loads(mpath.read_text(encoding="utf-8"))
                for entry in mdata.get("cities") or []:
                    pid = str(entry.get("pack_id") or "")
                    hint = str(entry.get("landmarks_hint") or "").strip()
                    if pid and hint:
                        hints[pid] = f"{entry.get('city')}, {entry.get('state_name')}: {hint}"
            except Exception:
                continue
    return hints


MANIFEST_LANDMARK_HINTS: Dict[str, str] = _load_manifest_landmark_hints()


def _local_tag_and_ns(raw_tag: str) -> Tuple[str, str]:
    if raw_tag.startswith("{") and "}" in raw_tag:
        ns, local = raw_tag[1:].split("}", 1)
        return local, ns
    return raw_tag, ""


def _strip_control_ws(text: str) -> str:
    return re.sub(r"[\x00-\x20]+", "", text or "")


def _extract_svg_fragment(raw_text: str) -> Optional[str]:
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:svg|xml|html)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```\s*$", "", cleaned)
    start_match = re.search(r"<svg\b", cleaned, re.IGNORECASE)
    if not start_match:
        return None
    end_idx = cleaned.lower().rfind("</svg>")
    if end_idx == -1 or end_idx <= start_match.start():
        return None
    return cleaned[start_match.start() : end_idx + len("</svg>")].strip()


def sanitize_and_validate_svg(raw_text: str) -> Tuple[bool, Optional[str], List[str]]:
    """
    Strictly extract, parse, sanitize, and validate a 960x430 SVG backdrop.
    Returns `(ok, clean_svg, reasons)`.
    """
    reasons: List[str] = []
    if isinstance(raw_text, str) and DTD_OR_ENTITY_RE.search(raw_text):
        return False, None, ["unsafe_dtd_or_entity"]

    fragment = _extract_svg_fragment(raw_text)
    if fragment is None:
        return False, None, ["missing_svg_root"]

    if DTD_OR_ENTITY_RE.search(fragment):
        return False, None, ["unsafe_dtd_or_entity"]

    if len(fragment.encode("utf-8")) > MAX_SVG_BYTES:
        return False, None, ["exceeds_100kb"]

    try:
        root = ET.fromstring(fragment)
    except ET.ParseError as exc:
        return False, None, [f"malformed_xml:{exc}"]

    root_local, root_ns = _local_tag_and_ns(root.tag)
    if root_local.lower() != "svg":
        return False, None, [f"invalid_root_tag:{root_local}"]
    if root_ns not in ALLOWED_NAMESPACES:
        return False, None, [f"invalid_root_namespace:{root_ns}"]

    # Enforce viewBox="0 0 960 430"
    viewbox_raw = None
    for attr_k, attr_v in list(root.attrib.items()):
        k_local, _ = _local_tag_and_ns(attr_k)
        if k_local.lower() == "viewbox":
            viewbox_raw = " ".join(str(attr_v).strip().split())
            break
    if viewbox_raw != EXPECTED_VIEWBOX:
        return False, None, [f"invalid_viewbox:{viewbox_raw or 'missing'}"]

    # Validate explicit numeric width/height if present (allow omitted or 100%), then normalize to 960x430
    for dim_key, expected_val in (("width", SVG_WIDTH), ("height", SVG_HEIGHT)):
        if dim_key in root.attrib:
            raw_dim = str(root.attrib[dim_key]).strip().lower().removesuffix("px")
            if raw_dim not in (str(expected_val), "100%"):
                return False, None, [f"invalid_{dim_key}:{root.attrib[dim_key]}"]

    primitive_count = 0

    for elem in root.iter():
        local_tag, ns = _local_tag_and_ns(elem.tag)
        tag_l = local_tag.lower()

        if ns not in ALLOWED_NAMESPACES:
            reasons.append(f"disallowed_namespace:{ns}")
            continue
        if tag_l in UNSAFE_SVG_TAGS:
            reasons.append(f"unsafe_tag:{tag_l}")
            continue
        if tag_l not in SAFE_SVG_TAGS:
            reasons.append(f"disallowed_tag:{tag_l}")
            continue

        if tag_l in PRIMITIVE_TAGS:
            primitive_count += 1

        # Validate element text content (especially <style>, <title>, <text>)
        for txt in (elem.text, elem.tail):
            if not txt:
                continue
            compact_txt = _strip_control_ws(txt)
            if UNSAFE_SCHEME_RE.search(compact_txt):
                reasons.append("unsafe_scheme_in_text")
            if EXTERNAL_URL_RE.search(txt):
                reasons.append("external_url_in_text")
            if tag_l == "style" and (CSS_DANGER_RE.search(txt) or DATA_URI_RE.search(txt)):
                reasons.append("unsafe_css_in_style")

        for attr_k, attr_v in list(elem.attrib.items()):
            attr_local, attr_ns = _local_tag_and_ns(attr_k)
            attr_l = attr_local.lower()
            val_str = str(attr_v or "")
            compact_val = _strip_control_ws(val_str)

            if attr_ns not in ALLOWED_NAMESPACES:
                reasons.append(f"disallowed_attr_ns:{attr_ns}")
                continue

            if attr_l.startswith("on"):
                reasons.append(f"unsafe_event_attr:{attr_l}")
                continue

            if UNSAFE_SCHEME_RE.search(compact_val):
                reasons.append(f"unsafe_uri_scheme:{attr_l}")
                continue

            if DATA_URI_RE.search(compact_val):
                reasons.append(f"disallowed_data_uri:{attr_l}")
                continue

            is_xmlns_attr = attr_l == "xmlns" or attr_k.lower().startswith("xmlns:")
            if not is_xmlns_attr and EXTERNAL_URL_RE.search(val_str):
                reasons.append(f"external_url:{attr_l}")
                continue

            if attr_l in ("href", "xlink:href", "src"):
                stripped_href = val_str.strip()
                if stripped_href and not stripped_href.startswith("#"):
                    reasons.append(f"external_or_non_fragment_href:{stripped_href[:40]}")
                    continue

            if attr_l == "style" and CSS_DANGER_RE.search(val_str):
                reasons.append("unsafe_css_style_attr")

    if primitive_count < MIN_PRIMITIVE_COUNT:
        reasons.append(f"insufficient_primitives:{primitive_count}<{MIN_PRIMITIVE_COUNT}")

    if reasons:
        # Deduplicate preserving order
        seen = set()
        unique_reasons = [r for r in reasons if not (r in seen or seen.add(r))]
        return False, None, unique_reasons

    # Normalize root attributes for deterministic browser <img> rendering
    root.attrib["viewBox"] = EXPECTED_VIEWBOX
    root.attrib["width"] = str(SVG_WIDTH)
    root.attrib["height"] = str(SVG_HEIGHT)

    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    clean_svg = ET.tostring(root, encoding="unicode")
    if f'xmlns="{SVG_NS}"' not in clean_svg.split(">", 1)[0]:
        clean_svg = clean_svg.replace("<svg", f'<svg xmlns="{SVG_NS}"', 1)

    if len(clean_svg.encode("utf-8")) > MAX_SVG_BYTES:
        return False, None, ["exceeds_100kb_after_serialize"]

    return True, clean_svg, []


def _extract_screen_historical_context(pack: Dict[str, Any], screen: Dict[str, Any]) -> str:
    """Gather concise city/screen historical context from city_metadata, history_cards, and templates."""
    pack_id = str(pack.get("pack_id") or "")
    meta = pack.get("city_metadata") or {}
    city = str(meta.get("city_name") or "")
    state = str(meta.get("state_region") or "Ohio")
    landmark = meta.get("threatened_modern_landmark") or {}
    core = meta.get("time_machine_core") or {}

    bits: List[str] = []
    if pack_id in CITY_LANDMARK_HINTS:
        bits.append(CITY_LANDMARK_HINTS[pack_id])
    elif pack_id in MANIFEST_LANDMARK_HINTS:
        bits.append(MANIFEST_LANDMARK_HINTS[pack_id])
    if landmark.get("real_name"):
        bits.append(f"Threatened modern landmark: {landmark['real_name']}.")
    if core.get("historic_brand"):
        bits.append(f"Historic chronometer brand: {core['historic_brand']}.")

    # Pull up to 3 relevant history card summaries
    cards = pack.get("history_cards") or []
    card_snippets: List[str] = []
    scr_title = str(screen.get("title") or "").lower()
    for c in cards:
        title = str(c.get("title") or "").strip()
        summary = str(c.get("summary") or c.get("fact") or "").strip()
        if title and summary:
            # Prioritize cards matching this screen title, else keep first few
            priority = 0 if title.lower() in scr_title else 1
            card_snippets.append((priority, f"{title}: {summary[:160]}"))
    card_snippets.sort(key=lambda x: x[0])
    for _, snip in card_snippets[:3]:
        bits.append(snip)

    # Note exits and major props so the backdrop leaves clean floor & complements scene flow
    exits = [
        f"{ex.get('label', 'Exit')} around x={ex.get('x', 0)}"
        for ex in (screen.get("exits") or [])
    ]
    if exits:
        bits.append("Screen exits: " + "; ".join(exits) + ".")

    bits.append(f"Location: {city}, {state}.")
    return " ".join(bits)


def build_svg_screen_prompt(
    pack: Dict[str, Any],
    screen: Dict[str, Any],
) -> Tuple[str, str, int]:
    """
    Build `(system_prompt, user_prompt, expected_output_tokens)` for generating
    one 960x430 LucasArts-style SVG backdrop.
    """
    pack_id = str(pack.get("pack_id") or "")
    meta = pack.get("city_metadata") or {}
    city = str(meta.get("city_name") or "City")
    state = str(meta.get("state_region") or "Ohio")
    theme = str(
        meta.get("architectural_theme")
        or pack.get("architectural_theme")
        or "rust_belt_brick"
    )
    palette = meta.get("palette_seed") or pack.get("palette_seed") or {}
    motifs = meta.get("motif_hints") or (pack.get("theme_metadata") or {}).get("motif_hints") or []

    scr_id = str(screen.get("screen_id") or "")
    era = screen.get("era")
    title = str(screen.get("title") or scr_id)
    subtitle = str(screen.get("subtitle") or "")
    eras_meta = meta.get("eras") or {}
    present_year = eras_meta.get("present_year") or 2026
    is_past = isinstance(era, int) and era < int(present_year)
    sky_color = palette.get("sky_past" if is_past else "sky_present", "#6D8BA6")

    system_prompt = (
        "You are an expert background illustrator for a 1990s LucasArts point-and-click "
        "adventure game (Day of the Tentacle / The Secret of Monkey Island style) crafting "
        "hand-tuned SVG scene backdrops for Chrono-City.\n\n"
        "STRICT TECHNICAL & VISUAL REQUIREMENTS:\n"
        '1. Output ONLY raw valid SVG XML with exact root: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 430" width="960" height="430">... </svg> (no markdown fences, no prose).\n'
        "2. Art style: Bold 1990s LucasArts cartoon aesthetic — thick dark ink outlines (#1A1625, stroke-width 2 to 3.5), "
        "playful slightly skewed/expressive perspective, vibrant 3-tone cel shading (base fill, shadow band, crisp highlight), "
        "clean layered geometry (sky gradient, distant skyline, midground architecture, foreground framing).\n"
        "3. MANDATORY WALKABLE FLOOR PLANE: Keep the entire bottom strip y=315..430 as an open, unobstructed "
        "sidewalk/plaza/cobblestone/alley floor plane (flat perspective slabs/curb/seams only — NO benches, bollards, hydrants, "
        "stairs, planters, or clutter blocking y=325..410) because animated characters Free-Walk across y=325..410.\n"
        "4. NO people, silhouettes, or characters in the scene (NPCs and Sam are rendered dynamically by the engine).\n"
        "5. NO dense text blocks — at most 1-2 short iconic architectural signs (e.g. a theater marquee or shop crest).\n"
        "6. Use >= 30 crisp vector primitives (path, rect, polygon, circle, ellipse, polyline), under 55 KB total.\n"
        "7. SECURITY: ZERO <script>, ZERO <foreignObject>, ZERO <image>, ZERO on* attributes, ZERO javascript: or http(s):// URLs."
    )

    hist_context = _extract_screen_historical_context(pack, screen)
    user_prompt = (
        f"Generate a 960x430 SVG backdrop for:\n"
        f"- City/State: {city}, {state} (pack_id: {pack_id})\n"
        f"- Screen ID: {scr_id} | Era: {era} ({'Historic Past' if is_past else 'Modern Present'})\n"
        f"- Title: {title}\n"
        f"- Subtitle: {subtitle}\n"
        f"- Architectural Theme: {theme} | Motifs: {', '.join(motifs) if motifs else 'historic brick & civic stone'}\n"
        f"- Palette Seed: {json.dumps(palette, ensure_ascii=False)} (primary sky mood: {sky_color}, ink outline: #1A1625)\n"
        f"- Historical & Landmark Context: {hist_context}\n\n"
        "Make the architecture unmistakably specific to this city and era! "
        "Remember: open walkable floor plane across y=315..430, bold #1A1625 ink outlines, 3-tone cel shading, "
        "no people, and output ONLY the <svg ...>...</svg> XML."
    )

    return system_prompt, user_prompt, ESTIMATED_OUTPUT_TOKENS_PER_SCREEN


def make_svg_batch_cache_key(
    requests_payload: List[Dict[str, Any]],
    *,
    model: str,
    max_tokens: int,
) -> str:
    """Build deterministic batch cache key that explicitly includes `max_tokens`."""
    safe_model = re.sub(r"[^a-zA-Z0-9_.-]+", "_", model).strip("_") or "model"
    canonical = json.dumps(
        {
            "model": model,
            "max_tokens": int(max_tokens),
            "requests": requests_payload,
        },
        sort_keys=True,
        ensure_ascii=True,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return f"svg_{safe_model}_mt{int(max_tokens)}_{digest}"[:80]


def generate_template_svg(pack: Dict[str, Any], screen: Dict[str, Any]) -> str:
    """
    Deterministic offline LucasArts-inspired palette-seeded SVG backdrop generator
    used when `--provider template` is selected (passes `sanitize_and_validate_svg`).
    """
    meta = pack.get("city_metadata") or {}
    palette = meta.get("palette_seed") or pack.get("palette_seed") or {}
    city = str(meta.get("city_name") or "City")
    scr_id = str(screen.get("screen_id") or "screen")
    era = screen.get("era")
    present_year = (meta.get("eras") or {}).get("present_year") or 2026
    is_past = isinstance(era, int) and era < int(present_year)
    is_alley = "alley" in scr_id.lower()

    sky_top = palette.get("sky_past" if is_past else "sky_present", "#6D8BA6")
    sky_bot = "#E8D5B7" if is_past else "#BDD4E7"
    brick_1 = palette.get("masonry_primary", "#8B4535")
    brick_2 = palette.get("masonry_secondary", "#5E3A32")
    metal = palette.get("accent_metal", "#B8860B")
    foliage = palette.get("foliage", "#3B6E4C")
    neon = palette.get("neon_sign", "#E85D3F")
    pave_base = "#8E8377" if is_past else "#9CA3AF"
    pave_dark = "#6E655B" if is_past else "#737B87"
    ink = "#1A1625"

    title_short = f"{city.upper()} {era}"
    if is_alley:
        midground = f"""
  <rect x="0" y="38" width="275" height="277" fill="{brick_1}" stroke="{ink}" stroke-width="3" />
  <rect x="275" y="54" width="220" height="261" fill="{brick_2}" stroke="{ink}" stroke-width="3" />
  <polygon points="495,70 725,52 725,315 495,315" fill="{brick_1}" stroke="{ink}" stroke-width="3" />
  <rect x="725" y="32" width="235" height="283" fill="{brick_2}" stroke="{ink}" stroke-width="3" />
  <rect x="40" y="90" width="52" height="72" rx="4" fill="#2A3342" stroke="{ink}" stroke-width="2.5" />
  <rect x="130" y="90" width="52" height="72" rx="4" fill="#2A3342" stroke="{ink}" stroke-width="2.5" />
  <rect x="330" y="102" width="54" height="78" rx="22" fill="#F2C864" stroke="{ink}" stroke-width="2.5" />
  <rect x="560" y="110" width="58" height="72" rx="4" fill="#2A3342" stroke="{ink}" stroke-width="2.5" />
  <rect x="780" y="88" width="60" height="80" rx="4" fill="#F2C864" stroke="{ink}" stroke-width="2.5" />
  <rect x="305" y="64" width="160" height="28" rx="4" fill="{neon}" stroke="{ink}" stroke-width="2.5" />
  <path d="M275 180 L495 180 M50 200 L220 200" stroke="{ink}" stroke-width="3" fill="none" />
  <circle cx="480" cy="215" r="14" fill="{metal}" stroke="{ink}" stroke-width="2.5" />
  <circle cx="710" cy="210" r="14" fill="{metal}" stroke="{ink}" stroke-width="2.5" />
"""
    else:
        midground = f"""
  <polygon points="35,112 195,88 195,315 35,315" fill="{brick_2}" stroke="{ink}" stroke-width="3" />
  <rect x="210" y="76" width="210" height="239" fill="{brick_1}" stroke="{ink}" stroke-width="3" />
  <polygon points="202,76 315,34 428,76" fill="{metal}" stroke="{ink}" stroke-width="3" />
  <rect x="445" y="118" width="180" height="197" fill="{brick_2}" stroke="{ink}" stroke-width="3" />
  <rect x="645" y="68" width="280" height="247" fill="{brick_1}" stroke="{ink}" stroke-width="3" />
  <rect x="748" y="28" width="74" height="44" fill="{brick_2}" stroke="{ink}" stroke-width="3" />
  <polygon points="742,28 785,8 828,28" fill="{metal}" stroke="{ink}" stroke-width="3" />
  <circle cx="785" cy="50" r="13" fill="#FFF7DF" stroke="{ink}" stroke-width="2.5" />
  <ellipse cx="145" cy="252" rx="68" ry="42" fill="{foliage}" stroke="{ink}" stroke-width="2.5" />
  <ellipse cx="595" cy="254" rx="74" ry="44" fill="{foliage}" stroke="{ink}" stroke-width="2.5" />
  <rect x="242" y="112" width="38" height="58" rx="4" fill="#F2C864" stroke="{ink}" stroke-width="2.5" />
  <rect x="300" y="112" width="38" height="58" rx="4" fill="#F2C864" stroke="{ink}" stroke-width="2.5" />
  <rect x="358" y="112" width="38" height="58" rx="4" fill="#2A3342" stroke="{ink}" stroke-width="2.5" />
  <rect x="682" y="108" width="44" height="62" rx="18" fill="#2A3342" stroke="{ink}" stroke-width="2.5" />
  <rect x="838" y="108" width="44" height="62" rx="18" fill="#F2C864" stroke="{ink}" stroke-width="2.5" />
"""

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 430" width="960" height="430">
  <defs>
    <linearGradient id="skyGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{sky_top}" />
      <stop offset="100%" stop-color="{sky_bot}" />
    </linearGradient>
    <linearGradient id="floorGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{pave_base}" />
      <stop offset="100%" stop-color="{pave_dark}" />
    </linearGradient>
  </defs>
  <rect x="0" y="0" width="960" height="318" fill="url(#skyGrad)" />
  <circle cx="835" cy="64" r="28" fill="#FFF3C4" stroke="{ink}" stroke-width="2.5" />
  <ellipse cx="180" cy="66" rx="68" ry="20" fill="#FFFFFF" opacity="0.72" />
  <ellipse cx="520" cy="52" rx="84" ry="22" fill="#FFFFFF" opacity="0.65" />
  {midground}
  <rect x="248" y="196" width="134" height="26" rx="4" fill="{neon}" stroke="{ink}" stroke-width="2.5" />
  <text x="315" y="214" text-anchor="middle" font-family="Trebuchet MS, sans-serif" font-weight="bold" font-size="13" fill="#FFF8E7">{title_short}</text>
  <!-- Mandatory Open Walkable Floor Plane y=315..430 -->
  <rect x="0" y="315" width="960" height="115" fill="url(#floorGrad)" stroke="{ink}" stroke-width="3" />
  <line x1="0" y1="336" x2="960" y2="336" stroke="{ink}" stroke-width="2" opacity="0.45" />
  <line x1="0" y1="378" x2="960" y2="378" stroke="{ink}" stroke-width="2" opacity="0.35" />
  <polygon points="120,315 80,430 100,430 138,315" fill="{ink}" opacity="0.16" />
  <polygon points="340,315 320,430 338,430 356,315" fill="{ink}" opacity="0.16" />
  <polygon points="610,315 628,430 646,430 626,315" fill="{ink}" opacity="0.16" />
  <polygon points="830,315 868,430 888,430 848,315" fill="{ink}" opacity="0.16" />
</svg>"""
    return svg.strip()


def resolve_pack_paths(
    pack_specs: List[str],
    packs_dir: Path = DEFAULT_PACKS_DIR,
) -> List[Path]:
    """Resolve pack IDs or JSON paths into concrete `Path` objects."""
    resolved: List[Path] = []
    for spec in pack_specs:
        cand = Path(spec)
        if cand.suffix.lower() == ".json" and cand.is_file():
            resolved.append(cand)
        else:
            pack_id = spec[:-5] if spec.endswith(".json") else spec
            resolved.append(packs_dir / f"{pack_id}.json")
    return resolved


def format_svg_summary_table(rows: List[Dict[str, Any]]) -> str:
    """Format a clean summary table of SVG generation results."""
    headers = (
        "pack_id",
        "screens_total",
        "svgs_generated",
        "fallbacks",
        "avg_kb",
        "in_tokens",
        "out_tokens",
        "est_usd",
    )
    str_rows: List[Tuple[str, ...]] = []
    for r in rows:
        str_rows.append(
            (
                str(r["pack_id"]),
                str(r["screens_total"]),
                str(r["svgs_generated"]),
                str(r["fallbacks"]),
                f"{r['avg_kb']:.1f}",
                str(r["input_tokens"]),
                str(r["output_tokens"]),
                f"${r['estimated_usd']:.4f}",
            )
        )

    widths = [len(h) for h in headers]
    for sr in str_rows:
        for i, cell in enumerate(sr):
            widths[i] = max(widths[i], len(cell))

    def _fmt(cells: Tuple[str, ...]) -> str:
        return " | ".join(
            cell.ljust(widths[i]) if i == 0 else cell.rjust(widths[i])
            for i, cell in enumerate(cells)
        )

    sep = "-+-".join("-" * w for w in widths)
    lines = [_fmt(headers), sep]
    for sr in str_rows:
        lines.append(_fmt(sr))
    return "\n".join(lines)


def run_svg_art_pass(
    pack_specs: List[str],
    *,
    provider: str = "template",
    model: Optional[str] = None,
    batch: bool = False,
    dry_run: bool = False,
    max_budget_usd: float = DEFAULT_MAX_BUDGET_USD,
    overwrite: bool = False,
    max_tokens: int = DEFAULT_SVG_MAX_TOKENS,
    packs_dir: Path = DEFAULT_PACKS_DIR,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    anthropic_client: Optional[AnthropicProvider] = None,
) -> Dict[str, Any]:
    """
    Run (or dry-run) the SVG backdrop generation pass for the requested packs.
    Returns summary dict `{rows, dry_run, batch_id, cache_hit, total_input_tokens, total_output_tokens, total_estimated_usd, total_svgs_generated, total_fallbacks}`.
    """
    resolved_model = (model or DEFAULT_MODEL).strip()
    resolved_max_tokens = max(MIN_SVG_MAX_TOKENS, int(max_tokens))
    pack_paths = resolve_pack_paths(pack_specs, packs_dir=packs_dir)

    loaded_packs: List[Tuple[Path, Dict[str, Any]]] = []
    for p_path in pack_paths:
        if not p_path.is_file():
            raise FileNotFoundError(f"Pack file not found: {p_path}")
        pack_data = json.loads(p_path.read_text(encoding="utf-8"))
        loaded_packs.append((p_path, pack_data))

    # Build target work items per pack/screen
    batch_requests: List[Dict[str, Any]] = []
    request_meta: Dict[str, Dict[str, Any]] = {}
    per_pack_state: Dict[str, Dict[str, Any]] = {}

    for p_path, pack_data in loaded_packs:
        pack_id = str(pack_data.get("pack_id") or p_path.stem)
        if pack_id in PROTECTED_PACK_IDS:
            # Guardrail: never modify us_oh_canton or Canton assets
            screens_list = pack_data.get("screens") if isinstance(pack_data.get("screens"), list) else []
            per_pack_state[pack_id] = {
                "path": p_path,
                "pack": pack_data,
                "protected": True,
                "screens_total": len(screens_list),
                "target_cids": [],
                "svgs_generated": 0,
                "fallbacks": 0,
                "kb_list": [],
                "input_tokens": 0,
                "output_tokens": 0,
                "estimated_usd": 0.0,
            }
            continue

        screens_raw = pack_data.get("screens")
        eras_meta = (pack_data.get("city_metadata") or {}).get("eras") or {}
        present_year = eras_meta.get("present_year", 2026)
        past_year = eras_meta.get("past_year", 1920)
        if isinstance(screens_raw, list):
            screens = screens_raw
        elif isinstance(screens_raw, dict):
            screens = []
            for s_id, s_obj in screens_raw.items():
                if not isinstance(s_obj, dict):
                    continue
                s_norm = dict(s_obj)
                s_norm.setdefault("screen_id", s_id)
                if "era" not in s_norm:
                    s_norm["era"] = present_year if "present" in str(s_id).lower() else past_year
                s_norm.setdefault("exits", [])
                screens.append(s_norm)
        else:
            raise ValueError(f"Pack {pack_id} has unsupported `screens` structure")

        target_cids: List[str] = []
        pack_est_in = 0
        pack_est_out = 0

        for scr in screens:
            scr_id = str(scr.get("screen_id") or "")
            existing_bg = scr.get("bg_asset")
            existing_exists = bool(existing_bg and (public_dir / existing_bg).is_file())
            if existing_bg and existing_exists and not overwrite:
                continue

            cid = f"svg__{pack_id}__{scr_id}"
            sys_prompt, user_prompt, exp_out = build_svg_screen_prompt(pack_data, scr)
            est_in = estimate_tokens(sys_prompt) + estimate_tokens(user_prompt) + 32
            params: Dict[str, Any] = {
                "model": resolved_model,
                "max_tokens": resolved_max_tokens,
                "system": sys_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            }
            if "fable" in resolved_model.lower():
                params["thinking"] = {"type": "adaptive"}
                params["output_config"] = {"effort": "low"}
            req = {
                "custom_id": cid,
                "params": params,
            }
            batch_requests.append(req)
            request_meta[cid] = {
                "pack_id": pack_id,
                "screen_id": scr_id,
                "screen_ref": scr,
                "pack_ref": pack_data,
                "est_in": est_in,
                "est_out": exp_out,
                "req": req,
            }
            target_cids.append(cid)
            pack_est_in += est_in
            pack_est_out += exp_out

        per_pack_state[pack_id] = {
            "path": p_path,
            "pack": copy.deepcopy(pack_data),
            "protected": False,
            "screens_total": len(screens),
            "target_cids": target_cids,
            "svgs_generated": 0,
            "fallbacks": 0,
            "kb_list": [],
            "input_tokens": pack_est_in if provider == "anthropic" else 0,
            "output_tokens": pack_est_out if provider == "anthropic" else 0,
            "estimated_usd": (
                estimate_cost_usd(pack_est_in, pack_est_out, model=resolved_model, batch=batch)
                if provider == "anthropic"
                else 0.0
            ),
        }

    total_est_in = sum(s["input_tokens"] for s in per_pack_state.values())
    total_est_out = sum(s["output_tokens"] for s in per_pack_state.values())
    total_est_usd = (
        estimate_cost_usd(total_est_in, total_est_out, model=resolved_model, batch=batch)
        if provider == "anthropic"
        else 0.0
    )

    if provider == "anthropic":
        client = anthropic_client or AnthropicProvider(
            model=resolved_model,
            max_poll_sec=1800.0,
        )
        check_budget_guard(
            total_est_usd,
            max_budget_usd=max_budget_usd,
            spent_so_far_usd=client.spent_usd,
        )
    else:
        client = None

    batch_id: Optional[str] = None
    cache_hit = False
    raw_svgs_by_cid: Dict[str, str] = {}
    actual_usage_by_cid: Dict[str, Dict[str, int]] = {}

    if dry_run:
        rows = []
        for pack_id, pst in per_pack_state.items():
            rows.append(
                {
                    "pack_id": pack_id,
                    "screens_total": pst["screens_total"],
                    "svgs_generated": 0,
                    "fallbacks": 0,
                    "avg_kb": 0.0,
                    "input_tokens": pst["input_tokens"],
                    "output_tokens": pst["output_tokens"],
                    "estimated_usd": pst["estimated_usd"],
                }
            )
        return {
            "rows": rows,
            "dry_run": True,
            "provider": provider,
            "model": resolved_model,
            "batch": batch,
            "max_tokens": resolved_max_tokens,
            "batch_id": None,
            "cache_hit": False,
            "total_input_tokens": total_est_in,
            "total_output_tokens": total_est_out,
            "total_estimated_usd": total_est_usd,
            "total_svgs_generated": 0,
            "total_fallbacks": 0,
        }

    # Live execution (either template or anthropic)
    if provider == "template":
        for cid, meta in request_meta.items():
            raw_svgs_by_cid[cid] = generate_template_svg(meta["pack_ref"], meta["screen_ref"])
            actual_usage_by_cid[cid] = {"input_tokens": 0, "output_tokens": 0}
    elif provider == "anthropic" and batch_requests:
        assert client is not None
        if batch:
            cache_key = make_svg_batch_cache_key(
                batch_requests,
                model=resolved_model,
                max_tokens=resolved_max_tokens,
            )
            batch_res = client.submit_and_collect_batch(batch_requests, cache_key=cache_key)
            batch_id = batch_res.get("batch_id")
            cache_hit = bool(batch_res.get("cache_hit"))
            raw_svgs_by_cid = dict(batch_res.get("results_by_custom_id") or {})
            actual_usage_by_cid = dict(batch_res.get("usage_by_custom_id") or {})
            if not cache_hit:
                actual_total = estimate_cost_usd(
                    int(batch_res.get("total_input_tokens") or 0),
                    int(batch_res.get("total_output_tokens") or 0),
                    model=resolved_model,
                    batch=True,
                )
                client.spent_usd += actual_total
        else:
            for req in batch_requests:
                cid = req["custom_id"]
                resp = client._api_json(
                    "POST",
                    f"{ANTHROPIC_API_BASE}/messages",
                    payload=req["params"],
                    timeout=120,
                )
                raw_svgs_by_cid[cid] = client._extract_message_text(resp)
                usage = resp.get("usage") or {}
                in_tok = int(usage.get("input_tokens") or 0)
                out_tok = int(usage.get("output_tokens") or 0)
                actual_usage_by_cid[cid] = {"input_tokens": in_tok, "output_tokens": out_tok}
                client.spent_usd += estimate_cost_usd(
                    in_tok, out_tok, model=resolved_model, batch=False
                )

    # Validate, sanitize, write SVG files, and update pack JSONs
    rows = []
    total_generated = 0
    total_fallbacks = 0
    total_in_tok = 0
    total_out_tok = 0
    total_usd = 0.0

    for pack_id, pst in per_pack_state.items():
        if pst["protected"]:
            rows.append(
                {
                    "pack_id": pack_id,
                    "screens_total": pst["screens_total"],
                    "svgs_generated": 0,
                    "fallbacks": 0,
                    "avg_kb": 0.0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_usd": 0.0,
                }
            )
            continue

        pack_copy = pst["pack"]
        raw_screens_copy = pack_copy["screens"]
        if isinstance(raw_screens_copy, list):
            screens_by_id = {s["screen_id"]: s for s in raw_screens_copy}
        else:
            screens_by_id = raw_screens_copy
        pack_in_tok = 0
        pack_out_tok = 0
        pack_modified = False

        for cid in pst["target_cids"]:
            scr_id = request_meta[cid]["screen_id"]
            u = actual_usage_by_cid.get(cid) or {}
            pack_in_tok += int(u.get("input_tokens") or 0)
            pack_out_tok += int(u.get("output_tokens") or 0)

            raw_svg = raw_svgs_by_cid.get(cid, "")
            ok, clean_svg, reasons = sanitize_and_validate_svg(raw_svg)
            if ok and clean_svg is not None:
                rel_asset = f"assets/packs/{pack_id}/bg_{scr_id}.svg"
                dest_path = public_dir / rel_asset
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_text(clean_svg + "\n", encoding="utf-8")
                screens_by_id[scr_id]["bg_asset"] = rel_asset
                pst["svgs_generated"] += 1
                pst["kb_list"].append(len(clean_svg.encode("utf-8")) / 1024.0)
                pack_modified = True
            else:
                # Leave bg_asset unchanged so procedural SVG fallback renders with zero 404s
                pst["fallbacks"] += 1
                print(
                    f"[WARN] {pack_id}/{scr_id} failed SVG gate ({'; '.join(reasons)}); keeping fallback bg_asset.",
                    file=sys.stderr,
                )

        if pack_modified:
            pst["path"].write_text(
                json.dumps(pack_copy, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

        pack_usd = (
            estimate_cost_usd(pack_in_tok, pack_out_tok, model=resolved_model, batch=batch)
            if provider == "anthropic"
            else 0.0
        )
        avg_kb = (sum(pst["kb_list"]) / len(pst["kb_list"])) if pst["kb_list"] else 0.0
        rows.append(
            {
                "pack_id": pack_id,
                "screens_total": pst["screens_total"],
                "svgs_generated": pst["svgs_generated"],
                "fallbacks": pst["fallbacks"],
                "avg_kb": avg_kb,
                "input_tokens": pack_in_tok,
                "output_tokens": pack_out_tok,
                "estimated_usd": pack_usd,
            }
        )
        total_generated += pst["svgs_generated"]
        total_fallbacks += pst["fallbacks"]
        total_in_tok += pack_in_tok
        total_out_tok += pack_out_tok
        total_usd += pack_usd

    return {
        "rows": rows,
        "dry_run": False,
        "provider": provider,
        "model": resolved_model,
        "batch": batch,
        "max_tokens": resolved_max_tokens,
        "batch_id": batch_id,
        "cache_hit": cache_hit,
        "total_input_tokens": total_in_tok,
        "total_output_tokens": total_out_tok,
        "total_estimated_usd": round(total_usd, 6),
        "total_svgs_generated": total_generated,
        "total_fallbacks": total_fallbacks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate 960x430 LucasArts-style SVG backdrops for Chrono-City packs."
    )
    parser.add_argument(
        "--packs",
        nargs="+",
        required=True,
        help="Pack IDs (e.g. us_oh_massillon) or JSON paths to process",
    )
    parser.add_argument(
        "--provider",
        choices=["template", "anthropic"],
        default="template",
        help="SVG backdrop provider (default: template -> offline procedural SVG)",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Anthropic model ID when --provider anthropic (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Use Anthropic Message Batches API (50%% off, cached under pipeline/.cache/anthropic_batches/)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Estimate tokens & USD cost with zero network calls, no API key required, and no file writes",
    )
    parser.add_argument(
        "--max-budget-usd",
        type=float,
        default=DEFAULT_MAX_BUDGET_USD,
        help=f"Hard pre-flight USD spend limit (default: {DEFAULT_MAX_BUDGET_USD:.2f})",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_SVG_MAX_TOKENS,
        help=f"Output token headroom per screen (minimum {MIN_SVG_MAX_TOKENS}, default: {DEFAULT_SVG_MAX_TOKENS})",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Regenerate SVGs even if a screen already has a valid bg_asset on disk",
    )
    parser.add_argument(
        "--packs-dir",
        default=str(DEFAULT_PACKS_DIR),
        help="Directory containing pack JSONs (default: public/packs)",
    )
    parser.add_argument(
        "--public-dir",
        default=str(DEFAULT_PUBLIC_DIR),
        help="Public web root directory (default: public)",
    )
    args = parser.parse_args()

    try:
        summary = run_svg_art_pass(
            args.packs,
            provider=args.provider,
            model=args.model,
            batch=args.batch,
            dry_run=args.dry_run,
            max_budget_usd=args.max_budget_usd,
            overwrite=args.overwrite,
            max_tokens=args.max_tokens,
            packs_dir=Path(args.packs_dir),
            public_dir=Path(args.public_dir),
        )
    except Exception as exc:
        print(f"[FAIL] SVG art pass failed: {exc}", file=sys.stderr)
        return 1

    tag = "[DRY-RUN]" if summary["dry_run"] else "[OK]"
    print(
        f"{tag} SVG Art Pass (provider={summary['provider']}, model={summary['model']}, "
        f"batch={summary['batch']}, max_tokens={summary['max_tokens']}, "
        f"batch_id={summary['batch_id']}, cache_hit={summary['cache_hit']})"
    )
    print(format_svg_summary_table(summary["rows"]))
    print(
        f"TOTAL: svgs_generated={summary['total_svgs_generated']} | "
        f"fallbacks={summary['total_fallbacks']} | "
        f"in_tokens={summary['total_input_tokens']} | "
        f"out_tokens={summary['total_output_tokens']} | "
        f"est_usd=${summary['total_estimated_usd']:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
