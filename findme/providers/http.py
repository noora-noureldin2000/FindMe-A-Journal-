"""Shared HTTP helpers for free scholarly metadata APIs."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlencode

import requests

from ..config import get_contact_email


def user_agent() -> str:
    email = get_contact_email()
    base = "FindMeJournal/0.1 (research journal-fit finder)"
    return f"{base} mailto:{email}" if email else base


def build_headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"User-Agent": user_agent(), "Accept": "application/json"}
    if extra:
        headers.update(extra)
    return headers


def get_json(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
    retries: int = 2,
) -> Any:
    """GET JSON with polite retry on 429/5xx. Raises on final failure."""

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = requests.get(
                url,
                params=params,
                headers=build_headers(headers),
                timeout=timeout,
            )
            if response.status_code in {429, 500, 502, 503, 504} and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            response.raise_for_status()
            return response.json()
        except Exception as exc:  # noqa: BLE001 - caller decides fallback
            last_exc = exc
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"HTTP request failed: {url} ({last_exc})")


def get_text(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> str:
    response = requests.get(url, params=params, headers=headers or {"User-Agent": user_agent()}, timeout=timeout)
    response.raise_for_status()
    return response.text


def cache_key(url: str, params: dict[str, Any] | None = None) -> str:
    query = urlencode(sorted((params or {}).items()), doseq=True)
    return f"{url}?{query}"
