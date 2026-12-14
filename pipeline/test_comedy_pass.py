#!/usr/bin/env python3
"""Unit tests for pipeline/comedy_pass.py (token locking & safe fallback)."""

from __future__ import annotations

import json
import sys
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
    def _build_cleveland_pack(self) -> dict:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="rich",
        )
        pack, _ = compile_pack.compile_and_verify(dossier, acts="auto")
        return pack

    def test_deterministic_comedy_pass_preserves_tokens_and_solvability(self) -> None:
        pack = self._build_cleveland_pack()
        polished, stats = comedy_pass.apply_comedy_pass(pack)
        self.assertFalse(stats["skipped_handcrafted"])
        self.assertGreater(stats["lines_inspected"], 15)
        self.assertGreater(stats["lines_polished"], 5)
        self.assertEqual(stats["fallbacks_triggered"], 0)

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
        canton_path = REPO_ROOT / "public" / "packs" / "us_oh_canton.json"
        canton = json.loads(canton_path.read_text(encoding="utf-8"))
        polished, stats = comedy_pass.apply_comedy_pass(canton)
        self.assertTrue(stats["skipped_handcrafted"])
        self.assertEqual(polished, canton)


if __name__ == "__main__":
    unittest.main()
