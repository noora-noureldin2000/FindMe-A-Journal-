"""End-to-end pipeline: discover candidates, verify checks, rank and build the DOCX."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .catalog import (
    apply_overrides,
    load_seed_journals,
    normalize_issn_digits,
)
from .checks.indexing import enrich_indexing, indexing_summary
from .checks.predatory import risk_label, run_predatory_check
from .config import DEFAULT_OUTPUT_DIR
from .matching import compute_scope_scores, metric_summary, quartile_summary, score_and_rank
from .models import JournalCandidate, Manuscript, PipelineResult, SearchSettings
from .providers import openalex
from .report import build_report
from .textutil import slugify


def _merge_openalex_into_seed(seed: JournalCandidate, source: dict[str, Any], fields: dict[str, Any], matched: dict[str, Any]) -> None:
    seed.openalex_id = fields.get("openalex_id") or seed.openalex_id
    seed.topics = list(dict.fromkeys(seed.topics + (fields.get("topics") or [])))
    seed.evidence_titles = list(matched.get("evidence_titles") or [])
    seed.match_count = int(matched.get("match_count") or 0)
    if not seed.scope and fields.get("scope"):
        seed.scope = fields["scope"]
    if not seed.subjects:
        seed.subjects = list(fields.get("subjects") or [])
    if not seed.keywords:
        seed.keywords = list(seed.topics)
    if seed.apc_usd is None and fields.get("apc_usd") is not None:
        seed.apc_usd = fields["apc_usd"]
        seed.apc_note = seed.apc_note or f"OpenAlex reports APC USD {fields['apc_usd']}; verify on the journal site."
    metrics = seed.metrics
    for key in ("two_year_citedness", "h_index", "works_count"):
        if metrics.get(key) in (None, "") and fields.get("metrics", {}).get(key) not in (None, ""):
            metrics[key] = fields["metrics"][key]
    seed.extra["is_suspected_hijacked"] = bool(fields.get("is_suspected_hijacked", False))
    seed.extra["is_core"] = fields.get("is_core")
    seed.extra["is_in_doaj"] = fields.get("is_in_doaj")
    seed.extra["openalex_match"] = True


def _candidate_from_openalex(source: dict[str, Any], matched: dict[str, Any], fields: dict[str, Any]) -> JournalCandidate:
    apc = fields.get("apc_usd")
    if apc is None:
        apc_note = "APC not confirmed automatically; check the journal's official fee page."
    elif float(apc) == 0:
        apc_note = "OpenAlex reports no APC; confirm on the journal website/DOAJ."
    else:
        apc_note = f"OpenAlex reports APC USD {apc}; confirm currency, waivers and subscription options."
    topics = list(fields.get("topics") or [])
    cand = JournalCandidate(
        key="oa-" + (fields.get("openalex_id") or slugify(fields.get("name", ""))),
        name=fields.get("name") or matched.get("display_name") or "Unknown journal",
        issn=fields.get("issn") or "",
        eissn=fields.get("eissn") or "",
        publisher=fields.get("publisher") or "",
        homepage=fields.get("homepage") or "",
        scope="",
        subjects=list(fields.get("subjects") or []),
        keywords=topics,
        languages=[],
        apc_usd=float(apc) if isinstance(apc, (int, float)) else None,
        apc_note=apc_note,
        is_oa=fields.get("is_oa"),
        metrics=dict(fields.get("metrics") or {}),
        indexing={
            "openalex": {"status": "verified", "evidence": f"OpenAlex source {fields.get('openalex_id', '')}.", "url": f"https://openalex.org/{fields.get('openalex_id', '')}"},
            "pubmed": {"status": "unknown", "evidence": "", "url": ""},
            "scopus": {"status": "unknown", "evidence": "", "url": ""},
            "wos": {"status": "unknown", "evidence": "", "url": ""},
            "doaj": {"status": "unknown", "evidence": "", "url": ""},
        },
        source="openalex",
        openalex_id=fields.get("openalex_id") or "",
        evidence_titles=list(matched.get("evidence_titles") or []),
        topics=topics,
        match_count=int(matched.get("match_count") or 0),
        extra={
            "is_suspected_hijacked": bool(fields.get("is_suspected_hijacked", False)),
            "is_core": fields.get("is_core"),
            "is_in_doaj": fields.get("is_in_doaj"),
            "listed_in": fields.get("listed_in") or [],
            "openalex_match": True,
        },
    )
    if fields.get("is_in_doaj"):
        cand.indexing["doaj"] = {"status": "verified", "evidence": "OpenAlex marks the source as in DOAJ; DOAJ API check will confirm.", "url": ""}
    return cand


def gather_candidates(manuscript: Manuscript, settings: SearchSettings) -> tuple[list[JournalCandidate], list[str]]:
    warnings: list[str] = []
    seeds = load_seed_journals()
    apply_overrides(seeds, settings.metrics_overrides)
    seed_by_issn: dict[str, JournalCandidate] = {}
    for seed in seeds:
        seed.source = "seed"
        seed.extra["curated"] = True
        for issn in seed.issns():
            norm = normalize_issn_digits(issn)
            if norm:
                seed_by_issn[norm] = seed

    candidates: list[JournalCandidate] = list(seeds)
    if not settings.live:
        warnings.append("Offline/curated-catalog mode: only seed journals were considered. Enable live mode to discover journals from OpenAlex.")
        return candidates, warnings

    result = openalex.search_similar_works_for_manuscript(
        manuscript.title,
        manuscript.abstract,
        manuscript.keywords,
    )
    if not result.get("ok"):
        warnings.append(f"OpenAlex discovery failed ({result.get('error')}); only the curated catalog was screened.")
        return candidates, warnings

    sources = result.get("sources", [])[:30]
    if not sources:
        warnings.append("OpenAlex returned no similar journal articles for the query variants; only the curated catalog was screened.")
        return candidates, warnings

    issns: list[str] = []
    for src in sources:
        for issn in src.get("issn") or []:
            if issn:
                issns.append(issn)
    full_map = openalex.get_sources_by_issns(issns)
    seen_oa: set[str] = set()

    for src in sources:
        issn_list = list(src.get("issn") or [])
        if src.get("issn_l") and src["issn_l"] not in issn_list:
            issn_list.insert(0, src["issn_l"])
        full_source: dict[str, Any] | None = None
        for issn in issn_list:
            if issn in full_map:
                full_source = full_map[issn]
                break
        if full_source:
            fields = openalex.source_to_candidate_fields(full_source)
            fields["is_core"] = full_source.get("is_core")
            fields["listed_in"] = full_source.get("listed_in") or []
        else:
            fields = {
                "openalex_id": src.get("openalex_id", ""),
                "name": src.get("display_name", ""),
                "issn": issn_list[0] if issn_list else "",
                "eissn": issn_list[1] if len(issn_list) > 1 else "",
                "publisher": src.get("publisher", ""),
                "homepage": "",
                "is_oa": src.get("is_oa"),
                "is_in_doaj": src.get("is_in_doaj"),
                "is_core": src.get("is_core"),
                "is_suspected_hijacked": src.get("is_suspected_hijacked", False),
                "listed_in": src.get("listed_in") or [],
                "apc_usd": None,
                "topics": [],
                "subjects": [],
                "metrics": {},
            }
        # Merge embedded values if full record omitted something.
        fields["name"] = fields.get("name") or src.get("display_name", "")
        if not fields.get("issn") and issn_list:
            fields["issn"] = issn_list[0]
        if not fields.get("publisher"):
            fields["publisher"] = src.get("publisher", "")

        # Match a seed journal by any ISSN.
        seed: JournalCandidate | None = None
        for issn in [fields.get("issn"), fields.get("eissn"), *issn_list]:
            norm = normalize_issn_digits(issn or "")
            if norm and norm in seed_by_issn:
                seed = seed_by_issn[norm]
                break
        if seed is not None:
            _merge_openalex_into_seed(seed, full_source or src, fields, src)
            continue

        oa_id = fields.get("openalex_id") or src.get("openalex_id") or ""
        if not oa_id or oa_id in seen_oa:
            continue
        seen_oa.add(oa_id)
        candidates.append(_candidate_from_openalex(full_source or src, src, fields))

    return candidates, warnings


def run_pipeline(
    manuscript: Manuscript,
    settings: SearchSettings | None = None,
    output_dir: str | Path | None = None,
    output_name: str | None = None,
) -> PipelineResult:
    settings = settings or SearchSettings()
    if not manuscript.title.strip() or not manuscript.abstract.strip():
        raise ValueError("Both a manuscript title and abstract are required.")
    out_dir = Path(output_dir or DEFAULT_OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    all_candidates, gather_warnings = gather_candidates(manuscript, settings)
    warnings.extend(gather_warnings)

    # Rank by scope first to decide which journals deserve expensive checks.
    compute_scope_scores(manuscript, all_candidates)
    all_candidates.sort(key=lambda c: (c.scope_score, c.match_count), reverse=True)
    pool_size = max(settings.candidate_pool, settings.max_journals * 3, 8)
    pool = all_candidates[:pool_size]

    for cand in pool:
        enrich_indexing(cand, live=settings.live, verify_indexing=settings.verify_indexing)
        if settings.metrics_overrides:
            apply_overrides([cand], settings.metrics_overrides)
        cand.risk = run_predatory_check(cand, scan_website=False)
        cand.links.setdefault("think_check_submit", "https://thinkchecksubmit.org/")

    # First scoring pass (metadata-only predatory screen) to choose top journals for website scan.
    kept, excluded = score_and_rank(manuscript, pool, settings)
    if settings.scan_websites and settings.live:
        scan_targets = kept[: min(len(kept), max(settings.max_journals + 4, 8))]
        for cand in scan_targets:
            cand.risk = run_predatory_check(cand, scan_website=True)
        kept, excluded = score_and_rank(manuscript, pool, settings)

    selected = kept[: settings.max_journals]
    if len(selected) < settings.max_journals:
        warnings.append(
            f"Only {len(selected)} journal(s) passed the filters; requested {settings.max_journals}. "
            "Relax required indexing/strict mode or check manually."
        )

    other = [
        {
            "name": c.name,
            "issn": c.primary_issn(),
            "fit_score": c.fit_score,
            "scope_score": c.scope_score,
            "reason": "excluded" if c in excluded else "not selected",
            "risk": (c.risk or {}).get("risk", ""),
            "warnings": c.warnings,
        }
        for c in (excluded + [c for c in kept if c not in selected])[:10]
    ]

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    if output_name:
        filename = output_name if output_name.lower().endswith(".docx") else output_name + ".docx"
    else:
        filename = f"Journal_Options_{slugify(manuscript.filename or manuscript.title)}.docx"
    output_path = out_dir / filename

    build_report(
        manuscript=manuscript,
        journals=selected,
        settings=settings,
        output_path=output_path,
        generated_at=generated_at,
        candidates_screened=len(all_candidates),
        warnings=warnings,
        other_candidates=other,
    )
    docx_bytes = output_path.read_bytes()
    return PipelineResult(
        manuscript=manuscript,
        settings=settings,
        journals=selected,
        output_path=str(output_path),
        docx_bytes=docx_bytes,
        generated_at=generated_at,
        candidates_screened=len(all_candidates),
        warnings=warnings,
        other_candidates=other,
    )


def run_batch(
    manuscripts: list[Manuscript],
    settings: SearchSettings | None = None,
    output_dir: str | Path | None = None,
) -> list[PipelineResult]:
    settings = settings or SearchSettings()
    out_dir = Path(output_dir or DEFAULT_OUTPUT_DIR)
    results: list[PipelineResult] = []
    for index, manuscript in enumerate(manuscripts, start=1):
        safe = slugify(manuscript.filename or manuscript.title)
        output_name = f"{index:02d}_Journal_Options_{safe}.docx"
        results.append(run_pipeline(manuscript, settings, out_dir, output_name))
    return results


def result_to_row(result: PipelineResult) -> list[dict[str, Any]]:
    """Flatten selected journals for UI tables/CSV export."""

    rows: list[dict[str, Any]] = []
    for rank, cand in enumerate(result.journals, start=1):
        rows.append(
            {
                "Rank": rank,
                "Journal": cand.name,
                "ISSN": cand.display_issn(),
                "Fit /5": cand.fit_out_of_five(),
                "Fit /100": cand.fit_score,
                "Scope /100": cand.score_parts.get("scope", 0),
                "Indexing /100": cand.score_parts.get("indexing", 0),
                "APC (USD)": cand.apc_usd if cand.apc_usd is not None else "Verify",
                "Indexing": indexing_summary(cand),
                "Metrics": metric_summary(cand),
                "Quartile": quartile_summary(cand),
                "Predatory screen": risk_label((cand.risk or {}).get("risk", "moderate")),
                "Homepage": cand.homepage,
            }
        )
    return rows
