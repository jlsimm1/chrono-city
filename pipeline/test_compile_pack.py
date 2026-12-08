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

        # Also verify forced --acts 3 on a sparse dossier synthesizes solvable multi-act graph
        pack3, diag3 = compile_pack.compile_and_verify(dossier, acts="3")
        self.assertTrue(diag3["initial_passed"])
        self.assertEqual([a["act_number"] for a in pack3["acts"]], [1, 2, 3])
        ok3, errs3 = compile_pack.verify_pack_solvability(pack3)
        self.assertTrue(ok3, msg=f"Forced 3-act sparse solvability failed: {errs3}")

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

    def test_existing_live_canton_passes_solvability_gate(self) -> None:
        canton_path = REPO_ROOT / "public" / "packs" / "us_oh_canton.json"
        canton = json.loads(canton_path.read_text(encoding="utf-8"))
        ok, errs = compile_pack.verify_pack_solvability(canton)
        self.assertTrue(ok, msg=errs)


if __name__ == "__main__":
    unittest.main()
