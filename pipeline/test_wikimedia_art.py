#!/usr/bin/env python3
"""Unit tests for pipeline/wikimedia_art.py (license gate, crop, offline fallback)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

PIPELINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE_DIR))

import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import verify_graph  # noqa: E402
import wikimedia_art  # noqa: E402


def _make_jpeg_bytes(width: int = 1280, height: int = 720, color: tuple = (72, 118, 168)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class TestWikimediaArt(unittest.TestCase):
    def test_license_allowlist_and_rejections(self) -> None:
        self.assertTrue(wikimedia_art.is_license_allowed("CC BY-SA 4.0"))
        self.assertTrue(wikimedia_art.is_license_allowed("CC-BY 3.0"))
        self.assertTrue(wikimedia_art.is_license_allowed("Public domain"))
        self.assertTrue(wikimedia_art.is_license_allowed("PD-US"))
        self.assertTrue(wikimedia_art.is_license_allowed("CC0"))

        self.assertFalse(wikimedia_art.is_license_allowed("CC BY-NC-SA 4.0"))
        self.assertFalse(wikimedia_art.is_license_allowed("CC BY-ND 4.0"))
        self.assertFalse(wikimedia_art.is_license_allowed("All rights reserved"))
        self.assertFalse(wikimedia_art.is_license_allowed("Fair use"))
        self.assertFalse(wikimedia_art.is_license_allowed(""))

    def test_candidate_selection_filters_portrait_svg_and_unlicensed(self) -> None:
        candidates = [
            {
                "title": "File:City_Logo.svg",
                "url": "https://upload.wikimedia.org/logo.svg",
                "source_url": "https://commons.wikimedia.org/wiki/File:City_Logo.svg",
                "width": 1200,
                "height": 800,
                "mime": "image/svg+xml",
                "license": "Public domain",
            },
            {
                "title": "File:Portrait_Tower.jpg",
                "url": "https://upload.wikimedia.org/portrait.jpg",
                "source_url": "https://commons.wikimedia.org/wiki/File:Portrait_Tower.jpg",
                "width": 800,
                "height": 1200,
                "mime": "image/jpeg",
                "license": "CC BY-SA 4.0",
            },
            {
                "title": "File:Commercial_Plaza.jpg",
                "url": "https://upload.wikimedia.org/nc.jpg",
                "source_url": "https://commons.wikimedia.org/wiki/File:Commercial_Plaza.jpg",
                "width": 1600,
                "height": 900,
                "mime": "image/jpeg",
                "license": "CC BY-NC 4.0",
            },
            {
                "title": "File:Downtown_Landmark.jpg",
                "url": "https://upload.wikimedia.org/valid.jpg",
                "source_url": "https://commons.wikimedia.org/wiki/File:Downtown_Landmark.jpg",
                "width": 1600,
                "height": 900,
                "mime": "image/jpeg",
                "license": "CC BY-SA 4.0",
                "artist": "Jane Doe",
            },
        ]
        best = wikimedia_art.select_best_wikimedia_candidate(candidates)
        self.assertIsNotNone(best)
        self.assertEqual(best["title"], "File:Downtown_Landmark.jpg")

    def test_apply_wikimedia_art_converts_960x430_webp_and_falls_back_cleanly(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            acts="1",
            offline_mock=True,
            mock_profile="rich",
        )
        pack, _ = compile_pack.compile_and_verify(dossier, acts="1")
        sample_jpg = _make_jpeg_bytes(1400, 800)

        call_count = {"api": 0}

        def _mock_http_get(url: str, _timeout: int) -> bytes:
            if "commons.wikimedia.org/w/api.php" in url:
                call_count["api"] += 1
                idx = call_count["api"]
                payload = {
                    "query": {
                        "pages": {
                            str(idx): {
                                "title": f"File:Cleveland_Landmark_{idx}.jpg",
                                "imageinfo": [
                                    {
                                        "url": f"https://upload.wikimedia.org/cle_{idx}.jpg",
                                        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:Cleveland_Landmark_{idx}.jpg",
                                        "width": 1400,
                                        "height": 800,
                                        "mime": "image/jpeg",
                                        "extmetadata": {
                                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                            "Artist": {"value": "<span>Test Photographer</span>"},
                                        },
                                    }
                                ],
                            }
                        }
                    }
                }
                return json.dumps(payload).encode("utf-8")
            return sample_jpg

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pub_dir = tmp / "public"
            cache_dir = tmp / "cache"

            # Live-mocked wikimedia success
            enriched, stats = wikimedia_art.apply_wikimedia_art(
                pack,
                public_dir=pub_dir,
                cache_dir=cache_dir,
                offline=False,
                http_get=_mock_http_get,
            )
            self.assertEqual(stats["plates_written"], 4)
            self.assertEqual(stats["svg_fallbacks"], 0)
            for scr in enriched["screens"]:
                self.assertTrue(scr["bg_asset"].endswith(".webp"))
                out_img = pub_dir / scr["bg_asset"]
                self.assertTrue(out_img.exists())
                with Image.open(out_img) as im:
                    self.assertEqual(im.size, (960, 430))
                    self.assertEqual(im.format, "WEBP")
                self.assertIn("bg_attribution", scr)

            ok, errs = verify_graph.verify_pack_solvability(enriched)
            self.assertTrue(ok, msg=errs)

            # Offline / failing network fallback leaves bg_asset as None cleanly
            fallback_pack, fb_stats = wikimedia_art.apply_wikimedia_art(
                pack,
                public_dir=pub_dir,
                cache_dir=tmp / "cache2",
                offline=True,
            )
            self.assertEqual(fb_stats["plates_written"], 0)
            self.assertEqual(fb_stats["svg_fallbacks"], 4)
            for scr in fallback_pack["screens"]:
                self.assertIsNone(scr["bg_asset"])

    def test_cli_compile_pack_art_wikimedia_offline_fallback(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Pittsburgh",
            state="PA",
            acts="1",
            offline_mock=True,
            mock_profile="rich",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            d_path = tmp / "pittsburgh.json"
            out_path = tmp / "us_pa_pittsburgh.json"
            d_path.write_text(json.dumps(dossier), encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "compile_pack.py"),
                    "--dossier",
                    str(d_path),
                    "--out",
                    str(out_path),
                    "--acts",
                    "1",
                    "--art",
                    "wikimedia",
                    "--art-offline",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            compiled = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(compiled["pack_id"], "us_pa_pittsburgh")
            for scr in compiled["screens"]:
                self.assertIsNone(scr["bg_asset"])


if __name__ == "__main__":
    unittest.main()
