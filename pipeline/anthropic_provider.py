#!/usr/bin/env python3
"""
Chrono-City Anthropic Provider & Message Batches Wrapper
=========================================================
Offline-safe wrapper around Anthropic Messages API and Message Batches API
using stdlib `urllib` (or optional `anthropic` SDK / custom transport for tests).

Features:
  - Reads `ANTHROPIC_API_KEY` from environment or `.env` without ever logging or
    printing the secret.
  - Supports `--dry-run` prompt building, token estimation, and USD cost estimation
    with zero network calls and no API key required.
  - Enforces a pre-flight `--max-budget-usd` circuit breaker before any API call.
  - Supports Message Batches API (`--batch`, 50% off) with persistent state/result
    caching under `pipeline/.cache/anthropic_batches/` and clean resume/polling.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = REPO_ROOT / ".env"
DEFAULT_BATCH_CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "anthropic_batches"

ANTHROPIC_API_BASE = "https://api.anthropic.com/v1"
ANTHROPIC_API_VERSION = "2023-06-01"

DEFAULT_SONNET_MODEL = "claude-sonnet-5-6"
DEFAULT_HAIKU_MODEL = "claude-haiku-5-5"
DEFAULT_MODEL = DEFAULT_SONNET_MODEL
DEFAULT_MAX_BUDGET_USD = 5.00

# Standard (non-batch) USD per 1M tokens: (input_per_mtok, output_per_mtok)
MODEL_PRICING_PER_MTOK: Dict[str, Tuple[float, float]] = {
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-sonnet-4-5-20250929": (3.00, 15.00),
    "claude-sonnet-4-20250514": (3.00, 15.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "claude-opus-5-6": (4.00, 20.00),
    "claude-opus-5-5": (4.00, 20.00),
}

SECRET_KEY_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}")

HttpRequestFn = Callable[[str, str, Dict[str, str], Optional[bytes], int], Tuple[int, bytes]]


class AnthropicProviderError(RuntimeError):
    """Base error for Anthropic provider failures."""


class BudgetExceededError(AnthropicProviderError):
    """Raised when estimated or cumulative spend exceeds --max-budget-usd."""


class MissingApiKeyError(AnthropicProviderError):
    """Raised when a live Anthropic call is attempted without ANTHROPIC_API_KEY."""


def redact_secrets(text: str, api_key: Optional[str] = None) -> str:
    """Scrub API keys from strings before logging, caching, or raising errors."""
    out = str(text or "")
    if api_key:
        out = out.replace(api_key, "[REDACTED]")
    out = SECRET_KEY_RE.sub("[REDACTED_ANTHROPIC_KEY]", out)
    return out


def load_anthropic_api_key(env_path: Optional[Path] = None) -> Optional[str]:
    """
    Load ANTHROPIC_API_KEY from `os.environ` or `.env` without printing it.
    Returns None if not configured or empty.
    """
    env_val = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if env_val:
        return env_val

    target_env = env_path or DEFAULT_ENV_PATH
    if not target_env.is_file():
        return None

    try:
        raw = target_env.read_text(encoding="utf-8")
    except OSError:
        return None

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        if k.strip() == "ANTHROPIC_API_KEY":
            cleaned = v.strip().strip('"').strip("'").strip()
            return cleaned or None
    return None


def get_model_pricing(model: str) -> Tuple[float, float]:
    """Return standard (input_usd_per_mtok, output_usd_per_mtok) for a model ID."""
    norm = (model or DEFAULT_MODEL).strip().lower()
    if norm in MODEL_PRICING_PER_MTOK:
        return MODEL_PRICING_PER_MTOK[norm]
    for prefix, rates in MODEL_PRICING_PER_MTOK.items():
        if norm.startswith(prefix):
            return rates
    if "haiku" in norm:
        return (0.10, 0.50) if "5" in norm else (1.00, 5.00)
    if "opus" in norm:
        return (4.00, 20.00)
    return (2.00, 10.00)


def estimate_tokens(text: str) -> int:
    """Deterministic lightweight token estimator (~4 chars per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    model: str = DEFAULT_MODEL,
    batch: bool = False,
) -> float:
    """Calculate USD cost for input/output tokens, applying 50% discount for Message Batches."""
    in_rate, out_rate = get_model_pricing(model)
    discount = 0.5 if batch else 1.0
    cost = ((max(0, input_tokens) / 1_000_000.0) * in_rate + (max(0, output_tokens) / 1_000_000.0) * out_rate) * discount
    return round(cost, 6)


def check_budget_guard(
    estimated_cost_usd: float,
    max_budget_usd: float,
    spent_so_far_usd: float = 0.0,
) -> None:
    """Enforce hard pre-flight spend circuit breaker."""
    if max_budget_usd <= 0:
        raise BudgetExceededError(
            f"Budget circuit breaker tripped: max_budget_usd={max_budget_usd:.4f} <= 0"
        )
    projected = spent_so_far_usd + estimated_cost_usd
    if projected > max_budget_usd + 1e-9:
        raise BudgetExceededError(
            f"Projected Anthropic spend ${projected:.4f} exceeds max budget ${max_budget_usd:.2f}"
        )


def build_comedy_batch_prompt(
    pack_id: str,
    city_name: str,
    items: List[Dict[str, Any]],
) -> Tuple[str, str, int]:
    """
    Build system & user prompts for rewriting a pack's dialogue lines as a
    single JSON map `{slot: rewritten_text}`, plus expected output token count.
    """
    system_prompt = (
        "You are a veteran point-and-click adventure game comedy writer (LucasArts/Sierra style) "
        "polishing dialogue for Chrono-City. Keep each line punchy, witty, warm, and concise "
        "(roughly 1-2 sentences, similar length to the original).\n\n"
        "CRITICAL FACT-LOCK RULES:\n"
        "1. For every entry, you MUST preserve EVERY string listed in `locked_tokens` verbatim "
        "(exact spelling, capitalization, quotes, hyphens, and numbers).\n"
        "2. NEVER invent or alter any item_* ID, UPPERCASE_FLAG, XX-XX-XX combination code, or 4-digit year.\n"
        "3. Return ONLY a single valid JSON object mapping each `slot` key to its rewritten string."
    )

    payload_items = [
        {
            "slot": it["slot"],
            "original": it["original"],
            "locked_tokens": it.get("locked_tokens") or [],
        }
        for it in items
    ]
    user_prompt = (
        f"City: {city_name} (pack_id: {pack_id})\n"
        "Rewrite the `original` dialogue lines below while preserving each entry's `locked_tokens` verbatim.\n"
        "Return ONLY a JSON object `{slot: rewritten_text}` with the exact same keys.\n\n"
        + json.dumps(payload_items, indent=2, ensure_ascii=False)
    )

    orig_tokens = sum(estimate_tokens(it["original"]) for it in items)
    expected_output_tokens = max(256, int(orig_tokens * 1.8) + len(items) * 28)
    return system_prompt, user_prompt, expected_output_tokens


def parse_comedy_json_response(raw_text: str) -> Dict[str, str]:
    """Parse a `{slot: rewritten_text}` JSON object from a model text response."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return {}

    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned)
    except ValueError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            return {}
        try:
            parsed = json.loads(cleaned[start : end + 1])
        except ValueError:
            return {}

    if not isinstance(parsed, dict):
        return {}
    return {str(k): str(v) for k, v in parsed.items() if isinstance(v, str)}


def _default_http_request(
    method: str,
    url: str,
    headers: Dict[str, str],
    body: Optional[bytes],
    timeout: int,
) -> Tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        err_body = err.read() if err.fp else b""
        return err.code, err_body


class AnthropicProvider:
    """Client for Anthropic Messages & Message Batches APIs with dry-run, caching, and budget guards."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        batch_cache_dir: Optional[Path] = None,
        env_path: Optional[Path] = None,
        http_request_fn: Optional[HttpRequestFn] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        poll_interval_sec: float = 5.0,
        max_poll_sec: float = 600.0,
    ) -> None:
        self._explicit_api_key = api_key
        self.env_path = env_path or DEFAULT_ENV_PATH
        self.model = (model or DEFAULT_MODEL).strip()
        self.batch_cache_dir = Path(batch_cache_dir or DEFAULT_BATCH_CACHE_DIR)
        self._http_request_fn = http_request_fn or _default_http_request
        self._sleep_fn = sleep_fn or time.sleep
        self.poll_interval_sec = float(poll_interval_sec)
        self.max_poll_sec = float(max_poll_sec)
        self.spent_usd = 0.0

    def _resolve_api_key(self) -> str:
        key = self._explicit_api_key or load_anthropic_api_key(self.env_path)
        if not key:
            raise MissingApiKeyError(
                "ANTHROPIC_API_KEY is not set in environment or .env; run with --dry-run or configure the key."
            )
        return key

    def _api_json(
        self,
        method: str,
        url: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: int = 60,
    ) -> Dict[str, Any]:
        api_key = self._resolve_api_key()
        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "content-type": "application/json",
            "accept": "application/json",
        }
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        try:
            status, raw = self._http_request_fn(method, url, headers, body, timeout)
        except Exception as exc:
            raise AnthropicProviderError(
                f"Anthropic request failed: {redact_secrets(str(exc), api_key)}"
            ) from exc

        text = raw.decode("utf-8", errors="replace")
        if status < 200 or status >= 300:
            raise AnthropicProviderError(
                f"Anthropic API HTTP {status}: {redact_secrets(text[:400], api_key)}"
            )
        try:
            return json.loads(text)
        except ValueError as exc:
            raise AnthropicProviderError(
                f"Invalid JSON from Anthropic API: {redact_secrets(text[:200], api_key)}"
            ) from exc

    def _api_text(self, method: str, url: str, timeout: int = 60) -> str:
        api_key = self._resolve_api_key()
        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "accept": "application/x-jsonl, application/json, text/plain",
        }
        try:
            status, raw = self._http_request_fn(method, url, headers, None, timeout)
        except Exception as exc:
            raise AnthropicProviderError(
                f"Anthropic download failed: {redact_secrets(str(exc), api_key)}"
            ) from exc

        text = raw.decode("utf-8", errors="replace")
        if status < 200 or status >= 300:
            raise AnthropicProviderError(
                f"Anthropic download HTTP {status}: {redact_secrets(text[:400], api_key)}"
            )
        return text

    @staticmethod
    def _extract_message_text(message: Dict[str, Any]) -> str:
        parts: List[str] = []
        for block in message.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "\n".join(parts).strip()

    @staticmethod
    def _make_batch_cache_key(requests_payload: List[Dict[str, Any]], explicit_key: Optional[str] = None) -> str:
        if explicit_key:
            safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", explicit_key).strip("_")
            if safe:
                return safe[:80]
        canonical = json.dumps(requests_payload, sort_keys=True, ensure_ascii=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]

    def _batch_cache_path(self, batch_key: str) -> Path:
        return self.batch_cache_dir / f"{batch_key}.json"

    def _read_batch_cache(self, batch_key: str) -> Optional[Dict[str, Any]]:
        path = self._batch_cache_path(batch_key)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _write_batch_cache(self, batch_key: str, data: Dict[str, Any]) -> None:
        self.batch_cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._batch_cache_path(batch_key)
        sanitized = json.loads(redact_secrets(json.dumps(data)))
        path.write_text(json.dumps(sanitized, indent=2), encoding="utf-8")

    def submit_and_collect_batch(
        self,
        requests_payload: List[Dict[str, Any]],
        *,
        cache_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Submit an Anthropic Message Batch (or resume a cached one), poll until
        `processing_status == "ended"`, download JSONL results, and return
        `{batch_id, cache_hit, results_by_custom_id, usage_by_custom_id, total_input_tokens, total_output_tokens}`.
        """
        batch_key = self._make_batch_cache_key(requests_payload, cache_key)
        cached = self._read_batch_cache(batch_key)
        if (
            isinstance(cached, dict)
            and cached.get("processing_status") == "ended"
            and isinstance(cached.get("results_by_custom_id"), dict)
        ):
            return {
                "batch_id": cached.get("batch_id"),
                "cache_hit": True,
                "results_by_custom_id": cached["results_by_custom_id"],
                "usage_by_custom_id": cached.get("usage_by_custom_id") or {},
                "total_input_tokens": int(cached.get("total_input_tokens") or 0),
                "total_output_tokens": int(cached.get("total_output_tokens") or 0),
            }

        batch_id = cached.get("batch_id") if isinstance(cached, dict) else None
        batch_obj: Optional[Dict[str, Any]] = None

        if not batch_id:
            batch_obj = self._api_json(
                "POST",
                f"{ANTHROPIC_API_BASE}/messages/batches",
                payload={"requests": requests_payload},
            )
            batch_id = batch_obj.get("id")
            if not batch_id:
                raise AnthropicProviderError("Anthropic batch creation response missing 'id'")
            self._write_batch_cache(
                batch_key,
                {
                    "batch_key": batch_key,
                    "batch_id": batch_id,
                    "model": self.model,
                    "processing_status": batch_obj.get("processing_status", "in_progress"),
                    "results_url": batch_obj.get("results_url"),
                    "custom_ids": [r.get("custom_id") for r in requests_payload],
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
            )

        deadline = time.monotonic() + self.max_poll_sec
        while True:
            if batch_obj is None:
                batch_obj = self._api_json(
                    "GET",
                    f"{ANTHROPIC_API_BASE}/messages/batches/{batch_id}",
                )
            status = batch_obj.get("processing_status")
            if status == "ended":
                break
            if time.monotonic() >= deadline:
                self._write_batch_cache(
                    batch_key,
                    {
                        "batch_key": batch_key,
                        "batch_id": batch_id,
                        "model": self.model,
                        "processing_status": status or "in_progress",
                        "results_url": batch_obj.get("results_url"),
                        "custom_ids": [r.get("custom_id") for r in requests_payload],
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
                raise AnthropicProviderError(
                    f"Timed out waiting for Anthropic batch {batch_id} (status={status})"
                )
            self._sleep_fn(self.poll_interval_sec)
            batch_obj = None

        results_url = batch_obj.get("results_url") or f"{ANTHROPIC_API_BASE}/messages/batches/{batch_id}/results"
        raw_jsonl = self._api_text("GET", results_url)

        results_by_id: Dict[str, str] = {}
        usage_by_id: Dict[str, Dict[str, int]] = {}
        total_in = 0
        total_out = 0

        for line in raw_jsonl.splitlines():
            line_s = line.strip()
            if not line_s:
                continue
            try:
                entry = json.loads(line_s)
            except ValueError:
                continue
            cid = str(entry.get("custom_id") or "")
            res = entry.get("result") or {}
            if res.get("type") == "succeeded":
                msg = res.get("message") or {}
                results_by_id[cid] = self._extract_message_text(msg)
                u = msg.get("usage") or {}
                in_tok = int(u.get("input_tokens") or 0)
                out_tok = int(u.get("output_tokens") or 0)
                usage_by_id[cid] = {"input_tokens": in_tok, "output_tokens": out_tok}
                total_in += in_tok
                total_out += out_tok
            else:
                results_by_id[cid] = ""
                usage_by_id[cid] = {"input_tokens": 0, "output_tokens": 0}

        self._write_batch_cache(
            batch_key,
            {
                "batch_key": batch_key,
                "batch_id": batch_id,
                "model": self.model,
                "processing_status": "ended",
                "results_url": results_url,
                "results_by_custom_id": results_by_id,
                "usage_by_custom_id": usage_by_id,
                "total_input_tokens": total_in,
                "total_output_tokens": total_out,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            },
        )

        return {
            "batch_id": batch_id,
            "cache_hit": False,
            "results_by_custom_id": results_by_id,
            "usage_by_custom_id": usage_by_id,
            "total_input_tokens": total_in,
            "total_output_tokens": total_out,
        }

    def prepare_comedy_request(
        self,
        pack_id: str,
        city_name: str,
        items: List[Dict[str, Any]],
        *,
        custom_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build a Messages API request dict + token/cost estimate for one pack."""
        system_prompt, user_prompt, expected_out = build_comedy_batch_prompt(
            pack_id=pack_id,
            city_name=city_name,
            items=items,
        )
        est_in = estimate_tokens(system_prompt) + estimate_tokens(user_prompt) + 32
        max_tokens = min(8192, max(4096, expected_out * 3 + 512))
        cid = custom_id or f"comedy_{pack_id}"
        return {
            "custom_id": cid,
            "params": {
                "model": self.model,
                "max_tokens": max_tokens,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_prompt}],
            },
            "estimated_input_tokens": est_in,
            "estimated_output_tokens": expected_out,
        }

    def rewrite_slots(
        self,
        *,
        pack_id: str,
        city_name: str,
        items: List[Dict[str, Any]],
        batch: bool = False,
        dry_run: bool = False,
        max_budget_usd: float = DEFAULT_MAX_BUDGET_USD,
        cache_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Rewrite all dialogue items for a single pack via Anthropic Messages or
        Message Batches API (or estimate-only in `--dry-run` with zero network calls).
        """
        if not items:
            return {
                "rewrites": {},
                "dry_run": dry_run,
                "model": self.model,
                "batch": batch,
                "batch_id": None,
                "cache_hit": False,
                "estimated_input_tokens": 0,
                "estimated_output_tokens": 0,
                "estimated_cost_usd": 0.0,
                "actual_input_tokens": 0,
                "actual_output_tokens": 0,
                "actual_cost_usd": 0.0,
            }

        req = self.prepare_comedy_request(pack_id=pack_id, city_name=city_name, items=items)
        est_in = req["estimated_input_tokens"]
        est_out = req["estimated_output_tokens"]
        est_cost = estimate_cost_usd(est_in, est_out, model=self.model, batch=batch)
        check_budget_guard(est_cost, max_budget_usd=max_budget_usd, spent_so_far_usd=self.spent_usd)

        if dry_run:
            return {
                "rewrites": {},
                "dry_run": True,
                "model": self.model,
                "batch": batch,
                "batch_id": None,
                "cache_hit": False,
                "estimated_input_tokens": est_in,
                "estimated_output_tokens": est_out,
                "estimated_cost_usd": est_cost,
                "actual_input_tokens": 0,
                "actual_output_tokens": 0,
                "actual_cost_usd": 0.0,
            }

        if batch:
            batch_req = {"custom_id": req["custom_id"], "params": req["params"]}
            resolved_key = cache_key or f"{pack_id}_{self.model}_{self._make_batch_cache_key([batch_req])[:12]}"
            batch_res = self.submit_and_collect_batch([batch_req], cache_key=resolved_key)
            raw_text = batch_res["results_by_custom_id"].get(req["custom_id"], "")
            u = batch_res["usage_by_custom_id"].get(req["custom_id"]) or {}
            actual_in = int(u.get("input_tokens") or 0)
            actual_out = int(u.get("output_tokens") or 0)
            actual_cost = estimate_cost_usd(actual_in, actual_out, model=self.model, batch=True)
            if not batch_res["cache_hit"]:
                self.spent_usd += actual_cost
            return {
                "rewrites": parse_comedy_json_response(raw_text),
                "dry_run": False,
                "model": self.model,
                "batch": True,
                "batch_id": batch_res["batch_id"],
                "cache_hit": batch_res["cache_hit"],
                "estimated_input_tokens": est_in,
                "estimated_output_tokens": est_out,
                "estimated_cost_usd": est_cost,
                "actual_input_tokens": actual_in,
                "actual_output_tokens": actual_out,
                "actual_cost_usd": actual_cost,
            }

        # Synchronous single-pack Messages API call
        resp = self._api_json("POST", f"{ANTHROPIC_API_BASE}/messages", payload=req["params"])
        raw_text = self._extract_message_text(resp)
        usage = resp.get("usage") or {}
        actual_in = int(usage.get("input_tokens") or 0)
        actual_out = int(usage.get("output_tokens") or 0)
        actual_cost = estimate_cost_usd(actual_in, actual_out, model=self.model, batch=False)
        self.spent_usd += actual_cost
        return {
            "rewrites": parse_comedy_json_response(raw_text),
            "dry_run": False,
            "model": self.model,
            "batch": False,
            "batch_id": None,
            "cache_hit": False,
            "estimated_input_tokens": est_in,
            "estimated_output_tokens": est_out,
            "estimated_cost_usd": est_cost,
            "actual_input_tokens": actual_in,
            "actual_output_tokens": actual_out,
            "actual_cost_usd": actual_cost,
        }

    def run_multi_pack_batch(
        self,
        pack_requests: List[Dict[str, Any]],
        *,
        dry_run: bool = False,
        max_budget_usd: float = DEFAULT_MAX_BUDGET_USD,
        cache_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Execute (or dry-run) a combined Anthropic Message Batch across multiple packs.
        `pack_requests` items: `{"pack_id": str, "city_name": str, "items": List[Dict]}`.
        Returns `{dry_run, total_estimated_cost_usd, total_actual_cost_usd, batch_id, per_pack}`.
        """
        prepared: List[Tuple[str, Dict[str, Any]]] = []
        total_est_in = 0
        total_est_out = 0
        for entry in pack_requests:
            pid = entry["pack_id"]
            req = self.prepare_comedy_request(
                pack_id=pid,
                city_name=entry["city_name"],
                items=entry["items"],
                custom_id=f"comedy_{pid}",
            )
            prepared.append((pid, req))
            total_est_in += req["estimated_input_tokens"]
            total_est_out += req["estimated_output_tokens"]

        total_est_cost = estimate_cost_usd(total_est_in, total_est_out, model=self.model, batch=True)
        check_budget_guard(total_est_cost, max_budget_usd=max_budget_usd, spent_so_far_usd=self.spent_usd)

        per_pack: Dict[str, Dict[str, Any]] = {}
        if dry_run or not prepared:
            for pid, req in prepared:
                est_c = estimate_cost_usd(
                    req["estimated_input_tokens"],
                    req["estimated_output_tokens"],
                    model=self.model,
                    batch=True,
                )
                per_pack[pid] = {
                    "rewrites": {},
                    "dry_run": True,
                    "model": self.model,
                    "batch": True,
                    "batch_id": None,
                    "cache_hit": False,
                    "estimated_input_tokens": req["estimated_input_tokens"],
                    "estimated_output_tokens": req["estimated_output_tokens"],
                    "estimated_cost_usd": est_c,
                    "actual_input_tokens": 0,
                    "actual_output_tokens": 0,
                    "actual_cost_usd": 0.0,
                }
            return {
                "dry_run": True,
                "batch_id": None,
                "cache_hit": False,
                "total_estimated_input_tokens": total_est_in,
                "total_estimated_output_tokens": total_est_out,
                "total_estimated_cost_usd": total_est_cost,
                "total_actual_input_tokens": 0,
                "total_actual_output_tokens": 0,
                "total_actual_cost_usd": 0.0,
                "per_pack": per_pack,
            }

        batch_payload = [{"custom_id": req["custom_id"], "params": req["params"]} for _, req in prepared]
        batch_res = self.submit_and_collect_batch(batch_payload, cache_key=cache_key)
        total_actual_cost = 0.0
        for pid, req in prepared:
            cid = req["custom_id"]
            raw_text = batch_res["results_by_custom_id"].get(cid, "")
            u = batch_res["usage_by_custom_id"].get(cid) or {}
            in_tok = int(u.get("input_tokens") or 0)
            out_tok = int(u.get("output_tokens") or 0)
            act_cost = estimate_cost_usd(in_tok, out_tok, model=self.model, batch=True)
            total_actual_cost += act_cost
            per_pack[pid] = {
                "rewrites": parse_comedy_json_response(raw_text),
                "dry_run": False,
                "model": self.model,
                "batch": True,
                "batch_id": batch_res["batch_id"],
                "cache_hit": batch_res["cache_hit"],
                "estimated_input_tokens": req["estimated_input_tokens"],
                "estimated_output_tokens": req["estimated_output_tokens"],
                "estimated_cost_usd": estimate_cost_usd(
                    req["estimated_input_tokens"],
                    req["estimated_output_tokens"],
                    model=self.model,
                    batch=True,
                ),
                "actual_input_tokens": in_tok,
                "actual_output_tokens": out_tok,
                "actual_cost_usd": act_cost,
            }
        if not batch_res["cache_hit"]:
            self.spent_usd += total_actual_cost

        return {
            "dry_run": False,
            "batch_id": batch_res["batch_id"],
            "cache_hit": batch_res["cache_hit"],
            "total_estimated_input_tokens": total_est_in,
            "total_estimated_output_tokens": total_est_out,
            "total_estimated_cost_usd": total_est_cost,
            "total_actual_input_tokens": batch_res["total_input_tokens"],
            "total_actual_output_tokens": batch_res["total_output_tokens"],
            "total_actual_cost_usd": round(total_actual_cost, 6),
            "per_pack": per_pack,
        }
