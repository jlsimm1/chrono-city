#!/usr/bin/env python3
"""Unit tests for pipeline/compile_pack.py (deterministic, zero network)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import verify_graph  # noqa: E402


class TestCompilePack(unittest.TestCase):
    def test_rich_offline_mock_compiles_3_acts_and_passes_solvability(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="rich",
        )
        pack, diag = compile_pack.compile_and_verify(dossier, acts="auto")
        self.assertTrue(diag["initial_passed"])
        self.assertFalse(diag["fallback_retry_used"])
        self.assertEqual(pack["schema_version"], 2)
        self.assertEqual(pack["pack_id"], "us_oh_cleveland")
        self.assertEqual([a["act_number"] for a in pack["acts"]], [1, 2, 3])
        self.assertEqual(pack["architectural_theme"], "rust_belt_brick")
        self.assertIn("palette_seed", pack["city_metadata"])
        self.assertGreaterEqual(len(pack["history_cards"]), 10)
        for card in pack["history_cards"]:
            self.assertTrue(card.get("source_url"))
            self.assertTrue(card.get("summary"))

        # Map pins within safe margins & non-overlapping
        nodes = pack["map_nodes"]
        self.assertGreaterEqual(len(nodes), 7)
        for mn in nodes:
            self.assertGreaterEqual(mn["x"], compile_pack.MAP_X_MIN - 1)
            self.assertLessEqual(mn["x"], compile_pack.MAP_X_MAX + 1)
            self.assertGreaterEqual(mn["y"], compile_pack.MAP_Y_MIN - 1)
            self.assertLessEqual(mn["y"], compile_pack.MAP_Y_MAX + 1)
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                dx = abs(nodes[i]["x"] - nodes[j]["x"])
                dy = abs(nodes[i]["y"] - nodes[j]["y"])
                self.assertFalse(dx < 100 and dy < 42, f"Overlap between {nodes[i]['node_id']} and {nodes[j]['node_id']}")

        ok, errs = compile_pack.verify_pack_solvability(pack)
        self.assertTrue(ok, msg=f"Solvability failed: {errs}")

        # Deterministic output across repeated runs
        pack2, _ = compile_pack.compile_and_verify(dossier, acts="auto")
        self.assertEqual(pack, pack2)

    def test_sparse_offline_mock_compiles_1_act_and_passes_solvability(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Mockville",
            state="OH",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="sparse",
        )
        pack, diag = compile_pack.compile_and_verify(dossier, acts="auto")
        self.assertTrue(diag["initial_passed"])
        self.assertEqual([a["act_number"] for a in pack["acts"]], [1])
        self.assertEqual(len(pack["screens"]), 4)
        self.assertGreaterEqual(len(pack["history_cards"]), 5)
        ok, errs = compile_pack.verify_pack_solvability(pack)
        self.assertTrue(ok, msg=f"Sparse solvability failed: {errs}")

        # Also verify forced --acts 2 and --acts 3 on a sparse dossier synthesize solvable multi-act graphs
        pack2, diag2 = compile_pack.compile_and_verify(dossier, acts="2")
        self.assertTrue(diag2["initial_passed"])
        self.assertEqual([a["act_number"] for a in pack2["acts"]], [1, 2])
        ok2, errs2 = verify_graph.verify_pack_solvability(pack2)
        self.assertTrue(ok2, msg=f"Forced 2-act sparse solvability failed: {errs2}")

        pack3, diag3 = compile_pack.compile_and_verify(dossier, acts="3")
        self.assertTrue(diag3["initial_passed"])
        self.assertEqual([a["act_number"] for a in pack3["acts"]], [1, 2, 3])
        ok3, errs3 = verify_graph.verify_pack_solvability(pack3)
        self.assertTrue(ok3, msg=f"Forced 3-act sparse solvability failed: {errs3}")

    def test_osm_map_pin_bounds_clamping_and_walk_box_defaults(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Marietta",
            state="OH",
            country="US",
            acts="2",
            offline_mock=True,
            mock_profile="rich",
        )
        # Inject extreme regional outlier coordinates and coincident pins
        dossier["act1_slots"]["THREATENED_MODERN_LANDMARK"]["lat"] = 48.0
        dossier["act1_slots"]["THREATENED_MODERN_LANDMARK"]["lng"] = -120.0
        dossier["act1_slots"]["FOUNDING_EVENT_NODE"]["lat"] = 10.0
        dossier["act1_slots"]["FOUNDING_EVENT_NODE"]["lng"] = -20.0
        pack, diag = compile_pack.compile_and_verify(dossier, acts="2")
        self.assertTrue(diag["initial_passed"])
        self.assertEqual([a["act_number"] for a in pack["acts"]], [1, 2])
        for scr in pack["screens"]:
            self.assertIn("walk_box", scr)
            wb = scr["walk_box"]
            self.assertLess(wb["minX"], wb["maxX"])
            self.assertLess(wb["minY"], wb["maxY"])
        for mn in pack["map_nodes"]:
            self.assertGreaterEqual(mn["x"], compile_pack.MAP_X_MIN - 1)
            self.assertLessEqual(mn["x"], compile_pack.MAP_X_MAX + 1)
            self.assertGreaterEqual(mn["y"], compile_pack.MAP_Y_MIN - 1)
            self.assertLessEqual(mn["y"], compile_pack.MAP_Y_MAX + 1)

    def test_citation_enforcement_rejects_missing_source_url(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            acts="1",
            offline_mock=True,
            mock_profile="rich",
        )
        pack = compile_pack.compile_dossier_to_pack(dossier, acts="1")
        pack["history_cards"][0]["source_url"] = ""
        ok, errs = verify_graph.verify_pack_solvability(pack)
        self.assertFalse(ok)
        self.assertTrue(any("citation URL" in e for e in errs))

    def test_solvability_gate_rejects_broken_graph_and_triggers_fallback_retry(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Mockville",
            state="OH",
            country="US",
            acts="1",
            offline_mock=True,
            mock_profile="sparse",
        )
        broken_pack = compile_pack.compile_dossier_to_pack(dossier, acts="1")
        # Break solvability: remove exit to present_alley & drop item_quarter
        broken_pack["screens"][0]["exits"] = []
        del broken_pack["items"]["item_quarter"]
        ok, errs = compile_pack.verify_pack_solvability(broken_pack)
        self.assertFalse(ok)
        self.assertTrue(any("Unreachable screens" in e or "item_quarter" in e for e in errs))

        # Automated retry in compile_and_verify recovers using deterministic slot templates
        real_compile = compile_pack.compile_dossier_to_pack
        calls = {"n": 0}

        def _flaky_first_compile(d: dict, acts: str = "auto") -> dict:
            calls["n"] += 1
            if calls["n"] == 1:
                return broken_pack
            return real_compile(d, acts=acts)

        with mock.patch("compile_pack.compile_dossier_to_pack", side_effect=_flaky_first_compile):
            recovered_pack, diag = compile_pack.compile_and_verify(dossier, acts="1")

        self.assertFalse(diag["initial_passed"])
        self.assertTrue(diag["fallback_retry_used"])
        self.assertEqual(diag["final_errors"], [])
        ok_rec, errs_rec = compile_pack.verify_pack_solvability(recovered_pack)
        self.assertTrue(ok_rec, msg=errs_rec)

    def test_cli_compile_and_register_manifest_in_tempdir(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            acts="auto",
            offline_mock=True,
            mock_profile="rich",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            d_path = tmp / "dossier.json"
            out_path = tmp / "us_oh_cleveland.json"
            manifest_path = tmp / "manifest.json"
            d_path.write_text(json.dumps(dossier), encoding="utf-8")
            manifest_path.write_text(
                json.dumps({"default_pack": "us_oh_canton", "packs": [{"pack_id": "us_oh_canton", "label": "Canton", "file": "packs/us_oh_canton.json"}]}),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "compile_pack.py"),
                    "--dossier",
                    str(d_path),
                    "--out",
                    str(out_path),
                    "--acts",
                    "auto",
                    "--register-manifest",
                    "--manifest",
                    str(manifest_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_path.exists())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["default_pack"], "us_oh_canton")
            ids = [p["pack_id"] for p in manifest["packs"]]
            self.assertIn("us_oh_canton", ids)
            self.assertIn("us_oh_cleveland", ids)

    def test_live_city_packs_pass_solvability_gate(self) -> None:
        for pack_file, expected_acts in (
            ("us_oh_canton.json", [1, 2, 3]),
            ("us_oh_cleveland.json", [1, 2, 3]),
            ("us_oh_columbus.json", [1, 2, 3]),
            ("us_pa_pittsburgh.json", [1, 2, 3]),
            ("us_oh_marietta.json", [1, 2]),
            ("us_oh_north_canton.json", [1]),
        ):
            p = REPO_ROOT / "public" / "packs" / pack_file
            self.assertTrue(p.exists(), msg=f"Missing pack {p}")
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual([a["act_number"] for a in data["acts"]], expected_acts, msg=pack_file)
            ok, errs = verify_graph.verify_pack_solvability(data)
            self.assertTrue(ok, msg=f"{pack_file} failed solvability: {errs}")

        akron_path = REPO_ROOT / "public" / "packs" / "us_oh_akron.json"
        akron = json.loads(akron_path.read_text(encoding="utf-8"))
        ok_akron, errs_akron = verify_graph.verify_pack_solvability(akron)
        self.assertTrue(ok_akron, msg=f"us_oh_akron.json failed: {errs_akron}")

    def test_compiled_act2_act3_use_declarative_sprites_and_comedy_gate(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="rich",
        )
        pack, diag = compile_pack.compile_and_verify(dossier, acts="auto", apply_comedy=True)
        self.assertIsNotNone(diag["comedy_stats"])
        self.assertEqual(diag["comedy_stats"]["fallbacks_triggered"], 0)
        self.assertGreater(diag["comedy_stats"]["lines_polished"], 0)

        expansion_screens = [
            s for s in pack["screens"] if s["screen_id"].startswith(("act2_", "act3_"))
        ]
        self.assertGreaterEqual(len(expansion_screens), 6)
        for scr in expansion_screens:
            for ent in scr.get("entities") or []:
                self.assertTrue(
                    ent.get("sprite_kind"),
                    msg=f"Expansion entity {ent['entity_id']} missing declarative sprite_kind",
                )
                self.assertNotIn("prop_", str(ent.get("sprite") or ""))

    def test_compiled_offline_art_produces_zero_404_assets(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Oberlin",
            state="OH",
            country="US",
            acts="2",
            offline_mock=True,
            mock_profile="rich",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            pub_dir = Path(tmpdir) / "public"
            pack, diag = compile_pack.compile_and_verify(
                dossier,
                acts="2",
                art_mode="wikimedia",
                art_offline=True,
                public_dir=pub_dir,
            )
            self.assertIsNotNone(diag["art_stats"])
            for scr in pack["screens"]:
                bg = scr.get("bg_asset")
                if bg:
                    self.assertTrue((pub_dir / bg).is_file(), msg=f"Missing compiled bg_asset {bg}")
            ok, errs = verify_graph.verify_pack_solvability(pack)
            self.assertTrue(ok, msg=errs)

    def test_cross_pack_zero_404_assets_and_non_canton_svg_fallback_isolation(self) -> None:
        public_dir = REPO_ROOT / "public"
        manifest = json.loads((public_dir / "packs" / "manifest.json").read_text(encoding="utf-8"))
        sprites = json.loads((public_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))

        for entry in manifest["packs"]:
            pid = entry["pack_id"]
            pack_path = public_dir / entry["file"]
            self.assertTrue(pack_path.is_file(), msg=f"Missing pack file {pack_path}")
            pack_data = json.loads(pack_path.read_text(encoding="utf-8"))
            screens = pack_data.get("screens")
            if isinstance(screens, list):
                for scr in screens:
                    bg = scr.get("bg_asset")
                    if bg:
                        self.assertTrue(
                            (public_dir / bg).is_file(),
                            msg=f"{pid}/{scr['screen_id']} missing bg_asset {bg}",
                        )
            if pid != "us_oh_canton":
                self.assertEqual(
                    sprites.get("props", {}).get(pid, []),
                    [],
                    msg=f"Non-Canton pack {pid} should fall back to SVG instead of referencing Canton props",
                )

        for stem in sprites.get("shared") or []:
            self.assertTrue((public_dir / "assets" / "chars" / f"{stem}.webp").is_file())
        for pid, stems in (sprites.get("packs") or {}).items():
            for stem in stems:
                self.assertTrue((public_dir / "assets" / "packs" / pid / "chars" / f"{stem}.webp").is_file())
        for pid, stems in (sprites.get("props") or {}).items():
            for stem in stems:
                self.assertTrue((public_dir / "assets" / "packs" / pid / f"{stem}.webp").is_file())

        engine_js = (public_dir / "engine.js").read_text(encoding="utf-8")
        self.assertIn("if (ent.sprite_kind)", engine_js)
        self.assertIn("renderDeclarativeEntitySprite(ent)", engine_js)
        self.assertIn("if (!propUrl) {\n      return fallbackSvg;", engine_js.replace("\r\n", "\n"))
        for prop_stem in (
            "prop_spangler_vacuum",
            "prop_kilgen_organ",
            "prop_georges_jukebox",
            "prop_hof_bust_glitched",
            "prop_hof_bust_restored",
        ):
            self.assertIn(prop_stem, engine_js)
            self.assertIn(prop_stem, sprites.get("props", {}).get("us_oh_canton", []))


if __name__ == "__main__":
    unittest.main()
