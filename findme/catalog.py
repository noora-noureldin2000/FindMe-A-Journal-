"""Seed journal catalog and optional user metrics/indexing overrides."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from .config import DEFAULT_SEED_PATH
from .models import JournalCandidate
from .textutil import normalize_text


def _normalise_indexing(raw: dict[str, Any] | None) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for db in ("pubmed", "scopus", "wos", "doaj", "openalex"):
        entry = (raw or {}).get(db)
        if isinstance(entry, str):
            result[db] = {"status": entry, "evidence": "", "url": ""}
        elif isinstance(entry, dict):
            result[db] = {
                "status": str(entry.get("status", "unknown")),
                "evidence": str(entry.get("evidence", "")),
                "url": str(entry.get("url", "")),
                "checked_at": str(entry.get("checked_at", "")),
            }
        else:
            result[db] = {"status": "unknown", "evidence": "", "url": ""}
    return result


def load_seed_journals(path: str | Path | None = None) -> list[JournalCandidate]:
    seed_path = Path(path) if path else DEFAULT_SEED_PATH
    if not seed_path.exists():
        return []
    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    journals: list[JournalCandidate] = []
    for item in payload.get("journals", []):
        links = dict(item.get("links") or {})
        cand = JournalCandidate(
            key=item.get("key") or normalize_text(item.get("name", "")).replace(" ", "-"),
            name=item.get("name", ""),
            issn=item.get("issn", ""),
            eissn=item.get("eissn", ""),
            publisher=item.get("publisher", ""),
            homepage=item.get("homepage", ""),
            scope=item.get("scope", ""),
            subjects=list(item.get("subjects") or []),
            keywords=list(item.get("keywords") or []),
            languages=list(item.get("languages") or []),
            apc_usd=item.get("apc_usd"),
            apc_note=item.get("apc_note", ""),
            is_oa=item.get("is_oa"),
            metrics=dict(item.get("metrics") or {}),
            indexing=_normalise_indexing(item.get("indexing")),
            acceptance_rate=item.get("acceptance_rate") or "Not published",
            review_time=item.get("review_time") or "Not published",
            review_days=item.get("review_days"),
            source="seed",
            links=links,
            last_verified=item.get("last_verified", ""),
        )
        # Ensure direct verification links exist even if not listed in the seed file.
        primary = cand.primary_issn()
        cand.links.setdefault("scopus", f"https://www.scopus.com/sources.uri?issn={primary}")
        cand.links.setdefault("wos", f"https://mjl.clarivate.com/search-results?issn={primary}")
        cand.links.setdefault("nlm", f"https://www.ncbi.nlm.nih.gov/nlmcatalog/?term={primary}")
        journals.append(cand)
    return journals


def normalize_issn_digits(issn: str) -> str:
    return "".join(ch for ch in (issn or "").upper() if ch.isdigit() or ch == "X")


def _candidate_issn_keys(candidate: JournalCandidate) -> set[str]:
    keys = {normalize_issn_digits(i) for i in candidate.issns() if i}
    return {k for k in keys if k}


def load_overrides_csv(source: str | Path | io.TextIOBase) -> dict[str, dict[str, Any]]:
    """Load a metrics/indexing override table keyed by normalised ISSN.

    Expected columns (all optional except issn):
      issn, jif, jcr_quartile, citescore, scopus_quartiles, sjr, apc_usd,
      acceptance_rate, review_time, review_days, pubmed, scopus, wos, doaj
    """

    if isinstance(source, (str, Path)):
        text = Path(source).read_text(encoding="utf-8-sig")
    else:
        content = source.read()
        text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    reader = csv.DictReader(io.StringIO(text))
    overrides: dict[str, dict[str, Any]] = {}
    for row in reader:
        issn = normalize_issn_digits(row.get("issn", ""))
        if not issn:
            continue
        cleaned: dict[str, Any] = {}
        for key, value in row.items():
            if key is None or value is None:
                continue
            value = value.strip()
            if value == "":
                continue
            key = key.strip().lower()
            if key == "issn":
                continue
            if key in {"jif", "citescore", "sjr", "apc_usd"}:
                try:
                    cleaned[key] = float(value)
                except ValueError:
                    cleaned[key] = value
            elif key == "review_days":
                try:
                    cleaned[key] = int(float(value))
                except ValueError:
                    pass
            elif key in {"pubmed", "scopus", "wos", "doaj"}:
                cleaned.setdefault("indexing", {})[key] = {"status": value, "evidence": "User-supplied override (verify source).", "url": ""}
            else:
                cleaned[key] = value
        overrides[issn] = cleaned
    return overrides


def apply_overrides(candidates: list[JournalCandidate], overrides: dict[str, dict[str, Any]] | None) -> None:
    if not overrides:
        return
    normalised = {normalize_issn_digits(k): v for k, v in overrides.items()}
    for candidate in candidates:
        matched: dict[str, Any] = {}
        for issn in _candidate_issn_keys(candidate):
            if issn in normalised:
                matched.update(normalised[issn])
        if not matched:
            continue
        for key, value in matched.items():
            if key == "indexing":
                for db, entry in value.items():
                    candidate.indexing[db] = dict(entry)
            elif key in {"scopus_quartiles", "citescore_quartile"}:
                candidate.metrics["scopus_quartiles"] = value
            elif key in {"jif", "citescore", "sjr", "jcr_quartile", "citescore_year"}:
                candidate.metrics[key] = value
            elif key in {"apc_usd", "acceptance_rate", "review_time", "review_days"}:
                setattr(candidate, key, value)
            elif key == "languages":
                if isinstance(value, str):
                    candidate.languages = [v.strip() for v in value.split(";") if v.strip()]
            else:
                candidate.extra[f"override_{key}"] = value
        candidate.extra["has_user_overrides"] = True
