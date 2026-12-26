#!/usr/bin/env python3
"""
Chrono-City 10-City Ohio Test Wave Runner (`build_ohio_wave.py`)
=================================================================
Orchestrates the 10-city Ohio 1-Act test wave:
  Massillon, North Canton, Alliance, Wooster, Akron,
  Cleveland, Columbus, Youngstown, Dayton, Cincinnati

Workflow per city:
  1. Inspect `public/packs/manifest.json` so existing verified packs
     (`us_oh_canton`, `us_oh_akron`, etc.) are preserved and never accidentally
     clobbered unless `--overwrite` (or `--version-existing`) is explicitly passed.
  2. `ingest_city` -> cached dossier under `pipeline/dossiers/<pack_id>.json`
  3. `compile_pack` (`--acts 1`, `--provider {template,anthropic}`, `--batch`,
     `art_mode="none"` for palette-seeded procedural SVG backdrops/rigs)
  4. Hard solvability gate via `verify_graph.verify_pack_solvability` +
     `validate_packs.validate_all`
  5. Register passing packs in `public/packs/manifest.json` (skipped in `--dry-run`)
  6. Print a clean summary table with city, pack_id, solvability PASS/FAIL,
     locked-token fallback count, input/output tokens, and estimated USD cost.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import comedy_pass  # noqa: E402
import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import validate_packs  # noqa: E402
import verify_graph  # noqa: E402
from anthropic_provider import (  # noqa: E402
    DEFAULT_MAX_BUDGET_USD,
    DEFAULT_MODEL,
    AnthropicProvider,
    check_budget_guard,
    estimate_cost_usd,
)

DEFAULT_DOSSIERS_DIR = SCRIPT_DIR / "dossiers"
DEFAULT_PACKS_DIR = REPO_ROOT / "public" / "packs"
DEFAULT_PUBLIC_DIR = REPO_ROOT / "public"
DEFAULT_MANIFEST_PATH = DEFAULT_PACKS_DIR / "manifest.json"

PROTECTED_PACK_IDS = frozenset({"us_oh_canton", "us_oh_akron"})

OHIO_WAVE_CITIES: List[Tuple[str, str]] = [
    ("Massillon", "OH"),
    ("North Canton", "OH"),
    ("Alliance", "OH"),
    ("Wooster", "OH"),
    ("Akron", "OH"),
    ("Cleveland", "OH"),
    ("Columbus", "OH"),
    ("Youngstown", "OH"),
    ("Dayton", "OH"),
    ("Cincinnati", "OH"),
]


def load_manifest_registered_ids(manifest_path: Path) -> Set[str]:
    """Read registered pack IDs from manifest.json without modifying it."""
    if not manifest_path.is_file():
        return set()
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return {
            str(entry.get("pack_id"))
            for entry in (data.get("packs") or [])
            if entry.get("pack_id")
        }
    except Exception:
        return set()


def _resolve_wave_policy(
    base_pack_id: str,
    registered_ids: Set[str],
    *,
    overwrite: bool = False,
    version_existing: bool = False,
    force_overwrite_protected: bool = False,
) -> Tuple[str, str]:
    """
    Determine `(target_pack_id, action_mode)` for a city pack:
      action_mode in {"new", "overwrite", "versioned", "skip_protected", "skip_registered"}
    """
    if base_pack_id in PROTECTED_PACK_IDS and not force_overwrite_protected:
        return base_pack_id, "skip_protected"
    if base_pack_id in registered_ids:
        if overwrite:
            return base_pack_id, "overwrite"
        if version_existing:
            return f"{base_pack_id}_act1", "versioned"
        return base_pack_id, "skip_registered"
    return base_pack_id, "new"


def _load_or_harvest_dossier(
    city: str,
    state: str,
    base_pack_id: str,
    *,
    acts: str,
    dossiers_dir: Path,
    refresh: bool,
    offline_mock: bool,
    write_dossier: bool = True,
) -> Dict[str, Any]:
    dossier_path = dossiers_dir / f"{base_pack_id}.json"
    if dossier_path.is_file() and not refresh:
        return json.loads(dossier_path.read_text(encoding="utf-8"))

    dossier = ingest_city.harvest_city(
        city=city,
        state=state,
        country="US",
        acts=acts,
        refresh=refresh,
        offline_mock=offline_mock,
    )
    if write_dossier:
        dossiers_dir.mkdir(parents=True, exist_ok=True)
        dossier_path.write_text(json.dumps(dossier, indent=2), encoding="utf-8")
    return dossier


def format_wave_summary_table(rows: List[Dict[str, Any]]) -> str:
    """Render a clean summary table of the 10-city Ohio wave."""
    headers = (
        "City",
        "Pack ID",
        "Action",
        "Solvability",
        "Polished",
        "Fallbacks",
        "In Tok",
        "Out Tok",
        "Est USD",
    )
    str_rows: List[Tuple[str, ...]] = []
    for r in rows:
        str_rows.append(
            (
                str(r["city"]),
                str(r["pack_id"]),
                str(r["action"]),
                str(r["solvability"]),
                str(r.get("polished", 0)),
                str(r["fallbacks"]),
                str(r["input_tokens"]),
                str(r["output_tokens"]),
                f"${r['estimated_usd']:.4f}",
            )
        )

    widths = [len(h) for h in headers]
    for sr in str_rows:
        for idx, cell in enumerate(sr):
            widths[idx] = max(widths[idx], len(cell))

    def _fmt_row(cells: Tuple[str, ...]) -> str:
        padded = []
        for idx, cell in enumerate(cells):
            if idx >= 4:
                padded.append(cell.rjust(widths[idx]))
            else:
                padded.append(cell.ljust(widths[idx]))
        return " | ".join(padded)

    sep = "-+-".join("-" * w for w in widths)
    lines = [_fmt_row(headers), sep]
    for sr in str_rows:
        lines.append(_fmt_row(sr))
    return "\n".join(lines)


def run_ohio_wave(
    *,
    cities: Optional[List[Tuple[str, str]]] = None,
    acts: str = "1",
    provider: str = "template",
    model: Optional[str] = None,
    batch: bool = False,
    dry_run: bool = False,
    max_budget_usd: float = DEFAULT_MAX_BUDGET_USD,
    overwrite: bool = False,
    version_existing: bool = False,
    force_overwrite_protected: bool = False,
    offline_mock: bool = False,
    refresh: bool = False,
    dossiers_dir: Path = DEFAULT_DOSSIERS_DIR,
    packs_dir: Path = DEFAULT_PACKS_DIR,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    anthropic_client: Optional[AnthropicProvider] = None,
    run_validate: bool = True,
) -> Dict[str, Any]:
    """
    Execute (or dry-run) the 10-city Ohio test wave.
    Returns summary dict `{rows, total_input_tokens, total_output_tokens, total_estimated_usd, active_estimated_usd, validate_errors}`.
    """
    wave_cities = cities or OHIO_WAVE_CITIES
    registered_ids = load_manifest_registered_ids(manifest_path)
    resolved_model = (model or DEFAULT_MODEL).strip()
    client = anthropic_client or (
        AnthropicProvider(model=resolved_model) if provider == "anthropic" else None
    )

    prepared_cities: List[Dict[str, Any]] = []
    for city, state in wave_cities:
        state_info = ingest_city.normalize_state(state, "US")
        base_pack_id = ingest_city.make_pack_id(city, state_info)
        target_pack_id, action_mode = _resolve_wave_policy(
            base_pack_id,
            registered_ids,
            overwrite=overwrite,
            version_existing=version_existing,
            force_overwrite_protected=force_overwrite_protected,
        )
        is_skipped = action_mode in ("skip_protected", "skip_registered")

        # In live mode, skip already-registered/protected cities cleanly before network/compile
        if is_skipped and not dry_run:
            prepared_cities.append(
                {
                    "city": city,
                    "state": state,
                    "base_pack_id": base_pack_id,
                    "pack_id": target_pack_id,
                    "action_mode": action_mode,
                    "skipped": True,
                    "dossier": None,
                    "base_pack": None,
                    "prompt_items": [],
                }
            )
            continue

        dossier = _load_or_harvest_dossier(
            city,
            state,
            base_pack_id,
            acts=acts,
            dossiers_dir=dossiers_dir,
            refresh=refresh,
            offline_mock=offline_mock,
            write_dossier=(not offline_mock) or (dossiers_dir != DEFAULT_DOSSIERS_DIR),
        )
        # Compile base deterministic pack (without comedy yet) and run initial solvability gate
        base_pack, base_diag = compile_pack.compile_and_verify(
            dossier,
            acts=acts,
            apply_comedy=False,
            art_mode="none",
            public_dir=public_dir,
        )
        if target_pack_id != base_pack_id:
            base_pack["pack_id"] = target_pack_id

        prompt_items, _ = comedy_pass.collect_comedy_prompt_items(base_pack)
        prepared_cities.append(
            {
                "city": city,
                "state": state,
                "base_pack_id": base_pack_id,
                "pack_id": target_pack_id,
                "action_mode": action_mode,
                "skipped": is_skipped,
                "dossier": dossier,
                "base_pack": base_pack,
                "base_diag": base_diag,
                "prompt_items": prompt_items,
            }
        )

    # Pre-flight budget + Anthropic batch/sync orchestration
    per_pack_anthropic: Dict[str, Dict[str, Any]] = {}
    batch_id: Optional[str] = None
    if provider == "anthropic" and client is not None:
        if dry_run:
            # Estimate all prepared cities (all 10 in dry-run) so full wave cost is visible
            pack_requests = [
                {
                    "pack_id": item["pack_id"],
                    "city_name": item["city"],
                    "items": item["prompt_items"],
                }
                for item in prepared_cities
                if item["base_pack"] is not None
            ]
            if batch:
                batch_summary = client.run_multi_pack_batch(
                    pack_requests,
                    dry_run=True,
                    max_budget_usd=max_budget_usd,
                )
                per_pack_anthropic = batch_summary["per_pack"]
            else:
                for req_item in pack_requests:
                    res = client.rewrite_slots(
                        pack_id=req_item["pack_id"],
                        city_name=req_item["city_name"],
                        items=req_item["items"],
                        batch=False,
                        dry_run=True,
                        max_budget_usd=max_budget_usd,
                    )
                    per_pack_anthropic[req_item["pack_id"]] = res
                    client.spent_usd += res["estimated_cost_usd"]
        else:
            active_requests = [
                {
                    "pack_id": item["pack_id"],
                    "city_name": item["city"],
                    "items": item["prompt_items"],
                }
                for item in prepared_cities
                if not item["skipped"] and item["base_pack"] is not None
            ]
            if active_requests:
                if batch:
                    sig_items = []
                    for r in active_requests:
                        prep = client.prepare_comedy_request(
                            pack_id=r["pack_id"],
                            city_name=r["city_name"],
                            items=r["items"],
                        )
                        sig_items.append(
                            (r["pack_id"], len(r["items"]), prep["params"]["max_tokens"])
                        )
                    sig = hashlib.sha256(
                        json.dumps(sig_items, sort_keys=True).encode("utf-8")
                    ).hexdigest()[:12]
                    wave_cache_key = f"ohio_wave_v2_{resolved_model}_{sig}"
                    batch_summary = client.run_multi_pack_batch(
                        active_requests,
                        dry_run=False,
                        max_budget_usd=max_budget_usd,
                        cache_key=wave_cache_key,
                    )
                    batch_id = batch_summary.get("batch_id")
                    per_pack_anthropic = batch_summary["per_pack"]
                else:
                    # Pre-flight total cost check before making any sequential calls
                    est_total = 0.0
                    for r in active_requests:
                        prep = client.prepare_comedy_request(
                            pack_id=r["pack_id"],
                            city_name=r["city_name"],
                            items=r["items"],
                        )
                        est_total += estimate_cost_usd(
                            prep["estimated_input_tokens"],
                            prep["estimated_output_tokens"],
                            model=resolved_model,
                            batch=False,
                        )
                    check_budget_guard(est_total, max_budget_usd=max_budget_usd, spent_so_far_usd=client.spent_usd)
                    for r in active_requests:
                        per_pack_anthropic[r["pack_id"]] = client.rewrite_slots(
                            pack_id=r["pack_id"],
                            city_name=r["city_name"],
                            items=r["items"],
                            batch=False,
                            dry_run=False,
                            max_budget_usd=max_budget_usd,
                        )

    rows: List[Dict[str, Any]] = []
    total_in = 0
    total_out = 0
    total_usd = 0.0
    active_usd = 0.0
    passed_count = 0
    failed_count = 0

    for item in prepared_cities:
        pid = item["pack_id"]
        city = item["city"]
        action_mode = item["action_mode"]

        if item["skipped"] and not dry_run:
            rows.append(
                {
                    "city": city,
                    "pack_id": pid,
                    "action": action_mode.upper(),
                    "solvability": "PASS (EXISTING)",
                    "polished": 0,
                    "fallbacks": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_usd": 0.0,
                }
            )
            continue

        base_pack = item["base_pack"]
        anth_res = per_pack_anthropic.get(pid)

        if dry_run:
            sol_ok = bool(item["base_diag"]["solvability_passed"])
            in_tok = int((anth_res or {}).get("estimated_input_tokens") or 0)
            out_tok = int((anth_res or {}).get("estimated_output_tokens") or 0)
            est_usd = float((anth_res or {}).get("estimated_cost_usd") or 0.0)
            total_in += in_tok
            total_out += out_tok
            total_usd += est_usd
            if not item["skipped"]:
                active_usd += est_usd
            if sol_ok:
                passed_count += 1
            else:
                failed_count += 1
            action_label = f"DRY:{action_mode.upper()}"
            rows.append(
                {
                    "city": city,
                    "pack_id": pid,
                    "action": action_label,
                    "solvability": "PASS" if sol_ok else "FAIL",
                    "polished": 0,
                    "fallbacks": 0,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "estimated_usd": est_usd,
                }
            )
            continue

        # Live compile + comedy lock + solvability gate + write + register
        polished_pack, c_stats = comedy_pass.apply_comedy_pass(
            base_pack,
            provider=provider,
            model=resolved_model,
            batch=batch,
            dry_run=False,
            max_budget_usd=max_budget_usd,
            anthropic_client=client,
            precomputed_anthropic_result=anth_res,
        )
        sol_ok, sol_errs = verify_graph.verify_pack_solvability(polished_pack)
        final_pack = polished_pack
        if not sol_ok:
            # Hard solvability gate: reject mutated pack and fall back to verified base_pack
            final_pack = base_pack
            sol_ok, sol_errs = verify_graph.verify_pack_solvability(final_pack)

        fallbacks = int(c_stats.get("fallbacks_triggered") or 0)
        in_tok = int((anth_res or {}).get("actual_input_tokens") or (anth_res or {}).get("estimated_input_tokens") or 0)
        out_tok = int((anth_res or {}).get("actual_output_tokens") or (anth_res or {}).get("estimated_output_tokens") or 0)
        est_usd = float((anth_res or {}).get("actual_cost_usd") or (anth_res or {}).get("estimated_cost_usd") or 0.0)
        total_in += in_tok
        total_out += out_tok
        total_usd += est_usd
        active_usd += est_usd

        if sol_ok:
            passed_count += 1
            packs_dir.mkdir(parents=True, exist_ok=True)
            out_path = packs_dir / f"{pid}.json"
            out_path.write_text(json.dumps(final_pack, indent=2), encoding="utf-8")
            compile_pack.register_in_manifest(final_pack, manifest_path=manifest_path)
            action_label = f"BUILT:{action_mode.upper()}"
        else:
            failed_count += 1
            action_label = f"FAILED:{';'.join(sol_errs[:1])}"

        rows.append(
            {
                "city": city,
                "pack_id": pid,
                "action": action_label,
                "solvability": "PASS" if sol_ok else "FAIL",
                "polished": int(c_stats.get("lines_polished") or 0),
                "fallbacks": fallbacks,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "estimated_usd": est_usd,
            }
        )

    validate_errors = 0
    if run_validate and not dry_run and passed_count > 0:
        validate_errors = validate_packs.validate_all(
            packs_dir=packs_dir,
            public_dir=public_dir,
            verbose=False,
        )

    return {
        "provider": provider,
        "model": resolved_model if provider == "anthropic" else "template",
        "batch": batch,
        "batch_id": batch_id,
        "dry_run": dry_run,
        "max_budget_usd": max_budget_usd,
        "rows": rows,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_estimated_usd": round(total_usd, 6),
        "active_estimated_usd": round(active_usd, 6),
        "validate_errors": validate_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the 10-city Ohio 1-Act Chrono-City wave with optional Anthropic Message Batches."
    )
    parser.add_argument(
        "--acts",
        choices=["1", "2", "3", "auto"],
        default="1",
        help="Target act count per city (default: 1 for 10-city test wave)",
    )
    parser.add_argument(
        "--provider",
        choices=["template", "anthropic"],
        default="template",
        help="Comedy rewrite provider (default: template)",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Anthropic model ID (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Use Anthropic Message Batches API (50%% off, cached under pipeline/.cache/anthropic_batches/)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Estimate tokens & USD cost with zero Anthropic network calls and no pack/manifest writes",
    )
    parser.add_argument(
        "--max-budget-usd",
        type=float,
        default=DEFAULT_MAX_BUDGET_USD,
        help=f"Hard pre-flight USD spend limit (default: {DEFAULT_MAX_BUDGET_USD:.2f})",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing non-protected packs already registered in manifest.json",
    )
    parser.add_argument(
        "--version-existing",
        action="store_true",
        help="Generate <pack_id>_act1 packs for non-protected cities already registered in manifest.json",
    )
    parser.add_argument(
        "--force-overwrite-protected",
        action="store_true",
        help="Allow overwriting protected packs (us_oh_canton / us_oh_akron)",
    )
    parser.add_argument(
        "--offline-mock",
        action="store_true",
        help="Use built-in offline mock dossiers when uncached",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-fetch public API dossiers instead of reading pipeline/dossiers/",
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST_PATH),
        help="Path to manifest.json",
    )
    parser.add_argument(
        "--report-out",
        default=None,
        help="Optional path to write JSON summary report",
    )
    args = parser.parse_args()

    try:
        summary = run_ohio_wave(
            acts=args.acts,
            provider=args.provider,
            model=args.model,
            batch=args.batch,
            dry_run=args.dry_run,
            max_budget_usd=args.max_budget_usd,
            overwrite=args.overwrite,
            version_existing=args.version_existing,
            force_overwrite_protected=args.force_overwrite_protected,
            offline_mock=args.offline_mock,
            refresh=args.refresh,
            manifest_path=Path(args.manifest),
        )
    except Exception as exc:
        print(f"[FAIL] Ohio wave failed: {exc}", file=sys.stderr)
        return 1

    print()
    print(format_wave_summary_table(summary["rows"]))
    print()
    mode_tag = "DRY-RUN" if summary["dry_run"] else "LIVE"
    print(
        f"[{mode_tag}] provider={summary['provider']} | model={summary['model']} | "
        f"batch={summary['batch']} | in_tok={summary['total_input_tokens']} | "
        f"out_tok={summary['total_output_tokens']} | "
        f"total_est_usd=${summary['total_estimated_usd']:.4f} | "
        f"active_est_usd=${summary['active_estimated_usd']:.4f} | "
        f"budget_usd=${summary['max_budget_usd']:.2f} | "
        f"validate_errors={summary['validate_errors']}"
    )

    if args.report_out:
        out_p = Path(args.report_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    if summary["failed_count"] > 0 or summary["validate_errors"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
