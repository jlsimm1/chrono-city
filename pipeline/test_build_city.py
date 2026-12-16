#!/usr/bin/env python3
"""Unit tests for pipeline/build_city.py (end-to-end orchestration & auto-retry)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PIPELINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE_DIR))

import build_city  # noqa: E402
import compile_pack  # noqa: E402
import verify_graph  # noqa: E402


class TestBuildCity(unittest.TestCase):
    def test_end_to_end_offline_build_and_manifest_registration(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dossier_out = tmp / "dossiers" / "us_oh_toledo.json"
            pack_out = tmp / "public" / "packs" / "us_oh_toledo.json"
            manifest_path = tmp / "public" / "packs" / "manifest.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(
                json.dumps(
                    {
                        "default_pack": "us_oh_canton",
                        "packs": [
                            {
                                "pack_id": "us_oh_canton",
                                "label": "Canton, Ohio — Act 1: Kickoff at Auto Row",
                                "file": "packs/us_oh_canton.json",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            dossier, pack, diag = build_city.build_city_pack(
                city="Toledo",
                state="OH",
                acts="auto",
                dossier_out=dossier_out,
                pack_out=pack_out,
                manifest_path=manifest_path,
                public_dir=tmp / "public",
                offline_mock=True,
                mock_profile="rich",
            )

            self.assertTrue(dossier_out.exists())
            self.assertTrue(pack_out.exists())
            self.assertEqual(pack["pack_id"], "us_oh_toledo")
            self.assertEqual(dossier["pack_id"], "us_oh_toledo")
            self.assertFalse(diag["fallback_retry_used"])
            self.assertIsNotNone(diag["comedy_stats"])
            self.assertGreater(diag["comedy_stats"]["lines_polished"], 0)

            ok, errs = verify_graph.verify_pack_solvability(pack)
            self.assertTrue(ok, msg=errs)

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["default_pack"], "us_oh_canton")
            ids = [p["pack_id"] for p in manifest["packs"]]
            self.assertIn("us_oh_canton", ids)
            self.assertIn("us_oh_toledo", ids)

    def test_auto_retry_recovers_when_initial_graph_check_fails(self) -> None:
        real_compile = compile_pack.compile_dossier_to_pack
        calls = {"n": 0}

        def _broken_then_valid(d: dict, acts: str = "auto") -> dict:
            calls["n"] += 1
            p = real_compile(d, acts=acts)
            if calls["n"] == 1:
                p["screens"][0]["exits"] = []
                del p["items"]["item_quarter"]
            return p

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            with mock.patch("compile_pack.compile_dossier_to_pack", side_effect=_broken_then_valid):
                _dossier, pack, diag = build_city.build_city_pack(
                    city="Oberlin",
                    state="OH",
                    acts="1",
                    dossier_out=tmp / "oberlin_dossier.json",
                    pack_out=tmp / "oberlin_pack.json",
                    register_manifest=False,
                    offline_mock=True,
                    mock_profile="sparse",
                )

            self.assertEqual(calls["n"], 2)
            self.assertTrue(diag["fallback_retry_used"])
            self.assertFalse(diag["initial_passed"])
            ok, errs = verify_graph.verify_pack_solvability(pack)
            self.assertTrue(ok, msg=errs)

    def test_protects_canton_and_akron_from_accidental_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            with self.assertRaises(RuntimeError):
                build_city.build_city_pack(
                    city="Canton",
                    state="OH",
                    acts="1",
                    dossier_out=tmp / "canton.json",
                    pack_out=tmp / "canton_pack.json",
                    register_manifest=False,
                    offline_mock=True,
                )

    def test_cli_offline_mock_builds_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dossier_out = tmp / "dossier.json"
            pack_out = tmp / "pack.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "build_city.py"),
                    "--city",
                    "Oberlin",
                    "--state",
                    "OH",
                    "--acts",
                    "1",
                    "--dossier-out",
                    str(dossier_out),
                    "--out",
                    str(pack_out),
                    "--no-register-manifest",
                    "--offline-mock",
                    "--art",
                    "wikimedia",
                    "--art-offline",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("[OK] Built us_oh_oberlin", proc.stdout)
            built = json.loads(pack_out.read_text(encoding="utf-8"))
            self.assertEqual(built["pack_id"], "us_oh_oberlin")
            ok, errs = verify_graph.verify_pack_solvability(built)
            self.assertTrue(ok, msg=errs)


if __name__ == "__main__":
    unittest.main()
