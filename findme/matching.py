"""Scope matching and transparent multi-criteria journal scoring."""

from __future__ import annotations

import math
from typing import Any

from .checks.indexing import status_label
from .checks.predatory import RISK_SCORES
from .config import LANGUAGE_NAMES, NAME_TO_LANGUAGE_CODE
from .models import JournalCandidate, Manuscript, SearchSettings
from .textutil import extract_terms, overlap_terms, tfidf_cosine, truncate

VERIFIED = {"verified", "verified_esci", "verified_pmc"}
NEGATIVE = {"not_found", "listed_not_indexed"}


def build_journal_document(candidate: JournalCandidate) -> str:
    parts = [
        candidate.name,
        candidate.scope,
        " ".join(candidate.subjects),
        " ".join(candidate.keywords),
        " ".join(candidate.topics),
        " ".join(candidate.evidence_titles),
    ]
    return "\n".join(p for p in parts if p)


def _query_terms(manuscript: Manuscript) -> list[str]:
    terms: list[str] = []
    for term in list(manuscript.keywords) + extract_terms(manuscript.full_text(), top_n=14):
        term = term.strip()
        if term and term.lower() not in {t.lower() for t in terms}:
            terms.append(term)
    return terms[:18]


def compute_scope_scores(manuscript: Manuscript, candidates: list[JournalCandidate]) -> None:
    """Set ``scope_score``, ``scope_terms`` and ``scope_rationale`` in place."""

    if not candidates:
        return
    query = manuscript.full_text()
    docs = [build_journal_document(c) for c in candidates]
    sims = tfidf_cosine(query, docs)
    max_sim = max(sims) if sims else 0.0
    max_sim = max_sim or 1.0

    terms = _query_terms(manuscript)
    max_count = max((c.match_count for c in candidates), default=0)
    live_evidence = max_count > 0

    for candidate, sim in zip(candidates, sims):
        doc = build_journal_document(candidate)
        hits = overlap_terms(terms, doc, limit=10)
        keyword_norm = min(1.0, len(hits) / max(1, min(8, len(terms)))) if terms else 0.0
        sem_norm = min(1.0, sim / max_sim) if max_sim else 0.0
        if live_evidence and max_count > 1:
            # A single incidental hit should not boost a venue; repeated appearances do.
            venue_norm = min(1.0, max(0.0, (candidate.match_count - 1) / (max_count - 1)))
            raw = 0.65 * sem_norm + 0.25 * venue_norm + 0.10 * keyword_norm
        else:
            raw = 0.80 * sem_norm + 0.20 * keyword_norm
        candidate.scope_score = round(100.0 * max(0.0, min(1.0, raw)), 1)
        candidate.scope_terms = hits

        bits: list[str] = []
        if hits:
            bits.append("Top overlapping terms: " + ", ".join(hits[:8]) + ".")
        elif candidate.scope:
            bits.append("No strong keyword overlap; scope assessed from the journal description and topics.")
        if candidate.evidence_titles:
            shown = "”; “".join(truncate(t, 110) for t in candidate.evidence_titles[:3])
            bits.append(f"Related recent articles indexed in OpenAlex include: “{shown}”.")
        if candidate.topics:
            bits.append("OpenAlex topics: " + "; ".join(candidate.topics[:5]) + ".")
        if not candidate.scope and candidate.subjects:
            bits.append("Subject areas: " + "; ".join(candidate.subjects[:4]) + ".")
        candidate.scope_rationale = " ".join(bits)


def indexing_score(candidate: JournalCandidate) -> float:
    weights = {"pubmed": 0.30, "scopus": 0.25, "wos": 0.25, "doaj": 0.10, "openalex": 0.10}
    status_values = {
        "verified": 1.0,
        "verified_esci": 0.9,
        "verified_pmc": 0.75,
        "listed_not_indexed": 0.25,
        "not_found": 0.0,
        "manual": 0.25,
        "unknown": 0.25,
        "": 0.25,
    }
    total = 0.0
    for db, weight in weights.items():
        status = (candidate.indexing.get(db) or {}).get("status", "unknown")
        total += weight * status_values.get(status, 0.25)
    return round(100.0 * total, 1)


def cost_score(candidate: JournalCandidate, budget_usd: float) -> float:
    apc = candidate.apc_usd
    if apc is None:
        return 0.5  # unknown, neutral
    if apc <= 0:
        return 1.0
    budget = float(budget_usd or 0.0)
    if budget <= 0:
        return 0.05
    return round(max(0.05, 1.0 - 0.9 * min(1.0, apc / budget)), 3)


def speed_score(candidate: JournalCandidate) -> float:
    days = candidate.review_days
    if not isinstance(days, (int, float)) or days <= 0:
        return 0.5  # unknown, neutral
    return round(max(0.10, min(1.0, 1.0 - (days - 30.0) / 365.0)), 3)


def language_score(manuscript: Manuscript, candidate: JournalCandidate) -> float:
    lang_code = (manuscript.language or "").strip().lower()
    if lang_code in {"auto", "other", ""}:
        return 0.75
    wanted = LANGUAGE_NAMES.get(lang_code, lang_code).lower()
    journal_langs = [l.strip().lower() for l in candidate.languages if l and l.strip()]
    if not journal_langs:
        return 0.55
    if wanted in journal_langs or lang_code in journal_langs:
        return 1.0
    # Some catalogs store codes instead of names.
    journal_codes = {NAME_TO_LANGUAGE_CODE.get(l, l) for l in journal_langs}
    if lang_code in journal_codes:
        return 1.0
    if "english" in journal_langs or "en" in journal_codes:
        return 0.35  # translation required
    return 0.25


def _required_indexing_ok(candidate: JournalCandidate, settings: SearchSettings) -> tuple[bool, list[str]]:
    warnings: list[str] = []
    for db in settings.required_indexing:
        status = (candidate.indexing.get(db) or {}).get("status", "unknown")
        ok_statuses = {"verified", "verified_esci"} if db == "wos" else {"verified"}
        if status in ok_statuses:
            continue
        if status in NEGATIVE or settings.strict_indexing:
            return False, warnings
        warnings.append(f"Required index not automatically verified: {db.upper()} ({status_label(status)}). Confirm manually.")
    return True, warnings


def score_and_rank(
    manuscript: Manuscript,
    candidates: list[JournalCandidate],
    settings: SearchSettings,
) -> tuple[list[JournalCandidate], list[JournalCandidate]]:
    """Score candidates, apply filters, and return ``(kept_sorted, excluded)``.

    Scope scores are computed across the whole supplied candidate set so the
    relative similarity is stable even after filtering.
    """

    if not candidates:
        return [], []
    compute_scope_scores(manuscript, candidates)
    weights = settings.weights

    kept: list[JournalCandidate] = []
    excluded: list[JournalCandidate] = []
    auto_prefixes = (
        "Required index not automatically verified",
        "Excluded automatically because",
        "Excluded because a required",
        "Excluded: scope fit",
    )
    for cand in candidates:
        cand.warnings = [w for w in cand.warnings if not w.startswith(auto_prefixes)]
        if cand.scope_score < settings.min_scope_score:
            cand.warnings.append("Excluded: scope fit below the minimum threshold (no meaningful overlap with the manuscript).")
            excluded.append(cand)
            continue
        risk = (cand.risk or {}).get("risk", "moderate")
        ok_required, required_warnings = _required_indexing_ok(cand, settings)
        cand.warnings.extend(required_warnings)

        parts = {
            "scope": cand.scope_score,
            "indexing": indexing_score(cand),
            "cost": 100.0 * cost_score(cand, settings.apc_budget_usd),
            "speed": 100.0 * speed_score(cand),
            "transparency": 100.0 * RISK_SCORES.get(risk, 0.55),
            "language": 100.0 * language_score(manuscript, cand),
        }
        cand.score_parts = {k: round(v, 1) for k, v in parts.items()}
        cand.language_fit = language_score(manuscript, cand)
        total_weight = sum(weights.values()) or 1.0
        cand.fit_score = round(
            sum(weights.get(key, 0.0) * parts[key] for key in parts) / total_weight,
            1,
        )
        if settings.exclude_high_risk and risk == "high":
            cand.warnings.append("Excluded automatically because the predatory-risk screen returned high risk.")
            excluded.append(cand)
        elif not ok_required:
            cand.warnings.append("Excluded because a required indexing check failed.")
            excluded.append(cand)
        else:
            kept.append(cand)

    kept.sort(
        key=lambda c: (c.fit_score, c.scope_score, c.score_parts.get("indexing", 0)),
        reverse=True,
    )
    return kept, excluded


def metric_summary(candidate: JournalCandidate) -> str:
    m = candidate.metrics or {}
    bits: list[str] = []
    if m.get("jif") not in (None, ""):
        q = f" / {m.get('jcr_quartile')}" if m.get("jcr_quartile") else ""
        bits.append(f"JIF {m.get('jif')}{q}")
    if m.get("citescore") not in (None, ""):
        bits.append(f"CiteScore {m.get('citescore')}")
    if m.get("sjr") not in (None, ""):
        bits.append(f"SJR {m.get('sjr')}")
    if m.get("two_year_citedness") not in (None, ""):
        bits.append(f"2-yr citedness {round(float(m['two_year_citedness']), 2)}")
    if m.get("h_index") not in (None, ""):
        bits.append(f"H-index {m['h_index']}")
    return "; ".join(bits) if bits else "No citation metrics available — verify in JCR/Scopus"


def quartile_summary(candidate: JournalCandidate) -> str:
    m = candidate.metrics or {}
    for key in ("scopus_quartiles", "jcr_quartile"):
        if m.get(key):
            return str(m[key])
    return "Quartile not available from free APIs — verify in JCR/Scopus"
