#!/usr/bin/env python3
"""
Chrono-City Phase 4 — End-to-End Any-City Generator CLI (`build_city.py`)
=========================================================================
Chains:
  1. `ingest_city.harvest_city` (multi-source fact harvest or `--offline-mock`)
  2. `compile_pack.compile_and_verify` (schema-v2 puzzle graph + automatic
     deterministic fallback retry + `comedy_pass` + optional `--art wikimedia`)
  3. `verify_graph.validate_pack_schema` + `verify_graph.verify_pack_solvability`
  4. `compile_pack.register_in_manifest` (registers in `manifest.json` while
     preserving `default_pack: "us_oh_canton"` and protecting flagship packs)

Usage:
    python pipeline/build_city.py --city "Toledo" --state "OH" --acts auto
    python pipeline/build_city.py --city "Oberlin" --state "OH" --acts 1 --offline-mock
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import verify_graph  # noqa: E402

REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_DOSSIERS_DIR = SCRIPT_DIR / "dossiers"
DEFAULT_PACKS_DIR = REPO_ROOT / "public" / "packs"
DEFAULT_PUBLIC_DIR = REPO_ROOT / "public"
DEFAULT_MANIFEST_PATH = DEFAULT_PACKS_DIR / "manifest.json"
PROTECTED_PACK_IDS = frozenset({"us_oh_canton", "us_oh_akron"})


def build_city_pack(
    city: str,
    state: str,
    country: str = "US",
    acts: str = "auto",
    dossier_out: Optional[Path] = None,
    pack_out: Optional[Path] = None,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    register_manifest: bool = True,
    apply_comedy: bool = True,
    art_mode: str = "none",
    art_offline: bool = False,
    refresh: bool = False,
    offline_mock: bool = False,
    mock_profile: str = "auto",
    force_overwrite_protected: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """
    Execute the full Chrono-City generation pipeline from city/state input to a
    validated, solvability-verified, manifest-registered City Pack JSON.
    """
    dossier = ingest_city.harvest_city(
        city=city,
        state=state,
        country=country,
        acts=acts,
        refresh=refresh,
        offline_mock=offline_mock,
        mock_profile=mock_profile,
    )
    pack_id = dossier["pack_id"]
    if pack_id in PROTECTED_PACK_IDS and not force_overwrite_protected:
        raise RuntimeError(
            f"Refusing to overwrite protected pack '{pack_id}' without force_overwrite_protected=True."
        )

    resolved_dossier_out = dossier_out or (DEFAULT_DOSSIERS_DIR / f"{pack_id}.json")
    resolved_dossier_out.parent.mkdir(parents=True, exist_ok=True)
    with open(resolved_dossier_out, "w", encoding="utf-8") as f:
        json.dump(dossier, f, indent=2)

    pack, diag = compile_pack.compile_and_verify(
        dossier,
        acts=acts,
        apply_comedy=apply_comedy,
        art_mode=art_mode,
        art_offline=art_offline,
        public_dir=public_dir,
    )

    schema_errs = verify_graph.validate_pack_schema(pack)
    if schema_errs:
        raise RuntimeError(f"Post-compile schema check failed: {'; '.join(schema_errs)}")
    sol_ok, sol_errs = verify_graph.verify_pack_solvability(pack)
    if not sol_ok:
        raise RuntimeError(f"Post-compile solvability check failed: {'; '.join(sol_errs)}")

    resolved_pack_out = pack_out or (DEFAULT_PACKS_DIR / f"{pack_id}.json")
    resolved_pack_out.parent.mkdir(parents=True, exist_ok=True)
    with open(resolved_pack_out, "w", encoding="utf-8") as f:
        json.dump(pack, f, indent=2)

    if register_manifest:
        compile_pack.register_in_manifest(pack, manifest_path=manifest_path)

    diag["dossier_path"] = str(resolved_dossier_out)
    diag["pack_path"] = str(resolved_pack_out)
    diag["registered_manifest"] = bool(register_manifest)
    return dossier, pack, diag


def main() -> int:
    parser = argparse.ArgumentParser(
        description="End-to-end Chrono-City generator: harvest -> compile -> comedy -> verify -> register."
    )
    parser.add_argument("--city", required=True, help="City name, e.g. Toledo")
    parser.add_argument("--state", required=True, help="State or region, e.g. OH or Ohio")
    parser.add_argument("--country", default="US", help="Country code (default: US)")
    parser.add_argument(
        "--acts",
        choices=["auto", "1", "2", "3"],
        default="auto",
        help="Target act count (default: auto)",
    )
    parser.add_argument("--dossier-out", default=None, help="Override dossier JSON output path")
    parser.add_argument("--out", default=None, help="Override pack JSON output path")
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST_PATH),
        help="Path to manifest.json (default: public/packs/manifest.json)",
    )
    parser.add_argument(
        "--no-register-manifest",
        action="store_true",
        help="Skip registering the generated pack in manifest.json",
    )
    parser.add_argument(
        "--no-comedy",
        action="store_true",
        help="Skip Phase 4C comedy/banter polish pass",
    )
    parser.add_argument(
        "--art",
        choices=["none", "wikimedia"],
        default="none",
        help="Optional background art harvester mode (default: none -> procedural SVG)",
    )
    parser.add_argument(
        "--art-offline",
        action="store_true",
        help="Force offline SVG fallback when --art wikimedia is selected",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass pipeline/.cache/ and re-fetch public APIs",
    )
    parser.add_argument(
        "--offline-mock",
        action="store_true",
        help="Run deterministically using built-in offline fixture data",
    )
    parser.add_argument(
        "--mock-profile",
        default="auto",
        help="Offline mock fixture profile: auto | rich | sparse",
    )
    parser.add_argument(
        "--force-overwrite-protected",
        action="store_true",
        help="Allow overwriting protected flagship pack IDs (us_oh_canton / us_oh_akron)",
    )
    args = parser.parse_args()

    try:
        dossier, pack, diag = build_city_pack(
            city=args.city,
            state=args.state,
            country=args.country,
            acts=args.acts,
            dossier_out=Path(args.dossier_out) if args.dossier_out else None,
            pack_out=Path(args.out) if args.out else None,
            manifest_path=Path(args.manifest),
            register_manifest=not args.no_register_manifest,
            apply_comedy=not args.no_comedy,
            art_mode=args.art,
            art_offline=args.art_offline,
            refresh=args.refresh,
            offline_mock=args.offline_mock,
            mock_profile=args.mock_profile,
            force_overwrite_protected=args.force_overwrite_protected,
        )
    except Exception as exc:
        print(f"[FAIL] build_city failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"[OK] Built {pack['pack_id']} -> {diag['pack_path']} | "
        f"acts={len(pack['acts'])} | screens={len(pack['screens'])} | "
        f"richness={dossier['richness_score']}/100 | "
        f"theme={pack['architectural_theme']} | "
        f"fallback_retry={diag['fallback_retry_used']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
