#!/usr/bin/env python3
"""
Regression tests for Chrono-City Beta Readiness, Multi-City Launcher,
Pack Metadata, Citations, Graph Solvability, and Scout Staging SEO/noindex.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent
PUBLIC_DIR = REPO_ROOT / "public"
PACKS_DIR = PUBLIC_DIR / "packs"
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
)

ALLOWED_THEMES = frozenset(
    {
        "rust_belt_brick",
        "riverfront",
        "prairie_town",
        "coastal",
        "prairie_courthouse",
        "coastal_harbor",
        "mountain_rail",
    }
)


class TestBetaReadinessAndScoutSeo(unittest.TestCase):
    def test_manifest_registers_all_7_packs_with_canton_default(self) -> None:
        manifest = json.loads((PACKS_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("default_pack"), "us_oh_canton")
        entries = manifest.get("packs") or []
        by_id = {p["pack_id"]: p for p in entries}
        for pid in EXPECTED_PACK_IDS:
            self.assertIn(pid, by_id, msg=f"{pid} missing from manifest.json")
            pack_path = PUBLIC_DIR / by_id[pid]["file"]
            self.assertTrue(pack_path.exists(), msg=f"Missing pack file {pack_path}")

    def test_all_registered_packs_metadata_citations_assets_and_solvability(self) -> None:
        manifest = json.loads((PACKS_DIR / "manifest.json").read_text(encoding="utf-8"))
        for entry in manifest["packs"]:
            pid = entry["pack_id"]
            data = json.loads((PUBLIC_DIR / entry["file"]).read_text(encoding="utf-8"))
            self.assertEqual(data.get("pack_id"), pid)

            # City metadata checks
            meta = data.get("city_metadata") or {}
            for key in (
                "city_name",
                "state_region",
                "act_title",
                "coordinates",
                "eras",
                "time_machine_core",
                "threatened_modern_landmark",
                "anchor_item_name",
            ):
                self.assertIn(key, meta, msg=f"{pid} missing city_metadata.{key}")
            coords = meta["coordinates"]
            self.assertIsInstance(coords.get("lat"), (int, float))
            self.assertIsInstance(coords.get("lng"), (int, float))

            # Graph solvability check
            ok, errs = verify_graph.verify_pack_solvability(data)
            self.assertTrue(ok, msg=f"{pid} failed solvability: {errs}")

            # Schema v2 pack checks: themes, walk_box, 960x430 WebP plates, cited history_cards
            if data.get("schema_version") == 2:
                if pid != "us_oh_canton":
                    theme = data.get("architectural_theme") or meta.get("architectural_theme")
                    self.assertIn(theme, ALLOWED_THEMES, msg=f"{pid} invalid theme {theme}")
                    self.assertIsInstance(meta.get("palette_seed") or data.get("palette_seed"), dict)

                for scr in data.get("screens") or []:
                    wb = scr.get("walk_box")
                    if pid != "us_oh_canton":
                        self.assertIsInstance(wb, dict, msg=f"{pid}/{scr['screen_id']} missing walk_box")
                    if isinstance(wb, dict):
                        self.assertLess(wb["minX"], wb["maxX"])
                        self.assertLess(wb["minY"], wb["maxY"])
                    bg = scr.get("bg_asset")
                    if bg:
                        bg_path = PUBLIC_DIR / bg
                        self.assertTrue(bg_path.exists(), msg=f"{pid} missing plate {bg_path}")
                        if bg_path.suffix.lower() == ".svg":
                            import svg_art_pass
                            ok_svg, _, svg_reasons = svg_art_pass.sanitize_and_validate_svg(
                                bg_path.read_text(encoding="utf-8")
                            )
                            self.assertTrue(ok_svg, msg=f"{bg_path} failed SVG validation: {svg_reasons}")
                        else:
                            with Image.open(bg_path) as im:
                                self.assertEqual(im.size, (960, 430), msg=f"{bg_path} wrong size")
                                self.assertEqual(im.format, "WEBP", msg=f"{bg_path} wrong format")

                cards = data.get("history_cards") or []
                self.assertGreaterEqual(len(cards), 5, msg=f"{pid} too few history_cards")
                for card in cards:
                    for ckey in ("card_id", "title", "landmark", "summary", "fun_fact", "unlock_flag"):
                        self.assertTrue(card.get(ckey), msg=f"{pid} card missing {ckey}")
                    if pid != "us_oh_canton":
                        src_url = str(card.get("source_url") or "")
                        self.assertRegex(src_url, r"^https?://", msg=f"{pid} card {card['card_id']} missing citation URL")

    def test_canton_flagship_has_all_18_plates_and_3_acts(self) -> None:
        canton = json.loads((PACKS_DIR / "us_oh_canton.json").read_text(encoding="utf-8"))
        self.assertEqual([a["act_number"] for a in canton["acts"]], [1, 2, 3])
        self.assertEqual(len(canton["screens"]), 18)
        for scr in canton["screens"]:
            self.assertTrue(scr.get("bg_asset"), msg=f"Canton {scr['screen_id']} missing bg_asset")
            self.assertTrue((PUBLIC_DIR / scr["bg_asset"]).exists())

    def test_scout_staging_noindex_and_seo_metadata_and_jsonld(self) -> None:
        htaccess = (PUBLIC_DIR / ".htaccess").read_text(encoding="utf-8")
        self.assertIn("STAGING_HOST", htaccess)
        self.assertIn("jeffhub\\.net", htaccess)
        self.assertIn("^/\\.well-known/", htaccess)
        self.assertIn("acme-challenge", htaccess)
        self.assertIn("pki-validation", htaccess)
        self.assertIn('X-Robots-Tag "noindex, nofollow, noarchive" env=STAGING_HOST', htaccess)

        robots = (PUBLIC_DIR / "robots.txt").read_text(encoding="utf-8")
        self.assertIn("User-agent: *", robots)
        self.assertIn("Disallow: /", robots)

        html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex, nofollow" />', html)
        self.assertIn('<meta name="description"', html)
        self.assertIn('<link id="canonical-link" rel="canonical" href="https://canton.jeffhub.net/" />', html)
        self.assertIn('<h1 id="brand-title" class="brand-title">CHRONO-CITY</h1>', html)
        self.assertIn('id="city-launcher-modal"', html)

        # Validate embedded VideoGame & BreadcrumbList JSON-LD blocks
        game_match = re.search(
            r'<script id="jsonld-videogame" type="application/ld\+json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(game_match, msg="Missing jsonld-videogame block")
        game_ld = json.loads(game_match.group(1))
        self.assertEqual(game_ld.get("@type"), "VideoGame")
        self.assertEqual(game_ld.get("url"), "https://canton.jeffhub.net/")

        crumb_match = re.search(
            r'<script id="jsonld-breadcrumb" type="application/ld\+json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(crumb_match, msg="Missing jsonld-breadcrumb block")
        crumb_ld = json.loads(crumb_match.group(1))
        self.assertEqual(crumb_ld.get("@type"), "BreadcrumbList")
        self.assertGreaterEqual(len(crumb_ld.get("itemListElement") or []), 2)

        # Validate sitemap.xml covers / and every pack in manifest.json
        tree = ET.parse(PUBLIC_DIR / "sitemap.xml")
        locs = {
            el.text
            for el in tree.getroot().iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
        }
        self.assertIn("https://canton.jeffhub.net/", locs)
        for pid in EXPECTED_PACK_IDS:
            self.assertIn(f"https://canton.jeffhub.net/?pack={pid}", locs)

    def test_engine_supports_all_4_svg_themes_and_all_7_launcher_packs(self) -> None:
        html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
        js = (PUBLIC_DIR / "engine.js").read_text(encoding="utf-8")
        for theme in ("rust_belt_brick", "riverfront", "prairie_town", "coastal"):
            self.assertIn(f"{theme}:", js)
        for pid in EXPECTED_PACK_IDS:
            self.assertIn(f"{pid}:", js)
        self.assertIn("updateSeoMetadata", js)
        self.assertIn('id="beta-modal"', html)
        self.assertIn('id="btn-beta"', html)
        for fn_name in (
            "buildBetaReportPayload",
            "sanitizeBetaText",
            "closeAllModals",
            "resolveCharSpriteUrl",
            "resolvePackPropUrl",
            "renderCroquetEmblemSvg",
            "syncTalkingSpeaker",
            "scheduleNextBlinkLoop",
            "getEraNpcArchetypeOpts",
        ):
            self.assertIn(fn_name, js)
        self.assertIn("prop_croquet_glitch", js)
        self.assertIn("croquet_dome_glitch", js)
        self.assertIn("parsedSprites.props", js)
        self.assertIn("parsedSprites.scales", js)
        self.assertIn("PRO CROQUET", js)
        glitch_block = js.split("function renderHallOfFameDomeGlitch()", 1)[1].split("function renderScene()", 1)[0]
        self.assertNotIn("stroke-dasharray", glitch_block)
        self.assertIn("walk-4", js)
        self.assertTrue((PUBLIC_DIR / "assets" / "chars" / ".gitkeep").exists())
        self.assertTrue((PUBLIC_DIR / "assets" / "chars" / "README.txt").exists())
        for prop_stem in (
            "prop_chrono_booth",
            "prop_timken_kiosk",
            "prop_buckeye_tree",
            "prop_croquet_glitch",
            "prop_hupmobile_broken",
            "prop_hupmobile_repaired",
            "prop_diebold_safe_locked",
            "prop_diebold_safe_open",
            "prop_spangler_vacuum",
            "prop_kilgen_organ",
            "prop_georges_jukebox",
            "prop_hof_bust_glitched",
            "prop_hof_bust_restored",
            "prop_handcart_broken",
            "prop_handcart_repaired",
            "prop_carnation_fence",
            "prop_watchmaker_bench",
            "prop_chrono_pedestal",
        ):
            self.assertTrue((PUBLIC_DIR / "assets" / "packs" / "us_oh_canton" / f"{prop_stem}.webp").exists())
        sprites_manifest = json.loads((PUBLIC_DIR / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
        self.assertIn("shared", sprites_manifest)
        self.assertIn("packs", sprites_manifest)
        for char_stem in (
            "sam_idle",
            "sam_talk",
        ):
            self.assertIn(char_stem, sprites_manifest.get("shared", []))
        for char_stem in (
            "tour_guide_idle",
            "tour_guide_talk",
            "mechanic_idle",
            "mechanic_talk",
            "npc_benders_bartender_idle",
            "npc_benders_bartender_talk",
            "parks_worker_idle",
            "parks_worker_talk",
            "act2_rotunda_ranger_idle",
            "act2_rotunda_ranger_talk",
            "act3_curator_1963_idle",
            "act3_curator_1963_talk",
            "act3_future_docent_idle",
            "act3_future_docent_talk",
            "act2_stagehand_idle",
            "act2_stagehand_talk",
            "act2_mason_idle",
            "act2_mason_talk",
            "act3_watchmaker_idle",
            "act3_watchmaker_talk",
            "act3_concierge_desk_idle",
            "act3_concierge_desk_talk",
            "act3_arts_bartender_idle",
            "act3_arts_bartender_talk",
        ):
            self.assertIn(char_stem, sprites_manifest.get("packs", {}).get("us_oh_canton", []))
        for prop_stem in (
            "prop_chrono_booth",
            "prop_timken_kiosk",
            "prop_buckeye_tree",
            "prop_croquet_glitch",
            "prop_hupmobile_broken",
            "prop_hupmobile_repaired",
            "prop_diebold_safe_locked",
            "prop_diebold_safe_open",
            "prop_spangler_vacuum",
            "prop_kilgen_organ",
            "prop_georges_jukebox",
            "prop_hof_bust_glitched",
            "prop_hof_bust_restored",
            "prop_handcart_broken",
            "prop_handcart_repaired",
            "prop_carnation_fence",
            "prop_watchmaker_bench",
            "prop_chrono_pedestal",
        ):
            self.assertIn(prop_stem, sprites_manifest.get("props", {}).get("us_oh_canton", []))

    def test_smart_toggle_separated_large_stage_and_no_hover_glow(self) -> None:
        html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
        css = (PUBLIC_DIR / "styles.css").read_text(encoding="utf-8")
        js = (PUBLIC_DIR / "engine.js").read_text(encoding="utf-8")

        self.assertIn('id="btn-smart-toggle"', html)
        self.assertIn('aria-pressed="true"', html)
        verb_grid_section = html.split('id="verb-grid"', 1)[1].split("</div>", 1)[0]
        self.assertNotIn('data-verb="smart"', verb_grid_section)
        self.assertIn("setSmartMode", js)

        self.assertIn("aspect-ratio: 960 / 430", css)
        self.assertNotIn("max-width: 1060px", css)
        self.assertNotIn(".sprite-entity.hovered", css)
        self.assertNotIn(".classList.add('hovered')", js)


if __name__ == "__main__":
    unittest.main()
