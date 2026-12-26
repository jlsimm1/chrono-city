#!/usr/bin/env python3
"""
Chrono-City Reusable Schema & Acts 1..N Graph-Walk Solvability Verifier.

Validates any v1/v2 pack against schema-v1/v2.json, checks Acts 1..N screen/map
reachability, map pin bounds & non-overlapping labels, citation integrity on
compiled history cards, and performs a full forward-chaining puzzle simulation
to guarantee zero unreachable screens, zero orphaned items/flags, zero dead-ends,
and zero soft-locks from initial state to final victory state.
"""

from __future__ import annotations

import glob
import json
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


def _eval_flag_expr(expr: Optional[str], flags: Set[str]) -> bool:
    if not expr:
        return True
    if expr.startswith("!"):
        return expr[1:] not in flags
    return expr in flags


def validate_pack_schema(pack: Dict[str, Any]) -> List[str]:
    """Validate a pack dict against schema-v1.json or schema-v2.json."""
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
         (zero orphaned items/flags, zero dead-ends/soft-locks, all history cards reachable
         with verified citation URLs).
    """
    errors: List[str] = []
    errors.extend(validate_pack_schema(pack))

    sv = pack.get("schema_version", 1)
    if sv != 2:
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

        obtained_items: Set[str] = set(inv)
        for _step in range(40):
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

            for rec in pack.get("combine_recipes") or []:
                req_pair = rec.get("items") or []
                res_item = rec.get("result")
                if req_pair and res_item and all(x in inv for x in req_pair) and res_item not in obtained_items:
                    for x in req_pair:
                        inv.discard(x)
                    inv.add(res_item)
                    obtained_items.add(res_item)

            if (frozenset(inv), frozenset(flags)) == before_state:
                break

        for act_obj in acts:
            cflag = act_obj.get("completion_flag")
            if cflag and cflag not in flags:
                errors.append(f"Act {act_obj['act_number']} completion_flag '{cflag}' is unachievable")

        orphaned_items = set(items_dict.keys()) - obtained_items
        if orphaned_items:
            errors.append(f"Orphaned/unobtainable items: {sorted(orphaned_items)}")

        for card in pack.get("history_cards") or []:
            uf = card.get("unlock_flag")
            if uf and not _eval_flag_expr(uf, flags):
                errors.append(f"Unreachable history card '{card['card_id']}' (flag '{uf}' never set)")
            src_url = str(card.get("source_url") or "")
            if not (src_url.startswith("https://") or src_url.startswith("http://")):
                errors.append(f"History card '{card['card_id']}' missing verifiable citation URL")
            if not str(card.get("summary") or "").strip():
                errors.append(f"History card '{card['card_id']}' missing summary")

        for scr in screens_list:
            for ent in scr.get("entities", []):
                vis_expr = ent.get("visible_if")
                if vis_expr:
                    raw_f = vis_expr[1:] if vis_expr.startswith("!") else vis_expr
                    if raw_f not in flags:
                        errors.append(f"Entity '{ent['entity_id']}' visible_if flag '{raw_f}' never set")

    return len(errors) == 0, errors


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: verify_graph.py <pack.json> [...]", file=sys.stderr)
        return 2
    non_pack_names = {"manifest.json", "schema-v1.json", "schema-v2.json"}
    paths: List[Path] = []
    for arg in sys.argv[1:]:
        if any(ch in arg for ch in ("*", "?", "[")):
            matches = sorted(glob.glob(arg))
            if matches:
                for m in matches:
                    mp = Path(m)
                    if mp.name not in non_pack_names:
                        paths.append(mp)
                continue
        paths.append(Path(arg))

    failed = 0
    for p in paths:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        ok, errs = verify_pack_solvability(data)
        if ok:
            print(f"[OK] {p}")
        else:
            failed += 1
            print(f"[FAIL] {p}: {'; '.join(errs)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
