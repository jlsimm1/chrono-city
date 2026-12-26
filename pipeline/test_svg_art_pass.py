#!/usr/bin/env python3
"""
Offline mocked unit tests for `svg_art_pass.py`:
  - `--dry-run` cost estimation with zero network calls & no API key required
  - `--max-budget-usd` circuit breaker & `max_tokens >= 8192` + cache key inclusion
  - Strict `sanitize_and_validate_svg` security/XML/primitive/size/viewBox checks
  - Mocked Message Batches SVG write, pack JSON `bg_asset` wiring, fallback safety,
    Canton protection, `validate_packs` zero-404 check, and secret hygiene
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
import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import svg_art_pass  # noqa: E402
import validate_packs  # noqa: E402


def _make_valid_svg(num_rects: int = 18, extra: str = "") -> str:
    shapes = "\n".join(
        f'  <rect x="{10 + i * 20}" y="80" width="16" height="120" fill="#8B4535" stroke="#1A1625" stroke-width="2.5" />'
        for i in range(num_rects)
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 430" width="960" height="430">\n'
        '  <rect x="0" y="0" width="960" height="315" fill="#6D8BA6" />\n'
        '  <rect x="0" y="315" width="960" height="115" fill="#8E8377" stroke="#1A1625" stroke-width="3" />\n'
        f"{shapes}\n"
        f"{extra}\n"
        "</svg>"
    )


class _MockSvgBatchTransport:
    """In-memory mock of Anthropic /v1/messages/batches for SVG generation."""

    def __init__(
        self,
        *,
        batch_id: str = "msgbatch_svg_mock_001",
        fail_custom_ids: Optional[set] = None,
    ) -> None:
        self.batch_id = batch_id
        self.fail_custom_ids = fail_custom_ids or set()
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
            return 200, json.dumps(
                {
                    "id": self.batch_id,
                    "processing_status": "in_progress",
                    "results_url": None,
                }
            ).encode("utf-8")

        if method == "GET" and url.endswith(f"/v1/messages/batches/{self.batch_id}"):
            return 200, json.dumps(
                {
                    "id": self.batch_id,
                    "processing_status": "ended",
                    "results_url": f"https://api.anthropic.com/v1/messages/batches/{self.batch_id}/results",
                }
            ).encode("utf-8")

        if method == "GET" and url.endswith(f"/v1/messages/batches/{self.batch_id}/results"):
            lines: List[str] = []
            for cid in self.requests_by_id:
                if cid in self.fail_custom_ids:
                    svg_text = "<svg viewBox='0 0 960 430'><script>alert(1)</script></svg>"
                else:
                    svg_text = _make_valid_svg(18, f'<title>{cid}</title>')
                lines.append(
                    json.dumps(
                        {
                            "custom_id": cid,
                            "result": {
                                "type": "succeeded",
                                "message": {
                                    "content": [{"type": "text", "text": svg_text}],
                                    "usage": {"input_tokens": 900, "output_tokens": 3100},
                                },
                            },
                        }
                    )
                )
            return 200, ("\n".join(lines) + "\n").encode("utf-8")

        return 404, b'{"error":"not_found"}'


class TestSvgArtPass(unittest.TestCase):
    def _build_temp_packs(self, tmp: Path, cities: List[str]) -> Tuple[Path, Path]:
        public_dir = tmp / "public"
        packs_dir = public_dir / "packs"
        packs_dir.mkdir(parents=True, exist_ok=True)
        for schema_name in ("schema-v1.json", "schema-v2.json"):
            (packs_dir / schema_name).write_text(
                (REPO_ROOT / "public" / "packs" / schema_name).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        manifest_entries = []
        for city in cities:
            dossier = ingest_city.harvest_city(
                city=city, state="OH", country="US", acts="1", offline_mock=True
            )
            pack, _ = compile_pack.compile_and_verify(dossier, acts="1", apply_comedy=False)
            pid = pack["pack_id"]
            (packs_dir / f"{pid}.json").write_text(
                json.dumps(pack, indent=2), encoding="utf-8"
            )
            manifest_entries.append(
                {
                    "pack_id": pid,
                    "city_name": city,
                    "state_region": "Ohio",
                    "file": f"packs/{pid}.json",
                    "acts": 1,
                }
            )
        (packs_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "default_pack": manifest_entries[0]["pack_id"],
                    "packs": manifest_entries,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return packs_dir, public_dir

    def test_dry_run_cost_estimation_zero_network_and_no_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            packs_dir, public_dir = self._build_temp_packs(tmp, ["Massillon", "Wooster"])

            clean_env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
            with mock.patch.dict(os.environ, clean_env, clear=True), mock.patch(
                "anthropic_provider.load_anthropic_api_key", return_value=None
            ), mock.patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("Network must not be called during --dry-run"),
            ):
                summary = svg_art_pass.run_svg_art_pass(
                    ["us_oh_massillon", "us_oh_wooster"],
                    provider="anthropic",
                    model=anthropic_provider.DEFAULT_SONNET_MODEL,
                    batch=True,
                    dry_run=True,
                    max_budget_usd=5.00,
                    packs_dir=packs_dir,
                    public_dir=public_dir,
                )

            self.assertTrue(summary["dry_run"])
            self.assertGreaterEqual(summary["max_tokens"], 8192)
            self.assertGreater(summary["total_input_tokens"], 0)
            self.assertGreater(summary["total_output_tokens"], 0)
            self.assertGreater(summary["total_estimated_usd"], 0.0)
            self.assertLess(summary["total_estimated_usd"], 5.00)
            self.assertFalse((public_dir / "assets").exists())

            # Subprocess CLI --dry-run with stripped ANTHROPIC_API_KEY
            proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "svg_art_pass.py"),
                    "--packs",
                    "us_oh_massillon",
                    "us_oh_wooster",
                    "--provider",
                    "anthropic",
                    "--batch",
                    "--dry-run",
                    "--max-budget-usd",
                    "5.00",
                    "--packs-dir",
                    str(packs_dir),
                    "--public-dir",
                    str(public_dir),
                ],
                env=clean_env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("[DRY-RUN]", proc.stdout)
            self.assertIn("us_oh_massillon", proc.stdout)
            self.assertIn("us_oh_wooster", proc.stdout)

    def test_budget_circuit_breaker_and_max_tokens_headroom(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            packs_dir, public_dir = self._build_temp_packs(tmp, ["Massillon"])

            with mock.patch(
                "urllib.request.urlopen",
                side_effect=AssertionError("Budget guard must trip before network"),
            ):
                with self.assertRaises(anthropic_provider.BudgetExceededError):
                    svg_art_pass.run_svg_art_pass(
                        ["us_oh_massillon"],
                        provider="anthropic",
                        batch=True,
                        dry_run=False,
                        max_budget_usd=0.001,
                        packs_dir=packs_dir,
                        public_dir=public_dir,
                        anthropic_client=anthropic_provider.AnthropicProvider(
                            api_key="sk-ant-test-unused"
                        ),
                    )

            # Verify cache key changes when max_tokens changes & includes max_tokens
            sample_req = [{"custom_id": "c1", "params": {"max_tokens": 8192}}]
            k_8192 = svg_art_pass.make_svg_batch_cache_key(
                sample_req, model="claude-sonnet-5-6", max_tokens=8192
            )
            k_10000 = svg_art_pass.make_svg_batch_cache_key(
                sample_req, model="claude-sonnet-5-6", max_tokens=10000
            )
            self.assertIn("8192", k_8192)
            self.assertIn("10000", k_10000)
            self.assertNotEqual(k_8192, k_10000)

    def test_sanitize_and_validate_svg_rejections_and_acceptance(self) -> None:
        # 1. Valid fenced SVG passes and normalizes
        fenced = f"```svg\n{_make_valid_svg(16)}\n```"
        ok, clean, reasons = svg_art_pass.sanitize_and_validate_svg(fenced)
        self.assertTrue(ok, msg=f"Unexpected rejection: {reasons}")
        self.assertIsNotNone(clean)
        self.assertIn('viewBox="0 0 960 430"', clean)

        # 2. Reject <script>
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(
            _make_valid_svg(16, "<script>alert(1)</script>")
        )
        self.assertFalse(ok)
        self.assertTrue(any("script" in r for r in reasons))

        # 3. Reject onclick / on* event attributes
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(
            _make_valid_svg(16, '<rect x="1" y="1" width="5" height="5" onclick="alert(1)" />')
        )
        self.assertFalse(ok)
        self.assertTrue(any("onclick" in r for r in reasons))

        # 4. Reject <foreignObject>
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(
            _make_valid_svg(16, '<foreignObject x="0" y="0" width="10" height="10"></foreignObject>')
        )
        self.assertFalse(ok)
        self.assertTrue(any("foreignobject" in r for r in reasons))

        # 5. Reject external href="https://..."
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(
            _make_valid_svg(16, '<use href="https://evil.example/sprite.svg#x" />')
        )
        self.assertFalse(ok)
        self.assertTrue(any("external_url" in r or "href" in r for r in reasons))

        # 6. Reject javascript: URI
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(
            _make_valid_svg(16, '<use href="javascript:alert(1)" />')
        )
        self.assertFalse(ok)
        self.assertTrue(any("unsafe_uri_scheme" in r for r in reasons))

        # 7. Reject malformed XML
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 430"><rect></svg>'
        )
        self.assertFalse(ok)
        self.assertTrue(any("malformed_xml" in r for r in reasons))

        # 8. Reject empty / under-detailed SVG (< 15 primitives)
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(_make_valid_svg(3))
        self.assertFalse(ok)
        self.assertTrue(any("insufficient_primitives" in r for r in reasons))

        # 9. Reject invalid viewBox
        bad_vb = _make_valid_svg(16).replace('viewBox="0 0 960 430"', 'viewBox="0 0 800 600"')
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(bad_vb)
        self.assertFalse(ok)
        self.assertTrue(any("invalid_viewbox" in r for r in reasons))

        # 10. Reject > 100 KB
        huge = _make_valid_svg(16, f"<!-- {'A' * (101 * 1024)} -->")
        ok, _, reasons = svg_art_pass.sanitize_and_validate_svg(huge)
        self.assertFalse(ok)
        self.assertTrue(any("exceeds_100kb" in r for r in reasons))

    def test_mocked_batch_write_fallback_validation_and_secret_hygiene(self) -> None:
        fake_secret = "sk-ant-api03-SVG-SUPER-SECRET-99999999"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            packs_dir, public_dir = self._build_temp_packs(tmp, ["Alliance", "Dayton"])
            cache_dir = tmp / "batch_cache"

            # Fail one screen (dayton/past_alley) to verify safe fallback leaves bg_asset None
            transport = _MockSvgBatchTransport(
                batch_id="msgbatch_svg_test_99",
                fail_custom_ids={"svg__us_oh_dayton__past_alley"},
            )
            client = anthropic_provider.AnthropicProvider(
                api_key=fake_secret,
                model="claude-sonnet-5-6",
                batch_cache_dir=cache_dir,
                http_request_fn=transport,
                sleep_fn=lambda _s: None,
            )

            summary = svg_art_pass.run_svg_art_pass(
                ["us_oh_alliance", "us_oh_dayton"],
                provider="anthropic",
                model="claude-sonnet-5-6",
                batch=True,
                dry_run=False,
                max_budget_usd=5.00,
                packs_dir=packs_dir,
                public_dir=public_dir,
                anthropic_client=client,
            )

            self.assertFalse(summary["dry_run"])
            self.assertEqual(summary["batch_id"], "msgbatch_svg_test_99")
            self.assertEqual(summary["total_svgs_generated"], 7)
            self.assertEqual(summary["total_fallbacks"], 1)

            # Assert max_tokens >= 8192 on every submitted request
            self.assertEqual(len(transport.requests_by_id), 8)
            for req in transport.requests_by_id.values():
                self.assertGreaterEqual(req["params"]["max_tokens"], 8192)

            # Verify Alliance has all 4 SVGs wired, Dayton has 3 wired and past_alley left None
            alliance_data = json.loads((packs_dir / "us_oh_alliance.json").read_text(encoding="utf-8"))
            for scr in alliance_data["screens"]:
                self.assertEqual(
                    scr["bg_asset"],
                    f"assets/packs/us_oh_alliance/bg_{scr['screen_id']}.svg",
                )
                self.assertTrue((public_dir / scr["bg_asset"]).is_file())

            dayton_data = json.loads((packs_dir / "us_oh_dayton.json").read_text(encoding="utf-8"))
            dayton_screens = {s["screen_id"]: s for s in dayton_data["screens"]}
            self.assertIsNone(dayton_screens["past_alley"]["bg_asset"])
            self.assertFalse((public_dir / "assets/packs/us_oh_dayton/bg_past_alley.svg").exists())
            self.assertEqual(
                dayton_screens["present_plaza"]["bg_asset"],
                "assets/packs/us_oh_dayton/bg_present_plaza.svg",
            )

            # Validator passes with zero 404s
            self.assertEqual(validate_packs.validate_all(packs_dir=packs_dir, public_dir=public_dir, verbose=False), 0)

            # Re-running without --overwrite hits cache / skips already-wired screens
            summary2 = svg_art_pass.run_svg_art_pass(
                ["us_oh_alliance"],
                provider="anthropic",
                model="claude-sonnet-5-6",
                batch=True,
                dry_run=False,
                packs_dir=packs_dir,
                public_dir=public_dir,
                anthropic_client=client,
            )
            self.assertEqual(summary2["total_svgs_generated"], 0)

            # Zero-secret hygiene across cache, SVGs, and pack JSONs
            for fpath in list(cache_dir.glob("*.json")) + list(packs_dir.glob("*.json")) + list((public_dir / "assets").rglob("*.svg")):
                self.assertNotIn(fake_secret, fpath.read_text(encoding="utf-8"))

    def test_fable_adaptive_low_effort_and_v1_dict_screens(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            packs_dir, public_dir = self._build_temp_packs(tmp, ["Akron"])
            # Convert temp Akron copy to schema-v1 dict screens format
            akron_path = packs_dir / "us_oh_akron.json"
            akron_v1 = {
                "pack_id": "us_oh_akron",
                "city_metadata": {
                    "city_name": "Akron",
                    "state_region": "Ohio",
                    "coordinates": {"lat": 41.0814, "lng": -81.519},
                    "eras": {"present_year": 2026, "past_year": 1920},
                    "time_machine_core": {"historic_brand": "Akron Works", "flavor_text": "1920 core"},
                    "threatened_modern_landmark": {"real_name": "Goodyear Airdock", "glitched_name": "Balloon Museum"},
                },
                "screens": {
                    "present_plaza": {"title": "Lock 3 Plaza (2026)", "subtitle": "Downtown Akron"},
                    "past_hub": {"title": "Goodyear Plant #1 (1920)", "subtitle": "Hangar"},
                },
                "templates": {
                    "FOUNDING_EVENT_NODE": {},
                    "LOCAL_INVENTION_FIX": {},
                    "LONGEST_RUNNING_BIZ_CLUE": {},
                    "FOUNDER_RIPPLE_BLOCKER": {},
                },
                "items": {},
                "dialogue": {},
                "act2_hook": "Alert!",
            }
            akron_path.write_text(json.dumps(akron_v1, indent=2), encoding="utf-8")

            transport = _MockSvgBatchTransport(batch_id="msgbatch_fable_v1_01")
            client = anthropic_provider.AnthropicProvider(
                api_key="sk-ant-test-fable-unused",
                model="claude-fable-5-2",
                batch_cache_dir=tmp / "cache",
                http_request_fn=transport,
                sleep_fn=lambda _s: None,
            )
            summary = svg_art_pass.run_svg_art_pass(
                ["us_oh_akron"],
                provider="anthropic",
                model="claude-fable-5-2",
                batch=True,
                dry_run=False,
                max_tokens=12288,
                packs_dir=packs_dir,
                public_dir=public_dir,
                anthropic_client=client,
            )
            self.assertEqual(summary["total_svgs_generated"], 2)
            self.assertEqual(summary["total_fallbacks"], 0)
            for req in transport.requests_by_id.values():
                self.assertEqual(req["params"].get("thinking"), {"type": "adaptive"})
                self.assertEqual(req["params"].get("output_config"), {"effort": "low"})

            updated = json.loads(akron_path.read_text(encoding="utf-8"))
            self.assertIsInstance(updated["screens"], dict)
            self.assertEqual(
                updated["screens"]["present_plaza"]["bg_asset"],
                "assets/packs/us_oh_akron/bg_present_plaza.svg",
            )
            self.assertEqual(
                updated["screens"]["past_hub"]["bg_asset"],
                "assets/packs/us_oh_akron/bg_past_hub.svg",
            )
            self.assertEqual(validate_packs.validate_all(packs_dir=packs_dir, public_dir=public_dir, verbose=False), 0)


if __name__ == "__main__":
    unittest.main()
