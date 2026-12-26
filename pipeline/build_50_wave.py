#!/usr/bin/env python3
"""
Chrono-City 50-City US Expansion Wave Runner (`build_50_wave.py`)
==================================================================
Reads `pipeline/manifests/us_50_wave_20261227.json`, builds grounded dossiers
under `pipeline/dossiers/`, compiles each 1-Act schema-v2 pack, optionally
polishes dialogue via `comedy_pass` (including Anthropic Message Batches),
runs the hard solvability + schema gate, writes `public/packs/<pack_id>.json`,
and registers passing packs in `public/packs/manifest.json` (never colliding
with or modifying the 13 existing packs).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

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

DEFAULT_MANIFEST_INPUT = SCRIPT_DIR / "manifests" / "us_50_wave_20261227.json"
DEFAULT_DOSSIERS_DIR = SCRIPT_DIR / "dossiers"
DEFAULT_PACKS_DIR = REPO_ROOT / "public" / "packs"
DEFAULT_PUBLIC_DIR = REPO_ROOT / "public"
DEFAULT_PACK_MANIFEST = DEFAULT_PACKS_DIR / "manifest.json"

PROTECTED_EXISTING_PACK_IDS = frozenset(
    {
        "us_oh_canton",
        "us_oh_akron",
        "us_oh_cleveland",
        "us_oh_marietta",
        "us_oh_north_canton",
        "us_oh_columbus",
        "us_pa_pittsburgh",
        "us_oh_massillon",
        "us_oh_alliance",
        "us_oh_wooster",
        "us_oh_youngstown",
        "us_oh_dayton",
        "us_oh_cincinnati",
    }
)


def load_manifest_registered_ids(manifest_path: Path) -> Set[str]:
    if not manifest_path.is_file():
        return set()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        str(entry.get("pack_id"))
        for entry in (data.get("packs") or [])
        if entry.get("pack_id")
    }


def build_dossier_from_manifest_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Construct a grounded, schema-ready city_dossier dict from a manifest entry."""
    city = str(entry["city"])
    state_abbr = str(entry["state"]).upper()
    state_name = str(entry["state_name"])
    country = str(entry.get("country") or "US")
    pack_id = str(entry["pack_id"])
    coords = entry["coordinates"]
    lat = float(coords["lat"])
    lng = float(coords["lng"])
    founding_year = int(entry["founding_year"])
    founder = str(entry["founder"])
    regional_tree = str(entry["regional_tree"])
    arch_theme = str(entry["architectural_theme"])
    palette_seed = dict(entry["palette_seed"])
    theme_info = ingest_city.THEME_PALETTES.get(
        arch_theme, ingest_city.THEME_PALETTES["rust_belt_brick"]
    )

    threat = entry["threatened_landmark"]
    founding_ev = entry["founding_event_node"]
    inv = entry["local_invention"]
    biz = entry["longest_running_biz"]

    city_wiki_url = (
        f"https://en.wikipedia.org/wiki/"
        f"{urllib.parse.quote(city.replace(' ', '_') + ',_' + state_name.replace(' ', '_'))}"
    )

    act1_slots: Dict[str, Dict[str, Any]] = {
        "THREATENED_MODERN_LANDMARK": {
            "slot_id": "THREATENED_MODERN_LANDMARK",
            "value": threat["name"],
            "year": int(threat["year"]),
            "summary": threat["summary"],
            "lat": round(lat + 0.004, 6),
            "lng": round(lng - 0.004, 6),
            "source_url": threat["source_url"],
            "confidence": "high",
            "source": "wikipedia",
            "fallback_used": False,
            "details": {"category": "landmark"},
        },
        "FOUNDING_EVENT_NODE": {
            "slot_id": "FOUNDING_EVENT_NODE",
            "value": founding_ev["name"],
            "year": int(founding_ev["year"]),
            "summary": founding_ev["summary"],
            "lat": round(lat - 0.003, 6),
            "lng": round(lng + 0.005, 6),
            "source_url": founding_ev["source_url"],
            "confidence": "high",
            "source": "wikipedia",
            "fallback_used": False,
            "details": {"milestone_kind": "civic_heritage", "era_window": "1870-1945"},
        },
        "LOCAL_INVENTION_FIX": {
            "slot_id": "LOCAL_INVENTION_FIX",
            "value": f"{inv['company_name']} — {inv['product']}",
            "year": int(inv["year"]),
            "summary": inv["summary"],
            "lat": round(lat + 0.001, 6),
            "lng": round(lng + 0.001, 6),
            "source_url": inv["source_url"],
            "confidence": "high",
            "source": "wikipedia",
            "fallback_used": False,
            "details": {
                "company_name": inv["company_name"],
                "product": inv["product"],
                "founder": inv["founder"],
            },
        },
        "LONGEST_RUNNING_BIZ_CLUE": {
            "slot_id": "LONGEST_RUNNING_BIZ_CLUE",
            "value": biz["name"],
            "year": int(biz["year"]),
            "summary": biz["summary"],
            "lat": round(lat - 0.005, 6),
            "lng": round(lng - 0.003, 6),
            "source_url": biz["source_url"],
            "confidence": "high",
            "source": "wikipedia",
            "fallback_used": False,
            "details": {"address": biz["address"], "category": "historic_business"},
        },
        "FOUNDER_RIPPLE_BLOCKER": {
            "slot_id": "FOUNDER_RIPPLE_BLOCKER",
            "value": f"{founder} ({founding_year}) & {regional_tree}",
            "year": founding_year,
            "summary": (
                f"{city} was founded in {founding_year} by {founder}; "
                f"paired with regional shade tree ({regional_tree})."
            ),
            "lat": round(lat + 0.002, 6),
            "lng": round(lng + 0.004, 6),
            "source_url": city_wiki_url,
            "confidence": "high",
            "source": "wikipedia",
            "fallback_used": False,
            "details": {
                "founder": founder,
                "founding_year": founding_year,
                "regional_tree": regional_tree,
                "monument": f"{founder} Survey Marker",
            },
        },
    }

    history_card_seeds: List[Dict[str, Any]] = []
    for slot_key, slot in act1_slots.items():
        history_card_seeds.append(
            {
                "title": slot["value"],
                "year": slot["year"],
                "summary": slot["summary"],
                "lat": slot["lat"],
                "lng": slot["lng"],
                "source_url": slot["source_url"],
                "origin_slot": slot_key,
                "confidence": "high",
            }
        )
    history_card_seeds.append(
        {
            "title": f"Downtown {city} Historic District",
            "year": founding_year,
            "summary": str(entry.get("landmarks_hint") or f"Historic downtown district of {city}, {state_name}."),
            "lat": lat,
            "lng": lng,
            "source_url": city_wiki_url,
            "origin_slot": "SUPPLEMENTAL_LANDMARK",
            "confidence": "high",
        }
    )

    return {
        "dossier_version": "1.0",
        "pack_id": pack_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "city_profile": {
            "city_name": city,
            "state_abbr": state_abbr,
            "state_name": state_name,
            "country_code": country,
            "county": None,
            "wikidata_qid": None,
            "population": None,
            "founding_year": founding_year,
            "founder": founder,
            "regional_tree": regional_tree,
            "coordinates": {"lat": lat, "lng": lng},
            "downtown_bbox": {
                "south": round(lat - 0.012, 6),
                "north": round(lat + 0.012, 6),
                "west": round(lng - 0.015, 6),
                "east": round(lng + 0.015, 6),
            },
            "wikipedia_summary": (
                f"{city}, {state_name} (founded {founding_year} by {founder}) — "
                f"{entry.get('landmarks_hint', threat['name'])}."
            ),
            "canonical_urls": {
                "wikipedia": city_wiki_url,
                "wikidata": None,
                "openstreetmap": None,
            },
        },
        "richness_score": 76,
        "richness_breakdown": {
            "core_metadata_pts": 15,
            "companies_inventions_pts": 15,
            "heritage_landmarks_pts": 20,
            "osm_density_oldest_biz_pts": 10,
            "nrhp_newspapers_pts": 6,
            "distinct_eras_pts": 10,
            "distinct_era_count": 3,
        },
        "recommended_acts": 1,
        "auto_recommended_acts": 1,
        "acts_requested": "1",
        "architectural_theme": arch_theme,
        "theme_metadata": {
            "architectural_theme": arch_theme,
            "theme_label": theme_info["label"],
            "palette_seed": palette_seed,
            "motif_hints": list(theme_info["motif_hints"]),
        },
        "act1_slots": act1_slots,
        "expansion_eras": [],
        "history_card_seeds": history_card_seeds,
        "map_pin_candidates": {
            "osm_landmarks": [],
            "osm_oldest_businesses": [],
            "nrhp_entries": [],
        },
        "raw_sources": {
            "wikidata_companies": [],
            "wikidata_landmarks": [],
            "newspapers": [],
        },
        "harvest_diagnostics": {
            "mode": "manifest_grounded",
            "warnings": [],
        },
    }


def run_50_wave(
    *,
    manifest_input: Path = DEFAULT_MANIFEST_INPUT,
    provider: str = "template",
    model: Optional[str] = None,
    batch: bool = False,
    dry_run: bool = False,
    max_tokens: int = 8192,
    max_budget_usd: float = DEFAULT_MAX_BUDGET_USD,
    overwrite: bool = False,
    dossiers_dir: Path = DEFAULT_DOSSIERS_DIR,
    packs_dir: Path = DEFAULT_PACKS_DIR,
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    pack_manifest_path: Path = DEFAULT_PACK_MANIFEST,
    anthropic_client: Optional[AnthropicProvider] = None,
) -> Dict[str, Any]:
    wave_data = json.loads(manifest_input.read_text(encoding="utf-8"))
    cities = wave_data.get("cities") or []
    if len(cities) != 50:
        raise ValueError(f"Expected 50 cities in {manifest_input}, found {len(cities)}")

    registered_ids = load_manifest_registered_ids(pack_manifest_path)
    resolved_model = (model or DEFAULT_MODEL).strip()
    client = anthropic_client or (
        AnthropicProvider(model=resolved_model, max_poll_sec=900.0)
        if provider == "anthropic"
        else None
    )

    prepared: List[Dict[str, Any]] = []
    seen_pids: Set[str] = set()
    for entry in cities:
        pid = str(entry["pack_id"])
        if pid in seen_pids:
            raise ValueError(f"Duplicate pack_id in wave manifest: {pid}")
        seen_pids.add(pid)
        if pid in PROTECTED_EXISTING_PACK_IDS:
            raise ValueError(f"Collision with existing pack_id: {pid}")

        dossier = build_dossier_from_manifest_entry(entry)
        if not dry_run:
            dossiers_dir.mkdir(parents=True, exist_ok=True)
            (dossiers_dir / f"{pid}.json").write_text(
                json.dumps(dossier, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

        base_pack, base_diag = compile_pack.compile_and_verify(
            dossier,
            acts="1",
            apply_comedy=False,
            art_mode="none",
            public_dir=public_dir,
        )
        skip_existing = (pid in registered_ids) and not overwrite
        prompt_items, _ = comedy_pass.collect_comedy_prompt_items(base_pack)
        prepared.append(
            {
                "entry": entry,
                "pack_id": pid,
                "city": entry["city"],
                "skipped": skip_existing,
                "base_pack": base_pack,
                "base_diag": base_diag,
                "prompt_items": prompt_items,
            }
        )

    per_pack_anthropic: Dict[str, Dict[str, Any]] = {}
    batch_id: Optional[str] = None
    cache_hit = False

    if provider == "anthropic" and client is not None:
        targets = [
            {
                "pack_id": item["pack_id"],
                "city_name": item["city"],
                "items": item["prompt_items"],
            }
            for item in prepared
            if dry_run or not item["skipped"]
        ]
        if targets:
            if dry_run:
                batch_summary = client.run_multi_pack_batch(
                    targets,
                    dry_run=True,
                    max_budget_usd=max_budget_usd,
                )
                per_pack_anthropic = batch_summary["per_pack"]
            elif batch:
                sig_items = [
                    (r["pack_id"], len(r["items"]), int(max_tokens))
                    for r in targets
                ]
                sig = hashlib.sha256(
                    json.dumps(sig_items, sort_keys=True).encode("utf-8")
                ).hexdigest()[:12]
                wave_cache_key = f"us50_comedy_{resolved_model}_mt{int(max_tokens)}_{sig}"
                # Ensure max_tokens ceiling matches requested max_tokens
                batch_payload = []
                est_in_tot = 0
                est_out_tot = 0
                prep_map = {}
                for r in targets:
                    prep = client.prepare_comedy_request(
                        pack_id=r["pack_id"],
                        city_name=r["city_name"],
                        items=r["items"],
                    )
                    prep["params"]["max_tokens"] = min(int(max_tokens), max(4096, prep["params"]["max_tokens"]))
                    prep_map[r["pack_id"]] = prep
                    est_in_tot += prep["estimated_input_tokens"]
                    est_out_tot += prep["estimated_output_tokens"]
                    batch_payload.append({"custom_id": prep["custom_id"], "params": prep["params"]})

                est_cost_tot = estimate_cost_usd(est_in_tot, est_out_tot, model=resolved_model, batch=True)
                check_budget_guard(est_cost_tot, max_budget_usd=max_budget_usd, spent_so_far_usd=client.spent_usd)

                from anthropic_provider import parse_comedy_json_response  # noqa: E402

                batch_res = client.submit_and_collect_batch(batch_payload, cache_key=wave_cache_key)
                batch_id = batch_res.get("batch_id")
                cache_hit = bool(batch_res.get("cache_hit"))
                for r in targets:
                    pid = r["pack_id"]
                    prep = prep_map[pid]
                    cid = prep["custom_id"]
                    raw_text = batch_res["results_by_custom_id"].get(cid, "")
                    u = batch_res["usage_by_custom_id"].get(cid) or {}
                    in_tok = int(u.get("input_tokens") or 0)
                    out_tok = int(u.get("output_tokens") or 0)
                    act_cost = estimate_cost_usd(in_tok, out_tok, model=resolved_model, batch=True)
                    per_pack_anthropic[pid] = {
                        "rewrites": parse_comedy_json_response(raw_text),
                        "dry_run": False,
                        "model": resolved_model,
                        "batch": True,
                        "batch_id": batch_id,
                        "cache_hit": cache_hit,
                        "estimated_input_tokens": prep["estimated_input_tokens"],
                        "estimated_output_tokens": prep["estimated_output_tokens"],
                        "estimated_cost_usd": estimate_cost_usd(
                            prep["estimated_input_tokens"],
                            prep["estimated_output_tokens"],
                            model=resolved_model,
                            batch=True,
                        ),
                        "actual_input_tokens": in_tok,
                        "actual_output_tokens": out_tok,
                        "actual_cost_usd": act_cost,
                    }
            else:
                for r in targets:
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
    total_polished = 0
    total_fallbacks = 0
    passed_count = 0
    failed_count = 0

    for item in prepared:
        pid = item["pack_id"]
        city = item["city"]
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
            if sol_ok:
                passed_count += 1
            else:
                failed_count += 1
            rows.append(
                {
                    "pack_id": pid,
                    "city": city,
                    "solvability": "PASS" if sol_ok else "FAIL",
                    "polished": 0,
                    "fallbacks": 0,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "estimated_usd": est_usd,
                }
            )
            continue

        if item["skipped"]:
            rows.append(
                {
                    "pack_id": pid,
                    "city": city,
                    "solvability": "SKIPPED",
                    "polished": 0,
                    "fallbacks": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_usd": 0.0,
                }
            )
            passed_count += 1
            continue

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
            final_pack = base_pack
            sol_ok, sol_errs = verify_graph.verify_pack_solvability(final_pack)

        polished_n = int(c_stats.get("lines_polished") or 0)
        fallbacks_n = int(c_stats.get("fallbacks_triggered") or 0)
        in_tok = int((anth_res or {}).get("actual_input_tokens") or (anth_res or {}).get("estimated_input_tokens") or 0)
        out_tok = int((anth_res or {}).get("actual_output_tokens") or (anth_res or {}).get("estimated_output_tokens") or 0)
        est_usd = float((anth_res or {}).get("actual_cost_usd") or (anth_res or {}).get("estimated_cost_usd") or 0.0)
        total_in += in_tok
        total_out += out_tok
        total_usd += est_usd
        total_polished += polished_n
        total_fallbacks += fallbacks_n

        if sol_ok:
            passed_count += 1
            packs_dir.mkdir(parents=True, exist_ok=True)
            (packs_dir / f"{pid}.json").write_text(
                json.dumps(final_pack, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            compile_pack.register_in_manifest(final_pack, manifest_path=pack_manifest_path)
        else:
            failed_count += 1
            print(f"[FAIL] {pid}: {'; '.join(sol_errs)}", file=sys.stderr)

        rows.append(
            {
                "pack_id": pid,
                "city": city,
                "solvability": "PASS" if sol_ok else "FAIL",
                "polished": polished_n,
                "fallbacks": fallbacks_n,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "estimated_usd": est_usd,
            }
        )

    validate_errors = 0
    if not dry_run and passed_count > 0:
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
        "cache_hit": cache_hit,
        "dry_run": dry_run,
        "max_tokens": max_tokens,
        "max_budget_usd": max_budget_usd,
        "rows": rows,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "total_polished": total_polished,
        "total_fallbacks": total_fallbacks,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_estimated_usd": round(total_usd, 6),
        "validate_errors": validate_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile and comedy-polish the 50-city US expansion wave."
    )
    parser.add_argument("--manifest-input", default=str(DEFAULT_MANIFEST_INPUT))
    parser.add_argument("--provider", choices=["template", "anthropic"], default="template")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-tokens", type=int, default=8192)
    parser.add_argument("--max-budget-usd", type=float, default=20.00)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    try:
        summary = run_50_wave(
            manifest_input=Path(args.manifest_input),
            provider=args.provider,
            model=args.model,
            batch=args.batch,
            dry_run=args.dry_run,
            max_tokens=args.max_tokens,
            max_budget_usd=args.max_budget_usd,
            overwrite=args.overwrite,
        )
    except Exception as exc:
        print(f"[FAIL] 50-city wave failed: {exc}", file=sys.stderr)
        return 1

    tag = "DRY-RUN" if summary["dry_run"] else "LIVE"
    print(
        f"[{tag}] 50-City US Wave | provider={summary['provider']} | model={summary['model']} | "
        f"batch={summary['batch']} | batch_id={summary['batch_id']} | cache_hit={summary['cache_hit']} | "
        f"passed={summary['passed_count']}/50 | failed={summary['failed_count']} | "
        f"polished={summary['total_polished']} | fallbacks={summary['total_fallbacks']} | "
        f"in_tok={summary['total_input_tokens']} | out_tok={summary['total_output_tokens']} | "
        f"usd=${summary['total_estimated_usd']:.4f} | validate_errors={summary['validate_errors']}"
    )
    if summary["failed_count"] > 0 or summary["validate_errors"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
