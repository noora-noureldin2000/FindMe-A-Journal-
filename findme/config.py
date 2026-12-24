"""Configuration, defaults and environment helpers for FindMe."""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = PACKAGE_DIR.parent
DEFAULT_SEED_PATH = REPO_DIR / "data" / "seed_journals.json"
DEFAULT_OUTPUT_DIR = REPO_DIR / "outputs"

# Scoring weights. They must sum to 1.0 (normalised defensively in scoring).
WEIGHT_PRESETS: dict[str, dict[str, float]] = {
    "balanced": {
        "scope": 0.40,
        "indexing": 0.20,
        "cost": 0.15,
        "speed": 0.10,
        "transparency": 0.10,
        "language": 0.05,
    },
    "cost_first": {
        "scope": 0.35,
        "indexing": 0.15,
        "cost": 0.30,
        "speed": 0.08,
        "transparency": 0.07,
        "language": 0.05,
    },
    "scope_first": {
        "scope": 0.55,
        "indexing": 0.15,
        "cost": 0.08,
        "speed": 0.07,
        "transparency": 0.10,
        "language": 0.05,
    },
    "speed_first": {
        "scope": 0.35,
        "indexing": 0.15,
        "cost": 0.10,
        "speed": 0.25,
        "transparency": 0.10,
        "language": 0.05,
    },
    "indexing_first": {
        "scope": 0.35,
        "indexing": 0.30,
        "cost": 0.10,
        "speed": 0.08,
        "transparency": 0.12,
        "language": 0.05,
    },
}

LANGUAGE_NAMES = {
    "en": "English",
    "ar": "Arabic",
    "fr": "French",
    "es": "Spanish",
    "tr": "Turkish",
    "de": "German",
    "pt": "Portuguese",
    "id": "Indonesian",
    "ms": "Malay",
    "ur": "Urdu",
    "fa": "Persian",
}
NAME_TO_LANGUAGE_CODE = {v.lower(): k for k, v in LANGUAGE_NAMES.items()}

INDEXING_LABELS = {
    "pubmed": "PubMed / MEDLINE",
    "scopus": "Scopus",
    "wos": "Web of Science",
    "doaj": "DOAJ",
    "openalex": "OpenAlex",
}

PREDATORY_CHECKLIST = [
    {
        "check": "Beall's List / Cabells",
        "how": "Search the journal name and publisher; treat hits as a warning, not a final verdict.",
        "url": "https://beallslist.net/",
    },
    {
        "check": "Search PubMed / NLM Catalog",
        "how": "Search the title or ISSN directly on PubMed/NLM; do not rely only on the journal website claim.",
        "url": "https://www.ncbi.nlm.nih.gov/nlmcatalog/",
    },
    {
        "check": "Clarivate Master Journal List (WoS)",
        "how": "Confirm the ISSN, index (SCIE/SSCI/AHCI/ESCI) and JIF directly in Clarivate.",
        "url": "https://mjl.clarivate.com/",
    },
    {
        "check": "Scopus Sources",
        "how": "Confirm active coverage and CiteScore quartile by ISSN on Scopus Sources.",
        "url": "https://www.scopus.com/sources",
    },
    {
        "check": "Think.Check.Submit",
        "how": "Run the free Think.Check.Submit questions before paying any fee or signing copyright.",
        "url": "https://thinkchecksubmit.org/",
    },
    {
        "check": "Email a random editorial board member",
        "how": "Politely ask whether they actually serve on the board; predatory venues often list names without consent.",
        "url": "",
    },
]

RED_FLAG_PHRASES = [
    "guaranteed publication",
    "guaranteed acceptance",
    "guaranteed fast publication",
    "publication within 72 hours",
    "publication within 24 hours",
    "accepted within 72 hours",
    "accept all papers",
    "accept all manuscripts",
    "no revisions needed",
    "no peer review",
    "100% acceptance",
    "fast track publication",
    "pay to publish",
]


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _setting(name: str) -> str:
    """Read an environment variable or a Streamlit secret (if available)."""

    value = os.getenv(name, "").strip()
    if value:
        return value
    try:
        import streamlit as st  # imported lazily so CLI/tests do not require a Streamlit runtime

        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def get_contact_email() -> str:
    return _setting("CONTACT_EMAIL")


def get_openalex_key() -> str:
    return _setting("OPENALEX_API_KEY")


def get_elsevier_key() -> str:
    return _setting("ELSEVIER_API_KEY")


def get_ncbi_key() -> str:
    return _setting("NCBI_API_KEY")


def get_cache_dir() -> Path:
    raw = os.getenv("FINDME_CACHE_DIR", "").strip()
    if raw:
        path = Path(raw).expanduser()
    else:
        base = os.getenv("LOCALAPPDATA") or os.getenv("XDG_CACHE_HOME")
        if base:
            path = Path(base) / "findme_cache"
        else:
            path = Path.home() / ".cache" / "findme"
    path.mkdir(parents=True, exist_ok=True)
    return path
