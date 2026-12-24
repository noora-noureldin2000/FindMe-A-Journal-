"""DOAJ API lookup: OA status, APC, languages, editorial links."""

from __future__ import annotations

from typing import Any

from ..cache import cached_json
from ..config import LANGUAGE_NAMES
from .http import get_json


def lookup_issn(issn: str) -> dict[str, Any]:
    """Return ``{"ok", "found", "data", "error"}`` for a DOAJ journal ISSN."""

    issn = (issn or "").strip()
    if not issn:
        return {"ok": True, "found": False, "data": None}
    url = f"https://doaj.org/api/search/journals/issn:{issn}"

    def fetch() -> dict[str, Any]:
        payload = get_json(url, timeout=30)
        results = payload.get("results") or []
        if not results:
            return {"found": False, "data": None}
        bj = results[0].get("bibjson") or {}
        apc = bj.get("apc") or {}
        has_apc = apc.get("has_apc")
        apc_prices = apc.get("max") or []
        usd_price = None
        for item in apc_prices:
            if str(item.get("currency", "")).upper() == "USD":
                usd_price = item.get("price")
                break
        languages: list[str] = []
        for code in bj.get("language") or []:
            name = LANGUAGE_NAMES.get(str(code).lower())
            if name and name not in languages:
                languages.append(name)
        editorial = bj.get("editorial") or {}
        ref = bj.get("ref") or {}
        data = {
            "title": bj.get("title") or "",
            "publisher": (bj.get("publisher") or {}).get("name") or "",
            "languages": languages,
            "has_apc": has_apc,
            "apc_usd": 0.0 if has_apc is False else (float(usd_price) if isinstance(usd_price, (int, float)) else None),
            "apc_prices": apc_prices,
            "apc_url": apc.get("url") or "",
            "review_process": editorial.get("review_process") or [],
            "review_url": editorial.get("review_url") or "",
            "board_url": editorial.get("board_url") or "",
            "aims_scope": ref.get("aims_scope") or "",
            "journal_url": ref.get("journal") or "",
            "author_instructions": ref.get("author_instructions") or "",
            "oa_start": bj.get("oa_start"),
            "license": [item.get("type") for item in bj.get("license") or []],
        }
        return {"found": True, "data": data}

    try:
        result = cached_json("doaj", issn, fetch, ttl_seconds=14 * 24 * 3600)
        return {"ok": True, **result}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "found": False, "data": None, "error": str(exc)}
