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

    def test_offcenter_gutter_slicing_and_double_ext_sheet_routing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_dir = tmp / "raw_chars"
            pub_dir = tmp / "public"
            raw_dir.mkdir()

            # Build an off-center 2x1 transparent sheet where pose 2 reaches left of center
            sheet = Image.new("RGBA", (600, 320), (0, 0, 0, 0))
            draw = ImageDraw.Draw(sheet)
            # Pose 1 shifted left (x=40..180)
            draw.rectangle((60, 40, 160, 290), fill=(180, 140, 90, 255))
            # Pose 2 extends left past x=300 (x=250..500) -> midpoint gutter is around x=215
            draw.rectangle((340, 40, 460, 290), fill=(180, 140, 90, 255))
            draw.rectangle((250, 120, 350, 145), fill=(255, 214, 165, 255))
            sheet.save(raw_dir / "npc_spangler_sheet.png.webp", "WEBP")

            written = build_char_sprites.process_char_sprites(in_dir=raw_dir, public_dir=pub_dir)
            self.assertEqual(len(written), 2)
            idle_path = pub_dir / "assets" / "packs" / "us_oh_canton" / "chars" / "act2_spangler_idle.webp"
            talk_path = pub_dir / "assets" / "packs" / "us_oh_canton" / "chars" / "act2_spangler_talk.webp"
            self.assertTrue(idle_path.exists())
            self.assertTrue(talk_path.exists())
            with Image.open(talk_path) as talk_im:
                self.assertEqual(talk_im.size, (128, 230))
                # Extended left arm should remain intact in talk frame (not cut off at x=300)
                bbox = talk_im.getbbox()
                self.assertIsNotNone(bbox)
                self.assertGreater(bbox[2] - bbox[0], 70)

            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertIn("act2_spangler_idle", manifest["packs"]["us_oh_canton"])
            self.assertIn("act2_spangler_talk", manifest["packs"]["us_oh_canton"])

    def test_sam_poses_sheet_uses_frames_1_and_2_of_3_for_idle_and_talk(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_dir = tmp / "raw_chars"
            pub_dir = tmp / "public"
            raw_dir.mkdir()

            sheet = Image.new("RGBA", (900, 320), (0, 0, 0, 0))
            colors = [(40, 140, 200, 255), (220, 90, 90, 255), (90, 200, 90, 255)]
            draw = ImageDraw.Draw(sheet)
            for idx, col in enumerate(colors):
                x0 = idx * 300 + 80
                draw.rectangle((x0, 40, x0 + 120, 290), fill=col)
            sheet.save(raw_dir / "sam_poses_sheet.png", "PNG")

            written = build_char_sprites.process_char_sprites(in_dir=raw_dir, public_dir=pub_dir)
            self.assertEqual(len(written), 2)
            idle_path = pub_dir / "assets" / "chars" / "sam_idle.webp"
            talk_path = pub_dir / "assets" / "chars" / "sam_talk.webp"
            self.assertTrue(idle_path.exists())
            self.assertTrue(talk_path.exists())
            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["shared"], ["sam_idle", "sam_talk"])

    def test_process_pack_prop_trims_resizes_and_registers_props_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_prop = tmp / "prop_croquet_glitch.png"
            pub_dir = tmp / "public"
            dest = pub_dir / "assets" / "packs" / "us_oh_canton" / "prop_croquet_glitch.webp"

            # Solid white exterior around an outlined white ellipse dome (preserve interior white + transparent corners!)
            im = Image.new("RGB", (720, 560), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            draw.ellipse((100, 80, 620, 480), fill=(255, 255, 255), outline=(26, 22, 37), width=6)
            im.save(raw_prop)

            out = build_char_sprites.process_pack_prop(raw_prop, dest, target_width=360, public_dir=pub_dir)
            self.assertTrue(out.exists())
            with Image.open(out) as prop_im:
                self.assertEqual(prop_im.size[0], 360)
                self.assertEqual(prop_im.format, "WEBP")
                self.assertEqual(prop_im.getpixel((0, 0))[3], 0)
                self.assertEqual(prop_im.getpixel((180, 140))[3], 255)

            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("props", {}).get("us_oh_canton"), ["prop_croquet_glitch"])

    def test_multi_state_prop_pair_and_sheet_preserve_uniform_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pub_dir = tmp / "public"
            pack_dir = pub_dir / "assets" / "packs" / "us_oh_canton"

            p1 = tmp / "broken.png"
            p2 = tmp / "repaired.png"
            im1 = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
            im2 = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
            ImageDraw.Draw(im1).rectangle((50, 20, 350, 280), fill=(40, 110, 90, 255))
            ImageDraw.Draw(im2).rectangle((50, 60, 350, 280), fill=(40, 110, 90, 255))
            im1.save(p1)
            im2.save(p2)

            out_pair = build_char_sprites.process_pack_prop_pair(
                [p1, p2],
                [pack_dir / "prop_hupmobile_broken.webp", pack_dir / "prop_hupmobile_repaired.webp"],
                target_width=440,
                public_dir=pub_dir,
            )
            with Image.open(out_pair[0]) as a, Image.open(out_pair[1]) as b:
                self.assertEqual(a.size, b.size)
                self.assertEqual(a.size[0], 440)

            sheet = Image.new("RGBA", (600, 300), (0, 0, 0, 0))
            d = ImageDraw.Draw(sheet)
            d.rectangle((50, 40, 230, 270), fill=(60, 90, 80, 255))
            d.rectangle((360, 40, 560, 270), fill=(60, 90, 80, 255))
            sheet_p = tmp / "safe_sheet.png"
            sheet.save(sheet_p)

            out_sheet = build_char_sprites.process_pack_prop_sheet(
                sheet_p,
                [pack_dir / "prop_diebold_safe_locked.webp", pack_dir / "prop_diebold_safe_open.webp"],
                cols=2,
                target_width=220,
                public_dir=pub_dir,
            )
            with Image.open(out_sheet[0]) as s1, Image.open(out_sheet[1]) as s2:
                self.assertEqual(s1.size, s2.size)
                self.assertEqual(s1.size[0], 220)
                self.assertEqual(s1.getbbox()[3], s2.getbbox()[3])

    def test_sam_walk_fallback_when_sam_poses_sheet_is_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            raw_dir = tmp / "raw_chars"
            pub_dir = tmp / "public"
            raw_dir.mkdir()

            sheet = Image.new("RGBA", (800, 320), (0, 255, 0))
            for i in range(4):
                frame = _make_solid_bg_character((200, 320), bg_color=(0, 255, 0))
                sheet.paste(frame, (i * 200, 0))
            sheet.save(raw_dir / "sam_walk_sheet.png", "PNG")

            written = build_char_sprites.process_char_sprites(in_dir=raw_dir, public_dir=pub_dir)
            self.assertEqual(len(written), 5)
            for stem in ("sam_idle", "sam_walk_1", "sam_walk_2", "sam_walk_3", "sam_walk_4"):
                p = pub_dir / "assets" / "chars" / f"{stem}.webp"
                self.assertTrue(p.is_file(), msg=f"Missing {stem}.webp")
                with Image.open(p) as im:
                    self.assertEqual(im.size, (128, 230))
                    self.assertEqual(im.format, "WEBP")
            self.assertFalse((pub_dir / "assets" / "chars" / "sam_talk.webp").exists())

            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertEqual(
                manifest["shared"],
                ["sam_idle", "sam_walk_1", "sam_walk_2", "sam_walk_3", "sam_walk_4"],
            )
            self.assertNotIn("sam_talk", manifest["shared"])

    def test_missing_raw_dir_writes_clean_empty_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pub_dir = tmp / "public"
            written = build_char_sprites.process_char_sprites(
                in_dir=tmp / "does_not_exist",
                public_dir=pub_dir,
            )
            self.assertEqual(written, [])
            manifest = json.loads((pub_dir / "assets" / "chars" / "sprites.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("shared"), [])
            self.assertEqual(manifest.get("packs"), {})

    def test_clear_enclosed_pockets_removes_lower_arm_ring_gaps_preserves_face_whites(self) -> None:
        raw = Image.new("RGB", (200, 320), (255, 255, 255))
        draw = ImageDraw.Draw(raw)
        # Upper head/eye white (y < 0.40 * 320 = 128) must stay opaque
        draw.ellipse((68, 28, 132, 92), fill=(255, 214, 165), outline=(26, 22, 37), width=4)
        draw.ellipse((84, 52, 98, 66), fill=(255, 255, 255), outline=(26, 22, 37), width=2)
        # Torso + bent arm loop enclosing a pure-white pocket at y=160..210 (> 0.40 * 320)
        draw.rectangle((60, 100, 140, 260), fill=(40, 110, 180), outline=(26, 22, 37), width=4)
        draw.rectangle((36, 130, 62, 225), fill=(40, 110, 180), outline=(26, 22, 37), width=4)
        draw.rectangle((46, 155, 58, 200), fill=(255, 255, 255))

        rgba = build_char_sprites.strip_background_to_rgba(raw, clear_enclosed_pockets=True)
        self.assertEqual(rgba.getpixel((91, 59))[3], 255)
        self.assertEqual(rgba.getpixel((52, 178))[3], 0)


if __name__ == "__main__":
    unittest.main()
