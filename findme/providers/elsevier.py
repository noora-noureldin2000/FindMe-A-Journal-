"""Optional Scopus verification through the Elsevier Serial Title API.

Set ``ELSEVIER_API_KEY`` (from dev.elsevier.com) to enable automatic checks.
Without a key, Scopus status is marked as manual verification required, with
a direct check link.
"""

from __future__ import annotations

from typing import Any

from ..cache import cached_json
from ..config import get_elsevier_key
from .http import get_json


def lookup_scopus(issn: str) -> dict[str, Any]:
    issn = (issn or "").strip()
    url = f"https://www.scopus.com/sources.uri?issn={issn}" if issn else "https://www.scopus.com/sources"
    key = get_elsevier_key()
    if not key:
        return {
            "ok": True,
            "status": "manual",
            "evidence": "No ELSEVIER_API_KEY configured; verify active coverage and quartile in Scopus Sources.",
            "url": url,
        }
    if not issn:
        return {"ok": True, "status": "manual", "evidence": "No ISSN available.", "url": url}

    api_url = f"https://api.elsevier.com/content/serial/title/issn/{issn}"

    def fetch() -> dict[str, Any]:
        payload = get_json(api_url, headers={"X-ELS-APIKey": key, "Accept": "application/json"}, timeout=30)
        response = (payload.get("serial-metadata-response") or {}) if isinstance(payload, dict) else {}
        entries = response.get("entry") or []
        if not entries:
            return {"status": "not_found", "evidence": "No serial record returned by Elsevier API."}
        entry = entries[0]
        active = entry.get("active")
        active_bool = str(active).strip().lower() in {"true", "1", "yes"}
        title = entry.get("dc:title") or entry.get("title") or ""
        return {
            "status": "verified" if active_bool else "listed_not_indexed",
            "evidence": f"Elsevier Serial Title API: {'active' if active_bool else 'inactive'} Scopus source ({title}).",
            "title": title,
            "raw_keys": sorted(entry.keys()),
        }

    try:
        data = cached_json("elsevier", issn, fetch, ttl_seconds=30 * 24 * 3600)
        return {"ok": True, "url": url, **data}
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "status": "manual",
            "evidence": f"Elsevier API check failed ({exc}); verify in Scopus Sources.",
            "url": url,
        }


def manual_wos_check(issn: str) -> dict[str, str]:
    return {
        "status": "manual",
        "evidence": "Web of Science has no free public API; verify index and JIF in Clarivate Master Journal List/JCR.",
        "url": "https://mjl.clarivate.com/search-results?issn=" + (issn or ""),
    }
