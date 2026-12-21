#!/usr/bin/env python3
"""
Chrono-City Comedy & Banter Polish Pass (Phase 4C)
===================================================
Polishes NPC dialogue, intro banners, and interactive entity feedback into
snappy classic adventure-game comedic banter while strictly locking
immutable puzzle tokens (`item_id`, `combination_code`, flag names, verified
years, and proper nouns) and falling back safely to the original line on any
token mismatch.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

HANDCRAFTED_PACK_IDS = frozenset({"us_oh_canton", "us_oh_akron"})

ITEM_ID_RE = re.compile(r"\bitem_[a-z0-9_]+\b")
FLAG_RE = re.compile(r"\b[A-Z][A-Z0-9_]{3,}\b")
COMBO_RE = re.compile(r"\b\d{2}-\d{2}-\d{2}\b")
YEAR_RE = re.compile(r"\b(?:1[6-9]\d{2}|20\d{2}|21\d{2}|2200)\b")
QUOTED_RE = re.compile(r"'([^']+)'")

# Uppercase shout/emphasis words in dialogue that are NOT engine flags
NON_FLAG_SHOUTS = frozenset(
    {
        "SPARK",
        "CHRONO",
        "CHRONO-CITY",
        "THAT",
        "WHOA",
        "WAIT",
        "ALERT",
        "COMPLETE",
        "CHRONOMETER",
        "FINAL",
        "SURGE",
        "MADE",
        "TIMELINE",
        "RESTORED",
    }
)

RewriterFn = Callable[[str, Dict[str, Any], List[str]], str]


def _add_noun(target: Set[str], value: Any) -> None:
    if isinstance(value, str):
        cleaned = value.strip()
        if len(cleaned) >= 3:
            target.add(cleaned)


def _collect_flags_from_value(val: Any, flags: Set[str], item_ids: Set[str]) -> None:
    if isinstance(val, str):
        for m in ITEM_ID_RE.findall(val):
            item_ids.add(m)
        for m in FLAG_RE.findall(val):
            if m not in NON_FLAG_SHOUTS and "_" in m:
                flags.add(m)
    elif isinstance(val, list):
        for elem in val:
            _collect_flags_from_value(elem, flags, item_ids)
    elif isinstance(val, dict):
        for v in val.values():
            _collect_flags_from_value(v, flags, item_ids)


def extract_immutable_tokens(pack: Dict[str, Any]) -> Dict[str, Any]:
    """Collect all puzzle-critical immutable tokens from a compiled city pack."""
    item_ids: Set[str] = set(pack.get("items", {}).keys())
    flag_names: Set[str] = set()
    combination_codes: Set[str] = set()
    verified_years: Set[str] = set()
    proper_nouns: Set[str] = set()

    meta = pack.get("city_metadata") or {}
    city = str(meta.get("city_name") or "").strip()
    _add_noun(proper_nouns, city)
    _add_noun(proper_nouns, meta.get("state_region"))
    _add_noun(proper_nouns, meta.get("anchor_item_name"))
    _add_noun(proper_nouns, meta.get("tour_guide_org"))
    _add_noun(proper_nouns, (meta.get("time_machine_core") or {}).get("historic_brand"))

    landmark = meta.get("threatened_modern_landmark") or {}
    _add_noun(proper_nouns, landmark.get("real_name"))
    _add_noun(proper_nouns, landmark.get("glitched_name"))

    eras = meta.get("eras") or {}
    for key in ("present_year", "past_year", "future_year"):
        if eras.get(key) is not None:
            verified_years.add(str(eras[key]))
    for yr in eras.get("past_years") or []:
        verified_years.add(str(yr))

    for act in pack.get("acts") or []:
        if act.get("completion_flag"):
            flag_names.add(str(act["completion_flag"]))
        for yr in act.get("available_eras") or []:
            verified_years.add(str(yr))

    for card in pack.get("history_cards") or []:
        _add_noun(proper_nouns, card.get("title"))
        for yr in YEAR_RE.findall(str(card.get("era_label") or "")):
            verified_years.add(yr)
        for yr in YEAR_RE.findall(str(card.get("summary") or "")):
            verified_years.add(yr)

    templates = pack.get("templates") or {}
    founding = (templates.get("FOUNDING_EVENT_NODE") or {}).get("historical_payload") or {}
    _add_noun(proper_nouns, founding.get("venue_name"))
    _add_noun(proper_nouns, founding.get("modern_site_name"))
    host_npc = founding.get("host_npc") or {}
    _add_noun(proper_nouns, host_npc.get("name"))
    for vip in founding.get("vip_npcs") or []:
        _add_noun(proper_nouns, vip.get("name"))
    safe = founding.get("locked_container") or {}
    if safe.get("combination_code"):
        combination_codes.add(str(safe["combination_code"]))
    for yr in YEAR_RE.findall(str(safe.get("combination_lore") or "")):
        verified_years.add(yr)

    inv = (templates.get("LOCAL_INVENTION_FIX") or {}).get("historical_payload") or {}
    _add_noun(proper_nouns, inv.get("mechanic_name"))
    mfg = inv.get("local_manufacturer") or {}
    _add_noun(proper_nouns, mfg.get("company_name"))
    _add_noun(proper_nouns, mfg.get("founder_name"))
    if mfg.get("founding_city_year") is not None:
        verified_years.add(str(mfg["founding_city_year"]))

    biz = (templates.get("LONGEST_RUNNING_BIZ_CLUE") or {}).get("historical_payload") or {}
    _add_noun(proper_nouns, biz.get("business_name"))
    if biz.get("established_year") is not None:
        verified_years.add(str(biz["established_year"]))
    gk = biz.get("past_gatekeeper") or {}
    _add_noun(proper_nouns, gk.get("correct_password"))
    _add_noun(proper_nouns, gk.get("name"))

    founder = (templates.get("FOUNDER_RIPPLE_BLOCKER") or {}).get("historical_payload") or {}
    cf = founder.get("city_founder") or {}
    _add_noun(proper_nouns, cf.get("name"))
    if cf.get("founding_year") is not None:
        verified_years.add(str(cf["founding_year"]))
    _add_noun(proper_nouns, founder.get("regional_tree_species"))
    pto = founder.get("past_trigger_objects") or {}
    _add_noun(proper_nouns, pto.get("worker_name"))

    raw_screens = pack.get("screens")
    screens_iter = raw_screens.values() if isinstance(raw_screens, dict) else (raw_screens or [])
    for scr in screens_iter:
        if not isinstance(scr, dict):
            continue
        if scr.get("era") is not None:
            verified_years.add(str(scr["era"]))
        for ent in scr.get("entities") or []:
            if not isinstance(ent, dict):
                continue
            _collect_flags_from_value(ent.get("visible_if"), flag_names, item_ids)
            _collect_flags_from_value(ent.get("action"), flag_names, item_ids)
            _collect_flags_from_value(ent.get("state_overrides"), flag_names, item_ids)
            if ent.get("sprite_kind") == "npc" and ent.get("name"):
                _add_noun(proper_nouns, ent["name"])

    _collect_flags_from_value(pack.get("dialogue"), flag_names, item_ids)
    _collect_flags_from_value(pack.get("map_nodes"), flag_names, item_ids)

    # Sort proper nouns longest-first for deterministic matching
    sorted_nouns = sorted(proper_nouns, key=lambda s: (-len(s), s))
    return {
        "item_ids": sorted(item_ids),
        "flag_names": sorted(flag_names),
        "combination_codes": sorted(combination_codes),
        "verified_years": sorted(verified_years),
        "proper_nouns": sorted_nouns,
    }


def extract_line_immutable_tokens(
    text: str, pack_tokens: Dict[str, Any]
) -> Dict[str, List[str]]:
    """Identify the specific immutable tokens present in a single dialogue line."""
    line_items = sorted(set(ITEM_ID_RE.findall(text)))
    known_flags = set(pack_tokens.get("flag_names") or [])
    line_flags = sorted(
        {
            m
            for m in FLAG_RE.findall(text)
            if m in known_flags or ("_" in m and m not in NON_FLAG_SHOUTS)
        }
    )
    line_combos = sorted(set(COMBO_RE.findall(text)))
    line_years = sorted(set(YEAR_RE.findall(text)))
    line_quoted = sorted({f"'{q}'" for q in QUOTED_RE.findall(text)})
    line_nouns = [
        noun for noun in (pack_tokens.get("proper_nouns") or []) if noun in text
    ]
    return {
        "item_ids": line_items,
        "flag_names": line_flags,
        "combination_codes": line_combos,
        "verified_years": line_years,
        "quoted_clues": line_quoted,
        "proper_nouns": line_nouns,
    }


def verify_tokens_preserved(
    original: str, candidate: str, pack_tokens: Dict[str, Any]
) -> Tuple[bool, List[str]]:
    """
    Verify that every immutable token in `original` is preserved verbatim in
    `candidate`, and that no foreign item_id, flag, combo, or unverified year
    was introduced.
    """
    reasons: List[str] = []
    if not isinstance(candidate, str) or not candidate.strip():
        return False, ["empty_candidate"]

    locked = extract_line_immutable_tokens(original, pack_tokens)
    for category in (
        "item_ids",
        "flag_names",
        "combination_codes",
        "verified_years",
        "quoted_clues",
        "proper_nouns",
    ):
        for tok in locked[category]:
            if tok not in candidate:
                reasons.append(f"missing_{category}:{tok}")

    # Reject hallucinated/mutated technical tokens or foreign years
    orig_items = set(locked["item_ids"])
    cand_items = set(ITEM_ID_RE.findall(candidate))
    for extra in sorted(cand_items - orig_items):
        reasons.append(f"unexpected_item_id:{extra}")

    orig_combos = set(locked["combination_codes"])
    cand_combos = set(COMBO_RE.findall(candidate))
    for extra in sorted(cand_combos - orig_combos):
        reasons.append(f"unexpected_combination_code:{extra}")

    orig_flags = set(locked["flag_names"])
    known_flags = set(pack_tokens.get("flag_names") or [])
    cand_flags = {
        m
        for m in FLAG_RE.findall(candidate)
        if m in known_flags or ("_" in m and m not in NON_FLAG_SHOUTS)
    }
    for extra in sorted(cand_flags - orig_flags):
        reasons.append(f"unexpected_flag:{extra}")

    orig_years = set(locked["verified_years"])
    allowed_years = orig_years | set(pack_tokens.get("verified_years") or [])
    for yr in sorted(set(YEAR_RE.findall(candidate))):
        if yr not in allowed_years:
            reasons.append(f"unverified_year:{yr}")

    return len(reasons) == 0, reasons


def _deterministic_comedy_rewrite(
    original: str, context: Dict[str, Any], pack_tokens: Dict[str, Any]
) -> str:
    """
    Apply deterministic classic adventure-game comedic banter polish while keeping
    every immutable token verbatim.
    """
    slot = context.get("slot", "")
    city = context.get("city_name", "town")

    # Targeted high-impact banter polish per narrative slot (idempotent)
    if slot == "intro_banner":
        if "flickers into" in original and "zoning board" not in original.lower():
            return f"{original} (No, the zoning board definitely didn't approve that.)"
    elif slot == "tour_guide.glitched":
        if "Help!" in original and "chronometer" not in original.lower():
            return original.replace(
                "Help! My ",
                "Code red! My ",
                1,
            ) + " Apparently time-travel doesn't come with a warranty!"
    elif slot == "tour_guide.restored":
        if "Amazing!" in original:
            return original.replace("Amazing!", "Phew—my tour brochure stopped vibrating!", 1)
    elif slot == "showroom_intro.1":
        if "nowhere to sit" in original and "standing-room-only upholstery" not in original:
            return f"{original} Nothing kills a historic vote like standing-room-only upholstery."
    elif slot == "showroom_intro.2":
        if "sweltering in here" in original and "hydrate before signing" not in original:
            return f"{original} Even time travelers hydrate before signing history."
    elif slot == "ralph_hay.greeting_default":
        if "Quick, traveler!" in original:
            return original.replace("Quick, traveler!", "Thank goodness—someone who actually looks like they own a wrench!", 1)
    elif slot == "ralph_hay.greeting_progress":
        if "Great headway!" in original and "becoming a footnote" not in original:
            return f"{original} We're one signature away from not becoming a footnote."
    elif slot == "jim_thorpe.before_beer":
        if "stay for the vote!" in original and "delegate bylaws" not in original:
            return f"{original} Dry charters are strictly against delegate bylaws."
    elif slot == "jim_thorpe.after_beer":
        if "Refreshing!" in original:
            return "Cold, crisp, and historically accurate! Now crack that iron safe before the ice melts!"
    elif slot == "george_halas.before_car":
        if "running-board seating!" in original and "tool crate" not in original:
            return f"{original} I refuse to ratify history while squatting on a tool crate."
    elif slot == "george_halas.after_car":
        if "executive seating!" in original:
            return "Now THAT'S first-class running-board ergonomics! Hand over the charter!"
    elif slot == "mechanic.before_fix":
        if "Bring me" in original and "mechanic cry" not in original:
            return f"{original} Dry metal makes this mechanic cry."
    elif slot == "mechanic.on_fix":
        if "Fits like a dream!" in original and "pocket watch" not in original:
            return f"Spins smoother than a pocket watch! {original}"
    elif slot == "bartender.no_password":
        if "no pour!" in original:
            return "Back-alley house rules, pal. No secret password, no tin pail—not even for a time traveler."
    elif slot == "bartender.on_pour":
        if "keep it discreet!" in original and "radiator coolant" not in original:
            return f"{original} If the constable asks, it's artisanal {city} radiator coolant."
    elif slot == "bartender.after_pour":
        if "Good luck" in original and "cobblestones" not in original:
            return f"{original} Try not to spill history on the cobblestones."
    elif slot == "parks_worker.before_pin":
        if "City orders" in original and "extra mystery" not in original:
            return f"{original} Nobody told me the soil came with extra mystery."
    elif slot == "parks_worker.after_pin":
        if "Safely replanted" in original and "Zero future lockboxes harmed" not in original:
            return f"{original} Zero future lockboxes harmed in the making of this park!"
    elif slot == "act2.intro_banner":
        if "CHRONOMETER ALERT:" in original and "swept under the rug" not in original.lower():
            return f"{original} Better grab a wrench before history gets swept under the rug!"
    elif slot == "act3.intro_banner":
        if "FINAL CHRONOMETER SURGE:" in original and "buckle" not in original.lower():
            return f"{original} Time-buckle up!"
    elif slot == "entity.action.missing_text":
        if (original.startswith("Locked:") or original.startswith("Socket both")) and "No brute-forcing the timeline today!" not in original:
            return f"{original} (No brute-forcing the timeline today!)"
    elif slot == "entity.action.done_text":
        if original.startswith("Already") and "One miracle per visit!" not in original:
            return f"{original} One miracle per visit!"

    return original


def polish_line(
    original: str,
    context: Dict[str, Any],
    pack_tokens: Dict[str, Any],
    rewriter: Optional[RewriterFn] = None,
) -> Tuple[str, bool, bool, List[str]]:
    """
    Polish a single line using `rewriter` (or the deterministic comedy pass),
    verifying immutable tokens and falling back safely to `original` on any
    mismatch.

    Returns: (final_text, changed, fell_back, mismatch_reasons)
    """
    if not isinstance(original, str) or not original.strip():
        return original, False, False, []

    locked = extract_line_immutable_tokens(original, pack_tokens)
    flat_locked: List[str] = []
    for k in (
        "item_ids",
        "flag_names",
        "combination_codes",
        "verified_years",
        "quoted_clues",
        "proper_nouns",
    ):
        flat_locked.extend(locked[k])

    try:
        if rewriter is not None:
            candidate = rewriter(original, context, flat_locked)
        else:
            candidate = _deterministic_comedy_rewrite(original, context, pack_tokens)
    except Exception as exc:
        return original, False, True, [f"rewriter_exception:{type(exc).__name__}"]

    ok, reasons = verify_tokens_preserved(original, candidate, pack_tokens)
    if not ok:
        return original, False, True, reasons

    return candidate, (candidate != original), False, []


def apply_comedy_pass(
    pack: Dict[str, Any],
    rewriter: Optional[RewriterFn] = None,
    skip_handcrafted: bool = True,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Apply the comedy & banter polish pass across a compiled Chrono-City pack.
    Returns `(polished_pack, stats)`.
    """
    out = copy.deepcopy(pack)
    pack_id = str(out.get("pack_id") or "")
    city_name = str((out.get("city_metadata") or {}).get("city_name") or "City")
    pack_tokens = extract_immutable_tokens(out)

    stats: Dict[str, Any] = {
        "pack_id": pack_id,
        "skipped_handcrafted": False,
        "lines_inspected": 0,
        "lines_polished": 0,
        "fallbacks_triggered": 0,
        "fallback_details": [],
        "immutable_token_counts": {k: len(v) for k, v in pack_tokens.items()},
    }

    if skip_handcrafted and pack_id in HANDCRAFTED_PACK_IDS:
        stats["skipped_handcrafted"] = True
        return out, stats

    def _polish_field(container: Dict[str, Any], key: str, slot: str) -> None:
        val = container.get(key)
        if not isinstance(val, str):
            return
        stats["lines_inspected"] += 1
        final_text, changed, fell_back, reasons = polish_line(
            val,
            {"slot": slot, "city_name": city_name, "pack_id": pack_id},
            pack_tokens,
            rewriter=rewriter,
        )
        container[key] = final_text
        if changed:
            stats["lines_polished"] += 1
        if fell_back:
            stats["fallbacks_triggered"] += 1
            stats["fallback_details"].append({"slot": slot, "reasons": reasons})

    dlg = out.get("dialogue") or {}
    _polish_field(dlg, "intro_banner", "intro_banner")

    for idx, line_obj in enumerate(dlg.get("showroom_intro") or []):
        if isinstance(line_obj, dict):
            _polish_field(line_obj, "text", f"showroom_intro.{idx}")

    if isinstance(dlg.get("tour_guide"), dict):
        _polish_field(dlg["tour_guide"], "glitched", "tour_guide.glitched")
        _polish_field(dlg["tour_guide"], "restored", "tour_guide.restored")

    rh = dlg.get("ralph_hay")
    if isinstance(rh, dict):
        _polish_field(rh, "greeting_default", "ralph_hay.greeting_default")
        _polish_field(rh, "greeting_progress", "ralph_hay.greeting_progress")
        for opt in rh.get("options") or []:
            if isinstance(opt, dict):
                opt_id = opt.get("id", "opt")
                for l_idx, l_obj in enumerate(opt.get("lines") or []):
                    if isinstance(l_obj, dict):
                        _polish_field(l_obj, "text", f"ralph_hay.options.{opt_id}.{l_idx}")

    for npc_key, fields in (
        ("jim_thorpe", ("before_beer", "on_beer", "after_beer")),
        ("george_halas", ("before_car", "after_car")),
        ("mechanic", ("before_fix", "need_grease", "on_fix")),
        ("bartender", ("no_password", "need_pail", "on_pour", "after_pour")),
        ("parks_worker", ("before_pin", "on_pin", "after_pin")),
    ):
        npc_dlg = dlg.get(npc_key)
        if isinstance(npc_dlg, dict):
            for field in fields:
                _polish_field(npc_dlg, field, f"{npc_key}.{field}")

    for idx, line_obj in enumerate(dlg.get("victory") or []):
        if isinstance(line_obj, dict):
            _polish_field(line_obj, "text", f"victory.{idx}")

    for act_key in ("act2", "act3"):
        act_dlg = dlg.get(act_key)
        if isinstance(act_dlg, dict):
            _polish_field(act_dlg, "intro_banner", f"{act_key}.intro_banner")
            for idx, line_obj in enumerate(act_dlg.get("victory") or []):
                if isinstance(line_obj, dict):
                    _polish_field(line_obj, "text", f"{act_key}.victory.{idx}")

    # Polish interactive action feedback strings on expansion screens
    action_text_keys = (
        "text",
        "missing_text",
        "missing_flag_text",
        "missing_item_text",
        "success_text",
        "done_text",
        "restored_text",
    )
    raw_screens = out.get("screens")
    screens_iter = raw_screens.values() if isinstance(raw_screens, dict) else (raw_screens or [])
    for scr in screens_iter:
        if not isinstance(scr, dict):
            continue
        for ent in scr.get("entities") or []:
            act = ent.get("action")
            if isinstance(act, dict):
                for key in action_text_keys:
                    _polish_field(act, key, f"entity.action.{key}")

    return out, stats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Polish Chrono-City pack dialogue while locking immutable puzzle tokens."
    )
    parser.add_argument("--pack", required=True, help="Path to input city pack JSON")
    parser.add_argument(
        "--out",
        help="Output path (defaults to in-place update of --pack unless --dry-run)",
    )
    parser.add_argument(
        "--include-handcrafted",
        action="store_true",
        help="Also inspect/polish handcrafted packs (us_oh_canton / us_oh_akron)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run token verification & comedy pass without writing files",
    )
    args = parser.parse_args()

    pack_path = Path(args.pack)
    if not pack_path.exists():
        print(f"[FAIL] Pack not found: {pack_path}", file=sys.stderr)
        return 1

    with open(pack_path, "r", encoding="utf-8") as f:
        pack = json.load(f)

    polished, stats = apply_comedy_pass(
        pack, skip_handcrafted=not args.include_handcrafted
    )
    if not args.dry_run:
        out_path = Path(args.out) if args.out else pack_path
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(polished, f, indent=2)

    print(
        f"[OK] Comedy pass {stats['pack_id']}: inspected={stats['lines_inspected']} | "
        f"polished={stats['lines_polished']} | fallbacks={stats['fallbacks_triggered']} | "
        f"skipped={stats['skipped_handcrafted']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
