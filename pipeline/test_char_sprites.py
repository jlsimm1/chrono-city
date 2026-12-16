#!/usr/bin/env python3
"""Unit tests for pipeline/build_char_sprites.py (chroma/solid strip, foot grounding, grid slice)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

PIPELINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE_DIR))

import build_char_sprites  # noqa: E402


def _make_solid_bg_character(
    size: tuple[int, int] = (200, 320),
    bg_color: tuple[int, int, int] = (255, 255, 255),
) -> Image.Image:
    im = Image.new("RGB", size, bg_color)
    draw = ImageDraw.Draw(im)
    # Dark outlined body + interior white sclera/apron (must NOT become transparent!)
    draw.rectangle((60, 100, 140, 260), fill=(40, 110, 180), outline=(26, 22, 37), width=4)
    draw.rectangle((76, 150, 124, 230), fill=(255, 255, 255), outline=(26, 22, 37), width=2)
    draw.ellipse((68, 30, 132, 94), fill=(255, 214, 165), outline=(26, 22, 37), width=4)
    draw.ellipse((84, 52, 96, 64), fill=(255, 255, 255))
    draw.rectangle((66, 260, 92, 290), fill=(26, 22, 37))
    draw.rectangle((108, 260, 134, 290), fill=(26, 22, 37))
    return im


class TestBuildCharSprites(unittest.TestCase):
    def test_strip_background_preserves_interior_whites_and_grounds_128x230(self) -> None:
        raw = _make_solid_bg_character()
        rgba = build_char_sprites.strip_background_to_rgba(raw)
        # Corner background is transparent
        self.assertEqual(rgba.getpixel((0, 0))[3], 0)
        self.assertEqual(rgba.getpixel((199, 319))[3], 0)
        # Interior white apron/eye stays opaque
        self.assertEqual(rgba.getpixel((100, 180))[3], 255)
        self.assertEqual(rgba.getpixel((90, 58))[3], 255)

        grounded = build_char_sprites.fit_and_ground_sprite(rgba)
        self.assertEqual(grounded.size, (128, 230))
        bbox = grounded.getbbox()
        self.assertIsNotNone(bbox)
        # Bottom-foot aligned to y = 222 (target_h 230 - bottom_margin 8)
        self.assertEqual(bbox[3], 222)

    def test_grid_slice_and_manifest_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_dir = tmp / "raw_chars"
            pub_dir = tmp / "public"
            raw_dir.mkdir()
            (pub_dir / "assets" / "chars").mkdir(parents=True)

            # Create a 4x1 green-screen walk sheet
            sheet = Image.new("RGB", (800, 320), (0, 255, 0))
            for i in range(4):
                frame = _make_solid_bg_character((200, 320), bg_color=(0, 255, 0))
                sheet.paste(frame, (i * 200, 0))
            sheet.save(raw_dir / "sam_walk_sheet.png")

            written = build_char_sprites.process_char_sprites(
                in_dir=raw_dir,
                public_dir=pub_dir,
                grid=(4, 1),
                prefix="sam_walk",
            )
            self.assertEqual(len(written), 4)
            for idx in range(1, 5):
                p = pub_dir / "assets" / "chars" / f"sam_walk_{idx}.webp"
                self.assertTrue(p.exists())
                with Image.open(p) as im:
                    self.assertEqual(im.size, (128, 230))
                    self.assertEqual(im.format, "WEBP")
                    self.assertEqual(im.getpixel((0, 0))[3], 0)

            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["shared"],
                ["sam_walk_1", "sam_walk_2", "sam_walk_3", "sam_walk_4"],
            )

    def test_pack_specific_cli_writes_pack_chars_and_updates_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_dir = tmp / "raw_chars"
            pub_dir = tmp / "public"
            raw_dir.mkdir()
            _make_solid_bg_character().save(raw_dir / "ralph_hay_idle.png")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "build_char_sprites.py"),
                    "--in",
                    str(raw_dir),
                    "--public-dir",
                    str(pub_dir),
                    "--pack-id",
                    "us_oh_canton",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out_img = pub_dir / "assets" / "packs" / "us_oh_canton" / "chars" / "ralph_hay_idle.webp"
            self.assertTrue(out_img.exists())
            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertIn("ralph_hay_idle", manifest["packs"].get("us_oh_canton", []))


if __name__ == "__main__":
    unittest.main()
