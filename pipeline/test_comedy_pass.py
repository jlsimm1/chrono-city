#!/usr/bin/env python3
"""Unit tests for pipeline/comedy_pass.py (token locking & safe fallback)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent
sys.path.insert(0, str(PIPELINE_DIR))

import comedy_pass  # noqa: E402
import compile_pack  # noqa: E402
import ingest_city  # noqa: E402
import verify_graph  # noqa: E402


class TestComedyPass(unittest.TestCase):
    def _build_cleveland_pack(self, apply_comedy: bool = True) -> dict:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="rich",
        )
        pack, _ = compile_pack.compile_and_verify(dossier, acts="auto", apply_comedy=apply_comedy)
        return pack

    def test_deterministic_comedy_pass_preserves_tokens_and_solvability(self) -> None:
        pack = self._build_cleveland_pack(apply_comedy=False)
        polished, stats = comedy_pass.apply_comedy_pass(pack)
        self.assertFalse(stats["skipped_handcrafted"])
        self.assertGreater(stats["lines_inspected"], 15)
        self.assertGreater(stats["lines_polished"], 5)
        self.assertEqual(stats["fallbacks_triggered"], 0)

        # Idempotent: running comedy pass a second time yields 0 changes
        polished_again, stats_again = comedy_pass.apply_comedy_pass(polished)
        self.assertEqual(stats_again["lines_polished"], 0)
        self.assertEqual(stats_again["fallbacks_triggered"], 0)
        self.assertEqual(polished_again, polished)

        ok, errs = verify_graph.verify_pack_solvability(polished)
        self.assertTrue(ok, msg=f"Comedy pass broke solvability: {errs}")

    def test_falls_back_safely_on_mutated_year_or_proper_noun(self) -> None:
        pack = self._build_cleveland_pack()
        tokens = comedy_pass.extract_immutable_tokens(pack)
        original = pack["dialogue"]["tour_guide"]["glitched"]

        def _bad_year_rewriter(_orig: str, _ctx: dict, _locked: list[str]) -> str:
            return "Help! Cleveland Museum of Art glitched into 'Cleveland Inflatable Flamingo Conservatory' back in 1999!"

        final_text, changed, fell_back, reasons = comedy_pass.polish_line(
            original, {"slot": "tour_guide.glitched"}, tokens, rewriter=_bad_year_rewriter
        )
        self.assertEqual(final_text, original)
        self.assertFalse(changed)
        self.assertTrue(fell_back)
        self.assertTrue(any("1931" in r or "unverified_year" in r or "Visit Cleveland" in r for r in reasons))

    def test_falls_back_safely_on_mutated_combo_item_or_flag(self) -> None:
        pack = self._build_cleveland_pack()
        tokens = comedy_pass.extract_immutable_tokens(pack)
        sample = "Use item_greased_bearing for FLAG_SEATING_FIXED or enter 17-96-31 at Cleveland."

        # Mutate combination code
        ok_combo, reasons_combo = comedy_pass.verify_tokens_preserved(
            sample,
            "Use item_greased_bearing for FLAG_SEATING_FIXED or enter 99-99-99 at Cleveland.",
            tokens,
        )
        self.assertFalse(ok_combo)
        self.assertTrue(any("17-96-31" in r for r in reasons_combo))

        # Mutate item_id
        ok_item, reasons_item = comedy_pass.verify_tokens_preserved(
            sample,
            "Use item_wrong_part for FLAG_SEATING_FIXED or enter 17-96-31 at Cleveland.",
            tokens,
        )
        self.assertFalse(ok_item)
        self.assertTrue(any("item_greased_bearing" in r for r in reasons_item))

        # Mutate flag name
        ok_flag, reasons_flag = comedy_pass.verify_tokens_preserved(
            sample,
            "Use item_greased_bearing for FLAG_BROKEN_NAME or enter 17-96-31 at Cleveland.",
            tokens,
        )
        self.assertFalse(ok_flag)
        self.assertTrue(any("FLAG_SEATING_FIXED" in r for r in reasons_flag))

        # Valid witty rewrite preserving every locked token passes cleanly
        good_rewrite = "Slap item_greased_bearing on there to unlock FLAG_SEATING_FIXED—or punch 17-96-31 in Cleveland!"
        final_text, changed, fell_back, reasons = comedy_pass.polish_line(
            sample,
            {"slot": "custom"},
            tokens,
            rewriter=lambda _o, _c, _l: good_rewrite,
        )
        self.assertTrue(changed)
        self.assertFalse(fell_back)
        self.assertEqual(reasons, [])
        self.assertEqual(final_text, good_rewrite)

    def test_handcrafted_canton_is_skipped_by_default(self) -> None:
        for pid in ("us_oh_canton", "us_oh_akron"):
            pack_path = REPO_ROOT / "public" / "packs" / f"{pid}.json"
            pack_data = json.loads(pack_path.read_text(encoding="utf-8"))
            polished, stats = comedy_pass.apply_comedy_pass(pack_data)
            self.assertTrue(stats["skipped_handcrafted"], msg=pid)
            self.assertEqual(polished, pack_data, msg=pid)

    def test_live_compiled_packs_pass_comedy_gate_with_zero_fallbacks(self) -> None:
        for pid in (
            "us_oh_cleveland",
            "us_oh_marietta",
            "us_oh_north_canton",
            "us_oh_columbus",
            "us_pa_pittsburgh",
        ):
            pack_path = REPO_ROOT / "public" / "packs" / f"{pid}.json"
            pack_data = json.loads(pack_path.read_text(encoding="utf-8"))
            polished, stats = comedy_pass.apply_comedy_pass(pack_data)
            self.assertFalse(stats["skipped_handcrafted"], msg=pid)
            self.assertGreater(stats["lines_inspected"], 10, msg=pid)
            self.assertEqual(stats["fallbacks_triggered"], 0, msg=f"{pid}: {stats['fallback_details']}")
            ok, errs = verify_graph.verify_pack_solvability(polished)
            self.assertTrue(ok, msg=f"{pid} comedy gate broke solvability: {errs}")

    def test_act2_act3_banners_and_expansion_actions_preserve_tokens(self) -> None:
        pack = self._build_cleveland_pack()
        polished, stats = comedy_pass.apply_comedy_pass(pack)
        self.assertEqual(stats["fallbacks_triggered"], 0)
        act2_banner = polished["dialogue"]["act2"]["intro_banner"]
        act3_banner = polished["dialogue"]["act3"]["intro_banner"]
        act2_year = str(pack["acts"][1]["available_eras"][0])
        future_year = str(pack["city_metadata"]["eras"]["future_year"])
        self.assertIn("CHRONOMETER ALERT:", act2_banner)
        self.assertIn("FINAL CHRONOMETER SURGE:", act3_banner)
        self.assertIn(act2_year, act2_banner)
        self.assertIn(future_year, act3_banner)
        # Idempotent: applying comedy pass again does not duplicate punchlines
        self.assertEqual(act2_banner.count("swept under the rug"), 1)
        self.assertEqual(act3_banner.count("Time-buckle up!"), 1)

        action_texts = [
            ent["action"].get("missing_text", "")
            for scr in polished["screens"]
            for ent in scr.get("entities", [])
            if isinstance(ent.get("action"), dict)
        ]
        self.assertTrue(any("No brute-forcing the timeline today!" in txt for txt in action_texts))

    def test_polish_line_safe_fallbacks_on_exception_empty_and_extra_tokens(self) -> None:
        pack = self._build_cleveland_pack()
        tokens = comedy_pass.extract_immutable_tokens(pack)
        sample = "Check 'Cleveland Lakefront' in 1931 with item_quarter for FLAG_TEST_OK."

        def _raising_rewriter(_o: str, _c: dict, _l: list[str]) -> str:
            raise RuntimeError("mock llm timeout")

        out_exc, ch_exc, fb_exc, r_exc = comedy_pass.polish_line(sample, {}, tokens, rewriter=_raising_rewriter)
        self.assertEqual(out_exc, sample)
        self.assertFalse(ch_exc)
        self.assertTrue(fb_exc)
        self.assertIn("rewriter_exception:RuntimeError", r_exc)

        out_empty, ch_empty, fb_empty, r_empty = comedy_pass.polish_line(
            sample, {}, tokens, rewriter=lambda _o, _c, _l: "   "
        )
        self.assertEqual(out_empty, sample)
        self.assertFalse(ch_empty)
        self.assertTrue(fb_empty)
        self.assertIn("empty_candidate", r_empty)

        # Hallucinated extra item_id, flag, combo, or unverified year must trigger fallback
        for bad_line, expected_reason in (
            (f"{sample} Plus item_hallucinated_wrench!", "unexpected_item_id:item_hallucinated_wrench"),
            (f"{sample} Unlocks FLAG_FAKE_DOOR!", "unexpected_flag:FLAG_FAKE_DOOR"),
            (f"{sample} Try 12-34-56!", "unexpected_combination_code:12-34-56"),
            (f"{sample} Circa 1899!", "unverified_year:1899"),
            ("Check Cleveland Lakefront in 1931 with item_quarter for FLAG_TEST_OK.", "missing_quoted_clues:'Cleveland Lakefront'"),
        ):
            out_bad, ch_bad, fb_bad, reasons_bad = comedy_pass.polish_line(
                sample, {}, tokens, rewriter=lambda _o, _c, _l, txt=bad_line: txt
            )
            self.assertEqual(out_bad, sample)
            self.assertFalse(ch_bad)
            self.assertTrue(fb_bad)
            self.assertIn(expected_reason, reasons_bad)

    def test_cli_comedy_pass_dry_run_and_out_in_tempdir(self) -> None:
        pack = self._build_cleveland_pack()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            in_path = tmp / "us_oh_cleveland.json"
            out_path = tmp / "polished.json"
            in_path.write_text(json.dumps(pack), encoding="utf-8")

            dry_proc = subprocess.run(
                [sys.executable, str(PIPELINE_DIR / "comedy_pass.py"), "--pack", str(in_path), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry_proc.returncode, 0, msg=dry_proc.stderr)
            self.assertIn("[OK] Comedy pass us_oh_cleveland", dry_proc.stdout)
            self.assertFalse(out_path.exists())

            write_proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "comedy_pass.py"),
                    "--pack",
                    str(in_path),
                    "--out",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(write_proc.returncode, 0, msg=write_proc.stderr)
            written = json.loads(out_path.read_text(encoding="utf-8"))
            ok, errs = verify_graph.verify_pack_solvability(written)
            self.assertTrue(ok, msg=errs)


if __name__ == "__main__":
    unittest.main()
