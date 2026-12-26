#!/usr/bin/env python3
"""Validate all city packs in public/packs/ against schema-v1/v2, solvability, and zero-404 assets."""
import glob
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import jsonschema
except ImportError:
    jsonschema = None

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
PUBLIC_DIR = REPO_ROOT / "public"
PACKS_DIR = PUBLIC_DIR / "packs"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    from verify_graph import verify_pack_solvability
except ImportError:
    verify_pack_solvability = None

SCHEMA_V1_PATH = PACKS_DIR / "schema-v1.json"
SCHEMA_V2_PATH = PACKS_DIR / "schema-v2.json"
MANIFEST_PATH = PACKS_DIR / "manifest.json"
SPRITES_MANIFEST_PATH = PUBLIC_DIR / "assets" / "chars" / "sprites.json"

def validate_all(
    packs_dir: Path = PACKS_DIR,
    public_dir: Path = PUBLIC_DIR,
    verbose: bool = True,
) -> int:
    """Validate all packs, manifest registrations, and sprites on disk. Returns error count."""
    with open(packs_dir / "schema-v1.json", "r", encoding="utf-8") as f:
        schema_v1 = json.load(f)
    with open(packs_dir / "schema-v2.json", "r", encoding="utf-8") as f:
        schema_v2 = json.load(f)

    schemas = {1: schema_v1, 2: schema_v2}
    manifest_path = packs_dir / "manifest.json"
    sprites_manifest_path = public_dir / "assets" / "chars" / "sprites.json"

    pack_files = sorted(glob.glob(str(packs_dir / "*.json")))
    errors = 0

    for path in pack_files:
        name = os.path.basename(path)
        if name in ("schema-v1.json", "schema-v2.json", "manifest.json"):
            continue
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        schema_version = data.get("schema_version", 1)
        if schema_version not in schemas:
            if verbose:
                print(f"[FAIL] {path}: unsupported schema_version '{schema_version}'")
            errors += 1
            continue
        schema = schemas[schema_version]
        schema_ok = True
        if jsonschema:
            try:
                jsonschema.validate(instance=data, schema=schema)
            except jsonschema.ValidationError as e:
                if verbose:
                    print(f"[FAIL] {path} (schema v{schema_version}): {e.message}")
                errors += 1
                schema_ok = False
        else:
            for req in schema["required"]:
                if req not in data:
                    if verbose:
                        print(f"[FAIL] {path} (schema v{schema_version}): missing required key '{req}'")
                    errors += 1
                    schema_ok = False

        # Verify all referenced bg_asset files exist on disk (zero 404s)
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
                asset_path = public_dir / bg_asset
                if not asset_path.is_file():
                    if verbose:
                        print(f"[FAIL] {path} ({scr.get('screen_id')}): missing bg_asset '{bg_asset}'")
                    errors += 1
                    schema_ok = False
                elif asset_path.suffix.lower() == ".svg":
                    try:
                        svg_root = ET.fromstring(asset_path.read_text(encoding="utf-8"))
                        vb = " ".join(str(svg_root.attrib.get("viewBox") or "").split())
                        if svg_root.tag.split("}")[-1].lower() != "svg" or vb != "0 0 960 430":
                            raise ValueError(f"invalid SVG root/viewBox '{vb}'")
                        for el in svg_root.iter():
                            t = el.tag.split("}")[-1].lower()
                            if t in ("script", "foreignobject"):
                                raise ValueError(f"unsafe SVG tag '{t}'")
                            for ak, av in el.attrib.items():
                                al = ak.split("}")[-1].lower()
                                if al.startswith("on") or re.search(r"javascript\s*:", str(av), re.I):
                                    raise ValueError(f"unsafe SVG attr '{al}'")
                    except Exception as svg_exc:
                        if verbose:
                            print(f"[FAIL] {path} ({scr.get('screen_id')}): invalid bg_asset SVG '{bg_asset}' ({svg_exc})")
                        errors += 1
                        schema_ok = False

        if schema_ok and schema_version == 2 and verify_pack_solvability is not None:
            solvable, sol_errors = verify_pack_solvability(data)
            if not solvable:
                if verbose:
                    print(f"[FAIL] {path} (solvability): {'; '.join(sol_errors)}")
                errors += 1
                continue

        if schema_ok and verbose:
            mode = "schema" if jsonschema else "basic"
            extra = " + solvability" if (schema_version == 2 and verify_pack_solvability) else ""
            print(f"[OK] {path} ({mode} v{schema_version}{extra})")

    # Validate manifest.json pack registrations
    if manifest_path.is_file():
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        manifest_ids = set()
        for entry in manifest.get("packs") or []:
            pid = entry.get("pack_id")
            rel_file = entry.get("file") or ""
            pack_path = public_dir / rel_file
            if not rel_file or not pack_path.is_file():
                if verbose:
                    print(f"[FAIL] manifest.json: missing pack file '{rel_file}' for '{pid}'")
                errors += 1
                continue
            manifest_ids.add(pid)
        default_pack = manifest.get("default_pack")
        if default_pack not in manifest_ids:
            if verbose:
                print(f"[FAIL] manifest.json: default_pack '{default_pack}' not registered in packs")
            errors += 1
        elif verbose:
            print(f"[OK] {manifest_path} ({len(manifest_ids)} registered packs)")
    else:
        if verbose:
            print(f"[FAIL] Missing {manifest_path}")
        errors += 1

    # Validate sprites.json references exist on disk (zero 404s)
    if sprites_manifest_path.is_file():
        with open(sprites_manifest_path, "r", encoding="utf-8") as f:
            sprites = json.load(f)
        sprite_count = 0
        for stem in sprites.get("shared") or []:
            p = public_dir / "assets" / "chars" / f"{stem}.webp"
            sprite_count += 1
            if not p.is_file():
                if verbose:
                    print(f"[FAIL] sprites.json: missing shared sprite '{p}'")
                errors += 1
        for pid, stems in (sprites.get("packs") or {}).items():
            for stem in stems:
                p = public_dir / "assets" / "packs" / pid / "chars" / f"{stem}.webp"
                sprite_count += 1
                if not p.is_file():
                    if verbose:
                        print(f"[FAIL] sprites.json: missing pack char sprite '{p}'")
                    errors += 1
        for pid, stems in (sprites.get("props") or {}).items():
            for stem in stems:
                p = public_dir / "assets" / "packs" / pid / f"{stem}.webp"
                sprite_count += 1
                if not p.is_file():
                    if verbose:
                        print(f"[FAIL] sprites.json: missing pack prop sprite '{p}'")
                    errors += 1
        if verbose:
            print(f"[OK] {sprites_manifest_path} ({sprite_count} sprite/prop assets verified)")

    return errors


if __name__ == "__main__":
    sys.exit(1 if validate_all() else 0)
