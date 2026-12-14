#!/usr/bin/env python3
"""
Chrono-City Phase 4D — Optional Wikimedia Commons Art Harvester & WebP Converter
===============================================================================
Fetches open-licensed historical/architectural photographs from Wikimedia Commons
for compiled City Packs when invoked with `--art wikimedia`, converts them to
960x430 centered cover-fit WebP plates in `public/assets/packs/<pack_id>/`,
records attribution metadata, and falls back cleanly to `bg_asset: null`
(procedural SVG backdrops) whenever offline, rate-limited, or unlicensed.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover
    Image = None  # type: ignore
    ImageOps = None  # type: ignore

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / ".cache"
DEFAULT_PUBLIC_DIR = REPO_ROOT / "public"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "ChronoCityPipeline/1.0 (https://github.com/jlsimm1/chrono-city)"

PLATE_SIZE = (960, 430)
PLATE_QUALITY = 84

ALLOWED_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
DISALLOWED_TITLE_WORDS = (
    "logo",
    "seal",
    "coat_of_arms",
    "flag_of",
    "locator_map",
    "map_of",
    "floor_plan",
    "floor plan",
    "diagram",
    "icon",
    "portrait",
    "headshot",
    ".svg",
    ".tif",
    ".pdf",
)

# Only accept clearly open/free licenses suitable for commercial/web distribution with attribution
ALLOWED_LICENSE_RE = re.compile(
    r"^(?:"
    r"public\s*domain|"
    r"pd(?:-[a-z0-9_]+)*|"
    r"cc0(?:\s*[0-9.]+)?|"
    r"cc[\s-]*zero|"
    r"cc[\s-]*by(?:[\s-]*sa)?(?:\s*[0-9.]+)?(?:\s*(?:unported|generic|us|deed))?"
    r")$",
    re.IGNORECASE,
)
DISALLOWED_LICENSE_RE = re.compile(
    r"(?:non[\s-]*commercial|\bnc\b|no[\s-]*deriv|\bnd\b|fair\s*use|all\s*rights\s*reserved|copyrighted)",
    re.IGNORECASE,
)

HttpGetFn = Callable[[str, int], bytes]


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


def is_license_allowed(
    license_short: str,
    usage_terms: str = "",
    copyrighted: str = "",
) -> bool:
    """Return True only when the Wikimedia metadata reflects an allowed free license."""
    combined = " ".join(
        p.strip() for p in (license_short, usage_terms) if isinstance(p, str) and p.strip()
    )
    if not combined:
        return False
    if DISALLOWED_LICENSE_RE.search(combined):
        return False
    if copyrighted.strip().lower() == "true" and not ALLOWED_LICENSE_RE.match(license_short.strip()):
        return False

    # Normalize common Commons variants like "CC BY-SA 4.0", "CC-BY 3.0", "Public domain"
    cleaned = re.sub(r"\s+", " ", license_short.strip())
    if ALLOWED_LICENSE_RE.match(cleaned):
        return True
    if "public domain" in cleaned.lower() or cleaned.lower().startswith("pd-"):
        return True
    return False


def _default_http_get(url: str, timeout: int = 12) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json,image/*;q=0.9,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _cached_api_query(
    query: str,
    cache_dir: Path,
    http_get: HttpGetFn,
    timeout: int = 12,
) -> Optional[Dict[str, Any]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()[:20]
    cache_file = cache_dir / f"wikimedia_{digest}.json"
    if cache_file.exists():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrlimit": "8",
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1280",
    }
    url = f"{COMMONS_API_URL}?{urllib.parse.urlencode(params)}"
    try:
        raw = http_get(url, timeout)
        data = json.loads(raw.decode("utf-8"))
        cache_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data
    except Exception:
        return None


def _extract_candidates_from_api(payload: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    pages = (payload.get("query") or {}).get("pages") or {}
    out: List[Dict[str, Any]] = []
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        title = str(page.get("title") or "")
        infos = page.get("imageinfo") or []
        if not infos or not isinstance(infos[0], dict):
            continue
        info = infos[0]
        ext = info.get("extmetadata") or {}
        lic_short = str((ext.get("LicenseShortName") or {}).get("value") or "")
        usage = str((ext.get("UsageTerms") or {}).get("value") or "")
        copyrighted = str((ext.get("Copyrighted") or {}).get("value") or "")
        artist = _strip_html(str((ext.get("Artist") or {}).get("value") or ""))
        out.append(
            {
                "title": title,
                "url": info.get("thumburl") or info.get("url") or "",
                "source_url": info.get("descriptionurl") or info.get("url") or "",
                "width": int(info.get("thumbwidth") or info.get("width") or 0),
                "height": int(info.get("thumbheight") or info.get("height") or 0),
                "mime": str(info.get("mime") or "").lower(),
                "license": lic_short.strip(),
                "usage_terms": usage.strip(),
                "copyrighted": copyrighted.strip(),
                "artist": artist,
            }
        )
    return out


def select_best_wikimedia_candidate(
    candidates: List[Dict[str, Any]],
    min_width: int = 800,
) -> Optional[Dict[str, Any]]:
    """Select the best landscape, open-licensed bitmap candidate."""
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for cand in candidates:
        title_l = str(cand.get("title") or "").lower()
        if any(bad in title_l for bad in DISALLOWED_TITLE_WORDS):
            continue
        if cand.get("mime") not in ALLOWED_MIMES:
            continue
        w = int(cand.get("width") or 0)
        h = int(cand.get("height") or 0)
        if w < min_width or h < 320 or w <= h:
            continue
        url = str(cand.get("url") or "")
        if not url.startswith("http"):
            continue
        if not is_license_allowed(
            str(cand.get("license") or ""),
            str(cand.get("usage_terms") or ""),
            str(cand.get("copyrighted") or ""),
        ):
            continue

        aspect = w / max(1, h)
        target_aspect = PLATE_SIZE[0] / PLATE_SIZE[1]
        aspect_penalty = abs(aspect - target_aspect)
        score = min(w, 1920) / 100.0 - aspect_penalty * 4.0
        scored.append((score, cand))

    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[0][1]


def _build_screen_queries(
    screen: Dict[str, Any],
    city: str,
    state: str,
    pack: Dict[str, Any],
) -> List[str]:
    meta = pack.get("city_metadata") or {}
    lm = (meta.get("threatened_modern_landmark") or {}).get("real_name") or ""
    hub = ((pack.get("templates") or {}).get("FOUNDING_EVENT_NODE") or {}).get("historical_payload") or {}
    venue = str(hub.get("venue_name") or "")
    biz = ((pack.get("templates") or {}).get("LONGEST_RUNNING_BIZ_CLUE") or {}).get("historical_payload") or {}
    biz_name = str(biz.get("business_name") or "")

    sid = str(screen.get("screen_id") or "")
    title = re.sub(r"\(\d{4}\)", "", str(screen.get("title") or "")).strip()

    queries: List[str] = []
    if sid == "present_plaza" and lm:
        queries.append(f"{lm} {city} {state}")
    elif sid in ("present_alley", "past_alley") and biz_name:
        queries.append(f"{biz_name} {city} {state}")
    elif sid == "past_hub" and venue:
        queries.append(f"{venue} {city} {state}")

    if title and city.lower() in title.lower():
        queries.append(f"{title} {state}")
    elif title:
        queries.append(f"{title} {city} {state}")

    if sid in ("present_plaza", "past_hub"):
        queries.append(f"{city} {state} downtown")

    # Deduplicate preserving order
    seen = set()
    deduped: List[str] = []
    for q in queries:
        qn = re.sub(r"\s+", " ", q).strip()
        if qn and qn.lower() not in seen:
            seen.add(qn.lower())
            deduped.append(qn)
    return deduped


def _convert_bytes_to_webp_plate(raw_bytes: bytes, out_path: Path) -> bool:
    if Image is None or ImageOps is None:
        return False
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            rgb = im.convert("RGB")
            fitted = ImageOps.fit(
                rgb,
                PLATE_SIZE,
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fitted.save(out_path, "WEBP", quality=PLATE_QUALITY, method=6)
        return out_path.exists() and out_path.stat().st_size > 0
    except Exception:
        return False


def apply_wikimedia_art(
    pack: Dict[str, Any],
    public_dir: Path = DEFAULT_PUBLIC_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    offline: bool = False,
    http_get: Optional[HttpGetFn] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Attempt to populate `bg_asset` on compiled pack screens using open-licensed
    Wikimedia Commons imagery converted to 960x430 WebP plates.

    Safely falls back to leaving `bg_asset: None` (procedural SVG backdrop)
    whenever `offline=True`, network requests fail, or no licensed candidate passes.
    """
    out = copy.deepcopy(pack)
    pack_id = str(out.get("pack_id") or "city_pack")
    meta = out.get("city_metadata") or {}
    city = str(meta.get("city_name") or "")
    state = str(meta.get("state_region") or "")

    stats: Dict[str, Any] = {
        "pack_id": pack_id,
        "mode": "wikimedia" if not offline else "wikimedia_offline_fallback",
        "screens_total": len(out.get("screens") or []),
        "plates_written": 0,
        "svg_fallbacks": 0,
        "attributions": [],
    }

    if offline or Image is None:
        for scr in out.get("screens") or []:
            if not scr.get("bg_asset"):
                scr["bg_asset"] = None
                stats["svg_fallbacks"] += 1
        return out, stats

    fetcher = http_get or _default_http_get
    used_urls: set[str] = set()

    for scr in out.get("screens") or []:
        if scr.get("bg_asset"):
            continue
        sid = str(scr.get("screen_id") or "screen")
        queries = _build_screen_queries(scr, city, state, out)

        chosen: Optional[Dict[str, Any]] = None
        for q in queries:
            payload = _cached_api_query(q, cache_dir=cache_dir, http_get=fetcher)
            cands = [
                c
                for c in _extract_candidates_from_api(payload)
                if c.get("url") not in used_urls
            ]
            chosen = select_best_wikimedia_candidate(cands)
            if chosen is not None:
                break

        if chosen is None:
            scr["bg_asset"] = None
            stats["svg_fallbacks"] += 1
            continue

        rel_asset = f"assets/packs/{pack_id}/bg_{sid}.webp"
        out_path = public_dir / rel_asset
        try:
            img_bytes = fetcher(str(chosen["url"]), 15)
        except Exception:
            img_bytes = b""

        if not img_bytes or not _convert_bytes_to_webp_plate(img_bytes, out_path):
            scr["bg_asset"] = None
            stats["svg_fallbacks"] += 1
            continue

        used_urls.add(str(chosen["url"]))
        scr["bg_asset"] = rel_asset
        attribution = {
            "screen_id": sid,
            "source": "Wikimedia Commons",
            "title": chosen["title"],
            "license": chosen["license"],
            "artist": chosen.get("artist") or "Wikimedia contributor",
            "source_url": chosen["source_url"],
        }
        scr["bg_attribution"] = attribution
        stats["plates_written"] += 1
        stats["attributions"].append(attribution)

    if stats["attributions"]:
        out["art_attribution"] = stats["attributions"]
    return out, stats
