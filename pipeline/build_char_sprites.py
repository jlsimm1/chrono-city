#!/usr/bin/env python3
"""
Chrono-City Transparent Character Sprite Pipeline (`build_char_sprites.py`)
===========================================================================
Ingests raw character illustrations from `raw_art/chars/` (single poses or
multi-frame grid sheets), strips solid/chroma backgrounds with border flood-fill
+ anti-aliased edge defringing (preserving interior highlights/whites), trims and
bottom-foot-aligns onto a `128x230` (@2x) transparent WebP canvas (`quality=88`),
and updates `public/assets/chars/sprites.json` so `engine.js` hot-swaps sprites
with zero 404 console errors.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import deque
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = REPO_ROOT / "raw_art" / "chars"
DEFAULT_PUBLIC_DIR = REPO_ROOT / "public"
SPRITE_CANVAS_SIZE = (128, 230)
SPRITE_WEBP_QUALITY = 88
SUPPORTED_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})


def _sample_border_key_color(rgb_img: Image.Image) -> Tuple[int, int, int]:
    """Estimate the solid/chroma backdrop color from the four image corners."""
    w, h = rgb_img.size
    px = rgb_img.load()
    corners = [
        px[0, 0],
        px[max(0, w - 1), 0],
        px[0, max(0, h - 1)],
        px[max(0, w - 1), max(0, h - 1)],
    ]
    r = round(sum(c[0] for c in corners) / 4.0)
    g = round(sum(c[1] for c in corners) / 4.0)
    b = round(sum(c[2] for c in corners) / 4.0)
    return (r, g, b)


def _color_dist(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def strip_background_to_rgba(
    im: Image.Image,
    tolerance: float = 34.0,
    feather: float = 16.0,
) -> Image.Image:
    """
    Remove solid/chroma background connected to image borders using flood-fill +
    anti-aliased edge defringing, preserving interior white eyes/aprons/collars.
    If the input already carries meaningful transparency, preserves alpha and
    applies subtle edge cleanup.
    """
    rgba = im.convert("RGBA")
    w, h = rgba.size
    alpha_extrema = rgba.getchannel("A").getextrema()
    if alpha_extrema[0] < 245:
        return rgba

    rgb = rgba.convert("RGB")
    key = _sample_border_key_color(rgb)
    rgb_px = rgb.load()
    out_px = rgba.load()

    soft_limit = tolerance + max(1.0, feather)
    visited = bytearray(w * h)
    bg_mask = bytearray(w * h)
    queue: deque[Tuple[int, int]] = deque()

    def _push_if_bg(x: int, y: int) -> None:
        idx = y * w + x
        if visited[idx]:
            return
        visited[idx] = 1
        d = _color_dist(rgb_px[x, y], key)
        if d <= soft_limit:
            bg_mask[idx] = 1
            queue.append((x, y))

    for x in range(w):
        _push_if_bg(x, 0)
        _push_if_bg(x, h - 1)
    for y in range(h):
        _push_if_bg(0, y)
        _push_if_bg(w - 1, y)

    while queue:
        cx, cy = queue.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                _push_if_bg(nx, ny)

    # Apply alpha ramp + color defringing on flood-filled background & boundary
    for y in range(h):
        for x in range(w):
            idx = y * w + x
            r, g, b, _ = out_px[x, y]
            d = _color_dist((r, g, b), key)
            if bg_mask[idx]:
                if d <= tolerance:
                    out_px[x, y] = (0, 0, 0, 0)
                else:
                    t = min(1.0, max(0.0, (d - tolerance) / max(1.0, feather)))
                    new_a = int(round(t * 255))
                    # Defringe against key color
                    inv = max(0.15, t)
                    dr = max(0, min(255, int(round((r - key[0] * (1.0 - inv)) / inv))))
                    dg = max(0, min(255, int(round((g - key[1] * (1.0 - inv)) / inv))))
                    db = max(0, min(255, int(round((b - key[2] * (1.0 - inv)) / inv))))
                    out_px[x, y] = (dr, dg, db, new_a)
            else:
                # Subtle outer edge defringe if bordering a transparent pixel
                touches_bg = False
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < w and 0 <= ny < h and bg_mask[ny * w + nx]:
                        touches_bg = True
                        break
                if touches_bg and d < soft_limit * 1.4:
                    t = min(1.0, max(0.25, (d - tolerance * 0.5) / max(1.0, soft_limit)))
                    out_px[x, y] = (r, g, b, int(round(t * 255)))

    return rgba


def fit_and_ground_sprite(
    rgba: Image.Image,
    target_size: Tuple[int, int] = SPRITE_CANVAS_SIZE,
    bottom_margin: int = 8,
    pad_x: int = 6,
    pad_top: int = 6,
) -> Image.Image:
    """Trim transparent margins and bottom-foot-align onto a `128x230` RGBA canvas."""
    tw, th = target_size
    bbox = rgba.getbbox()
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    if not bbox:
        return canvas

    cropped = rgba.crop(bbox)
    cw, ch = cropped.size
    avail_w = max(1, tw - 2 * pad_x)
    avail_h = max(1, th - pad_top - bottom_margin)
    scale = min(avail_w / cw, avail_h / ch)
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))

    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    dest_x = (tw - nw) // 2
    dest_y = th - bottom_margin - nh
    canvas.paste(resized, (dest_x, dest_y), resized)
    return canvas


def split_sprite_grid(im: Image.Image, cols: int, rows: int) -> List[Image.Image]:
    """Slice a multi-frame sprite sheet into `cols * rows` frames in row-major order."""
    w, h = im.size
    cell_w = w // max(1, cols)
    cell_h = h // max(1, rows)
    frames: List[Image.Image] = []
    for r in range(rows):
        for c in range(cols):
            box = (c * cell_w, r * cell_h, (c + 1) * cell_w, (r + 1) * cell_h)
            frames.append(im.crop(box))
    return frames


def update_sprite_manifest(public_dir: Path = DEFAULT_PUBLIC_DIR) -> Dict[str, object]:
    """Scan `public/assets/chars` & `public/assets/packs/*/chars` and write `sprites.json`."""
    shared_dir = public_dir / "assets" / "chars"
    shared_dir.mkdir(parents=True, exist_ok=True)
    shared = sorted(
        p.stem for p in shared_dir.glob("*.webp") if p.is_file()
    )

    packs_map: Dict[str, List[str]] = {}
    packs_root = public_dir / "assets" / "packs"
    if packs_root.exists():
        for pack_dir in sorted(packs_root.iterdir()):
            chars_dir = pack_dir / "chars"
            if chars_dir.is_dir():
                stems = sorted(p.stem for p in chars_dir.glob("*.webp") if p.is_file())
                if stems:
                    packs_map[pack_dir.name] = stems

    manifest = {"shared": shared, "packs": packs_map}
    (shared_dir / "sprites.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def process_char_sprites(
    in_dir: Path = DEFAULT_RAW_DIR,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    pack_id: Optional[str] = None,
    grid: Optional[Tuple[int, int]] = None,
    prefix: Optional[str] = None,
    tolerance: float = 34.0,
    feather: float = 16.0,
) -> List[Path]:
    """Convert raw character poses/sheets into `128x230` transparent WebP sprites."""
    out_dir = (
        public_dir / "assets" / "packs" / pack_id / "chars"
        if pack_id
        else public_dir / "assets" / "chars"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    if not in_dir.exists():
        update_sprite_manifest(public_dir=public_dir)
        return written

    files = sorted(
        p for p in in_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )
    for src_path in files:
        with Image.open(src_path) as im:
            if grid is not None:
                cols, rows = grid
                frames = split_sprite_grid(im, cols, rows)
                base_name = prefix or src_path.stem.replace("_sheet", "")
                for idx, frame in enumerate(frames, start=1):
                    rgba = strip_background_to_rgba(frame, tolerance=tolerance, feather=feather)
                    grounded = fit_and_ground_sprite(rgba)
                    dest = out_dir / f"{base_name}_{idx}.webp"
                    grounded.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
                    written.append(dest)
            else:
                rgba = strip_background_to_rgba(im, tolerance=tolerance, feather=feather)
                grounded = fit_and_ground_sprite(rgba)
                dest = out_dir / f"{src_path.stem}.webp"
                grounded.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
                written.append(dest)

    update_sprite_manifest(public_dir=public_dir)
    return written


def _parse_grid(val: Optional[str]) -> Optional[Tuple[int, int]]:
    if not val:
        return None
    parts = val.lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid --grid format '{val}'; expected COLSxROWS like 4x1")
    return (max(1, int(parts[0])), max(1, int(parts[1])))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert raw character art into 128x230 transparent WebP sprites."
    )
    parser.add_argument("--in", dest="in_dir", default=str(DEFAULT_RAW_DIR), help="Input directory (default: raw_art/chars)")
    parser.add_argument("--public-dir", default=str(DEFAULT_PUBLIC_DIR), help="Public root directory (default: public)")
    parser.add_argument("--pack-id", default=None, help="Optional pack ID (outputs to public/assets/packs/<pack_id>/chars)")
    parser.add_argument("--grid", default=None, help="Optional sheet grid COLSxROWS (e.g. 4x1)")
    parser.add_argument("--prefix", default=None, help="Optional output filename prefix for --grid frames (e.g. sam_walk)")
    parser.add_argument("--tolerance", type=float, default=34.0, help="Background color distance tolerance (default: 34)")
    parser.add_argument("--feather", type=float, default=16.0, help="Edge feather ramp width (default: 16)")
    args = parser.parse_args()

    grid = _parse_grid(args.grid)
    written = process_char_sprites(
        in_dir=Path(args.in_dir),
        public_dir=Path(args.public_dir),
        pack_id=args.pack_id,
        grid=grid,
        prefix=args.prefix,
        tolerance=args.tolerance,
        feather=args.feather,
    )
    print(f"[OK] Processed {len(written)} character sprite(s) -> manifest updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
