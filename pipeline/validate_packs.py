#!/usr/bin/env python3
"""Validate all city packs in public/packs/ against schema-v1.json."""
import glob
import json
import sys
import os

try:
    import jsonschema
except ImportError:
    jsonschema = None

SCHEMA_PATH = os.path.join("public", "packs", "schema-v1.json")
with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
    schema = json.load(f)

pack_files = sorted(glob.glob(os.path.join("public", "packs", "*.json")))
errors = 0

for path in pack_files:
    name = os.path.basename(path)
    if name in ("schema-v1.json", "manifest.json"):
        continue
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if jsonschema:
        try:
            jsonschema.validate(instance=data, schema=schema)
            print(f"[OK] {path}")
        except jsonschema.ValidationError as e:
            print(f"[FAIL] {path}: {e.message}")
            errors += 1
    else:
        for req in schema["required"]:
            if req not in data:
                print(f"[FAIL] {path}: missing required key '{req}'")
                errors += 1
        print(f"[BASIC OK] {path} (install jsonschema for full validation)")

sys.exit(1 if errors else 0)
