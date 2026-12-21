#!/usr/bin/env python3
"""Validate all city packs in public/packs/ against schema-v1/v2, solvability, and zero-404 assets."""
import glob
import json
import os
import sys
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

with open(SCHEMA_V1_PATH, "r", encoding="utf-8") as f:
    schema_v1 = json.load(f)
with open(SCHEMA_V2_PATH, "r", encoding="utf-8") as f:
    schema_v2 = json.load(f)

SCHEMAS = {1: schema_v1, 2: schema_v2}

pack_files = sorted(glob.glob(str(PACKS_DIR / "*.json")))
errors = 0

for path in pack_files:
    name = os.path.basename(path)
    if name in ("schema-v1.json", "schema-v2.json", "manifest.json"):
        continue
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    schema_version = data.get("schema_version", 1)
    if schema_version not in SCHEMAS:
        print(f"[FAIL] {path}: unsupported schema_version '{schema_version}'")
        errors += 1
        continue
    schema = SCHEMAS[schema_version]
    schema_ok = True
    if jsonschema:
        try:
            jsonschema.validate(instance=data, schema=schema)
        except jsonschema.ValidationError as e:
            print(f"[FAIL] {path} (schema v{schema_version}): {e.message}")
            errors += 1
            schema_ok = False
    else:
        for req in schema["required"]:
            if req not in data:
                print(f"[FAIL] {path} (schema v{schema_version}): missing required key '{req}'")
                errors += 1
                schema_ok = False

    # Verify all referenced bg_asset files exist on disk (zero 404s)
    screens = data.get("screens")
    if isinstance(screens, list):
        for scr in screens:
            bg_asset = scr.get("bg_asset")
            if bg_asset:
                asset_path = PUBLIC_DIR / bg_asset
                if not asset_path.is_file():
                    print(f"[FAIL] {path} ({scr.get('screen_id')}): missing bg_asset '{bg_asset}'")
                    errors += 1
                    schema_ok = False

    if schema_ok and schema_version == 2 and verify_pack_solvability is not None:
        solvable, sol_errors = verify_pack_solvability(data)
        if not solvable:
            print(f"[FAIL] {path} (solvability): {'; '.join(sol_errors)}")
            errors += 1
            continue

    if schema_ok:
        mode = "schema" if jsonschema else "basic"
        extra = " + solvability" if (schema_version == 2 and verify_pack_solvability) else ""
        print(f"[OK] {path} ({mode} v{schema_version}{extra})")

# Validate manifest.json pack registrations
if MANIFEST_PATH.is_file():
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    manifest_ids = set()
    for entry in manifest.get("packs") or []:
        pid = entry.get("pack_id")
        rel_file = entry.get("file") or ""
        pack_path = PUBLIC_DIR / rel_file
        if not rel_file or not pack_path.is_file():
            print(f"[FAIL] manifest.json: missing pack file '{rel_file}' for '{pid}'")
            errors += 1
            continue
        manifest_ids.add(pid)
    default_pack = manifest.get("default_pack")
    if default_pack not in manifest_ids:
        print(f"[FAIL] manifest.json: default_pack '{default_pack}' not registered in packs")
        errors += 1
    else:
        print(f"[OK] {MANIFEST_PATH} ({len(manifest_ids)} registered packs)")
else:
    print(f"[FAIL] Missing {MANIFEST_PATH}")
    errors += 1

# Validate sprites.json references exist on disk (zero 404s)
if SPRITES_MANIFEST_PATH.is_file():
    with open(SPRITES_MANIFEST_PATH, "r", encoding="utf-8") as f:
        sprites = json.load(f)
    sprite_count = 0
    for stem in sprites.get("shared") or []:
        p = PUBLIC_DIR / "assets" / "chars" / f"{stem}.webp"
        sprite_count += 1
        if not p.is_file():
            print(f"[FAIL] sprites.json: missing shared sprite '{p}'")
            errors += 1
    for pid, stems in (sprites.get("packs") or {}).items():
        for stem in stems:
            p = PUBLIC_DIR / "assets" / "packs" / pid / "chars" / f"{stem}.webp"
            sprite_count += 1
            if not p.is_file():
                print(f"[FAIL] sprites.json: missing pack char sprite '{p}'")
                errors += 1
    for pid, stems in (sprites.get("props") or {}).items():
        for stem in stems:
            p = PUBLIC_DIR / "assets" / "packs" / pid / f"{stem}.webp"
            sprite_count += 1
            if not p.is_file():
                print(f"[FAIL] sprites.json: missing pack prop sprite '{p}'")
                errors += 1
    print(f"[OK] {SPRITES_MANIFEST_PATH} ({sprite_count} sprite/prop assets verified)")

sys.exit(1 if errors else 0)
