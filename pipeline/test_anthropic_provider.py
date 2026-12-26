#!/usr/bin/env python3
"""
Offline mocked unit tests for Anthropic provider, Message Batches flow,
budget circuit breaker, immutable-token lock fallback, secret hygiene, and
10-city Ohio wave runner.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import anthropic_provider  # noqa: E402
import build_ohio_wave  # noqa: E402
import comedy_pass  # noqa: E402
import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import verify_graph  # noqa: E402


class _MockBatchTransport:
    """In-memory mock of Anthropic /v1/messages/batches submit -> poll -> JSONL download."""

    def __init__(
        self,
        *,
        batch_id: str = "msgbatch_mock_001",
        poll_states: Optional[List[str]] = None,
        rewrite_fn: Any = None,
    ) -> None:
        self.batch_id = batch_id
        self.poll_states = list(poll_states or ["in_progress", "ended"])
        self.rewrite_fn = rewrite_fn
        self.calls: List[Tuple[str, str]] = []
        self.requests_by_id: Dict[str, Dict[str, Any]] = {}
        self.seen_headers: List[Dict[str, str]] = []

    def __call__(
        self,
        method: str,
        url: str,
        headers: Dict[str, str],
        body: Optional[bytes],
        timeout: int,
    ) -> Tuple[int, bytes]:
        self.calls.append((method, url))
        self.seen_headers.append(dict(headers))

        if method == "POST" and url.endswith("/v1/messages/batches"):
            payload = json.loads(body.decode("utf-8"))
            for req in payload.get("requests") or []:
                self.requests_by_id[req["custom_id"]] = req
            initial_state = self.poll_states.pop(0) if self.poll_states else "in_progress"
            resp = {
                "id": self.batch_id,
                "processing_status": initial_state,
                "results_url": (
                    f"https://api.anthropic.com/v1/messages/batches/{self.batch_id}/results"
                    if initial_state == "ended"
                    else None
                ),
            }
            return 200, json.dumps(resp).encode("utf-8")

        if method == "GET" and url.endswith(f"/v1/messages/batches/{self.batch_id}"):
            state = self.poll_states.pop(0) if self.poll_states else "ended"
            resp = {
                "id": self.batch_id,
                "processing_status": state,
                "results_url": (
                    f"https://api.anthropic.com/v1/messages/batches/{self.batch_id}/results"
                    if state == "ended"
                    else None
                ),
            }
            return 200, json.dumps(resp).encode("utf-8")

        if method == "GET" and url.endswith(f"/v1/messages/batches/{self.batch_id}/results"):
            jsonl_lines: List[str] = []
            for cid, req in self.requests_by_id.items():
                user_msg = req["params"]["messages"][0]["content"]
                # Extract payload JSON array from user_prompt
                arr_start = user_msg.find("[")
                items = json.loads(user_msg[arr_start:])
                rewrites = self.rewrite_fn(cid, items) if self.rewrite_fn else {
                    it["slot"]: f"{it['original']} (Batch-polished!)" for it in items
                }
                entry = {
                    "custom_id": cid,
                    "result": {
                        "type": "succeeded",
                        "message": {
                            "content": [{"type": "text", "text": json.dumps(rewrites)}],
                            "usage": {"input_tokens": 1100, "output_tokens": 650},
                        },
                    },
                }
                jsonl_lines.append(json.dumps(entry))
            return 200, ("\n".join(jsonl_lines) + "\n").encode("utf-8")

        return 404, b'{"error":"not_found"}'


class TestAnthropicProvider(unittest.TestCase):
    def _make_mock_pack(self, city: str = "Massillon", acts: str = "1") -> Dict[str, Any]:
        dossier = ingest_city.harvest_city(
            city=city,
            state="OH",
            country="US",
            acts=acts,
            offline_mock=True,
            mock_profile="rich",
        )
        pack, _ = compile_pack.compile_and_verify(dossier, acts=acts, apply_comedy=False)
        return pack

    def test_dry_run_cost_estimation_zero_network_and_no_api_key_required(self) -> None:
        pack = self._make_mock_pack("Massillon", acts="1")
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pack_path = tmp / "us_oh_massillon.json"
            dossier_path = tmp / "dossier_massillon.json"
            out_path = tmp / "out_massillon.json"
            pack_path.write_text(json.dumps(pack), encoding="utf-8")
            dossier = ingest_city.harvest_city("Massillon", "OH", acts="1", offline_mock=True)
            dossier_path.write_text(json.dumps(dossier), encoding="utf-8")

            # Ensure ANTHROPIC_API_KEY is completely absent and urllib.request.urlopen is never called
            clean_env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
            with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch(
                "anthropic_provider.load_anthropic_api_key", return_value=None
            ), mock.patch(
                "urllib.request.urlopen", side_effect=AssertionError("Network must not be called in --dry-run")
            ):
                polished, stats = comedy_pass.apply_comedy_pass(
                    pack,
                    provider="anthropic",
                    model=anthropic_provider.DEFAULT_SONNET_MODEL,
                    batch=True,
                    dry_run=True,
                    max_budget_usd=5.00,
                )
                self.assertEqual(polished, pack)
                anth = stats["anthropic_stats"]
                self.assertTrue(anth["dry_run"])
                self.assertTrue(anth["batch"])
                self.assertGreater(anth["estimated_input_tokens"], 200)
                self.assertGreater(anth["estimated_output_tokens"], 100)
                self.assertGreater(anth["estimated_cost_usd"], 0.0)
                self.assertLess(anth["estimated_cost_usd"], 0.50)

            # Also verify CLI --dry-run on comedy_pass.py and compile_pack.py with no key
            cp_proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "compile_pack.py"),
                    "--dossier",
                    str(dossier_path),
                    "--out",
                    str(out_path),
                    "--acts",
                    "1",
                    "--provider",
                    "anthropic",
                    "--batch",
                    "--dry-run",
                ],
                env=clean_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cp_proc.returncode, 0, msg=cp_proc.stderr)
            self.assertIn("[DRY-RUN] us_oh_massillon", cp_proc.stdout)
            self.assertIn("est_usd=$", cp_proc.stdout)
            self.assertFalse(out_path.exists())

            cm_proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "comedy_pass.py"),
                    "--pack",
                    str(pack_path),
                    "--provider",
                    "anthropic",
                    "--batch",
                    "--dry-run",
                ],
                env=clean_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cm_proc.returncode, 0, msg=cm_proc.stderr)
            self.assertIn("[DRY-RUN] Comedy pass us_oh_massillon", cm_proc.stdout)

    def test_max_budget_circuit_breaker_rejects_overspend_before_network(self) -> None:
        pack = self._make_mock_pack("Wooster", acts="1")

        def _forbid_network(*_args: Any, **_kwargs: Any) -> Tuple[int, bytes]:
            raise AssertionError("Budget guard must reject before any network call")

        client = anthropic_provider.AnthropicProvider(
            api_key="sk-ant-test-budget-00000000",
            http_request_fn=_forbid_network,
        )
        with self.assertRaises(anthropic_provider.BudgetExceededError):
            comedy_pass.apply_comedy_pass(
                pack,
                provider="anthropic",
                batch=True,
                dry_run=False,
                max_budget_usd=0.0001,
                anthropic_client=client,
            )

        with self.assertRaises(anthropic_provider.BudgetExceededError):
            comedy_pass.apply_comedy_pass(
                pack,
                provider="anthropic",
                batch=False,
                dry_run=True,
                max_budget_usd=0.0001,
                anthropic_client=client,
            )

    def test_mocked_message_batches_submit_poll_parse_resume_and_token_lock_fallback(self) -> None:
        pack = self._make_mock_pack("Alliance", acts="1")

        def _selective_mutating_rewriter(_cid: str, items: List[Dict[str, Any]]) -> Dict[str, str]:
            out: Dict[str, str] = {}
            for it in items:
                slot = it["slot"]
                orig = it["original"]
                if slot == "tour_guide.glitched":
                    # Mutate year & drop proper nouns -> MUST trigger immutable-token lock fallback
                    out[slot] = "Oh no, our downtown thing glitched in 1999!"
                elif slot == "intro_banner":
                    # Valid witty rewrite preserving every locked token verbatim
                    out[slot] = f"{orig} (Time-traveler tip: keep your receipt.)"
                else:
                    out[slot] = orig
            return out

        transport = _MockBatchTransport(
            batch_id="msgbatch_alliance_01",
            poll_states=["in_progress", "in_progress", "ended"],
            rewrite_fn=_selective_mutating_rewriter,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir) / "anthropic_batches"
            client = anthropic_provider.AnthropicProvider(
                api_key="sk-ant-test-batch-12345678",
                batch_cache_dir=cache_dir,
                http_request_fn=transport,
                sleep_fn=lambda _s: None,
                poll_interval_sec=0.0,
            )

            polished, stats = comedy_pass.apply_comedy_pass(
                pack,
                provider="anthropic",
                batch=True,
                dry_run=False,
                max_budget_usd=5.00,
                anthropic_client=client,
            )

            # Verify submit + poll + results download happened
            self.assertEqual(
                transport.calls,
                [
                    ("POST", "https://api.anthropic.com/v1/messages/batches"),
                    ("GET", "https://api.anthropic.com/v1/messages/batches/msgbatch_alliance_01"),
                    ("GET", "https://api.anthropic.com/v1/messages/batches/msgbatch_alliance_01"),
                    ("GET", "https://api.anthropic.com/v1/messages/batches/msgbatch_alliance_01/results"),
                ],
            )
            self.assertEqual(stats["fallbacks_triggered"], 1)
            self.assertGreaterEqual(stats["lines_polished"], 1)
            self.assertGreaterEqual(
                transport.requests_by_id["comedy_us_oh_alliance"]["params"]["max_tokens"],
                4096,
            )
            self.assertEqual(stats["fallback_details"][0]["slot"], "tour_guide.glitched")
            # Mutated tour_guide.glitched fell back to original template line
            self.assertEqual(
                polished["dialogue"]["tour_guide"]["glitched"],
                pack["dialogue"]["tour_guide"]["glitched"],
            )
            # Valid rewrite applied cleanly
            self.assertIn(
                "(Time-traveler tip: keep your receipt.)",
                polished["dialogue"]["intro_banner"],
            )
            self.assertEqual(stats["anthropic_stats"]["batch_id"], "msgbatch_alliance_01")
            self.assertFalse(stats["anthropic_stats"]["cache_hit"])
            self.assertEqual(stats["anthropic_stats"]["actual_input_tokens"], 1100)
            self.assertEqual(stats["anthropic_stats"]["actual_output_tokens"], 650)

            ok, errs = verify_graph.verify_pack_solvability(polished)
            self.assertTrue(ok, msg=errs)

            # Second run with same requests must hit cache with zero extra HTTP calls
            calls_before = len(transport.calls)
            polished2, stats2 = comedy_pass.apply_comedy_pass(
                pack,
                provider="anthropic",
                batch=True,
                dry_run=False,
                max_budget_usd=5.00,
                anthropic_client=client,
            )
            self.assertEqual(len(transport.calls), calls_before)
            self.assertTrue(stats2["anthropic_stats"]["cache_hit"])
            self.assertEqual(polished2, polished)

    def test_secret_hygiene_api_key_never_leaks_into_pack_cache_or_logs(self) -> None:
        fake_secret = "sk-ant-api03-SUPERSECRETKEY9876543210"
        pack = self._make_mock_pack("Dayton", acts="1")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            env_file = tmp / ".env"
            env_file.write_text(f'ANTHROPIC_API_KEY="{fake_secret}"\n', encoding="utf-8")
            cache_dir = tmp / "anthropic_batches"

            # 1) Verify load_anthropic_api_key reads .env cleanly
            clean_env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
            with mock.patch.dict(os.environ, clean_env, clear=True):
                loaded = anthropic_provider.load_anthropic_api_key(env_file)
                self.assertEqual(loaded, fake_secret)

            # 2) Verify HTTP error containing key is redacted before raising
            def _echoing_error_http(
                _m: str, _u: str, _h: Dict[str, str], _b: Optional[bytes], _t: int
            ) -> Tuple[int, bytes]:
                return 401, f"invalid key {fake_secret}".encode("utf-8")

            err_client = anthropic_provider.AnthropicProvider(
                env_path=env_file,
                batch_cache_dir=cache_dir,
                http_request_fn=_echoing_error_http,
            )
            with mock.patch.dict(os.environ, clean_env, clear=True):
                with self.assertRaises(anthropic_provider.AnthropicProviderError) as ctx:
                    comedy_pass.apply_comedy_pass(
                        pack,
                        provider="anthropic",
                        batch=False,
                        dry_run=False,
                        anthropic_client=err_client,
                    )
                self.assertNotIn(fake_secret, str(ctx.exception))
                self.assertIn("[REDACTED", str(ctx.exception))

            # 3) Verify successful batch run leaves zero trace of secret in pack JSON or cache JSON
            transport = _MockBatchTransport(batch_id="msgbatch_dayton_hygiene", poll_states=["ended"])
            ok_client = anthropic_provider.AnthropicProvider(
                env_path=env_file,
                batch_cache_dir=cache_dir,
                http_request_fn=transport,
                sleep_fn=lambda _s: None,
            )
            with mock.patch.dict(os.environ, clean_env, clear=True):
                polished, stats = comedy_pass.apply_comedy_pass(
                    pack,
                    provider="anthropic",
                    batch=True,
                    dry_run=False,
                    anthropic_client=ok_client,
                )

            serialized_pack = json.dumps(polished)
            serialized_stats = json.dumps(stats)
            self.assertNotIn(fake_secret, serialized_pack)
            self.assertNotIn(fake_secret, serialized_stats)
            self.assertNotIn("sk-ant-", serialized_pack)
            for cache_file in cache_dir.glob("*.json"):
                txt = cache_file.read_text(encoding="utf-8")
                self.assertNotIn(fake_secret, txt)
                self.assertNotIn("sk-ant-", txt)

    def test_ohio_wave_dry_run_and_mocked_live_preserves_existing_packs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            dossiers_dir = tmp / "dossiers"
            packs_dir = tmp / "public" / "packs"
            public_dir = tmp / "public"
            packs_dir.mkdir(parents=True, exist_ok=True)
            (public_dir / "assets" / "chars").mkdir(parents=True, exist_ok=True)
            (public_dir / "assets" / "chars" / "sprites.json").write_text(
                json.dumps({"shared": [], "packs": {}, "props": {}}), encoding="utf-8"
            )
            (packs_dir / "schema-v1.json").write_text(
                (REPO_ROOT / "public" / "packs" / "schema-v1.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (packs_dir / "schema-v2.json").write_text(
                (REPO_ROOT / "public" / "packs" / "schema-v2.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            # Seed existing Canton + Akron + Cleveland packs in tempdir manifest
            canton_marker = {"pack_id": "us_oh_canton", "sentinel": "DO_NOT_TOUCH"}
            akron_marker = {"pack_id": "us_oh_akron", "sentinel": "DO_NOT_TOUCH"}
            (packs_dir / "us_oh_canton.json").write_text(json.dumps(canton_marker), encoding="utf-8")
            (packs_dir / "us_oh_akron.json").write_text(json.dumps(akron_marker), encoding="utf-8")
            manifest_path = packs_dir / "manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "default_pack": "us_oh_canton",
                        "packs": [
                            {"pack_id": "us_oh_canton", "label": "Canton", "file": "packs/us_oh_canton.json"},
                            {"pack_id": "us_oh_akron", "label": "Akron", "file": "packs/us_oh_akron.json"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            # 1) Dry-run across all 10 Ohio cities: zero network, <= $5.00, manifest untouched
            dry_summary = build_ohio_wave.run_ohio_wave(
                acts="1",
                provider="anthropic",
                batch=True,
                dry_run=True,
                max_budget_usd=5.00,
                offline_mock=True,
                dossiers_dir=dossiers_dir,
                packs_dir=packs_dir,
                public_dir=public_dir,
                manifest_path=manifest_path,
                run_validate=False,
            )
            self.assertEqual(len(dry_summary["rows"]), 10)
            self.assertLessEqual(dry_summary["total_estimated_usd"], 5.00)
            self.assertEqual(dry_summary["failed_count"], 0)
            self.assertEqual(len(json.loads(manifest_path.read_text(encoding="utf-8"))["packs"]), 2)

            # 2) Mocked live wave for 3 cities (Akron skipped/protected, Massillon + Wooster built)
            transport = _MockBatchTransport(batch_id="msgbatch_wave_01", poll_states=["ended"])
            client = anthropic_provider.AnthropicProvider(
                api_key="sk-ant-test-wave-00000000",
                batch_cache_dir=tmp / "batch_cache",
                http_request_fn=transport,
                sleep_fn=lambda _s: None,
            )
            live_summary = build_ohio_wave.run_ohio_wave(
                cities=[("Akron", "OH"), ("Massillon", "OH"), ("Wooster", "OH")],
                acts="1",
                provider="anthropic",
                batch=True,
                dry_run=False,
                max_budget_usd=5.00,
                offline_mock=True,
                dossiers_dir=dossiers_dir,
                packs_dir=packs_dir,
                public_dir=public_dir,
                manifest_path=manifest_path,
                anthropic_client=client,
                run_validate=False,
            )
            self.assertEqual(live_summary["batch_id"], "msgbatch_wave_01")
            self.assertEqual(live_summary["failed_count"], 0)
            # Akron untouched
            self.assertEqual(
                json.loads((packs_dir / "us_oh_akron.json").read_text(encoding="utf-8")),
                akron_marker,
            )
            # Massillon + Wooster written with procedural SVG (bg_asset: None) & registered
            manifest_after = json.loads(manifest_path.read_text(encoding="utf-8"))
            ids_after = {p["pack_id"] for p in manifest_after["packs"]}
            self.assertEqual(ids_after, {"us_oh_canton", "us_oh_akron", "us_oh_massillon", "us_oh_wooster"})
            for pid in ("us_oh_massillon", "us_oh_wooster"):
                pdata = json.loads((packs_dir / f"{pid}.json").read_text(encoding="utf-8"))
                for scr in pdata["screens"]:
                    self.assertIsNone(scr["bg_asset"])
                ok, errs = verify_graph.verify_pack_solvability(pdata)
                self.assertTrue(ok, msg=errs)


if __name__ == "__main__":
    unittest.main()
