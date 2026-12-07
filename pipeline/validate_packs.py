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

SCHEMA_V1_PATH = os.path.join("public", "packs", "schema-v1.json")
SCHEMA_V2_PATH = os.path.join("public", "packs", "schema-v2.json")
with open(SCHEMA_V1_PATH, "r", encoding="utf-8") as f:
    schema_v1 = json.load(f)
with open(SCHEMA_V2_PATH, "r", encoding="utf-8") as f:
    schema_v2 = json.load(f)

SCHEMAS = {1: schema_v1, 2: schema_v2}

pack_files = sorted(glob.glob(os.path.join("public", "packs", "*.json")))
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
    if jsonschema:
        try:
            jsonschema.validate(instance=data, schema=schema)
            print(f"[OK] {path} (schema v{schema_version})")
        except jsonschema.ValidationError as e:
            print(f"[FAIL] {path} (schema v{schema_version}): {e.message}")
            errors += 1
    else:
        for req in schema["required"]:
            if req not in data:
                print(f"[FAIL] {path} (schema v{schema_version}): missing required key '{req}'")
                errors += 1
        print(f"[BASIC OK] {path} (schema v{schema_version}; install jsonschema for full validation)")

sys.exit(1 if errors else 0)
