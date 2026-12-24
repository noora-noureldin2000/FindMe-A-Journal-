"""Predatory-journal screening: metadata signals, optional website scan and manual checklist."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from ..cache import cached_json
from ..config import PREDATORY_CHECKLIST, RED_FLAG_PHRASES, get_contact_email
from ..models import JournalCandidate
from ..providers.http import user_agent
from .indexing import validate_issn

FREE_EMAIL_DOMAINS = ("gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "protonmail.com")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
RISK_SCORES = {"low": 1.0, "moderate": 0.55, "high": 0.0}


def scan_text_for_red_flags(text: str) -> dict[str, Any]:
    """Pure heuristic scan of website text. Advisory only — never a verdict."""

    lower = " ".join((text or "").split()).lower()
    flags: list[str] = []
    warnings: list[str] = []
    positives: list[str] = []

    for phrase in RED_FLAG_PHRASES:
        if phrase in lower:
            flags.append(f"Website contains the phrase “{phrase}”.")

    if "impact factor" in lower:
        warnings.append("Website mentions an impact factor; confirm the exact value in Clarivate JCR — do not trust a site-only metric.")
    if "indexed in pubmed" in lower or "pubmed indexed" in lower:
        positives.append("Website claims PubMed indexing; verify independently in NLM Catalog.")
    if "scopus" in lower:
        positives.append("Website mentions Scopus; verify active coverage in Scopus Sources.")
    if "editorial board" in lower:
        positives.append("Editorial board information is present on the page.")
    else:
        warnings.append("No “editorial board” mention found on the page; check that named editors and affiliations are real.")
    if "peer review" in lower or "peer-reviewed" in lower:
        positives.append("Peer-review information is present on the page.")
    else:
        warnings.append("No peer-review statement found on the page.")
    if "aims and scope" in lower or "aims & scope" in lower or "scope" in lower:
        positives.append("Aims/scope information is present on the page.")

    emails = EMAIL_RE.findall(lower)
    free_emails = sorted({e for e in emails if e.split("@")[-1] in FREE_EMAIL_DOMAINS})
    if free_emails:
        warnings.append("Free-provider contact email detected (" + ", ".join(free_emails[:3]) + "); legitimate journals normally use an institutional domain.")

    return {"flags": flags, "warnings": warnings, "positives": positives, "emails": emails[:8]}


def _fetch_website(url: str) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    def fetch() -> dict[str, Any]:
        response = requests.get(
            url,
            headers={"User-Agent": user_agent() or "Mozilla/5.0 (FindMeJournal)"},
            timeout=15,
            allow_redirects=True,
        )
        soup = BeautifulSoup(response.text, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        visible = soup.get_text(" ", strip=True)[:20000]
        scan = scan_text_for_red_flags(visible)
        return {
            "scanned": True,
            "url": response.url,
            "status_code": response.status_code,
            "title": title[:200],
            "flags": scan["flags"],
            "warnings": scan["warnings"],
            "positives": scan["positives"],
            "error": "",
        }

    try:
        data = cached_json("website", url, fetch, ttl_seconds=7 * 24 * 3600)
        return data or {"scanned": False, "url": url, "flags": [], "warnings": [], "positives": [], "error": "Empty scan result"}
    except Exception as exc:  # noqa: BLE001
        return {
            "scanned": False,
            "url": url,
            "flags": [],
            "warnings": [],
            "positives": [],
            "error": f"Website scan failed: {exc}",
        }


def _compute_risk(flags: list[str], warnings: list[str], positives: list[str]) -> str:
    if flags:
        return "high"
    score = 0.0
    low = " ".join(positives).lower()
    if "pubmed/medline" in low or "medline (status y)" in low or "indexed in pubmed/medline" in low:
        score += 2.0
    if "scopus" in low:
        score += 1.5
    if "web of science" in low or "wos" in low:
        score += 1.5
    if "doaj" in low:
        score += 1.0
    if "openalex" in low or "core" in low:
        score += 0.5
    if "issn" in low:
        score += 0.3
    if "homepage" in low:
        score += 0.2
    if len(warnings) >= 4:
        score -= 1.0
    if score >= 2.5:
        return "low"
    if score >= 0.8:
        return "moderate"
    return "moderate"  # insufficient evidence is never labelled "low"


def metadata_screen(candidate: JournalCandidate) -> dict[str, Any]:
    flags: list[str] = []
    warnings: list[str] = []
    positives: list[str] = []

    if candidate.extra.get("is_suspected_hijacked"):
        flags.append("OpenAlex flags this source as suspected hijacked.")
    if candidate.extra.get("is_in_doaj"):
        positives.append("DOAJ: listed (editorial transparency evidence).")
    idx = candidate.indexing or {}
    if (idx.get("pubmed") or {}).get("status") == "verified":
        positives.append("PubMed/MEDLINE: verified in NLM Catalog (current indexing status Y).")
    elif (idx.get("pubmed") or {}).get("status") == "verified_pmc":
        positives.append("PubMed/PMC: curated evidence (not MEDLINE).")
    if (idx.get("scopus") or {}).get("status") == "verified":
        positives.append("Scopus: verified active coverage.")
    elif (idx.get("scopus") or {}).get("status") == "manual":
        warnings.append("Scopus: not verified automatically (no Elsevier API key configured).")
    wos_status = (idx.get("wos") or {}).get("status")
    if wos_status in {"verified", "verified_esci"}:
        positives.append("Web of Science: verified (" + ("ESCI" if wos_status == "verified_esci" else "Core Collection") + ").")
    elif wos_status == "manual":
        warnings.append("Web of Science: not verified automatically; check Clarivate MJL by ISSN.")
    if (idx.get("doaj") or {}).get("status") == "verified" and not candidate.extra.get("is_in_doaj"):
        positives.append("DOAJ: verified.")
    if candidate.openalex_id:
        positives.append(f"OpenAlex: journal source record present ({candidate.openalex_id}).")
        if candidate.extra.get("is_core"):
            positives.append("OpenAlex: marked as a core scholarly source.")
    elif candidate.source == "seed":
        warnings.append("OpenAlex: source not matched (curated catalog entry; verify identity on the journal site).")
    else:
        warnings.append("OpenAlex: no source record found (could not verify identity through OpenAlex).")

    issns = candidate.issns()
    if issns:
        valid = [i for i in issns if validate_issn(i)]
        if valid:
            positives.append("ISSN: checksum valid (" + ", ".join(valid) + ").")
        else:
            warnings.append("ISSN: checksum invalid for the supplied ISSN(s).")
    else:
        warnings.append("ISSN: missing.")
    if candidate.homepage:
        positives.append("Homepage: present.")
    else:
        warnings.append("Homepage: missing.")

    strong_index = sum(
        1
        for db in ("pubmed", "scopus", "wos", "doaj")
        if (idx.get(db) or {}).get("status") in {"verified", "verified_esci", "verified_pmc"}
    )
    if strong_index == 0:
        warnings.append("No verified indexing in PubMed, Scopus, WoS or DOAJ yet — complete the manual checks before submitting or paying any fee.")
    if candidate.apc_usd is None:
        warnings.append("APC: not confirmed automatically; check the journal's official fee page.")

    risk = _compute_risk(flags, warnings, positives)
    return {
        "risk": risk,
        "risk_score": RISK_SCORES.get(risk, 0.5),
        "flags": flags,
        "warnings": warnings,
        "positives": positives,
        "website": {"scanned": False, "url": candidate.homepage, "flags": [], "warnings": [], "positives": [], "error": ""},
        "manual_checks": PREDATORY_CHECKLIST,
        "checked_at": date.today().isoformat(),
        "disclaimer": "Automated screening is advisory. It does not prove a journal is predatory or legitimate; complete the manual checks before submitting.",
    }


def run_predatory_check(
    candidate: JournalCandidate,
    *,
    scan_website: bool = False,
    today: str | None = None,
) -> dict[str, Any]:
    result = metadata_screen(candidate)
    if scan_website and candidate.homepage:
        web = _fetch_website(candidate.homepage)
        result["website"] = web
        result["flags"] = list(dict.fromkeys(result["flags"] + web.get("flags", [])))
        result["warnings"] = list(dict.fromkeys(result["warnings"] + web.get("warnings", [])))
        result["positives"] = list(dict.fromkeys(result["positives"] + web.get("positives", [])))
        if result["flags"]:
            result["risk"] = "high"
        result["risk_score"] = RISK_SCORES.get(result["risk"], 0.5)
    if today:
        result["checked_at"] = today
    return result


def risk_label(risk: str) -> str:
    return {"low": "Low risk (metadata checks passed)", "moderate": "Moderate / complete manual checks", "high": "High risk — do not submit until resolved"}.get(risk, "Unclear")
