"""Core data models for manuscripts, journals, checks and pipeline results."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field as dc_field
from typing import Any


@dataclass
class Manuscript:
    title: str
    abstract: str
    author: str = ""
    field: str = ""
    keywords: list[str] = dc_field(default_factory=list)
    language: str = "en"
    notes: str = ""
    filename: str = ""

    def full_text(self) -> str:
        return " ".join(
            part for part in [self.title, self.abstract, self.field, " ".join(self.keywords)] if part
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Manuscript":
        keywords = data.get("keywords") or []
        if isinstance(keywords, str):
            keywords = [k.strip() for k in keywords.replace(";", ",").split(",") if k.strip()]
        return cls(
            title=str(data.get("title", "")).strip(),
            abstract=str(data.get("abstract", "")).strip(),
            author=str(data.get("author", "")).strip(),
            field=str(data.get("field", "")).strip(),
            keywords=list(keywords),
            language=str(data.get("language", "en")).strip() or "en",
            notes=str(data.get("notes", "")).strip(),
            filename=str(data.get("filename", "")).strip(),
        )


@dataclass
class SearchSettings:
    max_journals: int = 4
    apc_budget_usd: float = 2500.0
    weights: dict[str, float] = dc_field(default_factory=dict)
    required_indexing: list[str] = dc_field(default_factory=list)
    strict_indexing: bool = False
    live: bool = True
    verify_indexing: bool = True
    scan_websites: bool = True
    exclude_high_risk: bool = True
    candidate_pool: int = 12
    min_scope_score: float = 10.0
    metrics_overrides: dict[str, dict[str, Any]] = dc_field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.weights:
            from .config import WEIGHT_PRESETS

            self.weights = dict(WEIGHT_PRESETS["balanced"])
        total = sum(self.weights.values())
        if total > 0:
            self.weights = {k: v / total for k, v in self.weights.items()}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JournalCandidate:
    key: str
    name: str
    issn: str = ""
    eissn: str = ""
    publisher: str = ""
    homepage: str = ""
    scope: str = ""
    subjects: list[str] = dc_field(default_factory=list)
    keywords: list[str] = dc_field(default_factory=list)
    languages: list[str] = dc_field(default_factory=list)
    apc_usd: float | None = None
    apc_note: str = ""
    is_oa: bool | None = None
    metrics: dict[str, Any] = dc_field(default_factory=dict)
    indexing: dict[str, dict[str, str]] = dc_field(default_factory=dict)
    acceptance_rate: str = "Not published"
    review_time: str = "Not published"
    review_days: int | None = None
    source: str = "openalex"
    openalex_id: str = ""
    evidence_titles: list[str] = dc_field(default_factory=list)
    topics: list[str] = dc_field(default_factory=list)
    match_count: int = 0
    scope_score: float = 0.0
    scope_terms: list[str] = dc_field(default_factory=list)
    scope_rationale: str = ""
    fit_score: float = 0.0
    score_parts: dict[str, float] = dc_field(default_factory=dict)
    risk: dict[str, Any] = dc_field(default_factory=dict)
    language_fit: float = 0.6
    warnings: list[str] = dc_field(default_factory=list)
    links: dict[str, str] = dc_field(default_factory=dict)
    last_verified: str = ""
    extra: dict[str, Any] = dc_field(default_factory=dict)

    def issns(self) -> list[str]:
        values = [self.issn, self.eissn]
        return [v for v in dict.fromkeys(values) if v]

    def display_issn(self) -> str:
        if self.issn and self.eissn and self.issn != self.eissn:
            return f"{self.issn} (print); {self.eissn} (online)"
        return self.issn or self.eissn or "ISSN not available"

    def primary_issn(self) -> str:
        return self.issn or self.eissn

    def fit_out_of_five(self) -> float:
        return round(self.fit_score / 20.0, 1)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JournalCandidate":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class PipelineResult:
    manuscript: Manuscript
    settings: SearchSettings
    journals: list[JournalCandidate]
    output_path: str
    docx_bytes: bytes
    generated_at: str
    candidates_screened: int
    warnings: list[str] = dc_field(default_factory=list)
    other_candidates: list[dict[str, Any]] = dc_field(default_factory=list)
