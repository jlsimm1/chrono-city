#!/usr/bin/env python3
"""Offline unit tests for pipeline/ingest_city.py (deterministic, zero network)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

PIPELINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE_DIR))

import ingest_city  # noqa: E402


REQUIRED_SLOT_KEYS = {
    "THREATENED_MODERN_LANDMARK",
    "FOUNDING_EVENT_NODE",
    "LOCAL_INVENTION_FIX",
    "LONGEST_RUNNING_BIZ_CLUE",
    "FOUNDER_RIPPLE_BLOCKER",
}


class TestIngestCityOffline(unittest.TestCase):
    def test_rich_city_offline_mock_resolves_all_slots_and_multi_act(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="rich",
        )
        self.assertEqual(dossier["pack_id"], "us_oh_cleveland")
        self.assertEqual(set(dossier["act1_slots"].keys()), REQUIRED_SLOT_KEYS)
        self.assertGreaterEqual(dossier["richness_score"], 75)
        self.assertEqual(dossier["recommended_acts"], 3)
        self.assertEqual(dossier["architectural_theme"], "rust_belt_brick")
        self.assertTrue(dossier["expansion_eras"])
        for slot_id, slot in dossier["act1_slots"].items():
            self.assertTrue(slot["value"], f"Empty value in {slot_id}")
            self.assertTrue(slot["summary"], f"Empty summary in {slot_id}")
            self.assertTrue(slot["source_url"], f"Empty source_url in {slot_id}")
            self.assertFalse(slot["fallback_used"], f"Unexpected fallback on rich fixture for {slot_id}")
            self.assertIsNotNone(slot["lat"])
            self.assertIsNotNone(slot["lng"])

        ev_year = dossier["act1_slots"]["FOUNDING_EVENT_NODE"]["year"]
        self.assertIsNotNone(ev_year)
        self.assertTrue(1870 <= ev_year <= 1945)

    def test_sparse_town_offline_mock_uses_graceful_fallbacks(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Mockville",
            state="Ohio",
            country="US",
            acts="auto",
            offline_mock=True,
            mock_profile="sparse",
        )
        self.assertEqual(dossier["pack_id"], "us_oh_mockville")
        self.assertEqual(set(dossier["act1_slots"].keys()), REQUIRED_SLOT_KEYS)
        self.assertEqual(dossier["recommended_acts"], 1)
        self.assertLess(dossier["richness_score"], 55)

        self.assertTrue(dossier["act1_slots"]["LOCAL_INVENTION_FIX"]["fallback_used"])
        self.assertTrue(dossier["act1_slots"]["LONGEST_RUNNING_BIZ_CLUE"]["fallback_used"])
        self.assertTrue(dossier["act1_slots"]["FOUNDER_RIPPLE_BLOCKER"]["fallback_used"])
        self.assertIn("Ohio Buckeye Tree", dossier["act1_slots"]["FOUNDER_RIPPLE_BLOCKER"]["value"])

    def test_acts_override_respected(self) -> None:
        dossier = ingest_city.harvest_city(
            city="Cleveland",
            state="OH",
            acts="2",
            offline_mock=True,
            mock_profile="rich",
        )
        self.assertEqual(dossier["recommended_acts"], 2)
        self.assertEqual(dossier["auto_recommended_acts"], 3)

    def test_http_cache_and_backoff_non_fatal_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_session = mock.Mock()
            rate_limited = mock.Mock(status_code=429, headers={"Retry-After": "0"})
            ok_resp = mock.Mock(status_code=200, headers={})
            ok_resp.json.return_value = {"ok": True, "items": [1, 2]}
            ok_resp.raise_for_status.return_value = None
            fake_session.request.side_effect = [rate_limited, ok_resp]

            client = ingest_city.HttpCacheClient(
                cache_dir=Path(tmpdir),
                refresh=False,
                session=fake_session,
            )
            warnings: list[str] = []
            with mock.patch("ingest_city.time.sleep"):
                first = client.request_json(
                    "test_api",
                    "GET",
                    "https://example.org/data",
                    params={"q": "cleveland"},
                    backoff_base=0.01,
                    warnings=warnings,
                )
            self.assertEqual(first, {"ok": True, "items": [1, 2]})
            self.assertEqual(client.stats["network_requests"], 2)

            # Second call hits disk cache without calling session.request
            second = client.request_json(
                "test_api",
                "GET",
                "https://example.org/data",
                params={"q": "cleveland"},
                warnings=warnings,
            )
            self.assertEqual(second, {"ok": True, "items": [1, 2]})
            self.assertEqual(client.stats["cache_hits"], 1)
            self.assertEqual(fake_session.request.call_count, 2)

            # Timeout returns None and logs warning instead of raising
            fake_session.request.side_effect = requests.Timeout("read timed out")
            client_refresh = ingest_city.HttpCacheClient(
                cache_dir=Path(tmpdir),
                refresh=True,
                session=fake_session,
            )
            with mock.patch("ingest_city.time.sleep"):
                timed_out = client_refresh.request_json(
                    "slow_api",
                    "GET",
                    "https://example.org/slow",
                    max_retries=2,
                    backoff_base=0.01,
                    warnings=warnings,
                )
            self.assertIsNone(timed_out)
            self.assertEqual(len(warnings), 1)
            self.assertIn("slow_api", warnings[0])

    def test_cli_offline_mock_writes_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "mock_out.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(PIPELINE_DIR / "ingest_city.py"),
                    "--city",
                    "Mockville",
                    "--state",
                    "OH",
                    "--country",
                    "US",
                    "--acts",
                    "auto",
                    "--offline-mock",
                    "--out",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_path.exists())
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(data["pack_id"], "us_oh_mockville")
            self.assertEqual(set(data["act1_slots"].keys()), REQUIRED_SLOT_KEYS)

    def test_canton_acts_1_to_3_graph_walk_and_live_packs_untouched(self) -> None:
        canton_path = PIPELINE_DIR.parent / "public" / "packs" / "us_oh_canton.json"
        akron_path = PIPELINE_DIR.parent / "public" / "packs" / "us_oh_akron.json"
        self.assertTrue(canton_path.exists())
        self.assertTrue(akron_path.exists())

        canton = json.loads(canton_path.read_text(encoding="utf-8"))
        self.assertEqual(canton["schema_version"], 2)
        self.assertEqual([a["act_number"] for a in canton["acts"]], [1, 2, 3])

        screens = {s["screen_id"]: s for s in canton["screens"]}
        for act in canton["acts"]:
            act_num = act["act_number"]
            act_screens = set(act["screens"])
            self.assertIn(act["default_screen"], screens)
            visited = set()
            queue = [act["default_screen"]]
            while queue:
                cur = queue.pop(0)
                if cur in visited:
                    continue
                visited.add(cur)
                for ex in screens[cur].get("exits", []):
                    tgt = ex["target_screen"]
                    self.assertIn(tgt, screens, f"Broken exit {tgt} in {cur}")
                    if tgt in act_screens and tgt not in visited:
                        queue.append(tgt)
                for mn in canton["map_nodes"]:
                    if mn["act_number"] == act_num:
                        for scr in mn["era_screens"].values():
                            self.assertIn(scr, screens, f"Broken map_node {mn['node_id']} -> {scr}")
                            if scr in act_screens and scr not in visited:
                                queue.append(scr)
            self.assertEqual(visited, act_screens, f"Unreachable screens in Act {act_num}: {act_screens - visited}")

    def test_suburban_geo_bleed_prevention_prioritizes_exact_city_entities(self) -> None:
        suburb_geo = {
            "lat": 40.8759,
            "lng": -81.4023,
            "nominatim_bbox": {
                "south": 40.8531,
                "north": 40.9009,
                "west": -81.4243,
                "east": -81.3636,
            },
        }
        gs_r, op_r = ingest_city.compute_radial_search_meters(suburb_geo, has_exact_matches=True)
        self.assertLess(gs_r, 2500)
        self.assertLess(op_r, 2500)

        # Exact P131 landmark must beat a higher-tier radial GeoSearch spillover landmark
        exact_lm = {
            "qid": "Q142389079",
            "name": "Hoover Company Historic District",
            "category": "heritage_site",
            "exact_city_match": True,
            "lat": 40.87645,
            "lng": -81.40095,
        }
        spillover_lm = {
            "qid": None,
            "name": "Hall of Fame Bridge",
            "category": "geosearch_landmark",
            "exact_city_match": False,
            "lat": 40.8696,
            "lng": -81.4304,
            "summary": "Bridge in Canton, Ohio.",
        }
        ordered_lm = sorted([spillover_lm, exact_lm], key=lambda x: ingest_city._landmark_priority(x, "North Canton"))
        self.assertEqual(ordered_lm[0]["name"], "Hoover Company Historic District")

        # Company matching exact city landmark beats external HQ relocation
        timken = {
            "name": "Timken Company",
            "product": "lithium grease",
            "inception_year": 1899,
            "formed_in_city": False,
            "hq_in_city": True,
        }
        hoover = {
            "name": "The Hoover Company",
            "product": "vacuum cleaner",
            "inception_year": 1908,
            "formed_in_city": False,
            "hq_in_city": True,
        }
        tokens = ingest_city._extract_exact_landmark_tokens([exact_lm], "North Canton")
        ordered_comp = sorted([timken, hoover], key=lambda c: ingest_city._company_priority(c, tokens))
        self.assertEqual(ordered_comp[0]["name"], "The Hoover Company")


if __name__ == "__main__":
    unittest.main()
