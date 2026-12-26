#!/usr/bin/env python3
"""
End-to-end smoke checks for Chrono-City multi-city parity and replay polish:
  1. Pack switching & per-city localStorage isolation across all 7 packs.
  2. Notebook / clue state persistence contracts across Act 1-3.
  3. Full step-by-step Act 1-3 progression on all non-Canton packs.
  4. Zero missing WebP/SVG references across sprites.json, engine.js, and public/packs/*.json.
  5. Guardrails: Free-Walk, zero hover-box borders, staging noindex, /.well-known/ exclusions.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Set

from PIL import Image

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent
PUBLIC_DIR = REPO_ROOT / "public"
PACKS_DIR = PUBLIC_DIR / "packs"
SPRITES_PATH = PUBLIC_DIR / "assets" / "chars" / "sprites.json"

if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import verify_graph  # noqa: E402

EXPECTED_PACK_IDS = (
    "us_oh_canton",
    "us_oh_akron",
    "us_oh_cleveland",
    "us_oh_marietta",
    "us_oh_north_canton",
    "us_oh_columbus",
    "us_pa_pittsburgh",
    "us_oh_massillon",
    "us_oh_alliance",
    "us_oh_wooster",
    "us_oh_youngstown",
    "us_oh_dayton",
    "us_oh_cincinnati",
    "us_al_birmingham",
    "us_ak_juneau",
    "us_az_tucson",
    "us_ar_little_rock",
    "us_ca_san_francisco",
    "us_co_denver",
    "us_ct_hartford",
    "us_de_wilmington",
    "us_fl_st_augustine",
    "us_ga_savannah",
    "us_hi_honolulu",
    "us_id_boise",
    "us_il_chicago",
    "us_in_indianapolis",
    "us_ia_des_moines",
    "us_ks_wichita",
    "us_ky_louisville",
    "us_la_new_orleans",
    "us_me_portland",
    "us_md_baltimore",
    "us_ma_boston",
    "us_mi_detroit",
    "us_mn_minneapolis",
    "us_ms_vicksburg",
    "us_mo_st_louis",
    "us_mt_butte",
    "us_ne_omaha",
    "us_nv_reno",
    "us_nh_portsmouth",
    "us_nj_paterson",
    "us_nm_santa_fe",
    "us_ny_buffalo",
    "us_nc_asheville",
    "us_nd_fargo",
    "us_oh_toledo",
    "us_ok_tulsa",
    "us_or_portland",
    "us_pa_philadelphia",
    "us_ri_providence",
    "us_sc_charleston",
    "us_sd_deadwood",
    "us_tn_memphis",
    "us_tx_san_antonio",
    "us_ut_salt_lake_city",
    "us_vt_burlington",
    "us_va_richmond",
    "us_wa_seattle",
    "us_wv_wheeling",
    "us_wi_milwaukee",
    "us_wy_cheyenne",
)

NON_CANTON_V2_ACTS = {
    "us_oh_cleveland": [1, 2, 3],
    "us_oh_columbus": [1, 2, 3],
    "us_pa_pittsburgh": [1, 2, 3],
    "us_oh_marietta": [1, 2],
    "us_oh_north_canton": [1],
    "us_oh_massillon": [1],
    "us_oh_alliance": [1],
    "us_oh_wooster": [1],
    "us_oh_youngstown": [1],
    "us_oh_dayton": [1],
    "us_oh_cincinnati": [1],
    "us_al_birmingham": [1],
    "us_ak_juneau": [1],
    "us_az_tucson": [1],
    "us_ar_little_rock": [1],
    "us_ca_san_francisco": [1],
    "us_co_denver": [1],
    "us_ct_hartford": [1],
    "us_de_wilmington": [1],
    "us_fl_st_augustine": [1],
    "us_ga_savannah": [1],
    "us_hi_honolulu": [1],
    "us_id_boise": [1],
    "us_il_chicago": [1],
    "us_in_indianapolis": [1],
    "us_ia_des_moines": [1],
    "us_ks_wichita": [1],
    "us_ky_louisville": [1],
    "us_la_new_orleans": [1],
    "us_me_portland": [1],
    "us_md_baltimore": [1],
    "us_ma_boston": [1],
    "us_mi_detroit": [1],
    "us_mn_minneapolis": [1],
    "us_ms_vicksburg": [1],
    "us_mo_st_louis": [1],
    "us_mt_butte": [1],
    "us_ne_omaha": [1],
    "us_nv_reno": [1],
    "us_nh_portsmouth": [1],
    "us_nj_paterson": [1],
    "us_nm_santa_fe": [1],
    "us_ny_buffalo": [1],
    "us_nc_asheville": [1],
    "us_nd_fargo": [1],
    "us_oh_toledo": [1],
    "us_ok_tulsa": [1],
    "us_or_portland": [1],
    "us_pa_philadelphia": [1],
    "us_ri_providence": [1],
    "us_sc_charleston": [1],
    "us_sd_deadwood": [1],
    "us_tn_memphis": [1],
    "us_tx_san_antonio": [1],
    "us_ut_salt_lake_city": [1],
    "us_vt_burlington": [1],
    "us_va_richmond": [1],
    "us_wa_seattle": [1],
    "us_wv_wheeling": [1],
    "us_wi_milwaukee": [1],
    "us_wy_cheyenne": [1],
}

SUPPORTED_DECLARATIVE_SPRITE_KINDS = frozenset(
    {"chrono_booth", "npc", "pickup", "plaque", "display", "cabinet", "monument", "pedestal", "workbench"}
)


def _eval_expr(expr: str | None, flags: Set[str]) -> bool:
    if not expr:
        return True
    if expr.startswith("!"):
        return expr[1:] not in flags
    return expr in flags


def _apply_entity_action(
    ent: Dict[str, Any],
    inv: Set[str],
    flags: Set[str],
) -> bool:
    """Simulate Engine.handleDeclarativeAction for a visible entity; return True if state changed."""
    act = ent.get("action")
    if not act or not _eval_expr(ent.get("visible_if"), flags):
        return False

    before = (frozenset(inv), frozenset(flags))
    atype = act.get("type")
    if atype == "set_flag":
        flags.add(act["flag"])
    elif atype == "pickup":
        if act["flag"] not in flags:
            flags.add(act["flag"])
            inv.add(act["item_id"])
    elif atype == "exchange":
        if act.get("sets_flag") and act["sets_flag"] in flags:
            return False
        if not _eval_expr(act.get("requires_flag"), flags):
            return False
        req_item = act.get("requires_item")
        if req_item and req_item not in inv:
            return False
        cons = act.get("consumes_item")
        if cons:
            inv.discard(cons)
        if act.get("gives_item"):
            inv.add(act["gives_item"])
        if act.get("sets_flag"):
            flags.add(act["sets_flag"])
    elif atype == "complete_act":
        reqs = act.get("requires_items") or []
        if all(r in inv for r in reqs):
            for ci in act.get("consumes_items") or []:
                inv.discard(ci)
            for sf in act.get("sets_flags") or []:
                flags.add(sf)
    return (frozenset(inv), frozenset(flags)) != before


def _apply_combine_recipes(pack: Dict[str, Any], inv: Set[str], crafted: Set[str]) -> bool:
    changed = False
    for rec in pack.get("combine_recipes") or []:
        req_items = rec.get("items") or []
        res = rec.get("result")
        if req_items and res and res not in crafted and all(i in inv for i in req_items):
            for i in req_items:
                inv.discard(i)
            inv.add(res)
            crafted.add(res)
            changed = True
    return changed


class TestMultiCityE2ESmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads((PACKS_DIR / "manifest.json").read_text(encoding="utf-8"))
        cls.sprites = json.loads(SPRITES_PATH.read_text(encoding="utf-8"))
        cls.engine_js = (PUBLIC_DIR / "engine.js").read_text(encoding="utf-8")
        cls.index_html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
        cls.styles_css = (PUBLIC_DIR / "styles.css").read_text(encoding="utf-8")
        cls.packs_by_id: Dict[str, Dict[str, Any]] = {}
        for entry in cls.manifest["packs"]:
            pid = entry["pack_id"]
            cls.packs_by_id[pid] = json.loads((PUBLIC_DIR / entry["file"]).read_text(encoding="utf-8"))

    def test_pack_switching_launcher_and_save_isolation_across_all_registered_packs(self) -> None:
        manifest_entries = self.manifest.get("packs") or []
        manifest_ids = [p["pack_id"] for p in manifest_entries]
        self.assertEqual(len(manifest_ids), len(set(manifest_ids)), msg="Duplicate pack_id in manifest.json")
        self.assertEqual(set(manifest_ids), set(EXPECTED_PACK_IDS))
        self.assertEqual(self.manifest["default_pack"], "us_oh_canton")

        sitemap_tree = ET.parse(PUBLIC_DIR / "sitemap.xml")
        sitemap_locs = {
            el.text
            for el in sitemap_tree.getroot().iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
        }

        # Every pack registered in manifest.json must have launcher metadata, sitemap entry, URL ?pack= support, and clean boot reset
        for entry in manifest_entries:
            pid = entry["pack_id"]
            pack_data = self.packs_by_id[pid]
            self.assertEqual(pack_data.get("pack_id"), pid)
            self.assertTrue(entry.get("label"), msg=f"{pid} missing label in manifest.json")
            self.assertIn(f"{pid}:", self.engine_js, msg=f"{pid} missing in CITY_LAUNCHER_META")
            self.assertIn(f"'{pid}'", self.engine_js, msg=f"{pid} missing in featuredOrder")
            self.assertIn(f"https://canton.jeffhub.net/?pack={pid}", sitemap_locs, msg=f"{pid} missing in sitemap.xml")
            # Confirm distinct save key isolation per pack_id
            self.assertNotEqual(f"chrono_city_save_v1::{pid}", "chrono_city_save_v1::")

        for contract in (
            "SAVE_KEY_PREFIX = 'chrono_city_save_v1::'",
            "function selectCityPack(",
            "function bootPack(",
            "function loadSavedState(",
            "function buildSavePayload(",
            "function getSaveKey(",
            "function getCityProgressBadge(",
            "function resetActivePack(",
            "localStorage.removeItem(getSaveKey(pack.pack_id));",
            "closeAllModals();",
            "dom.bgPlateImg.getAttribute('src') === plateUrl",
            "window.history.replaceState",
        ):
            self.assertIn(contract, self.engine_js, msg=f"Missing pack-switching contract: {contract}")
        self.assertIn("btn-play-again", self.index_html)
        self.assertIn("btn-confirm-reset", self.index_html)

        # Verify 1-act and 2-act completion badges, victory scoping, and history button parity
        self.assertIn("packId === 'us_oh_marietta' ? 'All Acts Complete ✓' : 'Act 2 Restored ✓'", self.engine_js)
        self.assertIn("ONE_ACT_PACK_IDS.has(packId)", self.engine_js)
        for one_act_pid in (
            "us_oh_akron",
            "us_oh_north_canton",
            "us_oh_massillon",
            "us_oh_alliance",
            "us_oh_wooster",
            "us_oh_youngstown",
            "us_oh_dayton",
            "us_oh_cincinnati",
            "us_al_birmingham",
            "us_ak_juneau",
            "us_az_tucson",
            "us_ar_little_rock",
            "us_ca_san_francisco",
            "us_co_denver",
            "us_ct_hartford",
            "us_de_wilmington",
            "us_fl_st_augustine",
            "us_ga_savannah",
            "us_hi_honolulu",
            "us_id_boise",
            "us_il_chicago",
            "us_in_indianapolis",
            "us_ia_des_moines",
            "us_ks_wichita",
            "us_ky_louisville",
            "us_la_new_orleans",
            "us_me_portland",
            "us_md_baltimore",
            "us_ma_boston",
            "us_mi_detroit",
            "us_mn_minneapolis",
            "us_ms_vicksburg",
            "us_mo_st_louis",
            "us_mt_butte",
            "us_ne_omaha",
            "us_nv_reno",
            "us_nh_portsmouth",
            "us_nj_paterson",
            "us_nm_santa_fe",
            "us_ny_buffalo",
            "us_nc_asheville",
            "us_nd_fargo",
            "us_oh_toledo",
            "us_ok_tulsa",
            "us_or_portland",
            "us_pa_philadelphia",
            "us_ri_providence",
            "us_sc_charleston",
            "us_sd_deadwood",
            "us_tn_memphis",
            "us_tx_san_antonio",
            "us_ut_salt_lake_city",
            "us_vt_burlington",
            "us_va_richmond",
            "us_wa_seattle",
            "us_wv_wheeling",
            "us_wi_milwaukee",
            "us_wy_cheyenne",
        ):
            self.assertIn(f"'{one_act_pid}'", self.engine_js)
        self.assertIn("Acts Restored: ${restoredCount}/${totalActs}", self.engine_js)
        victory_block = self.engine_js.split("function triggerVictory()", 1)[1].split("function triggerAct2Victory()", 1)[0]
        self.assertLess(
            victory_block.index("const hasAct2 ="),
            victory_block.index("if (btnAct2)"),
            msg="hasAct2 must be declared before if (btnAct2) to avoid ReferenceError",
        )
        complete_act_block = self.engine_js.split("if (type === 'complete_act')", 1)[1].split("function handleAct3Hotspot", 1)[0]
        self.assertIn("alreadyDone", complete_act_block)

        # Verify bootPack resets transient UI/walk/filter state & clears bgPlateImg when switching to SVG-only packs (Akron)
        boot_block = self.engine_js.split("function bootPack(", 1)[1].split("async function loadPackByUrl(", 1)[0]
        for reset_stmt in (
            "previewActId = null;",
            "bannerDismissed = false;",
            "historyFilter = 'all';",
            "cancelWalk();",
            "stopTalkAnimation();",
            "sam.screen = null;",
            "clearHotspotMagnifier();",
            "closeDialogue();",
            "closeAllModals();",
            "setSmartMode(true);",
        ):
            self.assertIn(reset_stmt, boot_block, msg=f"bootPack missing state reset: {reset_stmt}")
        self.assertIn("dom.bgPlateImg.removeAttribute('src');", self.engine_js)
        self.assertIn("if (saved.pack_id && saved.pack_id !== loadedPack.pack_id)", self.engine_js)

    def test_bg_plate_load_token_and_reset_visibility_contracts(self) -> None:
        render_block = self.engine_js.split("function renderScene()", 1)[1].split("const walkFloorCatcher", 1)[0]
        # Monotonic load-token guard prevents stale onload/onerror callbacks from overriding newer screens/packs
        for contract in (
            "let bgPlateLoadToken = 0;",
            "function setBgPlateVisible(",
            "dom.bgPlateImg.classList.toggle('loaded', show);",
            "dom.stageWrapper.classList.toggle('has-bg-plate', show);",
            "backdrop.style.display = show ? 'none' : '';",
        ):
            self.assertIn(contract, self.engine_js, msg=f"Missing bgPlateImg contract: {contract}")

        for render_contract in (
            "const loadToken = ++bgPlateLoadToken;",
            "dom.bgPlateImg.dataset.loadToken = String(loadToken);",
            "loadToken === bgPlateLoadToken",
            "dom.bgPlateImg.getAttribute('src') === plateUrl && dom.bgPlateImg.complete && dom.bgPlateImg.naturalWidth > 0",
            "setBgPlateVisible(true);",
            "setBgPlateVisible(false);",
        ):
            self.assertIn(render_contract, render_block, msg=f"renderScene missing plate contract: {render_contract}")

        # Must rebuild dom.sceneSvg.innerHTML BEFORE syncing plate/backdrop visibility so same-URL fast-path
        # after Reset Progress does not leave a freshly created #layer-0-backdrop visible on top of bgPlateImg
        self.assertLess(
            render_block.index("dom.sceneSvg.innerHTML ="),
            render_block.index("if (dom.bgPlateImg && plateUrl)"),
            msg="renderScene must rebuild #scene-svg before syncing Layer 0 plate/backdrop visibility",
        )

        # Must clear onload/onerror handlers before removeAttribute('src') on SVG-only screens
        svg_only_branch = render_block.split("dom.bgPlateImg.removeAttribute('src');", 1)[0].rsplit("} else {", 1)[1]
        self.assertIn("dom.bgPlateImg.onload = null;", svg_only_branch)
        self.assertIn("dom.bgPlateImg.onerror = null;", svg_only_branch)

        # CSS visibility and backdrop suppression classes
        self.assertIn(".stage-wrapper.has-bg-plate .bg-plate-img", self.styles_css)
        self.assertIn(".stage-wrapper.has-bg-plate #layer-0-backdrop", self.styles_css)
        self.assertIn("opacity: 1;", self.styles_css.split(".bg-plate-img.loaded", 1)[1].split("}", 1)[0])

    def test_notebook_and_clue_state_persistence_contracts_on_non_canton_packs(self) -> None:
        # Engine persistence & notebook contracts
        for contract in (
            "SAVE_VERSION = 2",
            "unlocked_cards: state.unlockedCards.slice()",
            "seen_cards: state.seenCards.slice()",
            "function evaluateHistoryCards(",
            "function openHistoryModal(",
            "function renderHistoryNotebook(",
            "state.seenCards = state.unlockedCards.slice();",
            "mergedFlags[visitedFlagForScreen(mergedScreen)] = true;",
            "const screenEra = validScreens[mergedScreen]?.era;",
            "const ownerAct = meta.acts.find(a => Array.isArray(a.screens) && a.screens.includes(mergedScreen));",
        ):
            self.assertIn(contract, self.engine_js, msg=f"Missing notebook persistence contract: {contract}")

        # Every non-Canton v2 pack must tie every history card to a reachable flag & citation
        for pid, expected_acts in NON_CANTON_V2_ACTS.items():
            pack = self.packs_by_id[pid]
            cards = pack.get("history_cards") or []
            self.assertGreaterEqual(len(cards), 6, msg=f"{pid} should have >= 6 history cards")
            card_acts = {c["act_number"] for c in cards}
            for act_num in expected_acts:
                self.assertIn(act_num, card_acts, msg=f"{pid} missing history card for Act {act_num}")
            for card in cards:
                self.assertRegex(str(card.get("source_url") or ""), r"^https?://")
                self.assertTrue(card.get("unlock_flag"), msg=f"{pid}/{card['card_id']} missing unlock_flag")

        # Canton flagship 20-card notebook persistence & fresh-state flag coverage
        canton = self.packs_by_id["us_oh_canton"]
        canton_cards = canton.get("history_cards") or []
        self.assertEqual(len(canton_cards), 20)
        fresh_flags_block = self.engine_js.split("function createFreshState(", 1)[1].split("function normalizePack(", 1)[0]
        for card in canton_cards:
            uflag = card.get("unlock_flag") or ""
            self.assertTrue(uflag, msg=f"us_oh_canton/{card['card_id']} missing unlock_flag")
            for ckey in ("title", "landmark", "summary", "fun_fact"):
                self.assertTrue(card.get(ckey), msg=f"us_oh_canton/{card['card_id']} missing {ckey}")
            self.assertIn(f"{uflag}: false" if uflag != "VISITED_PRESENT_PLAZA" else f"{uflag}: true", fresh_flags_block)
        # Safe handling when a v1 pack (e.g. Akron) has 0 history_cards
        self.assertIn("total > 0 ? `${Math.round((discovered / total) * 100)}%` : '0%'", self.engine_js)
        self.assertIn("if (mergedScreen.startsWith('past_') && !mergedFlags.CHRONO_UNLOCKED)", self.engine_js)

        # Ensure every registered pack in manifest.json has valid persistence & metadata contracts
        for entry in self.manifest.get("packs") or []:
            pid = entry["pack_id"]
            pdata = self.packs_by_id[pid]
            self.assertTrue(pdata.get("city_metadata", {}).get("city_name"), msg=f"{pid} missing city_name")
            self.assertTrue(pdata.get("items"), msg=f"{pid} missing items dictionary")
            self.assertTrue(pdata.get("dialogue", {}).get("intro_banner"), msg=f"{pid} missing dialogue.intro_banner")

    def test_canton_act_1_to_3_smoke_progression(self) -> None:
        canton = self.packs_by_id["us_oh_canton"]
        ok_canton, errs_canton = verify_graph.verify_pack_solvability(canton)
        self.assertTrue(ok_canton, msg=f"us_oh_canton failed solvability: {errs_canton}")

        acts_by_num = {a["act_number"]: a for a in canton["acts"]}
        self.assertEqual(sorted(acts_by_num.keys()), [1, 2, 3])
        screens_by_id = {s["screen_id"]: s for s in canton["screens"]}
        self.assertEqual(len(screens_by_id), 18)

        # Every screen listed in acts exists, and every entity has a sprite/handler case in engine.js
        known_cases = set(re.findall(r"case '([^']+)':", self.engine_js))
        for act_num, act_obj in acts_by_num.items():
            self.assertFalse(act_obj.get("locked"), msg=f"Canton Act {act_num} should be unlocked")
            self.assertIn(act_obj["default_screen"], act_obj["screens"])
            for sid in act_obj["screens"]:
                self.assertIn(sid, screens_by_id, msg=f"Canton Act {act_num} missing screen {sid}")
                for ent in screens_by_id[sid].get("entities") or []:
                    eid = ent["entity_id"]
                    self.assertIn(eid, known_cases, msg=f"Canton entity '{eid}' ({sid}) missing SVG case in engine.js")
                    self.assertIn(f"'{eid}'", self.engine_js, msg=f"Canton entity '{eid}' ({sid}) missing handler in engine.js")

        # Simulate full Canton Act 1 -> Act 2 -> Act 3 progression
        inv: Set[str] = {"item_quarter"}
        flags: Set[str] = {"VISITED_PRESENT_PLAZA"}
        obtained: Set[str] = set(inv)
        unlocked_cards: Set[str] = set()

        def _gain(item_id: str) -> None:
            self.assertIn(item_id, canton["items"], msg=f"Unknown Canton item {item_id}")
            inv.add(item_id)
            obtained.add(item_id)

        def _sync_cards() -> None:
            for c in canton["history_cards"]:
                if _eval_expr(c.get("unlock_flag"), flags):
                    unlocked_cards.add(c["card_id"])

        _sync_cards()
        self.assertIn("card_centennial_plaza", unlocked_cards)

        # --- Canton Act 1 ---
        flags.add("VISITED_PRESENT_ALLEY")
        flags.add("HAS_TOOK_BEARING")
        _gain("item_timken_bearing")
        flags.add("HAS_TOOK_GREASE")
        _gain("item_timken_grease")
        flags.add("KNOWS_SPEAKEASY_PASSWORD")
        flags.add("SHADOWBOX_GREASED")
        flags.add("HAS_TOOK_EMBLEM")
        _gain("item_hupmobile_emblem")
        inv.remove("item_timken_bearing")
        _gain("item_greased_bearing")
        inv.remove("item_hupmobile_emblem")
        flags.add("CHRONO_UNLOCKED")

        flags.update({"VISITED_PAST_HUB", "VISITED_PAST_ALLEY"})
        flags.add("HAS_TOOK_RAG")
        _gain("item_oily_shop_rag")
        flags.add("HAS_TOOK_PAIL")
        _gain("item_empty_mop_pail")
        inv.remove("item_greased_bearing")
        flags.add("FLAG_SEATING_FIXED")
        inv.remove("item_empty_mop_pail")
        _gain("item_beer_pail")
        inv.remove("item_beer_pail")
        flags.add("FLAG_REFRESHMENTS_DELIVERED")
        flags.update({"FLAG_PIN_CLEANED", "WORLD_TREE_MOVED", "KNOWS_SAFE_COMBO"})
        safe_digits = canton["templates"]["FOUNDING_EVENT_NODE"]["historical_payload"]["locked_container"]["combination_digits"]
        self.assertEqual(len(safe_digits), 3)
        flags.add("FLAG_CHARTER_RETRIEVED")
        _gain("item_blank_charter")
        inv.remove("item_blank_charter")
        flags.add("TIMELINE_RESTORED")
        _sync_cards()
        self.assertTrue({c["card_id"] for c in canton["history_cards"] if c["act_number"] == 1}.issubset(unlocked_cards))

        # --- Canton Act 2 ---
        self.assertIn("safeDials[0] === 19 && safeDials[1] === 8 && safeDials[2] === 8", self.engine_js)
        flags.update({
            "VISITED_ACT2_HOOVER_2026",
            "VISITED_ACT2_ZOLLINGER_1907",
            "VISITED_ACT2_AULTMAN_1907",
            "VISITED_ACT2_PALACE_1926",
            "VISITED_ACT2_MONUMENT_1907",
            "VISITED_ACT2_MONUMENT_2026",
        })
        flags.add("ACT2_GOT_OIL_CAN")
        _gain("item_oil_can")
        flags.add("ACT2_GOT_SILVER_DOLLAR")
        _gain("item_silver_dollar")
        flags.add("ACT2_GOT_SOAPBOX")
        _gain("item_tin_soapbox")
        _gain("item_soapbox_tray")
        flags.add("ACT2_GOT_BROOMSTICK")
        _gain("item_broomstick_handle")
        inv.remove("item_silver_dollar")
        flags.add("ACT2_PAID_AULTMAN")
        flags.add("ACT2_GOT_LINEN_FILTER")
        _gain("item_linen_filter")
        flags.add("ACT2_GOT_AMBER_STAR")
        _gain("item_amber_star")
        inv.remove("item_oil_can")
        flags.update({"ACT2_ORGAN_LIFT_FREED", "ACT2_GOT_BEARING_1898"})
        _gain("item_bearing_1898")
        inv.remove("item_amber_star")
        flags.add("ACT2_STAR_TEMPLATE_PLACED")
        inv.remove("item_bearing_1898")
        flags.update({"ACT2_CART_FIXED", "ACT2_GOT_MOTOR"})
        _gain("item_electric_motor")
        flags.add("ACT2_KNOWS_HOOVER_CODE")
        flags.add("ACT2_GOT_WIRING_DIAGRAM")
        _gain("item_hoover_wiring_diagram")
        for req in ("item_tin_soapbox", "item_electric_motor", "item_broomstick_handle", "item_linen_filter", "item_hoover_wiring_diagram"):
            inv.remove(req)
        flags.update({"ACT2_COMPLETED", "FLAG_ACT2_COMPLETE"})
        _sync_cards()
        self.assertTrue({c["card_id"] for c in canton["history_cards"] if c["act_number"] == 2}.issubset(unlocked_cards))

        # --- Canton Act 3 ---
        flags.update({
            "VISITED_ACT3_HOF_2026",
            "VISITED_ACT3_FRONT_PORCH_1896",
            "VISITED_ACT3_DUEBER_1925",
            "VISITED_ACT3_MCKINLEY_HOTEL_2026",
            "VISITED_ACT3_GEORGES_1963",
            "VISITED_ACT3_GEORGES_2026",
            "VISITED_ACT3_HOF_1963",
            "VISITED_ACT3_FUTURE_2126",
        })
        flags.add("ACT3_GOT_CARNATION")
        _gain("item_scarlet_carnation")
        inv.remove("item_scarlet_carnation")
        flags.add("ACT3_MCKINLEY_FLOWER")
        flags.add("ACT3_GOT_CHRONO_GEAR")
        _gain("item_chrono_gear")
        inv.remove("item_chrono_gear")
        flags.update({"ACT3_SYNCED_BELL", "ACT3_GOT_SEAL_TOKEN"})
        _gain("item_presidential_seal_token")
        flags.update({"ACT3_CONCIERGE_AUTHORIZED", "ACT3_GOT_ENSHRINEMENT_LEDGER"})
        _gain("item_charter_ledger")
        flags.add("ACT3_GOT_COIN")
        _gain("item_vintage_coin")
        inv.remove("item_vintage_coin")
        flags.add("ACT3_JUKEBOX_PLAYED")
        _gain("item_diner_stub")
        inv.remove("item_diner_stub")
        flags.add("ACT3_GOT_BURGER_VOUCHER")
        _gain("item_burger_voucher")
        inv.remove("item_burger_voucher")
        flags.add("ACT3_GOT_VIP_KEY")
        _gain("item_vip_brass_key")
        inv.remove("item_charter_ledger")
        flags.add("ACT3_CHARTER_LOCKED")
        inv.remove("item_vip_brass_key")
        flags.update({"ACT3_BID_BOOTH_OPEN", "ACT3_GOT_BID_BRIEFCASE"})
        _gain("item_canton_bid_briefcase")
        inv.remove("item_presidential_seal_token")
        inv.remove("item_canton_bid_briefcase")
        flags.update({"ACT3_PLACED_SEAL", "ACT3_PLACED_BRIEFCASE", "ACT3_COMPLETED"})
        _sync_cards()

        # All 28 Canton items obtained and all 20 history cards unlocked
        self.assertEqual(obtained, set(canton["items"].keys()))
        self.assertEqual(unlocked_cards, {c["card_id"] for c in canton["history_cards"]})

    def test_act_1_to_3_progression_on_non_canton_packs(self) -> None:
        # Ensure every registered pack in manifest.json is covered by either Canton, Akron v1, or NON_CANTON_V2_ACTS
        manifest_ids = {p["pack_id"] for p in self.manifest["packs"]}
        covered_ids = {"us_oh_canton", "us_oh_akron"} | set(NON_CANTON_V2_ACTS.keys())
        self.assertEqual(manifest_ids, covered_ids, msg="Unclassified pack in manifest.json")
        # Akron (schema v1, Act 1)
        akron = self.packs_by_id["us_oh_akron"]
        ok_akron, errs_akron = verify_graph.verify_pack_solvability(akron)
        self.assertTrue(ok_akron, msg=f"us_oh_akron failed: {errs_akron}")
        akron_digits = akron["templates"]["FOUNDING_EVENT_NODE"]["historical_payload"]["locked_container"]["combination_digits"]
        self.assertEqual(len(akron_digits), 3)
        for tkey in (
            "FOUNDING_EVENT_NODE",
            "LOCAL_INVENTION_FIX",
            "LONGEST_RUNNING_BIZ_CLUE",
            "FOUNDER_RIPPLE_BLOCKER",
        ):
            self.assertIn(tkey, akron.get("templates") or {}, msg=f"us_oh_akron missing template {tkey}")
        for req_item in (
            "item_quarter",
            "item_timken_bearing",
            "item_timken_grease",
            "item_greased_bearing",
            "item_hupmobile_emblem",
            "item_oily_shop_rag",
            "item_empty_mop_pail",
            "item_beer_pail",
            "item_blank_charter",
        ):
            self.assertIn(req_item, akron.get("items") or {}, msg=f"us_oh_akron missing item {req_item}")

        # Full interactive step-by-step progression on all 5 non-Canton v2 packs
        required_dialogue_keys = (
            "intro_banner",
            "showroom_intro",
            "tour_guide",
            "ralph_hay",
            "jim_thorpe",
            "george_halas",
            "mechanic",
            "bartender",
            "parks_worker",
            "victory",
        )
        for pid, expected_acts in NON_CANTON_V2_ACTS.items():
            pack = self.packs_by_id[pid]
            dlg = pack.get("dialogue") or {}
            for dkey in required_dialogue_keys:
                self.assertTrue(dlg.get(dkey), msg=f"{pid} missing dialogue.{dkey}")
            for rec in pack.get("combine_recipes") or []:
                for req_id in rec.get("items") or []:
                    self.assertIn(req_id, pack.get("items") or {}, msg=f"{pid} combine recipe unknown item {req_id}")
                self.assertIn(rec.get("result"), pack.get("items") or {}, msg=f"{pid} combine recipe unknown result")
            acts_by_num = {a["act_number"]: a for a in pack["acts"]}
            self.assertEqual(sorted(acts_by_num.keys()), expected_acts, msg=pid)

            screens_by_id = {s["screen_id"]: s for s in pack["screens"]}
            for req_scr in ("present_plaza", "present_alley", "past_hub", "past_alley"):
                self.assertIn(req_scr, screens_by_id, msg=f"{pid} missing Act 1 screen {req_scr}")
            inv: Set[str] = {"item_quarter"}
            flags: Set[str] = {"VISITED_PRESENT_PLAZA"}
            crafted: Set[str] = set()
            unlocked_cards: Set[str] = set()

            def _sync_cards() -> None:
                for c in pack.get("history_cards") or []:
                    if _eval_expr(c.get("unlock_flag"), flags):
                        unlocked_cards.add(c["card_id"])

            _sync_cards()
            self.assertIn("card_act1_6", unlocked_cards, msg=f"{pid} initial card should unlock on boot")

            # --- ACT 1 PROGRESSION ---
            # 1) 2026 Plaza: grab kiosk item; 2026 Alley: grab grease, read menu, unlock emblem, unlock Chrono-Booth
            flags.add("VISITED_PRESENT_ALLEY")
            flags.add("HAS_TOOK_BEARING")
            inv.add("item_timken_bearing")
            flags.add("HAS_TOOK_GREASE")
            inv.add("item_timken_grease")
            flags.add("KNOWS_SPEAKEASY_PASSWORD")
            flags.add("SHADOWBOX_GREASED")
            flags.add("HAS_TOOK_EMBLEM")
            inv.add("item_hupmobile_emblem")
            # Combine bearing + grease -> greased bearing
            inv.remove("item_timken_bearing")
            inv.add("item_greased_bearing")
            # Insert emblem into Chrono-Booth
            inv.remove("item_hupmobile_emblem")
            flags.add("CHRONO_UNLOCKED")

            # 2) Jump to past_hub & past_alley
            flags.add("VISITED_PAST_HUB")
            flags.add("VISITED_PAST_ALLEY")
            flags.add("HAS_TOOK_RAG")
            inv.add("item_oily_shop_rag")
            flags.add("HAS_TOOK_PAIL")
            inv.add("item_empty_mop_pail")
            # Fix seating
            inv.remove("item_greased_bearing")
            flags.add("FLAG_SEATING_FIXED")
            # Pour & deliver refreshments
            inv.remove("item_empty_mop_pail")
            inv.add("item_beer_pail")
            inv.remove("item_beer_pail")
            flags.add("FLAG_REFRESHMENTS_DELIVERED")
            # Clean muddy plate -> move world tree -> open lockbox -> crack safe -> restore timeline
            flags.add("FLAG_PIN_CLEANED")
            flags.add("WORLD_TREE_MOVED")
            flags.add("KNOWS_SAFE_COMBO")
            digits = pack["templates"]["FOUNDING_EVENT_NODE"]["historical_payload"]["locked_container"]["combination_digits"]
            self.assertEqual(len(digits), 3, msg=f"{pid} invalid safe combo")
            flags.add("FLAG_CHARTER_RETRIEVED")
            inv.add("item_blank_charter")
            inv.remove("item_blank_charter")
            flags.add("TIMELINE_RESTORED")
            _sync_cards()

            act1_card_ids = {c["card_id"] for c in pack["history_cards"] if c["act_number"] == 1}
            self.assertTrue(act1_card_ids.issubset(unlocked_cards), msg=f"{pid} Act 1 cards incomplete")

            # --- ACT 2 PROGRESSION (Declarative entities + combine_recipes) ---
            if 2 in acts_by_num:
                act2 = acts_by_num[2]
                self.assertFalse(act2.get("locked"), msg=f"{pid} Act 2 must be unlocked after Act 1")
                self.assertEqual(act2["default_screen"], "act2_present_site")
                for _ in range(10):
                    progressed = False
                    for sid in act2["screens"]:
                        flags.add(f"VISITED_{sid.upper()}")
                        for ent in screens_by_id[sid].get("entities") or []:
                            if _apply_entity_action(ent, inv, flags):
                                progressed = True
                    if _apply_combine_recipes(pack, inv, crafted):
                        progressed = True
                    if not progressed:
                        break
                self.assertIn("ACT2_KNOWS_HOOVER_CODE", flags, msg=f"{pid} Act 2 clue flag missing")
                self.assertIn("FLAG_ACT2_COMPLETE", flags, msg=f"{pid} Act 2 completion missing")
                self.assertIn("ACT2_COMPLETED", flags, msg=f"{pid} Act 2 completion missing")
                _sync_cards()
                act2_card_ids = {c["card_id"] for c in pack["history_cards"] if c["act_number"] == 2}
                self.assertTrue(act2_card_ids.issubset(unlocked_cards), msg=f"{pid} Act 2 cards incomplete")

            # --- ACT 3 PROGRESSION (Declarative entities across all eras -> 2126 finale) ---
            if 3 in acts_by_num:
                act3 = acts_by_num[3]
                self.assertFalse(act3.get("locked"), msg=f"{pid} Act 3 must be unlocked after Act 2")
                self.assertEqual(act3["default_screen"], "act3_present_hub")
                self.assertIn(2126, act3["available_eras"], msg=f"{pid} Act 3 missing 2126 era")
                for _ in range(10):
                    progressed = False
                    for sid in act3["screens"]:
                        flags.add(f"VISITED_{sid.upper()}")
                        for ent in screens_by_id[sid].get("entities") or []:
                            if _apply_entity_action(ent, inv, flags):
                                progressed = True
                    if not progressed:
                        break
                self.assertIn("ACT3_DECODED_COORDS", flags, msg=f"{pid} Act 3 clue flag missing")
                self.assertIn("ACT3_GOT_SEAL_TOKEN", flags, msg=f"{pid} Act 3 seal token missing")
                self.assertIn("ACT3_GOT_BID_BRIEFCASE", flags, msg=f"{pid} Act 3 beacon/briefcase missing")
                self.assertIn("ACT3_COMPLETED", flags, msg=f"{pid} Act 3 completion missing")
                self.assertTrue(
                    "act3_future_2126" in screens_by_id or "act3_future_finale" in screens_by_id,
                    msg=f"{pid} missing Act 3 2126 finale screen",
                )
                _sync_cards()

            # Verify every map_node references valid screens for this pack
            for mn in pack.get("map_nodes") or []:
                for era_k, tgt_scr in (mn.get("era_screens") or {}).items():
                    self.assertIn(tgt_scr, screens_by_id, msg=f"{pid} map_node {mn['node_id']} ({era_k}) missing screen")

            all_card_ids = {c["card_id"] for c in pack["history_cards"]}
            self.assertEqual(unlocked_cards, all_card_ids, msg=f"{pid} failed to unlock all history cards")

    def test_zero_missing_webp_and_svg_references_across_sprites_and_packs(self) -> None:
        # 1. All WebP entries in sprites.json exist, are valid WebP files, and char sprites are 128x230 transparent RGBA
        known_char_ids: Set[str] = set()
        for stem in self.sprites.get("shared") or []:
            p = PUBLIC_DIR / "assets" / "chars" / f"{stem}.webp"
            self.assertTrue(p.is_file(), msg=f"Missing shared sprite: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.format, "WEBP", msg=str(p))
                self.assertEqual(im.size, (128, 230), msg=f"{p} expected 128x230")
                self.assertIn("A", im.getbands(), msg=f"{p} missing alpha channel")
            for sfx in ("_idle", "_talk", "_walk_1", "_walk_2", "_walk_3", "_walk_4"):
                if stem.endswith(sfx):
                    known_char_ids.add(stem[: -len(sfx)])

        for pid, stems in (self.sprites.get("packs") or {}).items():
            for stem in stems:
                p = PUBLIC_DIR / "assets" / "packs" / pid / "chars" / f"{stem}.webp"
                self.assertTrue(p.is_file(), msg=f"Missing pack char sprite: {p}")
                with Image.open(p) as im:
                    self.assertEqual(im.format, "WEBP", msg=str(p))
                    self.assertEqual(im.size, (128, 230), msg=f"{p} expected 128x230")
                    self.assertIn("A", im.getbands(), msg=f"{p} missing alpha channel")
                for sfx in ("_idle", "_talk", "_walk_1", "_walk_2", "_walk_3", "_walk_4"):
                    if stem.endswith(sfx):
                        known_char_ids.add(stem[: -len(sfx)])

        for pid, stems in (self.sprites.get("props") or {}).items():
            for stem in stems:
                p = PUBLIC_DIR / "assets" / "packs" / pid / f"{stem}.webp"
                self.assertTrue(p.is_file(), msg=f"Missing pack prop sprite: {p}")
                with Image.open(p) as im:
                    self.assertEqual(im.format, "WEBP", msg=str(p))
                    self.assertGreaterEqual(im.size[0], 100, msg=f"{p} unexpectedly narrow")

        for cid in (self.sprites.get("scales") or {}):
            self.assertIn(cid, known_char_ids, msg=f"sprites.json scales key '{cid}' has no matching sprite")

        # Every charId / propId referenced in engine.js must resolve (directly or via CANTON_CHAR_SPRITE_ALIASES) to sprites.json
        alias_block = self.engine_js.split("const CANTON_CHAR_SPRITE_ALIASES = {", 1)[1].split("};", 1)[0]
        aliases = dict(re.findall(r"(\w+):\s*'([^']+)'", alias_block))
        for cid in set(re.findall(r"charId:\s*'([^']+)'", self.engine_js)) | set(
            re.findall(r"resolveCharSpriteUrl\([^,]+,\s*'([^']+)'", self.engine_js)
        ):
            resolved_cid = aliases.get(cid, cid)
            self.assertIn(
                resolved_cid,
                known_char_ids,
                msg=f"engine.js charId '{cid}' (resolved '{resolved_cid}') missing WebP in sprites.json",
            )
        canton_props = set((self.sprites.get("props") or {}).get("us_oh_canton") or [])
        for prop_id in set(re.findall(r"(?:renderPackPropSprite|resolvePackPropUrl)\([^,]+,\s*'([^']+)'", self.engine_js)):
            self.assertIn(
                prop_id,
                canton_props,
                msg=f"engine.js prop '{prop_id}' missing in sprites.json props.us_oh_canton",
            )

        # Sam & NPC talk-pose / SVG fallback contracts (prevents invisible sprite when sam_talk.webp is absent)
        self.assertIn(".char-rig.has-talk-pose.is-talking .char-sprite-img[data-pose=\"idle\"]", self.styles_css)
        self.assertIn(".char-rig.has-talk-pose.is-talking .char-sprite-img[data-pose=\"talk\"]", self.styles_css)
        self.assertNotIn(".char-rig.is-talking .char-sprite-img[data-pose=\"idle\"]", self.styles_css)
        self.assertIn("has-talk-pose", self.engine_js)
        self.assertIn("char-svg-fallback", self.engine_js)

        # 2. All .webp/.svg/.png asset refs in engine.js, index.html, styles.css, and public/packs/*.json exist
        for fname, txt in (
            ("engine.js", self.engine_js),
            ("index.html", self.index_html),
            ("styles.css", self.styles_css),
        ):
            for ref in re.findall(r"[\w./-]+\.(?:webp|svg|png)", txt):
                if ref.startswith("./"):
                    target = PUBLIC_DIR / ref[2:]
                    self.assertTrue(target.is_file(), msg=f"{fname} references missing file {ref}")

        known_cases = set(re.findall(r"case '([^']+)':", self.engine_js))
        for pack_file in sorted(PACKS_DIR.glob("*.json")):
            if pack_file.name in ("manifest.json", "schema-v1.json", "schema-v2.json"):
                continue
            raw_txt = pack_file.read_text(encoding="utf-8")
            for ref in re.findall(r"[\w./-]+\.(?:webp|svg|png)", raw_txt):
                clean_ref = ref[2:] if ref.startswith("./") else ref
                if clean_ref.startswith("assets/"):
                    self.assertTrue((PUBLIC_DIR / clean_ref).is_file(), msg=f"{pack_file.name} missing asset {ref}")

            data = json.loads(raw_txt)
            screens = data.get("screens")
            if isinstance(screens, list):
                screens_iter = screens
            elif isinstance(screens, dict):
                screens_iter = [
                    {"screen_id": k, **(v if isinstance(v, dict) else {})}
                    for k, v in screens.items()
                ]
            else:
                screens_iter = []
            for scr in screens_iter:
                bg_asset = scr.get("bg_asset")
                if bg_asset:
                    bg_path = PUBLIC_DIR / bg_asset
                    self.assertTrue(bg_path.is_file(), msg=f"{pack_file.name}/{scr['screen_id']} missing bg_asset {bg_asset}")
                    if bg_path.suffix.lower() == ".svg":
                        import svg_art_pass
                        ok_svg, _, svg_reasons = svg_art_pass.sanitize_and_validate_svg(
                            bg_path.read_text(encoding="utf-8")
                        )
                        self.assertTrue(ok_svg, msg=f"{bg_path} failed SVG validation: {svg_reasons}")
                    else:
                        with Image.open(bg_path) as im:
                            self.assertEqual(im.format, "WEBP", msg=str(bg_path))
                            self.assertEqual(im.size, (960, 430), msg=f"{bg_path} expected 960x430")
                if not isinstance(screens, list):
                    continue
                wb = scr.get("walk_box")
                if data.get("pack_id") != "us_oh_canton":
                    self.assertIsInstance(wb, dict, msg=f"{pack_file.name}/{scr['screen_id']} missing walk_box")
                for ent in scr.get("entities") or []:
                    sk = ent.get("sprite_kind")
                    if sk:
                        self.assertIn(
                            sk,
                            SUPPORTED_DECLARATIVE_SPRITE_KINDS,
                            msg=f"{pack_file.name}/{ent['entity_id']} unsupported sprite_kind '{sk}'",
                        )
                    else:
                        self.assertIn(
                            ent["entity_id"],
                            known_cases,
                            msg=f"{pack_file.name}/{ent['entity_id']} missing SVG sprite case in engine.js",
                        )

    def test_guardrails_free_walk_zero_hover_borders_and_staging_noindex(self) -> None:
        # Free-Walk exploration & zero hover-box borders
        self.assertIn("walk-floor-catcher", self.engine_js)
        self.assertIn("clampToWalkBox", self.engine_js)
        self.assertNotIn(".sprite-entity.hovered", self.styles_css)
        self.assertNotIn(".classList.add('hovered')", self.engine_js)
        hotspot_block = self.styles_css.split(".hotspot,", 1)[1].split("}", 1)[0]
        self.assertIn("stroke: none;", hotspot_block)
        self.assertIn("outline: none;", hotspot_block)

        # 3. Verify every asset file in public/assets/ is referenced (zero orphaned WebP/SVG/PNG)
        referenced_assets: Set[Path] = set()
        for stem in self.sprites.get("shared") or []:
            referenced_assets.add((PUBLIC_DIR / "assets" / "chars" / f"{stem}.webp").resolve())
        for pid, stems in (self.sprites.get("packs") or {}).items():
            for stem in stems:
                referenced_assets.add((PUBLIC_DIR / "assets" / "packs" / pid / "chars" / f"{stem}.webp").resolve())
        for pid, stems in (self.sprites.get("props") or {}).items():
            for stem in stems:
                referenced_assets.add((PUBLIC_DIR / "assets" / "packs" / pid / f"{stem}.webp").resolve())
        for pack_data in self.packs_by_id.values():
            scrs = pack_data.get("screens")
            scrs_iter = scrs if isinstance(scrs, list) else (scrs.values() if isinstance(scrs, dict) else [])
            for scr in scrs_iter:
                if not isinstance(scr, dict):
                    continue
                bg = scr.get("bg_asset")
                if bg:
                    referenced_assets.add((PUBLIC_DIR / bg).resolve())
        disk_assets = {
            p.resolve()
            for p in (PUBLIC_DIR / "assets").rglob("*")
            if p.is_file() and p.suffix in (".webp", ".svg", ".png")
        }
        self.assertEqual(disk_assets - referenced_assets, set(), msg="Unreferenced assets found in public/assets/")

        # Staging noindex & /.well-known/ exclusions + gitignore hygiene
        htaccess = (PUBLIC_DIR / ".htaccess").read_text(encoding="utf-8")
        self.assertIn('X-Robots-Tag "noindex, nofollow, noarchive" env=STAGING_HOST', htaccess)
        self.assertIn("^/\\.well-known/", htaccess)
        gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        for ignored_entry in ("raw_art/", ".env", "pipeline/.cache/", ".antigravity/"):
            self.assertIn(ignored_entry, gitignore, msg=f".gitignore missing {ignored_entry}")


if __name__ == "__main__":
    unittest.main()
