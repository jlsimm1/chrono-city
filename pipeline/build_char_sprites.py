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
ALPHA_VISIBLE_THRESHOLD = 14

# Standard multi-pose sheet mappings for `raw_art/chars/` -> shared / pack sprites
CANTON_PACK_ID = "us_oh_canton"
RAW_SHEET_SPECS: Tuple[Tuple[str, Optional[str], Tuple[int, int], Tuple[str, ...]], ...] = (
    ("sam_poses_sheet", None, (3, 1), ("sam_idle", "sam_talk")),
    ("sam_walk_sheet", None, (4, 1), ("sam_walk_1", "sam_walk_2", "sam_walk_3", "sam_walk_4")),
    ("npc_tour_guide_sheet", CANTON_PACK_ID, (2, 1), ("tour_guide_idle", "tour_guide_talk")),
    ("npc_ralph_hay_sheet", CANTON_PACK_ID, (2, 1), ("ralph_hay_idle", "ralph_hay_talk")),
    ("npc_jim_thorpe_sheet", CANTON_PACK_ID, (2, 1), ("jim_thorpe_idle", "jim_thorpe_talk")),
    ("npc_george_halas_sheet", CANTON_PACK_ID, (2, 1), ("george_halas_idle", "george_halas_talk")),
    ("npc_mechanic_sheet", CANTON_PACK_ID, (2, 1), ("mechanic_idle", "mechanic_talk")),
    ("npc_bartender_sheet", CANTON_PACK_ID, (2, 1), ("npc_benders_bartender_idle", "npc_benders_bartender_talk")),
    ("npc_parks_worker_sheet", CANTON_PACK_ID, (2, 1), ("parks_worker_idle", "parks_worker_talk")),
    ("npc_spangler_sheet", CANTON_PACK_ID, (2, 1), ("act2_spangler_idle", "act2_spangler_talk")),
    ("npc_aultman_nurse_sheet", CANTON_PACK_ID, (2, 1), ("act2_student_nurse_idle", "act2_student_nurse_talk")),
    ("npc_mckinley_sheet", CANTON_PACK_ID, (2, 1), ("act3_mckinley_1896_idle", "act3_mckinley_1896_talk")),
    ("npc_george_lungociu_sheet", CANTON_PACK_ID, (2, 1), ("act3_george_lungociu_idle", "act3_george_lungociu_talk")),
    ("npc_ranger_sheet", CANTON_PACK_ID, (2, 1), ("act2_rotunda_ranger_idle", "act2_rotunda_ranger_talk")),
    ("npc_historian_sheet", CANTON_PACK_ID, (2, 1), ("act3_curator_1963_idle", "act3_curator_1963_talk")),
    ("npc_2126_guide_sheet", CANTON_PACK_ID, (2, 1), ("act3_future_docent_idle", "act3_future_docent_talk")),
    ("npc_stagehand_sheet", CANTON_PACK_ID, (2, 1), ("act2_stagehand_idle", "act2_stagehand_talk")),
    ("npc_mason_sheet", CANTON_PACK_ID, (2, 1), ("act2_mason_idle", "act2_mason_talk")),
    ("npc_watchmaker_sheet", CANTON_PACK_ID, (2, 1), ("act3_watchmaker_idle", "act3_watchmaker_talk")),
    ("npc_concierge_sheet", CANTON_PACK_ID, (2, 1), ("act3_concierge_desk_idle", "act3_concierge_desk_talk")),
    ("npc_grill_chef_sheet", CANTON_PACK_ID, (2, 1), ("act3_arts_bartender_idle", "act3_arts_bartender_talk")),
)

CLEAR_POCKETS_SHEET_KEYS = frozenset({
    "sam_poses_sheet",
    "npc_ranger_sheet",
    "npc_historian_sheet",
    "npc_2126_guide_sheet",
    "npc_stagehand_sheet",
    "npc_mason_sheet",
    "npc_watchmaker_sheet",
    "npc_concierge_sheet",
    "npc_grill_chef_sheet",
})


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


def _mark_enclosed_backdrop_pockets(
    rgb_px: object,
    w: int,
    h: int,
    key: Tuple[int, int, int],
    visited: bytearray,
    bg_mask: bytearray,
    min_y_ratio: float = 0.40,
    pocket_dist: float = 18.0,
    min_area: int = 15,
    max_area: int = 2200,
) -> None:
    """Clear enclosed backdrop gaps (arm loops, key rings, rope loops) below the head."""
    min_y_cut = int(h * min_y_ratio)
    seen = bytearray(visited)
    for y in range(min_y_cut, h):
        for x in range(w):
            idx = y * w + x
            if seen[idx]:
                continue
            seen[idx] = 1
            if _color_dist(rgb_px[x, y], key) > pocket_dist:
                continue
            comp: List[int] = []
            top_y = y
            cq: deque[Tuple[int, int]] = deque([(x, y)])
            while cq:
                cx, cy = cq.popleft()
                comp.append(cy * w + cx)
                if cy < top_y:
                    top_y = cy
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if 0 <= nx < w and 0 <= ny < h:
                        nidx = ny * w + nx
                        if not seen[nidx]:
                            seen[nidx] = 1
                            if _color_dist(rgb_px[nx, ny], key) <= pocket_dist:
                                cq.append((nx, ny))
            if top_y >= min_y_cut and min_area <= len(comp) <= max_area:
                for pidx in comp:
                    bg_mask[pidx] = 1


def strip_background_to_rgba(
    im: Image.Image,
    tolerance: float = 34.0,
    feather: float = 16.0,
    clear_enclosed_pockets: bool = False,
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
        # Scrub faint compression haze (alpha <= 8) while keeping smooth AA edges
        alpha_band = rgba.getchannel("A")
        cleaned_alpha = alpha_band.point(lambda v: 0 if v <= 8 else v)
        rgba.putalpha(cleaned_alpha)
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

    if clear_enclosed_pockets:
        _mark_enclosed_backdrop_pockets(rgb_px, w, h, key, visited, bg_mask)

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


def _visible_bbox(
    rgba: Image.Image,
    alpha_threshold: int = ALPHA_VISIBLE_THRESHOLD,
) -> Optional[Tuple[int, int, int, int]]:
    """Return bounding box of pixels with alpha > alpha_threshold."""
    alpha_band = rgba.getchannel("A")
    mask = alpha_band.point(lambda v: 255 if v > alpha_threshold else 0)
    return mask.getbbox()


def _lower_body_anchor_x(
    cropped: Image.Image,
    alpha_threshold: int = ALPHA_VISIBLE_THRESHOLD,
) -> float:
    """Estimate horizontal centroid of the lower body/feet so poses stay planted."""
    cw, ch = cropped.size
    y_start = int(ch * 0.55)
    y_end = max(y_start + 1, int(ch * 0.96))
    alpha = cropped.getchannel("A").tobytes()
    weighted_x = 0.0
    total_w = 0.0
    for y in range(y_start, y_end):
        row_off = y * cw
        for x in range(cw):
            a = alpha[row_off + x]
            if a > alpha_threshold:
                weighted_x += x * a
                total_w += a
    if total_w > 0:
        return weighted_x / total_w
    return cw / 2.0


def fit_and_ground_sprite(
    rgba: Image.Image,
    target_size: Tuple[int, int] = SPRITE_CANVAS_SIZE,
    bottom_margin: int = 8,
    pad_x: int = 4,
    pad_top: int = 4,
    forced_scale: Optional[float] = None,
    anchor_by_feet: bool = False,
) -> Image.Image:
    """Trim transparent margins and bottom-foot-align onto a `128x230` RGBA canvas."""
    tw, th = target_size
    bbox = _visible_bbox(rgba) or rgba.getbbox()
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    if not bbox:
        return canvas

    cropped = rgba.crop(bbox)
    cw, ch = cropped.size
    avail_w = max(1, tw - 2 * pad_x)
    avail_h = max(1, th - pad_top - bottom_margin)
    fit_scale = min(avail_w / cw, avail_h / ch)
    scale = min(fit_scale, forced_scale) if forced_scale is not None else fit_scale
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))

    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
    if anchor_by_feet:
        anchor_x = _lower_body_anchor_x(cropped) * (nw / max(1, cw))
        dest_x = int(round((tw / 2.0) - anchor_x))
        dest_x = max(pad_x, min(tw - pad_x - nw, dest_x))
    else:
        dest_x = (tw - nw) // 2
    dest_y = th - bottom_margin - nh
    canvas.paste(resized, (dest_x, dest_y), resized)
    return canvas


def fit_pose_group_uniform(
    poses: List[Image.Image],
    target_size: Tuple[int, int] = SPRITE_CANVAS_SIZE,
    bottom_margin: int = 8,
    pad_x: int = 4,
    pad_top: int = 4,
) -> List[Image.Image]:
    """Scale all poses from one sheet uniformly so head size stays locked and feet planted."""
    tw, th = target_size
    avail_w = max(1, tw - 2 * pad_x)
    avail_h = max(1, th - pad_top - bottom_margin)
    bboxes = [(_visible_bbox(p) or p.getbbox()) for p in poses]
    dims = [(b[2] - b[0], b[3] - b[1]) for b in bboxes if b]
    shared_scale: Optional[float] = None
    if dims:
        max_w = max(w for w, _ in dims)
        max_h = max(h for _, h in dims)
        shared_scale = min(avail_w / max(1, max_w), avail_h / max(1, max_h))
    return [
        fit_and_ground_sprite(
            p,
            target_size=target_size,
            bottom_margin=bottom_margin,
            pad_x=pad_x,
            pad_top=pad_top,
            forced_scale=shared_scale,
            anchor_by_feet=True,
        )
        for p in poses
    ]


def _find_horizontal_split_cuts(rgba: Image.Image, cols: int) -> Optional[List[int]]:
    """Locate `cols - 1` clean vertical split X coordinates between horizontal sheet poses."""
    if cols <= 1 or rgba.getchannel("A").getextrema()[0] >= 245:
        return None
    w, h = rgba.size
    alpha = rgba.getchannel("A").tobytes()
    col_max = [max(alpha[y * w + x] for y in range(h)) for x in range(w)]

    # Group contiguous active character spans (col_max > 12), bridging gaps < 5px
    spans: List[Tuple[int, int]] = []
    in_span = False
    start_x = 0
    for x, val in enumerate(col_max):
        if val > 12 and not in_span:
            start_x = x
            in_span = True
        elif val <= 12 and in_span:
            spans.append((start_x, x))
            in_span = False
    if in_span:
        spans.append((start_x, w))

    merged: List[Tuple[int, int]] = []
    for s, e in spans:
        if merged and s - merged[-1][1] < 5:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))

    if len(merged) == cols:
        return [(merged[i][1] + merged[i + 1][0]) // 2 for i in range(cols - 1)]

    # Fallback for close poses: choose lowest-alpha valley column near expected divisions
    cell_w = w / cols
    cuts: List[int] = []
    prev_cut = 0
    for c in range(1, cols):
        target = int(round(c * cell_w))
        lo = max(prev_cut + 20, int(round((c - 0.35) * cell_w)))
        hi = min(w - 20, int(round((c + 0.35) * cell_w)))
        if lo >= hi:
            cuts.append(target)
        else:
            best_x = min(
                range(lo, hi),
                key=lambda x: (col_max[x], sum(alpha[y * w + x] for y in range(0, h, 4))),
            )
            cuts.append(best_x)
        prev_cut = cuts[-1]
    return cuts


def split_sprite_grid(im: Image.Image, cols: int, rows: int) -> List[Image.Image]:
    """Slice a multi-frame sprite sheet into `cols * rows` frames using clean gutters when available."""
    w, h = im.size
    if rows == 1 and cols > 1:
        rgba = im.convert("RGBA")
        cuts = _find_horizontal_split_cuts(rgba, cols)
        if cuts is not None:
            xs = [0] + cuts + [w]
            return [im.crop((xs[c], 0, xs[c + 1], h)) for c in range(cols)]

    cell_w = w // max(1, cols)
    cell_h = h // max(1, rows)
    frames: List[Image.Image] = []
    for r in range(rows):
        for c in range(cols):
            box = (c * cell_w, r * cell_h, (c + 1) * cell_w, (r + 1) * cell_h)
            frames.append(im.crop(box))
    return frames


def _sprite_drawn_height(webp_path: Path) -> int:
    """Measure visible character height inside a 128x230 WebP sprite."""
    with Image.open(webp_path) as im:
        rgba = im.convert("RGBA")
        bbox = _visible_bbox(rgba) or rgba.getbbox()
        if not bbox:
            return 0
        return bbox[3] - bbox[1]


def _char_id_from_stem(stem: str) -> str:
    for suffix in ("_idle", "_talk", "_walk_1", "_walk_2", "_walk_3", "_walk_4"):
        if stem.endswith(suffix):
            return stem[: -len(suffix)]
    return stem


def update_sprite_manifest(public_dir: Path = DEFAULT_PUBLIC_DIR) -> Dict[str, object]:
    """Scan `public/assets/chars` & `public/assets/packs/*/chars` and write `sprites.json`."""
    shared_dir = public_dir / "assets" / "chars"
    shared_dir.mkdir(parents=True, exist_ok=True)
    shared_files = sorted(p for p in shared_dir.glob("*.webp") if p.is_file())
    shared = [p.stem for p in shared_files]

    height_by_char: Dict[str, int] = {}
    for p in shared_files:
        cid = _char_id_from_stem(p.stem)
        height_by_char[cid] = max(height_by_char.get(cid, 0), _sprite_drawn_height(p))

    packs_map: Dict[str, List[str]] = {}
    props_map: Dict[str, List[str]] = {}
    packs_root = public_dir / "assets" / "packs"
    if packs_root.exists():
        for pack_dir in sorted(packs_root.iterdir()):
            chars_dir = pack_dir / "chars"
            if chars_dir.is_dir():
                pack_files = sorted(p for p in chars_dir.glob("*.webp") if p.is_file())
                stems = [p.stem for p in pack_files]
                if stems:
                    packs_map[pack_dir.name] = stems
                    for p in pack_files:
                        cid = _char_id_from_stem(p.stem)
                        height_by_char[cid] = max(height_by_char.get(cid, 0), _sprite_drawn_height(p))
            prop_stems = sorted(p.stem for p in pack_dir.glob("prop_*.webp") if p.is_file())
            if prop_stems:
                props_map[pack_dir.name] = prop_stems

    # Height normalization so wide-arm poses (e.g. holding broom/record) stay adult-sized on stage
    target_drawn_h = 204.0
    scales: Dict[str, float] = {}
    for cid, h in sorted(height_by_char.items()):
        if 40 <= h < 194:
            scales[cid] = round(min(1.38, target_drawn_h / h), 3)

    manifest: Dict[str, object] = {"shared": shared, "packs": packs_map}
    if props_map:
        manifest["props"] = props_map
    if scales:
        manifest["scales"] = scales
    (shared_dir / "sprites.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


_RAW_SHEET_BY_KEY: Dict[str, Tuple[Optional[str], Tuple[int, int], Tuple[str, ...]]] = {
    key: (spec_pack, spec_grid, pose_names)
    for key, spec_pack, spec_grid, pose_names in RAW_SHEET_SPECS
}


def _stem_key(path: Path) -> str:
    """Return base stem stripping double extensions such as `.png.webp`."""
    return path.name.split(".", 1)[0]


def _resolve_char_out_dir(public_dir: Path, pack_id: Optional[str]) -> Path:
    out_dir = (
        public_dir / "assets" / "packs" / pack_id / "chars"
        if pack_id
        else public_dir / "assets" / "chars"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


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
    default_out_dir = _resolve_char_out_dir(public_dir, pack_id)
    written: List[Path] = []

    if not in_dir.exists():
        update_sprite_manifest(public_dir=public_dir)
        return written

    files = sorted(
        p for p in in_dir.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )
    file_keys = {_stem_key(p) for p in files}

    for src_path in files:
        key = _stem_key(src_path)
        with Image.open(src_path) as im:
            if grid is not None:
                cols, rows = grid
                frames = split_sprite_grid(im, cols, rows)
                rgba_frames = [
                    strip_background_to_rgba(f, tolerance=tolerance, feather=feather)
                    for f in frames
                ]
                grounded_frames = fit_pose_group_uniform(rgba_frames)
                base_name = prefix or key.replace("_sheet", "")
                for idx, grounded in enumerate(grounded_frames, start=1):
                    dest = default_out_dir / f"{base_name}_{idx}.webp"
                    grounded.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
                    written.append(dest)
            elif pack_id is None and prefix is None and key in _RAW_SHEET_BY_KEY:
                spec_pack, (cols, rows), pose_names = _RAW_SHEET_BY_KEY[key]
                target_dir = _resolve_char_out_dir(public_dir, spec_pack)
                frames = split_sprite_grid(im, cols, rows)
                clear_pockets = key in CLEAR_POCKETS_SHEET_KEYS
                rgba_frames = [
                    strip_background_to_rgba(
                        f,
                        tolerance=tolerance,
                        feather=feather,
                        clear_enclosed_pockets=clear_pockets,
                    )
                    for f in frames
                ]
                grounded_frames = fit_pose_group_uniform(rgba_frames)
                for pose_name, grounded in zip(pose_names, grounded_frames):
                    dest = target_dir / f"{pose_name}.webp"
                    grounded.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
                    written.append(dest)
                # Populate `sam_idle.webp` from standing pose 4 if no dedicated `sam_idle.*` or `sam_poses_sheet.*` exists
                if key == "sam_walk_sheet" and "sam_idle" not in file_keys and "sam_poses_sheet" not in file_keys and len(grounded_frames) >= 4:
                    idle_dest = target_dir / "sam_idle.webp"
                    grounded_frames[3].save(idle_dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
                    written.append(idle_dest)
            elif key.endswith("_sheet") and pack_id is None:
                # Skip unmapped multi-frame sheets in auto mode unless explicit --grid/--pack-id is supplied
                continue
            else:
                rgba = strip_background_to_rgba(im, tolerance=tolerance, feather=feather)
                grounded = fit_and_ground_sprite(rgba)
                dest = default_out_dir / f"{key}.webp"
                grounded.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
                written.append(dest)

    update_sprite_manifest(public_dir=public_dir)
    return written


def process_pack_prop(
    src_path: Path,
    dest_path: Path,
    target_width: int = 360,
    tolerance: float = 34.0,
    feather: float = 16.0,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
) -> Path:
    """Trim exterior transparency/backdrop, resize to @2x width, save transparent WebP, and update manifest."""
    with Image.open(src_path) as im:
        rgba = strip_background_to_rgba(im, tolerance=tolerance, feather=feather)
        bbox = _visible_bbox(rgba, alpha_threshold=8) or rgba.getbbox()
        cropped = rgba.crop(bbox) if bbox else rgba
        cw, ch = cropped.size
        nw = max(1, target_width)
        nh = max(1, int(round(nw * ch / max(1, cw))))
        resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        resized.save(dest_path, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
    update_sprite_manifest(public_dir=public_dir)
    return dest_path


def process_pack_prop_pair(
    src_paths: List[Path],
    dest_paths: List[Path],
    target_width: int = 440,
    tolerance: float = 34.0,
    feather: float = 16.0,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
) -> List[Path]:
    """Convert aligned multi-state prop frames using a shared union bbox so state swaps never jump."""
    rgbas: List[Image.Image] = []
    bboxes: List[Tuple[int, int, int, int]] = []
    for src in src_paths:
        with Image.open(src) as im:
            rgba = strip_background_to_rgba(im, tolerance=tolerance, feather=feather)
            rgbas.append(rgba)
            b = _visible_bbox(rgba, alpha_threshold=8) or rgba.getbbox()
            if b:
                bboxes.append(b)
    union_bbox = (
        min(b[0] for b in bboxes),
        min(b[1] for b in bboxes),
        max(b[2] for b in bboxes),
        max(b[3] for b in bboxes),
    ) if bboxes else (0, 0, rgbas[0].size[0], rgbas[0].size[1])
    uw = max(1, union_bbox[2] - union_bbox[0])
    uh = max(1, union_bbox[3] - union_bbox[1])
    nw = max(1, target_width)
    nh = max(1, int(round(nw * uh / uw)))
    for rgba, dest in zip(rgbas, dest_paths):
        cropped = rgba.crop(union_bbox)
        resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        resized.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
    update_sprite_manifest(public_dir=public_dir)
    return dest_paths


def process_pack_prop_sheet(
    src_path: Path,
    dest_paths: List[Path],
    cols: int = 2,
    target_width: int = 220,
    tolerance: float = 34.0,
    feather: float = 16.0,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    anchor_by_base: bool = False,
) -> List[Path]:
    """Slice a horizontal multi-state prop sheet onto identical bottom-aligned canvases."""
    with Image.open(src_path) as im:
        frames = split_sprite_grid(im, cols, 1)
    crops: List[Image.Image] = []
    for frame in frames[:len(dest_paths)]:
        rgba = strip_background_to_rgba(frame, tolerance=tolerance, feather=feather)
        bbox = _visible_bbox(rgba, alpha_threshold=8) or rgba.getbbox()
        crops.append(rgba.crop(bbox) if bbox else rgba)
    max_w = max((c.size[0] for c in crops), default=1)
    max_h = max((c.size[1] for c in crops), default=1)
    scale = max(1, target_width) / max(1, max_w)
    out_w = max(1, target_width)
    out_h = max(1, int(round(max_h * scale)))
    for crop, dest in zip(crops, dest_paths):
        rw = max(1, int(round(crop.size[0] * scale)))
        rh = max(1, int(round(crop.size[1] * scale)))
        resized = crop.resize((rw, rh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        if anchor_by_base:
            anchor_x = _lower_body_anchor_x(crop, alpha_threshold=8) * (rw / max(1, crop.size[0]))
            dest_x = int(round((out_w / 2.0) - anchor_x))
            dest_x = max(0, min(out_w - rw, dest_x))
        else:
            dest_x = (out_w - rw) // 2
        dest_y = out_h - rh
        canvas.paste(resized, (dest_x, dest_y), resized)
        dest.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(dest, "WEBP", quality=SPRITE_WEBP_QUALITY, method=6)
    update_sprite_manifest(public_dir=public_dir)
    return dest_paths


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
    parser.add_argument("--prop-in", default=None, help="Optional single prop image path to convert (e.g. raw_art/prop_croquet_glitch.png)")
    parser.add_argument("--prop-out", default=None, help="Optional output path for --prop-in WebP")
    parser.add_argument("--prop-width", type=int, default=360, help="Target @2x width for --prop-in (default: 360)")
    parser.add_argument("--tolerance", type=float, default=34.0, help="Background color distance tolerance (default: 34)")
    parser.add_argument("--feather", type=float, default=16.0, help="Edge feather ramp width (default: 16)")
    args = parser.parse_args()

    if args.prop_in:
        src = Path(args.prop_in)
        if args.prop_out:
            dest = Path(args.prop_out)
        elif args.pack_id:
            dest = Path(args.public_dir) / "assets" / "packs" / args.pack_id / f"{src.stem}.webp"
        else:
            dest = Path(args.public_dir) / "assets" / f"{src.stem}.webp"
        out = process_pack_prop(
            src_path=src,
            dest_path=dest,
            target_width=args.prop_width,
            tolerance=args.tolerance,
            feather=args.feather,
            public_dir=Path(args.public_dir),
        )
        print(f"[OK] Processed prop sprite -> {out} (manifest updated).")
        return 0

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
