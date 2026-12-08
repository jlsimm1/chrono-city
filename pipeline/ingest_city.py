#!/usr/bin/env python3
"""
Chrono-City Phase 4 — Sprint 4A: Multi-Source Fact Harvester.

Queries OpenStreetMap Nominatim & Overpass, Wikidata SPARQL + wbgetentities,
Wikipedia REST API, NPS National Register of Historic Places (NRHP), and
Library of Congress Chronicling America to build a cited, schema-v2-ready
city_dossier.json with canonical Act 1 slots, richness scoring, expansion eras,
and architectural theme seeds.

Usage:
    python pipeline/ingest_city.py --city "Cleveland" --state "OH" --country "US"
    python pipeline/ingest_city.py --city "Akron" --state "OH" --acts auto
    python pipeline/ingest_city.py --city "Mockville" --state "OH" --offline-mock
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

DEFAULT_USER_AGENT = (
    "ChronoCityFactHarvester/1.0 "
    "(https://github.com/chrono-city; offline-dossier-builder)"
)
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / ".cache"
DEFAULT_DOSSIERS_DIR = Path(__file__).resolve().parent / "dossiers"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
WIKIDATA_API_URL = "https://www.wikidata.org/w/api.php"
WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
OVERPASS_URL = OVERPASS_URLS[0]
NRHP_QUERY_URL = (
    "https://mapservices.nps.gov/arcgis/rest/services/"
    "cultural_resources/nrhp_locations/MapServer/0/query"
)
CHRONICLING_AMERICA_URL = (
    "https://chroniclingamerica.loc.gov/search/titles/results/"
)

# Minimum polite delay (seconds) between live requests to the same host.
HOST_MIN_INTERVAL_SEC: Dict[str, float] = {
    "nominatim.openstreetmap.org": 1.1,
    "overpass-api.de": 0.8,
    "overpass.private.coffee": 0.5,
    "maps.mail.ru": 0.5,
    "query.wikidata.org": 0.4,
    "www.wikidata.org": 0.25,
    "en.wikipedia.org": 0.2,
    "mapservices.nps.gov": 0.3,
    "chroniclingamerica.loc.gov": 0.5,
}

# US State normalization + native shade tree / regional fallback metadata.
US_STATES: Dict[str, Tuple[str, str, str]] = {
    "AL": ("Alabama", "Southern Longleaf Pine", "gulf_south"),
    "AK": ("Alaska", "Sitka Spruce", "mountain_rail"),
    "AZ": ("Arizona", "Palo Verde Tree", "mountain_rail"),
    "AR": ("Arkansas", "Loblolly Pine", "riverfront"),
    "CA": ("California", "California Redwood", "coastal_harbor"),
    "CO": ("Colorado", "Colorado Blue Spruce", "mountain_rail"),
    "CT": ("Connecticut", "Charter Oak", "coastal_harbor"),
    "DE": ("Delaware", "American Holly", "coastal_harbor"),
    "DC": ("District of Columbia", "Scarlet Oak", "riverfront"),
    "FL": ("Florida", "Sabal Palm", "coastal_harbor"),
    "GA": ("Georgia", "Southern Live Oak", "coastal_harbor"),
    "HI": ("Hawaii", "Kukui Candlenut Tree", "coastal_harbor"),
    "ID": ("Idaho", "Western White Pine", "mountain_rail"),
    "IL": ("Illinois", "White Oak", "prairie_courthouse"),
    "IN": ("Indiana", "Tulip Poplar", "prairie_courthouse"),
    "IA": ("Iowa", "Bur Oak", "prairie_courthouse"),
    "KS": ("Kansas", "Eastern Cottonwood", "prairie_courthouse"),
    "KY": ("Kentucky", "Tulip Poplar", "riverfront"),
    "LA": ("Louisiana", "Bald Cypress", "riverfront"),
    "ME": ("Maine", "Eastern White Pine", "coastal_harbor"),
    "MD": ("Maryland", "White Oak", "coastal_harbor"),
    "MA": ("Massachusetts", "American Elm", "coastal_harbor"),
    "MI": ("Michigan", "Eastern White Pine", "rust_belt_brick"),
    "MN": ("Minnesota", "Red Pine", "riverfront"),
    "MS": ("Mississippi", "Southern Magnolia", "riverfront"),
    "MO": ("Missouri", "Flowering Dogwood", "riverfront"),
    "MT": ("Montana", "Ponderosa Pine", "mountain_rail"),
    "NE": ("Nebraska", "Eastern Cottonwood", "prairie_courthouse"),
    "NV": ("Nevada", "Single-leaf Pinyon", "mountain_rail"),
    "NH": ("New Hampshire", "Paper Birch", "mountain_rail"),
    "NJ": ("New Jersey", "Northern Red Oak", "coastal_harbor"),
    "NM": ("New Mexico", "Pinon Pine", "mountain_rail"),
    "NY": ("New York", "Sugar Maple", "rust_belt_brick"),
    "NC": ("North Carolina", "Longleaf Pine", "coastal_harbor"),
    "ND": ("North Dakota", "American Elm", "prairie_courthouse"),
    "OH": ("Ohio", "Ohio Buckeye Tree", "rust_belt_brick"),
    "OK": ("Oklahoma", "Eastern Redbud", "prairie_courthouse"),
    "OR": ("Oregon", "Douglas Fir", "coastal_harbor"),
    "PA": ("Pennsylvania", "Eastern Hemlock", "rust_belt_brick"),
    "RI": ("Rhode Island", "Red Maple", "coastal_harbor"),
    "SC": ("South Carolina", "Sabal Palmetto", "coastal_harbor"),
    "SD": ("South Dakota", "Black Hills Spruce", "prairie_courthouse"),
    "TN": ("Tennessee", "Tulip Poplar", "riverfront"),
    "TX": ("Texas", "Pecan Tree", "prairie_courthouse"),
    "UT": ("Utah", "Quaking Aspen", "mountain_rail"),
    "VT": ("Vermont", "Sugar Maple", "mountain_rail"),
    "VA": ("Virginia", "Flowering Dogwood", "coastal_harbor"),
    "WA": ("Washington", "Western Hemlock", "coastal_harbor"),
    "WV": ("West Virginia", "Sugar Maple", "mountain_rail"),
    "WI": ("Wisconsin", "Sugar Maple", "rust_belt_brick"),
    "WY": ("Wyoming", "Plains Cottonwood", "mountain_rail"),
}

STATE_NAME_TO_ABBR: Dict[str, str] = {
    meta[0].lower(): abbr for abbr, meta in US_STATES.items()
}

THEME_PALETTES: Dict[str, Dict[str, Any]] = {
    "rust_belt_brick": {
        "label": "Rust Belt Brick & Steel",
        "palette": {
            "sky_present": "#6D8BA6",
            "sky_past": "#C9B08B",
            "masonry_primary": "#8B4535",
            "masonry_secondary": "#5E3A32",
            "accent_metal": "#B8860B",
            "foliage": "#3B6E4C",
            "neon_sign": "#E85D3F",
        },
        "motif_hints": [
            "red_brick_warehouses",
            "riveted_steel_trusses",
            "smokestack_skyline",
            "streetcar_cobbles",
        ],
    },
    "riverfront": {
        "label": "Riverfront & Canal Landing",
        "palette": {
            "sky_present": "#6CA6CD",
            "sky_past": "#D6C49E",
            "masonry_primary": "#9C6B4F",
            "masonry_secondary": "#4A6475",
            "accent_metal": "#C49A45",
            "foliage": "#2F6F4E",
            "neon_sign": "#45B8AC",
        },
        "motif_hints": [
            "stone_canal_locks",
            "arched_river_bridge",
            "steamboat_wharf",
            "brick_mercantile_row",
        ],
    },
    "prairie_courthouse": {
        "label": "Prairie Courthouse Square",
        "palette": {
            "sky_present": "#72A8D8",
            "sky_past": "#DFC89B",
            "masonry_primary": "#C2A67D",
            "masonry_secondary": "#7A5C43",
            "accent_metal": "#D4A74A",
            "foliage": "#4E7A44",
            "neon_sign": "#E07A38",
        },
        "motif_hints": [
            "limestone_clocktower",
            "gazebo_town_square",
            "grain_elevator_horizon",
            "cast_iron_streetlamps",
        ],
    },
    "coastal_harbor": {
        "label": "Coastal Harbor & Maritime",
        "palette": {
            "sky_present": "#5B9BD5",
            "sky_past": "#D4C6AA",
            "masonry_primary": "#788B99",
            "masonry_secondary": "#A65E4E",
            "accent_metal": "#D69E2E",
            "foliage": "#376D5C",
            "neon_sign": "#38B2AC",
        },
        "motif_hints": [
            "timber_wharf_pilings",
            "granite_customhouse",
            "harbor_lighthouse",
            "clapboard_storefronts",
        ],
    },
    "mountain_rail": {
        "label": "Mountain Rail & Timber Depot",
        "palette": {
            "sky_present": "#5E86B5",
            "sky_past": "#CEB492",
            "masonry_primary": "#6E5A4F",
            "masonry_secondary": "#4E6151",
            "accent_metal": "#C27D38",
            "foliage": "#2A543B",
            "neon_sign": "#E69F00",
        },
        "motif_hints": [
            "stone_rail_depot",
            "ridge_silhouette",
            "timber_water_tower",
            "iron_trestle_bridge",
        ],
    },
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")


def normalize_state(state: str, country: str = "US") -> Dict[str, str]:
    raw = (state or "").strip()
    country_code = (country or "US").strip().upper()
    if country_code in ("USA", "UNITED STATES", "UNITED STATES OF AMERICA"):
        country_code = "US"

    if country_code == "US":
        upper = raw.upper()
        if upper in US_STATES:
            name, tree, default_theme = US_STATES[upper]
            return {
                "abbr": upper,
                "name": name,
                "country_code": "US",
                "default_tree": tree,
                "default_theme": default_theme,
            }
        lower = raw.lower()
        if lower in STATE_NAME_TO_ABBR:
            abbr = STATE_NAME_TO_ABBR[lower]
            name, tree, default_theme = US_STATES[abbr]
            return {
                "abbr": abbr,
                "name": name,
                "country_code": "US",
                "default_tree": tree,
                "default_theme": default_theme,
            }

    abbr = slugify(raw)[:4].upper() or "REG"
    return {
        "abbr": abbr,
        "name": raw,
        "country_code": country_code,
        "default_tree": "Native Oak Tree",
        "default_theme": "prairie_courthouse",
    }


def make_pack_id(city: str, state_info: Dict[str, str]) -> str:
    country_slug = slugify(state_info["country_code"])[:2] or "us"
    state_slug = slugify(state_info["abbr"])[:4] or "reg"
    city_slug = slugify(city)
    return f"{country_slug}_{state_slug}_{city_slug}"


def parse_year(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw if 1500 <= raw <= 2100 else None
    text = str(raw).strip()
    m = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", text)
    if m:
        return int(m.group(1))
    return None


def parse_wkt_point(wkt: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    if not wkt:
        return None, None
    m = re.search(r"Point\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)", wkt)
    if not m:
        return None, None
    return float(m.group(2)), float(m.group(1))


class HttpCacheClient:
    """Polite HTTP client with disk JSON caching, rate limiting, and exponential backoff."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        refresh: bool = False,
        user_agent: str = DEFAULT_USER_AGENT,
        session: Optional[requests.Session] = None,
    ) -> None:
        self.cache_dir = Path(cache_dir or DEFAULT_CACHE_DIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.refresh = refresh
        self.user_agent = user_agent
        self.session = session or requests.Session()
        self._last_host_call: Dict[str, float] = {}
        self.stats = {"cache_hits": 0, "network_requests": 0, "errors": 0}

    def _cache_path(self, namespace: str, method: str, url: str, payload_obj: Any) -> Path:
        canonical = json.dumps(
            {"method": method, "url": url, "payload": payload_obj},
            sort_keys=True,
            ensure_ascii=True,
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]
        safe_ns = slugify(namespace) or "http"
        return self.cache_dir / f"{safe_ns}_{digest}.json"

    def _polite_wait(self, url: str) -> None:
        host = urllib.parse.urlparse(url).netloc.lower()
        min_interval = HOST_MIN_INTERVAL_SEC.get(host, 0.2)
        last = self._last_host_call.get(host)
        if last is not None:
            elapsed = time.monotonic() - last
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)
        self._last_host_call[host] = time.monotonic()

    def request_json(
        self,
        namespace: str,
        method: str,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: int = 15,
        max_retries: int = 3,
        backoff_base: float = 1.2,
        warnings: Optional[List[str]] = None,
    ) -> Optional[Any]:
        cache_payload = {"params": params or {}, "data": data or {}}
        cache_file = self._cache_path(namespace, method.upper(), url, cache_payload)

        if not self.refresh and cache_file.exists():
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                self.stats["cache_hits"] += 1
                return cached.get("payload")
            except Exception:
                pass

        req_headers = {"User-Agent": self.user_agent}
        if headers:
            req_headers.update(headers)

        last_err: Optional[str] = None
        for attempt in range(max_retries):
            self._polite_wait(url)
            try:
                self.stats["network_requests"] += 1
                resp = self.session.request(
                    method=method.upper(),
                    url=url,
                    params=params,
                    data=data,
                    headers=req_headers,
                    timeout=timeout,
                )
                if resp.status_code in (429, 502, 503, 504):
                    retry_after = resp.headers.get("Retry-After")
                    wait_s = (
                        float(retry_after)
                        if retry_after and retry_after.isdigit()
                        else backoff_base * (2 ** attempt)
                    )
                    last_err = f"HTTP {resp.status_code} from {url}"
                    if attempt < max_retries - 1:
                        time.sleep(min(wait_s, 10.0))
                        continue
                    break
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                payload = resp.json()
                with open(cache_file, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "cached_at": datetime.now(timezone.utc).isoformat(),
                            "url": url,
                            "payload": payload,
                        },
                        f,
                        indent=2,
                    )
                return payload
            except (requests.RequestException, ValueError) as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < max_retries - 1:
                    time.sleep(backoff_base * (2 ** attempt))
                    continue

        self.stats["errors"] += 1
        if warnings is not None and last_err:
            warnings.append(f"[{namespace}] {last_err}")
        return None


def fetch_city_geo(
    client: HttpCacheClient,
    city: str,
    state_info: Dict[str, str],
    warnings: List[str],
) -> Dict[str, Any]:
    """Resolve city lat/lng, bounding box, and Wikidata QID via Nominatim + Wikidata search."""
    data = client.request_json(
        "nominatim",
        "GET",
        NOMINATIM_URL,
        params={
            "city": city,
            "state": state_info["name"],
            "country": "USA" if state_info["country_code"] == "US" else state_info["country_code"],
            "format": "json",
            "extratags": 1,
            "addressdetails": 1,
            "limit": 1,
        },
        timeout=15,
        warnings=warnings,
    )
    geo: Dict[str, Any] = {
        "lat": None,
        "lng": None,
        "wikidata_qid": None,
        "county": None,
        "display_name": f"{city}, {state_info['name']}",
        "nominatim_bbox": None,
        "source_url": None,
    }

    if isinstance(data, list) and data:
        top = data[0]
        geo["lat"] = float(top["lat"])
        geo["lng"] = float(top["lon"])
        geo["wikidata_qid"] = top.get("extratags", {}).get("wikidata")
        addr = top.get("address", {})
        geo["county"] = addr.get("county")
        geo["display_name"] = top.get("display_name") or geo["display_name"]
        bbox = top.get("boundingbox")
        if isinstance(bbox, list) and len(bbox) == 4:
            geo["nominatim_bbox"] = {
                "south": float(bbox[0]),
                "north": float(bbox[1]),
                "west": float(bbox[2]),
                "east": float(bbox[3]),
            }
        osm_type = top.get("osm_type", "relation")
        osm_id = top.get("osm_id")
        if osm_id:
            geo["source_url"] = f"https://www.openstreetmap.org/{osm_type}/{osm_id}"

    if not geo["wikidata_qid"]:
        search_res = client.request_json(
            "wikidata_search",
            "GET",
            WIKIDATA_API_URL,
            params={
                "action": "wbsearchentities",
                "search": f"{city}, {state_info['name']}",
                "language": "en",
                "format": "json",
                "limit": 3,
            },
            timeout=12,
            warnings=warnings,
        )
        if isinstance(search_res, dict):
            hits = search_res.get("search", [])
            if hits:
                geo["wikidata_qid"] = hits[0].get("id")

    if geo["lat"] is None or geo["lng"] is None:
        raise ValueError(f"Could not resolve coordinates for {city}, {state_info['name']}")
    return geo


def fetch_wikidata_sitelinks(
    client: HttpCacheClient,
    qids: List[str],
    warnings: List[str],
) -> Dict[str, Dict[str, str]]:
    """Batch-resolve English Wikipedia article titles & URLs for Wikidata QIDs."""
    clean_qids = [q for q in dict.fromkeys(qids) if q and q.startswith("Q")]
    out: Dict[str, Dict[str, str]] = {}
    for i in range(0, len(clean_qids), 45):
        batch = clean_qids[i : i + 45]
        res = client.request_json(
            "wikidata_sitelinks",
            "GET",
            WIKIDATA_API_URL,
            params={
                "action": "wbgetentities",
                "ids": "|".join(batch),
                "props": "sitelinks/urls",
                "sitefilter": "enwiki",
                "format": "json",
            },
            timeout=15,
            warnings=warnings,
        )
        if not isinstance(res, dict):
            continue
        for qid, entity in res.get("entities", {}).items():
            enwiki = entity.get("sitelinks", {}).get("enwiki")
            if enwiki and enwiki.get("title"):
                out[qid] = {
                    "title": enwiki["title"],
                    "url": enwiki.get("url")
                    or f"https://en.wikipedia.org/wiki/{urllib.parse.quote(enwiki['title'].replace(' ', '_'))}",
                }
    return out


def _extract_qid(uri_or_val: Optional[str]) -> Optional[str]:
    if not uri_or_val:
        return None
    m = re.search(r"(Q\d+)$", uri_or_val)
    return m.group(1) if m else None


def _run_sparql(
    client: HttpCacheClient,
    namespace: str,
    sparql: str,
    warnings: List[str],
    timeout: int = 20,
) -> List[Dict[str, Any]]:
    res = client.request_json(
        namespace,
        "GET",
        WIKIDATA_SPARQL_URL,
        params={"query": sparql, "format": "json"},
        headers={"Accept": "application/sparql-results+json"},
        timeout=timeout,
        max_retries=2,
        warnings=warnings,
    )
    if isinstance(res, dict):
        return res.get("results", {}).get("bindings", [])
    return []


def fetch_wikidata_facts(
    client: HttpCacheClient,
    qid: Optional[str],
    state_info: Dict[str, str],
    warnings: List[str],
) -> Dict[str, Any]:
    """Query bounded Wikidata SPARQL queries for city core, companies, landmarks, and newspapers."""
    facts: Dict[str, Any] = {
        "qid": qid,
        "wikidata_url": f"https://www.wikidata.org/wiki/{qid}" if qid else None,
        "founder": None,
        "founder_qid": None,
        "founding_year": None,
        "population": None,
        "state_symbol": state_info["default_tree"],
        "companies": [],
        "landmarks": [],
        "newspapers": [],
    }
    if not qid:
        return facts

    # 1. Core city query (founder, inception, coords, population)
    core_q = f"""
    SELECT ?founder ?founderLabel ?inception ?population WHERE {{
      OPTIONAL {{ wd:{qid} wdt:P112 ?founder. }}
      OPTIONAL {{ wd:{qid} wdt:P571 ?inception. }}
      OPTIONAL {{ wd:{qid} wdt:P1082 ?population. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT 10
    """
    for row in _run_sparql(client, "wikidata_core", core_q, warnings, timeout=15):
        if not facts["founder"] and "founderLabel" in row:
            val = row["founderLabel"]["value"]
            if not val.startswith("Q"):
                facts["founder"] = val
                facts["founder_qid"] = _extract_qid(row.get("founder", {}).get("value"))
        if not facts["founding_year"] and "inception" in row:
            facts["founding_year"] = parse_year(row["inception"]["value"])
        if not facts["population"] and "population" in row:
            try:
                facts["population"] = int(float(row["population"]["value"]))
            except (ValueError, TypeError):
                pass

    # 2. Historic companies & products/inventions headquartered or formed in city
    comp_q = f"""
    SELECT ?company ?companyLabel ?productLabel ?inception ?founderLabel ?coords ?formedIn ?hqIn WHERE {{
      {{ ?company wdt:P159 wd:{qid}. }} UNION {{ ?company wdt:P740 wd:{qid}. }}
      ?company wdt:P1056 ?product.
      BIND(EXISTS {{ ?company wdt:P740 wd:{qid}. }} AS ?formedIn)
      BIND(EXISTS {{ ?company wdt:P159 wd:{qid}. }} AS ?hqIn)
      OPTIONAL {{ ?company wdt:P571 ?inception. }}
      OPTIONAL {{ ?company wdt:P112 ?founder. }}
      OPTIONAL {{ ?company wdt:P625 ?coords. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT 30
    """
    comp_rows = _run_sparql(client, "wikidata_companies", comp_q, warnings, timeout=18)
    if len(comp_rows) < 3:
        # Broaden slightly to any notable business/enterprise with inception date
        comp_q2 = f"""
        SELECT ?company ?companyLabel ?inception ?founderLabel ?coords ?formedIn ?hqIn WHERE {{
          ?company wdt:P159 wd:{qid};
                   wdt:P571 ?inception;
                   wdt:P31 ?cls.
          VALUES ?cls {{ wd:Q4830453 wd:Q6881511 wd:Q783794 wd:Q891723 }}
          BIND(EXISTS {{ ?company wdt:P740 wd:{qid}. }} AS ?formedIn)
          BIND(EXISTS {{ ?company wdt:P159 wd:{qid}. }} AS ?hqIn)
          OPTIONAL {{ ?company wdt:P112 ?founder. }}
          OPTIONAL {{ ?company wdt:P625 ?coords. }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
        }} LIMIT 25
        """
        comp_rows.extend(_run_sparql(client, "wikidata_companies_broad", comp_q2, warnings, timeout=18))

    seen_comp: Dict[str, Dict[str, Any]] = {}
    for row in comp_rows:
        cqid = _extract_qid(row.get("company", {}).get("value"))
        name = row.get("companyLabel", {}).get("value")
        if not name or name.startswith("Q"):
            continue
        key = cqid or name.lower()
        lat, lng = parse_wkt_point(row.get("coords", {}).get("value"))
        product = row.get("productLabel", {}).get("value")
        if product and product.startswith("Q"):
            product = None
        year = parse_year(row.get("inception", {}).get("value"))
        founder = row.get("founderLabel", {}).get("value")
        if founder and founder.startswith("Q"):
            founder = None
        formed_in = str(row.get("formedIn", {}).get("value", "")).lower() == "true"
        hq_in = str(row.get("hqIn", {}).get("value", "")).lower() == "true"

        if key not in seen_comp:
            seen_comp[key] = {
                "qid": cqid,
                "name": name,
                "products": [product] if product else [],
                "product": product,
                "inception_year": year,
                "founder": founder,
                "lat": lat,
                "lng": lng,
                "formed_in_city": formed_in,
                "hq_in_city": hq_in,
                "exact_city_match": True,
                "source_url": f"https://www.wikidata.org/wiki/{cqid}" if cqid else None,
            }
        else:
            existing = seen_comp[key]
            existing["formed_in_city"] = existing["formed_in_city"] or formed_in
            existing["hq_in_city"] = existing["hq_in_city"] or hq_in
            if product and product not in existing["products"]:
                existing["products"].append(product)
                if not existing["product"]:
                    existing["product"] = product
            if not existing["inception_year"] and year:
                existing["inception_year"] = year
            if not existing["founder"] and founder:
                existing["founder"] = founder
            if existing["lat"] is None and lat is not None:
                existing["lat"], existing["lng"] = lat, lng

    # Sort older/historic manufacturing/invention companies first
    facts["companies"] = sorted(seen_comp.values(), key=_company_priority)[:15]

    # 3. Heritage landmarks, museums, stadiums, theaters, courthouses, libraries, parks
    lm_heritage_q = f"""
    SELECT ?item ?itemLabel ?inception ?coords ?nrhp WHERE {{
      ?item wdt:P131 wd:{qid};
            wdt:P1435 ?heritage.
      OPTIONAL {{ ?item wdt:P571 ?inception. }}
      OPTIONAL {{ ?item wdt:P625 ?coords. }}
      OPTIONAL {{ ?item wdt:P649 ?nrhp. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT 35
    """
    lm_types_q = f"""
    SELECT ?item ?itemLabel ?clsLabel ?inception ?coords ?nrhp WHERE {{
      ?item wdt:P131 wd:{qid};
            wdt:P31 ?cls.
      VALUES ?cls {{
        wd:Q33506 wd:Q483110 wd:Q24354 wd:Q1137809 wd:Q7075
        wd:Q55488 wd:Q4989906 wd:Q22698 wd:Q11303 wd:Q570116
      }}
      OPTIONAL {{ ?item wdt:P571 ?inception. }}
      OPTIONAL {{ ?item wdt:P625 ?coords. }}
      OPTIONAL {{ ?item wdt:P649 ?nrhp. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT 35
    """
    lm_rows = _run_sparql(client, "wikidata_heritage", lm_heritage_q, warnings, timeout=18)
    lm_rows.extend(_run_sparql(client, "wikidata_venues", lm_types_q, warnings, timeout=18))

    seen_lm: Dict[str, Dict[str, Any]] = {}
    for row in lm_rows:
        lqid = _extract_qid(row.get("item", {}).get("value"))
        name = row.get("itemLabel", {}).get("value")
        if not name or name.startswith("Q"):
            continue
        key = lqid or name.lower()
        lat, lng = parse_wkt_point(row.get("coords", {}).get("value"))
        year = parse_year(row.get("inception", {}).get("value"))
        category = row.get("clsLabel", {}).get("value") or "heritage_site"
        nrhp = row.get("nrhp", {}).get("value")
        if key not in seen_lm:
            seen_lm[key] = {
                "qid": lqid,
                "name": name,
                "category": category,
                "inception_year": year,
                "lat": lat,
                "lng": lng,
                "nrhp_ref": nrhp,
                "exact_city_match": True,
                "source_url": f"https://www.wikidata.org/wiki/{lqid}" if lqid else None,
            }
        else:
            existing = seen_lm[key]
            if not existing["inception_year"] and year:
                existing["inception_year"] = year
            if existing["lat"] is None and lat is not None:
                existing["lat"], existing["lng"] = lat, lng
            if not existing["nrhp_ref"] and nrhp:
                existing["nrhp_ref"] = nrhp

    facts["landmarks"] = sorted(seen_lm.values(), key=_landmark_priority)[:25]
    exact_tokens = _extract_exact_landmark_tokens(facts["landmarks"])
    facts["companies"] = sorted(
        facts["companies"],
        key=lambda c: _company_priority(c, exact_tokens),
    )[:15]

    # 4. Historic local newspapers in Wikidata
    paper_q = f"""
    SELECT ?paper ?paperLabel ?inception WHERE {{
      ?paper wdt:P291 wd:{qid};
             wdt:P31 wd:Q11032.
      OPTIONAL {{ ?paper wdt:P571 ?inception. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT 10
    """
    seen_papers: set = set()
    for row in _run_sparql(client, "wikidata_newspapers", paper_q, warnings, timeout=12):
        pqid = _extract_qid(row.get("paper", {}).get("value"))
        name = row.get("paperLabel", {}).get("value")
        if not name or name.startswith("Q") or name in seen_papers:
            continue
        seen_papers.add(name)
        facts["newspapers"].append(
            {
                "qid": pqid,
                "name": name,
                "inception_year": parse_year(row.get("inception", {}).get("value")),
                "source_url": f"https://www.wikidata.org/wiki/{pqid}" if pqid else None,
            }
        )

    # Batch-resolve English Wikipedia sitelinks for all discovered QIDs
    all_qids = [qid]
    if facts["founder_qid"]:
        all_qids.append(facts["founder_qid"])
    all_qids.extend(c["qid"] for c in facts["companies"] if c.get("qid"))
    all_qids.extend(lm["qid"] for lm in facts["landmarks"] if lm.get("qid"))
    all_qids.extend(p["qid"] for p in facts["newspapers"] if p.get("qid"))

    sitelinks = fetch_wikidata_sitelinks(client, all_qids, warnings)
    facts["city_wikipedia_title"] = sitelinks.get(qid, {}).get("title")
    facts["city_wikipedia_url"] = sitelinks.get(qid, {}).get("url")
    if facts["founder_qid"] and facts["founder_qid"] in sitelinks:
        facts["founder_wikipedia_title"] = sitelinks[facts["founder_qid"]]["title"]
        facts["founder_wikipedia_url"] = sitelinks[facts["founder_qid"]]["url"]

    for collection in (facts["companies"], facts["landmarks"], facts["newspapers"]):
        for item in collection:
            sl = sitelinks.get(item.get("qid") or "")
            if sl:
                item["wikipedia_title"] = sl["title"]
                item["source_url"] = sl["url"]

    return facts


def fetch_wikipedia_summary(
    client: HttpCacheClient,
    title: str,
    warnings: List[str],
) -> Optional[Dict[str, Any]]:
    if not title:
        return None
    slug = urllib.parse.quote(title.replace(" ", "_"), safe="")
    res = client.request_json(
        "wikipedia_summary",
        "GET",
        f"{WIKIPEDIA_SUMMARY_URL}{slug}",
        timeout=12,
        warnings=warnings,
    )
    if not isinstance(res, dict) or res.get("type") == "https://mediawiki.org/wiki/HyperSwitch/errors/not_found":
        return None
    coords = res.get("coordinates") or {}
    return {
        "title": res.get("title") or title,
        "description": res.get("description") or "",
        "extract": res.get("extract") or "",
        "lat": coords.get("lat"),
        "lng": coords.get("lon"),
        "source_url": (
            res.get("content_urls", {}).get("desktop", {}).get("page")
            or f"https://en.wikipedia.org/wiki/{slug}"
        ),
    }


def compute_radial_search_meters(
    geo: Dict[str, Any],
    has_exact_matches: bool = False,
) -> Tuple[int, int]:
    """Scale GeoSearch & Overpass radii proportionally to the Nominatim bounding box."""
    bbox = geo.get("nominatim_bbox")
    lat = geo.get("lat")
    if isinstance(bbox, dict) and lat is not None:
        lat_span_m = max(600.0, (float(bbox["north"]) - float(bbox["south"])) * 111_320.0)
        cos_lat = max(0.25, math.cos(math.radians(float(lat))))
        lng_span_m = max(600.0, (float(bbox["east"]) - float(bbox["west"])) * 111_320.0 * cos_lat)
        half_min_m = 0.5 * min(lat_span_m, lng_span_m)
        if has_exact_matches:
            gs_radius = int(max(1200, min(5000, half_min_m * 0.72)))
            op_radius = int(max(1200, min(5000, half_min_m * 0.80)))
        else:
            gs_radius = int(max(1800, min(5000, half_min_m * 0.95)))
            op_radius = int(max(1800, min(5000, half_min_m * 0.95)))
        return gs_radius, op_radius
    if has_exact_matches:
        return 2500, 3000
    return 5000, 5000


def _point_in_bbox(
    lat: Optional[float],
    lng: Optional[float],
    bbox: Optional[Dict[str, float]],
    pad_deg: float = 0.0,
) -> bool:
    if lat is None or lng is None or not isinstance(bbox, dict):
        return True
    return (
        (bbox["south"] - pad_deg) <= float(lat) <= (bbox["north"] + pad_deg)
        and (bbox["west"] - pad_deg) <= float(lng) <= (bbox["east"] + pad_deg)
    )


def fetch_wikipedia_geosearch(
    client: HttpCacheClient,
    lat: float,
    lng: float,
    warnings: List[str],
    radius_m: int = 5000,
    bbox: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    res = client.request_json(
        "wikipedia_geosearch",
        "GET",
        WIKIPEDIA_API_URL,
        params={
            "action": "query",
            "list": "geosearch",
            "gscoord": f"{lat}|{lng}",
            "gsradius": int(max(500, min(10000, radius_m))),
            "gslimit": 15,
            "format": "json",
        },
        timeout=12,
        warnings=warnings,
    )
    if not isinstance(res, dict):
        return []
    hits = res.get("query", {}).get("geosearch", [])
    out = [
        {
            "title": h.get("title"),
            "lat": h.get("lat"),
            "lng": h.get("lon"),
            "dist_m": h.get("dist"),
        }
        for h in hits
        if h.get("title")
    ]
    if isinstance(bbox, dict) and out:
        strict_in_box = [h for h in out if _point_in_bbox(h.get("lat"), h.get("lng"), bbox)]
        if strict_in_box:
            return strict_in_box
    return out


def fetch_overpass_downtown(
    client: HttpCacheClient,
    lat: float,
    lng: float,
    city: str,
    warnings: List[str],
    radius_m: int = 5000,
    bbox: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Query OSM Overpass for downtown landmark pins and pre-1945 historic businesses."""
    d_lat = 0.014
    d_lng = 0.018
    south, north = lat - d_lat, lat + d_lat
    west, east = lng - d_lng, lng + d_lng
    if isinstance(bbox, dict):
        south = max(south, float(bbox["south"]))
        north = min(north, float(bbox["north"]))
        west = max(west, float(bbox["west"]))
        east = min(east, float(bbox["east"]))
        if south >= north:
            south, north = lat - d_lat, lat + d_lat
        if west >= east:
            west, east = lng - d_lng, lng + d_lng

    query = f"""
    [out:json][timeout:18];
    (
      node["amenity"~"pub|restaurant|bar|cafe|theatre|cinema|library"]["start_date"](around:{int(radius_m)},{lat},{lng});
      way["amenity"~"pub|restaurant|bar|cafe|theatre|cinema|library"]["start_date"](around:{int(radius_m)},{lat},{lng});
      node["tourism"~"museum|attraction|monument|gallery"]({south},{west},{north},{east});
      way["tourism"~"museum|attraction|monument|gallery"]({south},{west},{north},{east});
      node["historic"~"monument|memorial|railway_station"]({south},{west},{north},{east});
      way["historic"~"monument|memorial|railway_station"]({south},{west},{north},{east});
      node["amenity"~"theatre|library|courthouse|townhall"]({south},{west},{north},{east});
      way["amenity"~"theatre|library|courthouse|townhall"]({south},{west},{north},{east});
    );
    out center 50;
    """
    res = None
    for endpoint in OVERPASS_URLS:
        res = client.request_json(
            "overpass",
            "POST",
            endpoint,
            data={"data": query},
            timeout=14,
            max_retries=1,
            warnings=warnings,
        )
        if isinstance(res, dict):
            break

    oldest_businesses: List[Dict[str, Any]] = []
    landmark_pins: List[Dict[str, Any]] = []
    seen_ids: set = set()

    if isinstance(res, dict):
        for el in res.get("elements", []):
            tags = el.get("tags", {})
            name = tags.get("name")
            if not name:
                continue
            el_type = el.get("type", "node")
            el_id = el.get("id")
            osm_id = f"{el_type}/{el_id}"
            if osm_id in seen_ids:
                continue
            seen_ids.add(osm_id)

            center = el.get("center") or {}
            el_lat = el.get("lat") if el.get("lat") is not None else center.get("lat")
            el_lng = el.get("lon") if el.get("lon") is not None else center.get("lon")
            if el_lat is None or el_lng is None:
                continue

            street = tags.get("addr:street") or ""
            housenumber = tags.get("addr:housenumber") or ""
            address = f"{housenumber} {street}".strip() or street or f"Downtown {city}"
            start_year = parse_year(tags.get("start_date"))
            amenity = tags.get("amenity")
            tourism = tags.get("tourism")
            historic = tags.get("historic")
            shop = tags.get("shop")
            category = tourism or historic or amenity or shop or "landmark"

            pin = {
                "osm_id": osm_id,
                "name": name,
                "category": category,
                "lat": float(el_lat),
                "lng": float(el_lng),
                "address": address,
                "street": street or None,
                "start_year": start_year,
                "wikidata_qid": tags.get("wikidata"),
                "source_url": f"https://www.openstreetmap.org/{osm_id}",
            }

            if start_year is not None and start_year < 1945 and (amenity or shop or historic):
                oldest_businesses.append(pin)
            if tourism or historic or amenity in ("theatre", "library", "courthouse", "townhall"):
                landmark_pins.append(pin)

    oldest_businesses.sort(key=lambda b: (b["start_year"] or 9999, b["name"]))
    landmark_pins.sort(key=lambda p: (0 if p.get("start_year") else 1, p["name"]))

    pins_for_box = landmark_pins[:20] + oldest_businesses[:10]
    if pins_for_box:
        lats = [p["lat"] for p in pins_for_box] + [lat]
        lngs = [p["lng"] for p in pins_for_box] + [lng]
        bbox = {
            "south": round(min(min(lats), lat - 0.008), 6),
            "north": round(max(max(lats), lat + 0.008), 6),
            "west": round(min(min(lngs), lng - 0.010), 6),
            "east": round(max(max(lngs), lng + 0.010), 6),
        }
    else:
        bbox = {
            "south": round(south, 6),
            "north": round(north, 6),
            "west": round(west, 6),
            "east": round(east, 6),
        }

    return {
        "downtown_bbox": bbox,
        "oldest_businesses": oldest_businesses[:15],
        "landmark_pins": landmark_pins[:25],
    }


def fetch_nrhp_entries(
    client: HttpCacheClient,
    city: str,
    state_info: Dict[str, str],
    lat: float,
    lng: float,
    warnings: List[str],
    bbox: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """Query NPS NRHP ArcGIS API around city coordinates with non-fatal fallback."""
    if state_info["country_code"] != "US":
        return []
    env_w, env_s, env_e, env_n = lng - 0.045, lat - 0.045, lng + 0.045, lat + 0.045
    if isinstance(bbox, dict):
        env_s = max(env_s, float(bbox["south"]))
        env_n = min(env_n, float(bbox["north"]))
        env_w = max(env_w, float(bbox["west"]))
        env_e = min(env_e, float(bbox["east"]))
        if env_s >= env_n or env_w >= env_e:
            env_w, env_s, env_e, env_n = lng - 0.045, lat - 0.045, lng + 0.045, lat + 0.045
    envelope = f"{env_w},{env_s},{env_e},{env_n}"
    res = client.request_json(
        "nrhp",
        "GET",
        NRHP_QUERY_URL,
        params={
            "geometry": envelope,
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "RESNAME,ResType,Address,City,County,State,CertDate,NRIS_Refnum,Is_NHL,NARA_URL",
            "returnGeometry": "true",
            "outSR": "4326",
            "f": "json",
            "resultRecordCount": 25,
        },
        timeout=12,
        max_retries=2,
        warnings=warnings,
    )
    if not isinstance(res, dict):
        return []

    city_lower = city.lower()
    entries: List[Dict[str, Any]] = []
    for feat in res.get("features", []):
        attrs = feat.get("attributes") or {}
        geom = feat.get("geometry") or {}
        name = attrs.get("RESNAME")
        if not name:
            continue
        entry_city = (attrs.get("City") or "").strip()
        if entry_city and city_lower not in entry_city.lower():
            # Keep nearby county entries only if nothing else matches later, deprioritized
            city_match = False
        else:
            city_match = True
        ref = attrs.get("NRIS_Refnum")
        entries.append(
            {
                "name": name,
                "resource_type": (attrs.get("ResType") or "building").lower(),
                "address": attrs.get("Address") or "",
                "city": entry_city or city,
                "county": attrs.get("County") or "",
                "cert_year": parse_year(attrs.get("CertDate")),
                "nris_refnum": ref,
                "is_nhl": bool(attrs.get("Is_NHL")),
                "lat": geom.get("y"),
                "lng": geom.get("x"),
                "city_match": city_match,
                "source_url": attrs.get("NARA_URL")
                or (f"https://npgallery.nps.gov/NRHP/AssetDetail/{ref}" if ref else None),
            }
        )

    matched_entries = [e for e in entries if e["city_match"]]
    if matched_entries:
        entries = matched_entries

    entries.sort(
        key=lambda e: (
            0 if e["city_match"] else 1,
            0 if e["is_nhl"] else 1,
            0 if e["resource_type"] == "district" else 1,
            e["cert_year"] or 9999,
            e["name"],
        )
    )
    return entries[:20]


def fetch_chronicling_america_titles(
    client: HttpCacheClient,
    city: str,
    state_info: Dict[str, str],
    warnings: List[str],
) -> List[Dict[str, Any]]:
    """Attempt Chronicling America newspaper lookup with tight timeout and non-fatal fallback."""
    if state_info["country_code"] != "US":
        return []
    res = client.request_json(
        "chronicling_america",
        "GET",
        CHRONICLING_AMERICA_URL,
        params={"terms": city, "format": "json"},
        timeout=6,
        max_retries=1,
        warnings=warnings,
    )
    if not isinstance(res, dict):
        return []

    items = res.get("items", [])
    out: List[Dict[str, Any]] = []
    state_name_l = state_info["name"].lower()
    for item in items[:15]:
        title = item.get("title")
        if not title:
            continue
        place_str = " ".join(item.get("place_of_publication") or [])
        state_list = " ".join(item.get("state") or []).lower()
        if state_list and state_name_l not in state_list:
            continue
        out.append(
            {
                "name": title.rstrip("."),
                "start_year": parse_year(item.get("start_year")),
                "end_year": parse_year(item.get("end_year")),
                "place": place_str or f"{city}, {state_info['name']}",
                "source_url": item.get("url")
                or f"https://chroniclingamerica.loc.gov/lccn/{item.get('lccn', '')}/",
            }
        )
    return out[:8]


def _extract_founder_from_text(text: str) -> Optional[str]:
    if not text:
        return None
    patterns = [
        r"\bfounded (?:in \d{4} )?by ([A-Z][a-z]+(?: [A-Z]\.?)? [A-Z][a-z]+)",
        r"\bsettled (?:in \d{4} )?by ([A-Z][a-z]+(?: [A-Z]\.?)? [A-Z][a-z]+)",
        r"\bplatted (?:in \d{4} )?by ([A-Z][a-z]+(?: [A-Z]\.?)? [A-Z][a-z]+)",
        r"\bnamed (?:for|after) (?:General |Col\. |Capt\. )?([A-Z][a-z]+ [A-Z][a-z]+)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return None


def _extract_years_from_text(text: str) -> List[int]:
    if not text:
        return []
    return [int(y) for y in re.findall(r"\b(1[7-9]\d{2}|20[0-2]\d)\b", text)]


def _first_sentence(text: str, max_len: int = 240) -> str:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return ""
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0].rstrip(",;:")
    return f"{cut}..."


GENERIC_LANDMARK_TOKENS = {
    "company", "historic", "district", "street", "center", "centre",
    "school", "house", "building", "church", "park", "square", "monument",
    "memorial", "museum", "library", "county", "state", "north", "south",
    "east", "west", "western", "eastern", "northern", "southern", "central",
    "american", "united", "first", "great", "lake", "city", "town", "hall",
    "bridge", "tower", "market", "theatre", "theater", "hotel", "hospital",
    "station", "depot", "farm", "national", "public", "ohio", "reserve",
}


def _extract_exact_landmark_tokens(landmarks: List[Dict[str, Any]], city: str = "") -> set:
    city_tokens = {t for t in re.findall(r"[a-z0-9]+", (city or "").lower()) if len(t) >= 3}
    tokens = set()
    for lm in landmarks:
        if not lm.get("exact_city_match"):
            continue
        for tok in re.findall(r"[a-z0-9]+", (lm.get("name") or "").lower()):
            if len(tok) >= 4 and tok not in GENERIC_LANDMARK_TOKENS and tok not in city_tokens:
                tokens.add(tok)
    return tokens


def _company_priority(
    comp: Dict[str, Any],
    exact_landmark_tokens: Optional[set] = None,
) -> Tuple[int, int, int, int, int, int, str]:
    product_l = (comp.get("product") or "").lower()
    name_l = comp["name"].lower()
    service_words = ("bank", "mortgage", "insurance", "financial", "software", "management system", "telecommunications", "retail")
    is_service = 1 if any(w in product_l or w in name_l for w in service_words) else 0
    formed_rank = 0 if comp.get("formed_in_city") else 1
    comp_tokens = set(re.findall(r"[a-z0-9]+", name_l))
    landmark_affinity = 0 if (exact_landmark_tokens and (comp_tokens & exact_landmark_tokens)) else 1
    has_product = 0 if comp.get("product") else 1
    yr = comp.get("inception_year") or 2025
    era_pref = 0 if 1860 <= yr <= 1955 else 1
    return (is_service, has_product, era_pref, landmark_affinity, yr if isinstance(yr, int) else 2025, formed_rank, comp["name"])


def _landmark_priority(lm: Dict[str, Any], city: str = "") -> Tuple[int, int, int, int, str]:
    exact_rank = 0 if lm.get("exact_city_match", bool(lm.get("qid"))) else 1
    name_l = lm["name"].lower()
    cat_l = (lm.get("category") or "").lower()
    bad_words = ("cemetery", "graveyard", "highway", "interstate", "airport", "school district")
    if any(b in name_l or b in cat_l for b in bad_words):
        tier = 4
    elif any(k in cat_l or k in name_l for k in ("hall of fame", "museum", "stadium", "arena", "market", "terminal", "tower", "conservatory", "square")):
        tier = 0
    elif any(k in cat_l or k in name_l for k in ("theater", "theatre", "monument", "memorial", "courthouse", "library", "bridge", "lighthouse")):
        tier = 1
    elif lm.get("summary"):
        tier = 2
    else:
        tier = 3
    has_coords = 0 if lm.get("lat") is not None else 1
    year_score = 0 if (lm.get("inception_year") and lm["inception_year"] <= 1995) else 1
    return (exact_rank, tier, has_coords, year_score, lm["name"])


def resolve_act1_slots(
    city: str,
    state_info: Dict[str, str],
    geo: Dict[str, Any],
    facts: Dict[str, Any],
    wiki_city: Optional[Dict[str, Any]],
    overpass: Dict[str, Any],
    nrhp_entries: List[Dict[str, Any]],
    newspapers: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Resolve the 5 canonical Act 1 slots with deterministic priority & graceful fallbacks."""
    center_lat = geo["lat"]
    center_lng = geo["lng"]
    city_url = (
        (wiki_city or {}).get("source_url")
        or facts.get("city_wikipedia_url")
        or facts.get("wikidata_url")
        or geo.get("source_url")
        or "https://www.openstreetmap.org/"
    )

    landmarks = sorted(facts.get("landmarks", []), key=lambda x: _landmark_priority(x, city))
    exact_tokens = _extract_exact_landmark_tokens(landmarks, city)
    osm_pins = overpass.get("landmark_pins", [])
    companies = sorted(facts.get("companies", []), key=lambda c: _company_priority(c, exact_tokens))
    oldest_biz = overpass.get("oldest_businesses", [])

    # 1. THREATENED_MODERN_LANDMARK
    chosen_lm: Optional[Dict[str, Any]] = None
    for lm in landmarks:
        name_l = lm["name"].lower()
        if any(b in name_l for b in ("cemetery", "highway", "interstate")):
            continue
        chosen_lm = lm
        break

    if chosen_lm:
        lm_lat = chosen_lm.get("lat") if chosen_lm.get("lat") is not None else center_lat
        lm_lng = chosen_lm.get("lng") if chosen_lm.get("lng") is not None else center_lng
        slot_threatened = {
            "slot_id": "THREATENED_MODERN_LANDMARK",
            "value": chosen_lm["name"],
            "year": chosen_lm.get("inception_year"),
            "summary": _first_sentence(
                chosen_lm.get("summary")
                or f"{chosen_lm['name']} is a verified cultural landmark in {city}, {state_info['name']}."
            ),
            "lat": lm_lat,
            "lng": lm_lng,
            "source_url": chosen_lm.get("source_url") or city_url,
            "confidence": "high" if chosen_lm.get("summary") else "medium",
            "source": "wikipedia" if chosen_lm.get("summary") else "wikidata",
            "fallback_used": False,
            "details": {
                "category": chosen_lm.get("category", "landmark"),
                "nrhp_ref": chosen_lm.get("nrhp_ref"),
                "osm_node_id": chosen_lm.get("osm_id"),
            },
        }
    elif nrhp_entries:
        nrhp_top = nrhp_entries[0]
        slot_threatened = {
            "slot_id": "THREATENED_MODERN_LANDMARK",
            "value": nrhp_top["name"],
            "year": nrhp_top.get("cert_year"),
            "summary": f"{nrhp_top['name']} is listed on the National Register of Historic Places in {city}, {state_info['name']}.",
            "lat": nrhp_top.get("lat") or center_lat,
            "lng": nrhp_top.get("lng") or center_lng,
            "source_url": nrhp_top.get("source_url") or city_url,
            "confidence": "medium",
            "source": "nrhp",
            "fallback_used": False,
            "details": {
                "category": nrhp_top.get("resource_type", "historic_site"),
                "nrhp_ref": nrhp_top.get("nris_refnum"),
                "address": nrhp_top.get("address"),
            },
        }
    elif osm_pins:
        top_pin = osm_pins[0]
        slot_threatened = {
            "slot_id": "THREATENED_MODERN_LANDMARK",
            "value": top_pin["name"],
            "year": top_pin.get("start_year"),
            "summary": f"{top_pin['name']} is a mapped downtown {top_pin['category']} anchor in {city}, {state_info['name']}.",
            "lat": top_pin["lat"],
            "lng": top_pin["lng"],
            "source_url": top_pin["source_url"],
            "confidence": "medium",
            "source": "osm",
            "fallback_used": False,
            "details": {
                "category": top_pin["category"],
                "osm_node_id": top_pin["osm_id"],
                "address": top_pin["address"],
            },
        }
    else:
        county = geo.get("county") or f"{city} County"
        courthouse_name = f"{county} Courthouse & Historic Square"
        slot_threatened = {
            "slot_id": "THREATENED_MODERN_LANDMARK",
            "value": courthouse_name,
            "year": facts.get("founding_year"),
            "summary": f"Fallback civic landmark representing {city}'s historic downtown courthouse square.",
            "lat": center_lat,
            "lng": center_lng,
            "source_url": city_url,
            "confidence": "fallback",
            "source": "fallback",
            "fallback_used": True,
            "details": {"category": "courthouse_square", "fallback_rule": "County Courthouse / Historic Downtown Square"},
        }

    # 2. FOUNDING_EVENT_NODE (1870-1945 historical milestone)
    event_candidate: Optional[Dict[str, Any]] = None
    for lm in landmarks:
        if chosen_lm and lm["name"] == chosen_lm["name"]:
            continue
        yr = lm.get("inception_year")
        if yr and 1870 <= yr <= 1945:
            event_candidate = {
                "value": lm["name"],
                "year": yr,
                "summary": _first_sentence(
                    lm.get("summary")
                    or f"Established in {yr}, {lm['name']} marks a pivotal 1870–1945 civic milestone in {city}."
                ),
                "lat": lm.get("lat") if lm.get("lat") is not None else center_lat,
                "lng": lm.get("lng") if lm.get("lng") is not None else center_lng,
                "source_url": lm.get("source_url") or city_url,
                "confidence": "high" if lm.get("summary") else "medium",
                "source": "wikipedia" if lm.get("summary") else "wikidata",
                "details": {"milestone_kind": lm.get("category", "historic_building"), "era_window": "1870-1945"},
            }
            break

    if not event_candidate:
        for comp in companies:
            yr = comp.get("inception_year")
            if yr and 1870 <= yr <= 1945:
                event_candidate = {
                    "value": f"{comp['name']} Founding ({yr})",
                    "year": yr,
                    "summary": _first_sentence(
                        comp.get("summary")
                        or f"Founded in {yr} in {city}, {comp['name']} helped define the city's industrial era."
                    ),
                    "lat": comp.get("lat") if comp.get("lat") is not None else center_lat,
                    "lng": comp.get("lng") if comp.get("lng") is not None else center_lng,
                    "source_url": comp.get("source_url") or city_url,
                    "confidence": "high" if comp.get("summary") else "medium",
                    "source": "wikipedia" if comp.get("summary") else "wikidata",
                    "details": {"milestone_kind": "industrial_charter", "era_window": "1870-1945"},
                }
                break

    if not event_candidate:
        # Check OSM pins or NRHP for depots/city halls/halls
        for pin in osm_pins:
            yr = pin.get("start_year")
            if yr and 1870 <= yr <= 1945:
                event_candidate = {
                    "value": pin["name"],
                    "year": yr,
                    "summary": f"Constructed in {yr}, {pin['name']} anchored downtown {city} during the 1870–1945 era.",
                    "lat": pin["lat"],
                    "lng": pin["lng"],
                    "source_url": pin["source_url"],
                    "confidence": "medium",
                    "source": "osm",
                    "details": {"milestone_kind": pin["category"], "osm_id": pin["osm_id"]},
                }
                break

    if not event_candidate and wiki_city:
        for yr in _extract_years_from_text(wiki_city.get("extract", "")):
            if 1870 <= yr <= 1945:
                event_candidate = {
                    "value": f"{city} Civic Era Milestone ({yr})",
                    "year": yr,
                    "summary": _first_sentence(wiki_city["extract"]),
                    "lat": center_lat,
                    "lng": center_lng,
                    "source_url": wiki_city["source_url"],
                    "confidence": "medium",
                    "source": "wikipedia",
                    "details": {"milestone_kind": "city_history_milestone", "era_window": "1870-1945"},
                }
                break

    if event_candidate:
        slot_founding = {
            "slot_id": "FOUNDING_EVENT_NODE",
            **event_candidate,
            "fallback_used": False,
        }
    else:
        depot_pin = next(
            (p for p in osm_pins if any(k in p["name"].lower() or k in p["category"] for k in ("station", "depot", "city hall", "townhall"))),
            None,
        )
        slot_founding = {
            "slot_id": "FOUNDING_EVENT_NODE",
            "value": depot_pin["name"] if depot_pin else f"{city} Historic Train Depot & City Hall Dedication",
            "year": (depot_pin or {}).get("start_year") or 1912,
            "summary": f"Fallback 1870–1945 civic milestone centered on {city}'s historic rail depot and municipal hall dedication.",
            "lat": (depot_pin or {}).get("lat") or center_lat,
            "lng": (depot_pin or {}).get("lng") or center_lng,
            "source_url": (depot_pin or {}).get("source_url") or city_url,
            "confidence": "fallback",
            "source": "fallback",
            "fallback_used": True,
            "details": {"fallback_rule": "Historic Train Depot / City Hall dedication"},
        }

    # 3. LOCAL_INVENTION_FIX
    chosen_comp: Optional[Dict[str, Any]] = None
    for comp in companies:
        if comp.get("product") or comp.get("summary"):
            chosen_comp = comp
            break
    if not chosen_comp and companies:
        chosen_comp = companies[0]

    if chosen_comp:
        product = chosen_comp.get("product") or "precision industrial equipment"
        slot_invention = {
            "slot_id": "LOCAL_INVENTION_FIX",
            "value": f"{chosen_comp['name']} — {product}",
            "year": chosen_comp.get("inception_year"),
            "summary": _first_sentence(
                chosen_comp.get("summary")
                or f"{chosen_comp['name']} produced {product} in {city}, {state_info['name']}."
            ),
            "lat": chosen_comp.get("lat") if chosen_comp.get("lat") is not None else center_lat,
            "lng": chosen_comp.get("lng") if chosen_comp.get("lng") is not None else center_lng,
            "source_url": chosen_comp.get("source_url") or city_url,
            "confidence": "high" if chosen_comp.get("product") and chosen_comp.get("summary") else "medium",
            "source": "wikipedia" if chosen_comp.get("summary") else "wikidata",
            "fallback_used": False,
            "details": {
                "company_name": chosen_comp["name"],
                "product": product,
                "founder": chosen_comp.get("founder"),
            },
        }
    else:
        fallback_device = f"{state_info['name']} Railroad Chronometer & Foundry Valve"
        slot_invention = {
            "slot_id": "LOCAL_INVENTION_FIX",
            "value": f"{city} Iron & Rail Works — {fallback_device}",
            "year": 1905,
            "summary": f"Fallback regional industrial/railroad mechanical assembly calibrated for {city}, {state_info['name']}.",
            "lat": center_lat,
            "lng": center_lng,
            "source_url": city_url,
            "confidence": "fallback",
            "source": "fallback",
            "fallback_used": True,
            "details": {
                "company_name": f"{city} Iron & Rail Works",
                "product": fallback_device,
                "fallback_rule": "regional railroad/industrial/agricultural device",
            },
        }

    # 4. LONGEST_RUNNING_BIZ_CLUE (OSM < 1945 business, fallback Carnegie Library / Historic Newspaper)
    if oldest_biz:
        biz = oldest_biz[0]
        slot_biz = {
            "slot_id": "LONGEST_RUNNING_BIZ_CLUE",
            "value": biz["name"],
            "year": biz.get("start_year"),
            "summary": f"Operating on {biz['address']} since {biz.get('start_year')}, {biz['name']} is a verified pre-1945 downtown {biz['category']}.",
            "lat": biz["lat"],
            "lng": biz["lng"],
            "source_url": biz["source_url"],
            "confidence": "high",
            "source": "osm",
            "fallback_used": False,
            "details": {
                "category": biz["category"],
                "address": biz["address"],
                "osm_id": biz["osm_id"],
            },
        }
    else:
        # Check OSM/NRHP/Wikidata for a non-duplicate library or newspaper before synthesized fallback
        used_event_name = slot_founding["value"].lower()
        library_pin = next(
            (
                p for p in osm_pins
                if ("library" in p["name"].lower() or p["category"] == "library")
                and p["name"].lower() != used_event_name
            ),
            None,
        )
        nrhp_lib = next(
            (
                e for e in nrhp_entries
                if "library" in e["name"].lower() and e["name"].lower() != used_event_name
            ),
            None,
        )
        all_papers = newspapers + facts.get("newspapers", [])
        if all_papers:
            paper = all_papers[0]
            slot_biz = {
                "slot_id": "LONGEST_RUNNING_BIZ_CLUE",
                "value": paper["name"],
                "year": paper.get("start_year") or paper.get("inception_year") or 1895,
                "summary": f"Historic local newspaper '{paper['name']}' archiving early {city} business advertisements and civic notices.",
                "lat": center_lat,
                "lng": center_lng,
                "source_url": paper.get("source_url") or city_url,
                "confidence": "medium",
                "source": "chronicling_america" if paper.get("place") else "wikidata",
                "fallback_used": True,
                "details": {"fallback_rule": "Carnegie Public Library / Historic Newspaper"},
            }
        elif library_pin or nrhp_lib:
            src_obj = library_pin or nrhp_lib
            slot_biz = {
                "slot_id": "LONGEST_RUNNING_BIZ_CLUE",
                "value": src_obj["name"],
                "year": src_obj.get("start_year") or 1905,
                "summary": f"Historic civic reading room ({src_obj['name']}) preserving {city}'s early local directories and lore.",
                "lat": src_obj.get("lat") or center_lat,
                "lng": src_obj.get("lng") or center_lng,
                "source_url": src_obj.get("source_url") or city_url,
                "confidence": "medium",
                "source": "osm" if library_pin else "nrhp",
                "fallback_used": True,
                "details": {"fallback_rule": "Carnegie Public Library / Historic Newspaper"},
            }
        else:
            slot_biz = {
                "slot_id": "LONGEST_RUNNING_BIZ_CLUE",
                "value": f"{city} Carnegie Public Library",
                "year": 1906,
                "summary": f"Fallback civic archive at the {city} Carnegie Public Library holding early downtown business directories.",
                "lat": center_lat,
                "lng": center_lng,
                "source_url": city_url,
                "confidence": "fallback",
                "source": "fallback",
                "fallback_used": True,
                "details": {"fallback_rule": "Carnegie Public Library / Historic Newspaper"},
            }

    # 5. FOUNDER_RIPPLE_BLOCKER (Founder + founding year + regional tree/monument)
    founder_name = facts.get("founder") or _extract_founder_from_text((wiki_city or {}).get("extract", ""))
    founding_year = facts.get("founding_year")
    if not founding_year and wiki_city:
        early_years = [y for y in _extract_years_from_text(wiki_city.get("extract", "")) if 1700 <= y <= 1900]
        if early_years:
            founding_year = min(early_years)

    regional_tree = state_info["default_tree"]
    monument_lm = next(
        (
            lm
            for lm in landmarks
            if (
                "monument" in (lm.get("category") or "").lower()
                or any(k in lm["name"].lower() for k in ("monument", "statue", "square"))
            )
            and not any(x in lm["name"].lower() for x in ("library", "hospital", "cemetery"))
        ),
        None,
    )

    if founder_name:
        f_year = founding_year or 1825
        monument_label = monument_lm["name"] if monument_lm else f"{founder_name} Survey Marker"
        slot_founder = {
            "slot_id": "FOUNDER_RIPPLE_BLOCKER",
            "value": f"{founder_name} ({f_year}) & {regional_tree}",
            "year": f_year,
            "summary": f"{city} was founded/platted in {f_year} by {founder_name}; paired with regional shade tree ({regional_tree}) and {monument_label}.",
            "lat": (monument_lm or {}).get("lat") or center_lat,
            "lng": (monument_lm or {}).get("lng") or center_lng,
            "source_url": facts.get("founder_wikipedia_url") or city_url,
            "confidence": "high" if facts.get("founder") and facts.get("founding_year") else "medium",
            "source": "wikidata" if facts.get("founder") else "wikipedia",
            "fallback_used": False,
            "details": {
                "founder": founder_name,
                "founding_year": f_year,
                "regional_tree": regional_tree,
                "monument": monument_label,
            },
        }
    else:
        f_year = founding_year or 1825
        slot_founder = {
            "slot_id": "FOUNDER_RIPPLE_BLOCKER",
            "value": f"19th-Century {city} Surveyor Marker & {regional_tree}",
            "year": f_year,
            "summary": f"Fallback 19th-century brass surveyor marker ({f_year}) entangled beneath a native {regional_tree}.",
            "lat": (monument_lm or {}).get("lat") or center_lat,
            "lng": (monument_lm or {}).get("lng") or center_lng,
            "source_url": city_url,
            "confidence": "fallback",
            "source": "fallback",
            "fallback_used": True,
            "details": {
                "founder": f"{city} Town Surveyor",
                "founding_year": f_year,
                "regional_tree": regional_tree,
                "monument": (monument_lm or {}).get("name") or f"{city} Surveyor Marker",
                "fallback_rule": "19th-century surveyor marker + native shade tree",
            },
        }

    return {
        "THREATENED_MODERN_LANDMARK": slot_threatened,
        "FOUNDING_EVENT_NODE": slot_founding,
        "LOCAL_INVENTION_FIX": slot_invention,
        "LONGEST_RUNNING_BIZ_CLUE": slot_biz,
        "FOUNDER_RIPPLE_BLOCKER": slot_founder,
    }


def compute_richness_and_acts(
    facts: Dict[str, Any],
    wiki_city: Optional[Dict[str, Any]],
    overpass: Dict[str, Any],
    nrhp_entries: List[Dict[str, Any]],
    newspapers: List[Dict[str, Any]],
    slots: Dict[str, Dict[str, Any]],
    acts_arg: str = "auto",
) -> Tuple[int, Dict[str, Any], int, int, List[Dict[str, Any]]]:
    """Compute richness_score (0-100), recommended_acts, and candidate expansion_eras."""
    landmarks = facts.get("landmarks", [])
    exact_tokens = _extract_exact_landmark_tokens(landmarks)
    companies = sorted(facts.get("companies", []), key=lambda c: _company_priority(c, exact_tokens))
    oldest_biz = overpass.get("oldest_businesses", [])
    osm_pins = overpass.get("landmark_pins", [])
    all_papers = newspapers + facts.get("newspapers", [])

    # Distinct historical eras represented by verified entities
    era_buckets: Dict[str, List[Dict[str, Any]]] = {
        "early_founding_pre_1870": [],
        "industrial_boom_1870_1909": [],
        "interwar_1910_1945": [],
        "midcentury_modern_1946_2005": [],
    }

    def _bucket_year(y: Optional[int]) -> Optional[str]:
        if y is None:
            return None
        if y < 1870:
            return "early_founding_pre_1870"
        if 1870 <= y <= 1909:
            return "industrial_boom_1870_1909"
        if 1910 <= y <= 1945:
            return "interwar_1910_1945"
        if 1946 <= y <= 2005:
            return "midcentury_modern_1946_2005"
        return None

    for lm in landmarks:
        b = _bucket_year(lm.get("inception_year"))
        if b:
            era_buckets[b].append({"kind": "landmark", **lm})
    for comp in companies:
        b = _bucket_year(comp.get("inception_year"))
        if b:
            era_buckets[b].append({"kind": "company", **comp})
    for biz in oldest_biz:
        b = _bucket_year(biz.get("start_year"))
        if b:
            era_buckets[b].append({"kind": "business", "inception_year": biz.get("start_year"), **biz})
    if facts.get("founding_year"):
        b = _bucket_year(facts["founding_year"])
        if b:
            era_buckets[b].append(
                {
                    "kind": "founding",
                    "name": f"City Founding ({facts['founding_year']})",
                    "inception_year": facts["founding_year"],
                    "source_url": facts.get("city_wikipedia_url") or facts.get("wikidata_url"),
                }
            )

    active_eras = [k for k, v in era_buckets.items() if v]
    wiki_summaries_count = (1 if wiki_city else 0) + sum(
        1 for item in (landmarks + companies) if item.get("summary")
    )

    core_pts = (
        (5 if facts.get("founding_year") else 0)
        + (5 if facts.get("founder") else 0)
        + (5 if wiki_city and wiki_city.get("extract") else 0)
    )
    company_pts = min(20, len(companies) * 5)
    landmark_pts = min(25, len(landmarks) * 2.5)
    osm_pts = min(9, len(oldest_biz) * 3) + min(6, len(osm_pins) * 0.75)
    archive_pts = min(7, len(nrhp_entries) * 1.0) + min(3, len(all_papers) * 1.5)
    era_pts = min(15, len(active_eras) * 3.75)

    raw_score = core_pts + company_pts + landmark_pts + osm_pts + archive_pts + era_pts
    richness_score = max(0, min(100, int(round(raw_score))))

    breakdown = {
        "core_metadata_pts": round(core_pts, 1),
        "companies_inventions_pts": round(company_pts, 1),
        "heritage_landmarks_pts": round(landmark_pts, 1),
        "osm_density_oldest_biz_pts": round(osm_pts, 1),
        "nrhp_newspapers_pts": round(archive_pts, 1),
        "distinct_eras_pts": round(era_pts, 1),
        "distinct_era_count": len(active_eras),
        "verified_landmark_count": len(landmarks),
        "verified_company_count": len(companies),
        "osm_oldest_biz_count": len(oldest_biz),
        "nrhp_count": len(nrhp_entries),
        "wikipedia_summary_count": wiki_summaries_count,
    }

    auto_acts = 1
    if richness_score >= 55 and len(active_eras) >= 2 and len(landmarks) >= 5:
        auto_acts = 2
    if (
        richness_score >= 75
        and len(active_eras) >= 3
        and len(landmarks) >= 9
        and len(companies) >= 2
    ):
        auto_acts = 3

    recommended_acts = auto_acts if acts_arg == "auto" else int(acts_arg)

    # Build candidate expansion_eras[] for Acts 2 & 3 when multi-era candidates exist
    used_names = {
        slots["THREATENED_MODERN_LANDMARK"]["value"],
        slots["FOUNDING_EVENT_NODE"]["value"],
    }
    expansion_eras: List[Dict[str, Any]] = []
    era_defs = [
        ("industrial_boom_1870_1909", 2, "Gilded & Industrial Boom (1870–1909)", 1905),
        ("midcentury_modern_1946_2005", 3, "Mid-Century & Modern Cultural Era (1946–2005)", 1963),
        ("early_founding_pre_1870", 3, "Frontier & Canal Origins (Pre-1870)", 1835),
    ]
    for bucket_key, target_act, era_label, fallback_year in era_defs:
        items = [
            it for it in era_buckets[bucket_key]
            if it.get("name") not in used_names and it.get("kind") != "founding"
        ]
        if not items:
            continue
        anchor = items[0]
        anchor_year = anchor.get("inception_year") or fallback_year
        expansion_eras.append(
            {
                "act_number": target_act,
                "era_bucket": bucket_key,
                "era_year": anchor_year,
                "era_label": era_label,
                "anchor_name": anchor["name"],
                "anchor_kind": anchor["kind"],
                "anchor_summary": _first_sentence(anchor.get("summary") or f"{anchor['name']} ({anchor_year}) anchor for {era_label}."),
                "lat": anchor.get("lat"),
                "lng": anchor.get("lng"),
                "source_url": anchor.get("source_url"),
                "supporting_candidates": [
                    {
                        "name": it["name"],
                        "kind": it["kind"],
                        "year": it.get("inception_year"),
                        "source_url": it.get("source_url"),
                    }
                    for it in items[1:5]
                ],
            }
        )

    return richness_score, breakdown, recommended_acts, auto_acts, expansion_eras


def infer_architectural_theme(
    city: str,
    state_info: Dict[str, str],
    facts: Dict[str, Any],
    wiki_city: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Infer architectural_theme tag and color palette seed for Sprint 4D SVG renderer."""
    corpus_parts = [
        city,
        state_info["name"],
        (wiki_city or {}).get("extract", ""),
        (wiki_city or {}).get("description", ""),
        " ".join(c.get("name", "") + " " + (c.get("product") or "") for c in facts.get("companies", [])),
        " ".join(lm.get("name", "") for lm in facts.get("landmarks", [])),
    ]
    corpus = " ".join(corpus_parts).lower()

    theme_scores: Dict[str, int] = {
        "rust_belt_brick": 0,
        "riverfront": 0,
        "coastal_harbor": 0,
        "mountain_rail": 0,
        "prairie_courthouse": 0,
    }
    keyword_map = {
        "rust_belt_brick": ("steel", "rubber", "tire", "manufacturing", "auto", "factory", "iron", "foundry", "lake erie", "industrial"),
        "riverfront": ("river", "canal", "lock", "steamboat", "ohio river", "mississippi", "levee", "wharf", "confluence", "cuyahoga"),
        "coastal_harbor": ("ocean", "harbor", "bay", "seaport", "maritime", "atlantic", "pacific", "lighthouse", "coastal", "sound"),
        "mountain_rail": ("mountain", "appalachian", "rockies", "mining", "pass", "canyon", "elevation", "railroad junction", "foothills"),
        "prairie_courthouse": ("prairie", "county seat", "agriculture", "farming", "corn", "wheat", "plains", "town square", "courthouse"),
    }
    for theme, keywords in keyword_map.items():
        for kw in keywords:
            if kw in corpus:
                theme_scores[theme] += 1

    # Seed slightly with state default theme so ties resolve naturally
    default_theme = state_info.get("default_theme", "prairie_courthouse")
    if default_theme in theme_scores:
        theme_scores[default_theme] += 1

    chosen_theme = max(theme_scores.items(), key=lambda kv: kv[1])[0]
    theme_meta = THEME_PALETTES[chosen_theme]
    return {
        "architectural_theme": chosen_theme,
        "theme_label": theme_meta["label"],
        "palette_seed": theme_meta["palette"],
        "motif_hints": theme_meta["motif_hints"],
    }


def _build_offline_mock_bundle(city: str, state_info: Dict[str, str], profile: str) -> Dict[str, Any]:
    """Return deterministic offline fixtures for CI/unit testing without network access."""
    city_l = city.lower()
    if profile == "auto":
        sparse_names = {"mockville", "smalltown", "north canton", "marietta", "oberlin", "chillicothe"}
        profile = "sparse" if city_l in sparse_names else "rich"

    if profile == "sparse":
        return {
            "geo": {
                "lat": 40.8759,
                "lng": -81.4023,
                "wikidata_qid": "Q999001",
                "county": f"{city} County",
                "display_name": f"{city}, {state_info['name']}",
                "nominatim_bbox": {"south": 40.86, "north": 40.89, "west": -81.42, "east": -81.38},
                "source_url": "https://www.openstreetmap.org/relation/999001",
            },
            "facts": {
                "qid": "Q999001",
                "wikidata_url": "https://www.wikidata.org/wiki/Q999001",
                "founder": None,
                "founder_qid": None,
                "founding_year": 1831,
                "population": 17500,
                "state_symbol": state_info["default_tree"],
                "city_wikipedia_title": f"{city}, {state_info['name']}",
                "city_wikipedia_url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(city)}",
                "companies": [],
                "landmarks": [
                    {
                        "qid": "Q999010",
                        "name": f"{city} Heritage Square",
                        "category": "town square",
                        "inception_year": None,
                        "lat": 40.876,
                        "lng": -81.402,
                        "nrhp_ref": None,
                        "source_url": "https://www.wikidata.org/wiki/Q999010",
                    }
                ],
                "newspapers": [],
            },
            "wiki_city": {
                "title": f"{city}, {state_info['name']}",
                "description": f"City in {state_info['name']}",
                "extract": f"{city} is a quiet community in {state_info['name']} laid out in 1831 along a regional stagecoach road.",
                "lat": 40.8759,
                "lng": -81.4023,
                "source_url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(city)}",
            },
            "overpass": {
                "downtown_bbox": {"south": 40.868, "north": 40.884, "west": -81.412, "east": -81.392},
                "oldest_businesses": [],
                "landmark_pins": [],
            },
            "nrhp": [],
            "newspapers": [],
        }

    # Rich fixture (multi-era industrial + cultural hub)
    return {
        "geo": {
            "lat": 41.4997,
            "lng": -81.6937,
            "wikidata_qid": "Q37320",
            "county": "Cuyahoga County",
            "display_name": f"{city}, {state_info['name']}",
            "nominatim_bbox": {"south": 41.45, "north": 41.54, "west": -81.75, "east": -81.62},
            "source_url": "https://www.openstreetmap.org/relation/182130",
        },
        "facts": {
            "qid": "Q37320",
            "wikidata_url": "https://www.wikidata.org/wiki/Q37320",
            "founder": "Moses Cleaveland",
            "founder_qid": "Q6915730",
            "founder_wikipedia_url": "https://en.wikipedia.org/wiki/Moses_Cleaveland",
            "founding_year": 1796,
            "population": 362656,
            "state_symbol": state_info["default_tree"],
            "city_wikipedia_title": f"{city}, {state_info['name']}",
            "city_wikipedia_url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(city)}",
            "companies": [
                {
                    "qid": "Q591733",
                    "name": "Sherwin-Williams",
                    "product": "industrial coatings & architectural paint",
                    "inception_year": 1866,
                    "founder": "Henry Sherwin",
                    "lat": 41.498,
                    "lng": -81.694,
                    "source_url": "https://en.wikipedia.org/wiki/Sherwin-Williams",
                    "summary": "Founded in 1866 in Cleveland, Sherwin-Williams revolutionized ready-mixed paint and industrial coatings.",
                },
                {
                    "qid": "Q1145633",
                    "name": "Warner & Swasey Company",
                    "product": "precision turret lathes & telescope mounts",
                    "inception_year": 1880,
                    "founder": "Worcester R. Warner",
                    "lat": 41.503,
                    "lng": -81.648,
                    "source_url": "https://en.wikipedia.org/wiki/Warner_%26_Swasey_Company",
                    "summary": "Precision machine tool and astronomical telescope manufacturer founded in Cleveland in 1880.",
                },
                {
                    "qid": "Q502263",
                    "name": "Standard Oil",
                    "product": "refined kerosene & lubricants",
                    "inception_year": 1870,
                    "founder": "John D. Rockefeller",
                    "lat": 41.497,
                    "lng": -81.692,
                    "source_url": "https://en.wikipedia.org/wiki/Standard_Oil",
                    "summary": "Established in Cleveland in 1870, Standard Oil transformed Great Lakes refining and rail logistics.",
                },
            ],
            "landmarks": [
                {
                    "qid": "Q299502",
                    "name": "Rock and Roll Hall of Fame",
                    "category": "museum",
                    "inception_year": 1995,
                    "lat": 41.5085,
                    "lng": -81.6954,
                    "source_url": "https://en.wikipedia.org/wiki/Rock_and_Roll_Hall_of_Fame",
                    "summary": "Lakefront museum on Lake Erie celebrating the history of rock and roll music.",
                },
                {
                    "qid": "Q1752522",
                    "name": "Terminal Tower",
                    "category": "skyscraper",
                    "inception_year": 1930,
                    "lat": 41.4984,
                    "lng": -81.6942,
                    "nrhp_ref": "76001389",
                    "source_url": "https://en.wikipedia.org/wiki/Terminal_Tower",
                    "summary": "Dedicated in 1930 on Public Square, Terminal Tower served as Cleveland's landmark rail terminal and skyscraper.",
                },
                {
                    "qid": "Q338340",
                    "name": "Cleveland Museum of Art",
                    "category": "museum",
                    "inception_year": 1916,
                    "lat": 41.5089,
                    "lng": -81.6117,
                    "source_url": "https://en.wikipedia.org/wiki/Cleveland_Museum_of_Art",
                    "summary": "Opened in 1916 in Wade Park, the Cleveland Museum of Art houses world-renowned collections.",
                },
                {
                    "qid": "Q3569959",
                    "name": "West Side Market",
                    "category": "heritage_site",
                    "inception_year": 1912,
                    "lat": 41.4844,
                    "lng": -81.7031,
                    "nrhp_ref": "73001407",
                    "source_url": "https://en.wikipedia.org/wiki/West_Side_Market",
                    "summary": "Opened in 1912 in Ohio City, West Side Market is Cleveland's oldest continuously operating municipal market.",
                },
                {
                    "qid": "Q7203299",
                    "name": "Playhouse Square",
                    "category": "theater",
                    "inception_year": 1921,
                    "lat": 41.5015,
                    "lng": -81.6805,
                    "nrhp_ref": "78002032",
                    "source_url": "https://en.wikipedia.org/wiki/Playhouse_Square",
                    "summary": "Historic 1920s theater district along Euclid Avenue restored into a major performing arts center.",
                },
                {
                    "qid": "Q1337948",
                    "name": "Cleveland Arcade",
                    "category": "heritage_site",
                    "inception_year": 1890,
                    "lat": 41.4998,
                    "lng": -81.6902,
                    "nrhp_ref": "73001402",
                    "source_url": "https://en.wikipedia.org/wiki/Cleveland_Arcade",
                    "summary": "Built in 1890, the Victorian glass-roofed Cleveland Arcade was America's first indoor shopping arcade.",
                },
                {
                    "qid": "Q328969",
                    "name": "Soldiers' and Sailors' Monument",
                    "category": "monument",
                    "inception_year": 1894,
                    "lat": 41.4994,
                    "lng": -81.6931,
                    "source_url": "https://en.wikipedia.org/wiki/Soldiers%27_and_Sailors%27_Monument_(Cleveland)",
                    "summary": "Dedicated in 1894 on Public Square honoring Cuyahoga County Civil War veterans.",
                },
                {
                    "qid": "Q3524448",
                    "name": "Progressive Field",
                    "category": "stadium",
                    "inception_year": 1994,
                    "lat": 41.4962,
                    "lng": -81.6852,
                    "source_url": "https://en.wikipedia.org/wiki/Progressive_Field",
                    "summary": "Downtown Cleveland ballpark opened in 1994 in the Gateway Sports Complex.",
                },
                {
                    "qid": "Q5132248",
                    "name": "Cleveland Public Library",
                    "category": "library",
                    "inception_year": 1869,
                    "lat": 41.5010,
                    "lng": -81.6914,
                    "source_url": "https://en.wikipedia.org/wiki/Cleveland_Public_Library",
                    "summary": "Founded in 1869, the Main Library on Superior Avenue anchors Cleveland's civic core.",
                },
                {
                    "qid": "Q757143",
                    "name": "Severance Hall",
                    "category": "theater",
                    "inception_year": 1931,
                    "lat": 41.5064,
                    "lng": -81.6094,
                    "source_url": "https://en.wikipedia.org/wiki/Severance_Hall",
                    "summary": "Opened in 1931 in University Circle as the Art Deco home of the Cleveland Orchestra.",
                },
                {
                    "qid": "Q5560662",
                    "name": "Great Lakes Science Center",
                    "category": "museum",
                    "inception_year": 1996,
                    "lat": 41.5070,
                    "lng": -81.6967,
                    "source_url": "https://en.wikipedia.org/wiki/Great_Lakes_Science_Center",
                    "summary": "Science and spaceflight museum on Cleveland's North Coast Harbor.",
                },
            ],
            "newspapers": [
                {
                    "qid": "Q2915730",
                    "name": "The Plain Dealer",
                    "inception_year": 1842,
                    "source_url": "https://en.wikipedia.org/wiki/The_Plain_Dealer",
                }
            ],
        },
        "wiki_city": {
            "title": f"{city}, {state_info['name']}",
            "description": f"Major city on Lake Erie in {state_info['name']}",
            "extract": f"{city} was founded in 1796 near the mouth of the Cuyahoga River on Lake Erie and grew into a major Great Lakes manufacturing, steel, and rail center.",
            "lat": 41.4997,
            "lng": -81.6937,
            "source_url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(city)}",
        },
        "overpass": {
            "downtown_bbox": {"south": 41.484, "north": 41.512, "west": -81.706, "east": -81.678},
            "oldest_businesses": [
                {
                    "osm_id": "node/1001001",
                    "name": "Flat Iron Cafe",
                    "category": "pub",
                    "lat": 41.4947,
                    "lng": -81.7037,
                    "address": "1114 Center St",
                    "street": "Center St",
                    "start_year": 1910,
                    "wikidata_qid": None,
                    "source_url": "https://www.openstreetmap.org/node/1001001",
                }
            ],
            "landmark_pins": [
                {
                    "osm_id": "way/2002001",
                    "name": "Terminal Tower",
                    "category": "building",
                    "lat": 41.4984,
                    "lng": -81.6942,
                    "address": "50 Public Square",
                    "street": "Public Square",
                    "start_year": 1930,
                    "wikidata_qid": "Q1752522",
                    "source_url": "https://www.openstreetmap.org/way/2002001",
                }
            ],
        },
        "nrhp": [
            {
                "name": "Euclid Avenue Historic District",
                "resource_type": "district",
                "address": "Euclid Ave",
                "city": city,
                "county": "Cuyahoga",
                "cert_year": 2002,
                "nris_refnum": "02001388",
                "is_nhl": False,
                "lat": 41.5005,
                "lng": -81.686,
                "city_match": True,
                "source_url": "https://npgallery.nps.gov/NRHP/AssetDetail/02001388",
            }
        ],
        "newspapers": [
            {
                "name": "The Cleveland Leader",
                "start_year": 1854,
                "end_year": 1917,
                "place": f"{city}, {state_info['name']}",
                "source_url": "https://chroniclingamerica.loc.gov/lccn/sn83035143/",
            }
        ],
    }


def harvest_city(
    city: str,
    state: str,
    country: str = "US",
    acts: str = "auto",
    refresh: bool = False,
    offline_mock: bool = False,
    mock_profile: str = "auto",
    mock_data: Optional[Dict[str, Any]] = None,
    cache_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run the full multi-source harvest and return the structured city_dossier dict."""
    state_info = normalize_state(state, country)
    pack_id = make_pack_id(city, state_info)
    warnings: List[str] = []

    if offline_mock:
        bundle = mock_data or _build_offline_mock_bundle(city, state_info, mock_profile)
        geo = bundle["geo"]
        facts = bundle["facts"]
        wiki_city = bundle.get("wiki_city")
        overpass = bundle["overpass"]
        nrhp_entries = bundle.get("nrhp", [])
        newspapers = bundle.get("newspapers", [])
        cache_stats = {"cache_hits": 0, "network_requests": 0, "errors": 0, "mode": "offline_mock"}
    else:
        client = HttpCacheClient(cache_dir=cache_dir, refresh=refresh)
        geo = fetch_city_geo(client, city, state_info, warnings)
        facts = fetch_wikidata_facts(client, geo.get("wikidata_qid"), state_info, warnings)

        city_wiki_title = facts.get("city_wikipedia_title") or f"{city}, {state_info['name']}"
        wiki_city = fetch_wikipedia_summary(client, city_wiki_title, warnings)
        if not wiki_city and facts.get("city_wikipedia_title") is None:
            wiki_city = fetch_wikipedia_summary(client, city, warnings)

        # Supplement landmarks via Wikipedia GeoSearch if Wikidata landmarks are sparse
        has_exact_landmarks = any(lm.get("exact_city_match") for lm in facts["landmarks"])
        gs_radius_m, op_radius_m = compute_radial_search_meters(
            geo, has_exact_matches=has_exact_landmarks
        )
        if len(facts["landmarks"]) < 10:
            geo_hits = fetch_wikipedia_geosearch(
                client,
                geo["lat"],
                geo["lng"],
                warnings,
                radius_m=gs_radius_m,
                bbox=geo.get("nominatim_bbox"),
            )
            existing_titles = {
                (lm.get("wikipedia_title") or lm["name"]).lower()
                for lm in facts["landmarks"]
            }
            for hit in geo_hits:
                title = hit["title"]
                if title.lower() in existing_titles or title.lower().startswith(city.lower() + ", "):
                    continue
                if len(facts["landmarks"]) >= 16:
                    break
                facts["landmarks"].append(
                    {
                        "qid": None,
                        "name": title,
                        "category": "geosearch_landmark",
                        "inception_year": None,
                        "lat": hit["lat"],
                        "lng": hit["lng"],
                        "nrhp_ref": None,
                        "exact_city_match": False,
                        "wikipedia_title": title,
                        "source_url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                    }
                )
                existing_titles.add(title.lower())

        # Fetch Wikipedia REST summaries for top landmarks & companies
        for comp in facts["companies"][:4]:
            title = comp.get("wikipedia_title") or comp["name"]
            summary = fetch_wikipedia_summary(client, title, warnings)
            if summary:
                comp["summary"] = _first_sentence(summary["extract"])
                comp["source_url"] = summary["source_url"]
                if comp["lat"] is None and summary.get("lat") is not None:
                    comp["lat"], comp["lng"] = summary["lat"], summary["lng"]

        for lm in facts["landmarks"][:10]:
            title = lm.get("wikipedia_title")
            if not title:
                continue
            summary = fetch_wikipedia_summary(client, title, warnings)
            if summary:
                lm["summary"] = _first_sentence(summary["extract"])
                lm["source_url"] = summary["source_url"]
                if lm.get("lat") is None and summary.get("lat") is not None:
                    lm["lat"], lm["lng"] = summary["lat"], summary["lng"]
                if not lm.get("inception_year"):
                    yrs = [y for y in _extract_years_from_text(summary["extract"]) if 1750 <= y <= 1985]
                    if yrs:
                        lm["inception_year"] = min(yrs)

        overpass = fetch_overpass_downtown(
            client,
            geo["lat"],
            geo["lng"],
            city,
            warnings,
            radius_m=op_radius_m,
            bbox=geo.get("nominatim_bbox"),
        )
        nrhp_entries = fetch_nrhp_entries(
            client,
            city,
            state_info,
            geo["lat"],
            geo["lng"],
            warnings,
            bbox=geo.get("nominatim_bbox"),
        )
        newspapers = fetch_chronicling_america_titles(client, city, state_info, warnings)
        cache_stats = {
            **client.stats,
            "mode": "live",
            "geosearch_radius_m": gs_radius_m,
            "overpass_radius_m": op_radius_m,
        }

    act1_slots = resolve_act1_slots(
        city=city,
        state_info=state_info,
        geo=geo,
        facts=facts,
        wiki_city=wiki_city,
        overpass=overpass,
        nrhp_entries=nrhp_entries,
        newspapers=newspapers,
    )

    richness_score, richness_breakdown, recommended_acts, auto_recommended_acts, expansion_eras = (
        compute_richness_and_acts(
            facts=facts,
            wiki_city=wiki_city,
            overpass=overpass,
            nrhp_entries=nrhp_entries,
            newspapers=newspapers,
            slots=act1_slots,
            acts_arg=acts,
        )
    )

    theme_info = infer_architectural_theme(
        city=city,
        state_info=state_info,
        facts=facts,
        wiki_city=wiki_city,
    )

    # Assemble cited history_card_seeds for Sprint 4B notebook generation
    history_card_seeds: List[Dict[str, Any]] = []
    seen_card_titles: set = set()
    for slot_key, slot in act1_slots.items():
        if slot["value"] not in seen_card_titles:
            seen_card_titles.add(slot["value"])
            history_card_seeds.append(
                {
                    "title": slot["value"],
                    "year": slot.get("year") or facts.get("founding_year") or 1920,
                    "summary": slot["summary"],
                    "lat": slot.get("lat"),
                    "lng": slot.get("lng"),
                    "source_url": slot["source_url"],
                    "origin_slot": slot_key,
                    "confidence": slot["confidence"],
                }
            )
    for lm in facts.get("landmarks", [])[:8]:
        if lm["name"] in seen_card_titles:
            continue
        if lm.get("summary") or lm.get("inception_year"):
            seen_card_titles.add(lm["name"])
            history_card_seeds.append(
                {
                    "title": lm["name"],
                    "year": lm.get("inception_year") or 1920,
                    "summary": _first_sentence(
                        lm.get("summary") or f"Verified {city} landmark ({lm.get('category', 'heritage')})."
                    ),
                    "lat": lm.get("lat"),
                    "lng": lm.get("lng"),
                    "source_url": lm.get("source_url") or facts.get("city_wikipedia_url"),
                    "origin_slot": "SUPPLEMENTAL_LANDMARK",
                    "confidence": "high" if lm.get("summary") else "medium",
                }
            )

    return {
        "dossier_version": "1.0",
        "pack_id": pack_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "city_profile": {
            "city_name": city,
            "state_abbr": state_info["abbr"],
            "state_name": state_info["name"],
            "country_code": state_info["country_code"],
            "county": geo.get("county"),
            "wikidata_qid": facts.get("qid"),
            "population": facts.get("population"),
            "founding_year": facts.get("founding_year"),
            "founder": facts.get("founder"),
            "regional_tree": state_info["default_tree"],
            "coordinates": {"lat": geo["lat"], "lng": geo["lng"]},
            "downtown_bbox": overpass["downtown_bbox"],
            "wikipedia_summary": _first_sentence((wiki_city or {}).get("extract", ""), max_len=360),
            "canonical_urls": {
                "wikipedia": (wiki_city or {}).get("source_url") or facts.get("city_wikipedia_url"),
                "wikidata": facts.get("wikidata_url"),
                "openstreetmap": geo.get("source_url"),
            },
        },
        "richness_score": richness_score,
        "richness_breakdown": richness_breakdown,
        "recommended_acts": recommended_acts,
        "auto_recommended_acts": auto_recommended_acts,
        "acts_requested": acts,
        "architectural_theme": theme_info["architectural_theme"],
        "theme_metadata": theme_info,
        "act1_slots": act1_slots,
        "expansion_eras": expansion_eras,
        "history_card_seeds": history_card_seeds,
        "map_pin_candidates": {
            "osm_landmarks": overpass["landmark_pins"],
            "osm_oldest_businesses": overpass["oldest_businesses"],
            "nrhp_entries": nrhp_entries,
        },
        "raw_sources": {
            "wikidata_companies": facts.get("companies", []),
            "wikidata_landmarks": facts.get("landmarks", []),
            "newspapers": newspapers + facts.get("newspapers", []),
        },
        "harvest_diagnostics": {
            **cache_stats,
            "warnings": warnings,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Harvest multi-source verified local history into a Chrono-City dossier JSON."
    )
    parser.add_argument("--city", required=True, help="City name, e.g. Cleveland")
    parser.add_argument("--state", required=True, help="State or region, e.g. OH or Ohio")
    parser.add_argument("--country", default="US", help="Country code, e.g. US")
    parser.add_argument(
        "--acts",
        choices=["auto", "1", "2", "3"],
        default="auto",
        help="Target act count (default: auto)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output dossier path (default: pipeline/dossiers/<pack_id>.json)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass pipeline/.cache/ and re-fetch live public API responses",
    )
    parser.add_argument(
        "--offline-mock",
        action="store_true",
        help="Run deterministically using built-in offline fixture data (no network calls)",
    )
    parser.add_argument(
        "--mock-profile",
        default="auto",
        help="Offline mock fixture profile: auto | rich | sparse | <path-to-json>",
    )
    args = parser.parse_args()

    mock_data = None
    mock_profile = args.mock_profile
    if args.offline_mock and os.path.isfile(args.mock_profile):
        with open(args.mock_profile, "r", encoding="utf-8") as f:
            mock_data = json.load(f)
        mock_profile = "custom"

    dossier = harvest_city(
        city=args.city,
        state=args.state,
        country=args.country,
        acts=args.acts,
        refresh=args.refresh,
        offline_mock=args.offline_mock,
        mock_profile=mock_profile,
        mock_data=mock_data,
    )

    out_path = Path(args.out) if args.out else (DEFAULT_DOSSIERS_DIR / f"{dossier['pack_id']}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(dossier, f, indent=2)

    print(
        f"[OK] {dossier['city_profile']['city_name']}, {dossier['city_profile']['state_abbr']} "
        f"-> {out_path} | richness={dossier['richness_score']}/100 "
        f"| recommended_acts={dossier['recommended_acts']} "
        f"| theme={dossier['architectural_theme']}"
    )
    for slot_id, slot in dossier["act1_slots"].items():
        print(
            f"  - {slot_id}: {slot['value']} "
            f"(year={slot.get('year')}, conf={slot['confidence']}, fallback={slot['fallback_used']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
