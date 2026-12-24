"""Indexing verification and summary helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

from ..models import JournalCandidate
from ..providers import doaj, elsevier, ncbi


def validate_issn(issn: str) -> bool:
    """Validate an ISSN using the standard mod-11 check digit."""

    digits = "".join(ch for ch in (issn or "").upper() if ch.isdigit() or ch == "X")
    if len(digits) != 8:
        return False
    total = 0
    for index, char in enumerate(digits[:7]):
        total += int(char) * (8 - index)
    remainder = total % 11
    check = (11 - remainder) % 11
    expected = "X" if check == 10 else str(check)
    return expected == digits[7]


STATUS_LABELS = {
    "verified": "Verified",
    "verified_esci": "Verified (ESCI)",
    "verified_pmc": "Verified (PubMed/PMC, not MEDLINE)",
    "listed_not_indexed": "Listed, not currently indexed",
    "not_found": "Not found",
    "manual": "Manual check required",
    "unknown": "Not checked",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.replace("_", " ").title())


def _ensure_links(candidate: JournalCandidate) -> None:
    primary = candidate.primary_issn()
    if primary:
        candidate.links.setdefault("scopus", f"https://www.scopus.com/sources.uri?issn={primary}")
        candidate.links.setdefault("wos", f"https://mjl.clarivate.com/search-results?issn={primary}")
        candidate.links.setdefault("nlm", f"https://www.ncbi.nlm.nih.gov/nlmcatalog/?term={primary}")
        candidate.links.setdefault("doaj", f"https://doaj.org/search/journals?source=%7B%22query%22%3A%7B%22query_string%22%3A%7B%22query%22%3A%22{primary}%22%7D%7D%7D")


def enrich_indexing(
    candidate: JournalCandidate,
    *,
    live: bool = True,
    verify_indexing: bool = True,
    today: str | None = None,
) -> JournalCandidate:
    """Populate/refresh indexing statuses for one journal.

    Live checks use DOAJ (free), NLM Catalog/PubMed (free), Elsevier Scopus API
    when a key is configured, and manual/curated status for Web of Science.
    """

    checked_at = today or date.today().isoformat()
    _ensure_links(candidate)
    indexing = candidate.indexing
    for db in ("pubmed", "scopus", "wos", "doaj", "openalex"):
        indexing.setdefault(db, {"status": "unknown", "evidence": "", "url": ""})

    # OpenAlex is evidence of source identity, not an indexing badge.
    if candidate.openalex_id:
        indexing["openalex"] = {
            "status": "verified",
            "evidence": f"OpenAlex source {candidate.openalex_id}.",
            "url": f"https://openalex.org/{candidate.openalex_id}",
            "checked_at": checked_at,
        }
    else:
        indexing["openalex"].setdefault("evidence", "No OpenAlex source match (curated catalog entry).")

    # Make sure curated statuses carry a URL.
    for db, link_key in (("pubmed", "nlm"), ("scopus", "scopus"), ("wos", "wos"), ("doaj", "doaj")):
        if not indexing[db].get("url"):
            indexing[db]["url"] = candidate.links.get(link_key, "")

    if not live or not verify_indexing:
        return candidate

    # --- DOAJ: free, authoritative for OA/APC and editorial transparency ---
    primary_issns = candidate.issns()
    doaj_result: dict[str, Any] = {"ok": True, "found": False, "data": None}
    for issn in primary_issns[:2]:
        doaj_result = doaj.lookup_issn(issn)
        if doaj_result.get("ok") and doaj_result.get("found"):
            break
    if doaj_result.get("ok"):
        if doaj_result.get("found"):
            data = doaj_result["data"] or {}
            indexing["doaj"] = {
                "status": "verified",
                "evidence": "Listed in DOAJ" + (f" (review: {', '.join(data.get('review_process') or [])})" if data.get("review_process") else ""),
                "url": candidate.links.get("doaj", "https://doaj.org"),
                "checked_at": checked_at,
            }
            candidate.is_oa = True
            if data.get("has_apc") is False:
                candidate.apc_usd = 0.0
                candidate.apc_note = "No publication fees (APC) reported by DOAJ."
            elif data.get("has_apc") is True and isinstance(data.get("apc_usd"), (int, float)):
                candidate.apc_usd = float(data["apc_usd"])
                if not candidate.apc_note:
                    candidate.apc_note = "DOAJ reports an APC; confirm currency and waivers on the journal site."
            if data.get("languages") and not candidate.languages:
                candidate.languages = list(data["languages"])
            if data.get("journal_url") and not candidate.homepage:
                candidate.homepage = data["journal_url"]
            for key in ("aims_scope", "author_instructions", "board_url", "review_url", "apc_url"):
                if data.get(key):
                    candidate.links[key] = data[key]
        elif indexing["doaj"].get("status") in {"unknown", "manual", ""}:
            indexing["doaj"] = {
                "status": "not_found",
                "evidence": "No DOAJ record found for this ISSN.",
                "url": candidate.links.get("doaj", "https://doaj.org"),
                "checked_at": checked_at,
            }

    # --- PubMed / MEDLINE via NLM Catalog ---
    if verify_indexing and candidate.primary_issn():
        nlm = ncbi.lookup_medline(candidate.primary_issn())
        if nlm.get("ok") and nlm.get("status") != "unknown":
            new_status = nlm["status"]
            existing = indexing["pubmed"].get("status")
            if existing == "verified_pmc" and new_status == "listed_not_indexed":
                # Curated PubMed/PMC evidence is more specific than NLM status N.
                indexing["pubmed"]["evidence"] = (
                    indexing["pubmed"].get("evidence", "PubMed/PMC indexed (not MEDLINE).")
                    + " NLM Catalog current MEDLINE status: N."
                )
            else:
                indexing["pubmed"] = {
                    "status": new_status,
                    "evidence": nlm.get("evidence", ""),
                    "url": nlm.get("url") or candidate.links.get("nlm", ""),
                    "checked_at": checked_at,
                }
        else:
            indexing["pubmed"].setdefault("checked_at", checked_at)

    # --- Scopus (optional Elsevier API key; otherwise manual) ---
    if candidate.primary_issn():
        scopus = elsevier.lookup_scopus(candidate.primary_issn())
        current = indexing["scopus"].get("status")
        if scopus.get("status") in {"verified", "not_found", "listed_not_indexed"}:
            indexing["scopus"] = {
                "status": scopus["status"],
                "evidence": scopus.get("evidence", ""),
                "url": scopus.get("url") or candidate.links.get("scopus", ""),
                "checked_at": checked_at,
            }
        elif current == "verified":
            indexing["scopus"]["url"] = scopus.get("url") or candidate.links.get("scopus", "")
        else:
            indexing["scopus"] = {
                "status": "manual",
                "evidence": scopus.get("evidence", "Verify in Scopus Sources."),
                "url": scopus.get("url") or candidate.links.get("scopus", ""),
                "checked_at": checked_at,
            }

    # --- Web of Science: no free public API; preserve curated/override status ---
    current_wos = indexing["wos"].get("status")
    if current_wos in {"unknown", "manual", ""} and candidate.primary_issn():
        manual = elsevier.manual_wos_check(candidate.primary_issn())
        indexing["wos"] = {"status": "manual", "evidence": manual["evidence"], "url": manual["url"], "checked_at": checked_at}
    elif candidate.primary_issn():
        indexing["wos"].setdefault("url", candidate.links.get("wos", ""))
        indexing["wos"].setdefault("checked_at", checked_at)

    candidate.last_verified = checked_at
    return candidate


def indexing_summary(candidate: JournalCandidate) -> str:
    """Short human-readable indexing summary for tables and reports."""

    idx = candidate.indexing
    parts: list[str] = []
    wos_status = (idx.get("wos") or {}).get("status")
    if wos_status == "verified_esci":
        parts.append("WoS ESCI")
    elif wos_status == "verified":
        parts.append("WoS")
    pubmed_status = (idx.get("pubmed") or {}).get("status")
    if pubmed_status == "verified":
        parts.append("PubMed/MEDLINE")
    elif pubmed_status == "verified_pmc":
        parts.append("PubMed/PMC")
    elif pubmed_status == "listed_not_indexed":
        parts.append("NLM-listed only (not MEDLINE)")
    scopus_status = (idx.get("scopus") or {}).get("status")
    if scopus_status == "verified":
        parts.append("Scopus")
    elif scopus_status == "manual":
        parts.append("Scopus: verify")
    if (idx.get("doaj") or {}).get("status") == "verified":
        parts.append("DOAJ")
    if not parts:
        return "No major index verified — check manually"
    return "; ".join(parts)


def unverified_databases(candidate: JournalCandidate) -> list[str]:
    missing: list[str] = []
    for db, label in (("pubmed", "PubMed/MEDLINE"), ("scopus", "Scopus"), ("wos", "Web of Science"), ("doaj", "DOAJ")):
        item = candidate.indexing.get(db) or {}
        if item.get("status") in {"unknown", "manual", ""}:
            missing.append(label)
    return missing
