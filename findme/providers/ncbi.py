"""PubMed / MEDLINE indexing verification through the NLM Catalog (NCBI E-utilities)."""

from __future__ import annotations

import threading
import time
from typing import Any

from ..cache import cached_json
from ..config import get_ncbi_key
from .http import get_json

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_LOCK = threading.Lock()
_LAST_CALL = 0.0


def _polite_wait() -> None:
    """Keep requests under NCBI's 3-per-second limit without a key."""

    global _LAST_CALL
    minimum = 0.12 if get_ncbi_key() else 0.36
    with _LOCK:
        now = time.time()
        wait = minimum - (now - _LAST_CALL)
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL = time.time()


def _params(extra: dict[str, Any]) -> dict[str, Any]:
    params = dict(extra)
    key = get_ncbi_key()
    if key:
        params["api_key"] = key
    return params


def lookup_medline(issn: str) -> dict[str, Any]:
    """Check whether an ISSN is currently indexed for MEDLINE/PubMed.

    Status values:
      - ``verified``: current NLM indexing status is Y (currently MEDLINE-indexed)
      - ``listed_not_indexed``: present in NLM Catalog but current status is N
      - ``not_found``: no NLM Catalog record for this ISSN
      - ``unknown``: API error / ambiguous record
    """

    issn = (issn or "").strip()
    if not issn:
        return {"ok": True, "status": "unknown", "evidence": "No ISSN available", "url": ""}
    url = f"https://www.ncbi.nlm.nih.gov/nlmcatalog/?term={issn}"

    def fetch() -> dict[str, Any]:
        _polite_wait()
        search = get_json(
            f"{EUTILS}/esearch.fcgi",
            params=_params({"db": "nlmcatalog", "term": f"{issn}[ISSN]", "retmode": "json"}),
            timeout=30,
        )
        ids = ((search.get("esearchresult") or {}).get("idlist") or []) if isinstance(search, dict) else []
        if not ids:
            return {
                "status": "not_found",
                "evidence": f"No NLM Catalog record found for ISSN {issn}.",
                "title": "",
                "medline_ta": "",
                "url": url,
            }
        _polite_wait()
        summary = get_json(
            f"{EUTILS}/esummary.fcgi",
            params=_params({"db": "nlmcatalog", "id": ",".join(ids[:3]), "retmode": "json"}),
            timeout=30,
        )
        result = (summary.get("result") or {}) if isinstance(summary, dict) else {}
        record = result.get(ids[0]) or {}
        current = str(record.get("currentindexingstatus", "")).strip().upper()
        titles = record.get("titlemainlist") or []
        title = ""
        if titles and isinstance(titles, list):
            title = titles[0].get("title", "")
        medline_ta = record.get("medlineta") or ""
        if current == "Y":
            return {
                "status": "verified",
                "evidence": f"NLM Catalog: currently indexed for MEDLINE (status Y). MEDLINE title: {medline_ta or title}.",
                "title": title,
                "medline_ta": medline_ta,
                "url": url,
            }
        if current == "N":
            return {
                "status": "listed_not_indexed",
                "evidence": (
                    f"NLM Catalog record exists ({medline_ta or title}) but current MEDLINE indexing status is N. "
                    "Not currently MEDLINE-indexed; check whether the journal is in PubMed Central separately."
                ),
                "title": title,
                "medline_ta": medline_ta,
                "url": url,
            }
        return {
            "status": "unknown",
            "evidence": f"NLM Catalog record found but indexing status was '{current or 'blank'}'.",
            "title": title,
            "medline_ta": medline_ta,
            "url": url,
        }

    try:
        return {"ok": True, **cached_json("nlm", issn, fetch, ttl_seconds=30 * 24 * 3600)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": "unknown", "evidence": f"NLM lookup failed: {exc}", "url": url}
