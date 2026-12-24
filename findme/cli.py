"""Command-line interface for FindMe.

Examples:
  python -m findme.cli --title "..." --abstract "..." --budget 0 --offline
  python -m findme.cli --input examples/sample_manuscripts.csv --budget 2500
  python -m findme.cli --title "..." --abstract "..." --required-indexing scopus --no-scan
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .batch import load_manuscripts
from .catalog import load_overrides_csv
from .config import DEFAULT_OUTPUT_DIR, WEIGHT_PRESETS
from .matching import metric_summary, quartile_summary
from .models import Manuscript, SearchSettings
from .pipeline import run_batch, run_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Find best-fit journals, compare them transparently, and generate one Word report per manuscript.",
    )
    source = parser.add_argument_group("manuscript")
    source.add_argument("--title", help="Manuscript title")
    source.add_argument("--abstract", help="Manuscript abstract")
    source.add_argument("--input", help="CSV or JSON file with one or more manuscripts (title, abstract, ...)")
    source.add_argument("--author", default="", help="Author name(s)")
    source.add_argument("--field", default="", help="Field / focus")
    source.add_argument("--keywords", default="", help="Comma-separated keywords")
    source.add_argument("--language", default="en", help="Manuscript language code (en, ar, fr, ...)")

    settings = parser.add_argument_group("search settings")
    settings.add_argument("--out", default=str(DEFAULT_OUTPUT_DIR), help="Output directory")
    settings.add_argument("--max-journals", type=int, default=4, help="Number of recommendations per paper (default 4)")
    settings.add_argument("--budget", type=float, default=2500, help="APC budget in USD (default 2500; use 0 for no-APC only)")
    settings.add_argument("--preset", choices=sorted(WEIGHT_PRESETS), default="balanced", help="Scoring weight preset")
    settings.add_argument("--required-indexing", nargs="*", default=[], choices=["pubmed", "scopus", "wos", "doaj"], help="Indexes that must be confirmed")
    settings.add_argument("--strict-indexing", action="store_true", help="Exclude journals whose required index is not verified")
    settings.add_argument("--offline", action="store_true", help="Use only the curated seed catalog (no live API discovery)")
    settings.add_argument("--no-verify", action="store_true", help="Skip live PubMed/DOAJ/Scopus indexing checks")
    settings.add_argument("--no-scan", action="store_true", help="Skip scanning journal websites for red-flag phrases")
    settings.add_argument("--allow-high-risk", action="store_true", help="Do not auto-exclude high predatory-screen risk")
    settings.add_argument("--min-scope", type=float, default=10.0, help="Minimum scope score (0-100) for a journal to remain eligible (default 10)")
    settings.add_argument("--overrides", help="CSV of manual metrics/indexing overrides keyed by ISSN")
    settings.add_argument("--cache-dir", help="Override cache directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cache_dir:
        import os

        os.environ["FINDME_CACHE_DIR"] = args.cache_dir

    manuscripts: list[Manuscript] = []
    if args.input:
        manuscripts = load_manuscripts(args.input)
    else:
        if not args.title or not args.abstract:
            parser.error("Provide --title and --abstract, or --input FILE.")
        manuscripts = [
            Manuscript(
                title=args.title,
                abstract=args.abstract,
                author=args.author,
                field=args.field,
                keywords=[k.strip() for k in args.keywords.split(",") if k.strip()],
                language=args.language,
            )
        ]

    overrides = load_overrides_csv(args.overrides) if args.overrides else {}
    settings = SearchSettings(
        max_journals=args.max_journals,
        apc_budget_usd=args.budget,
        weights=dict(WEIGHT_PRESETS[args.preset]),
        required_indexing=args.required_indexing,
        strict_indexing=args.strict_indexing,
        live=not args.offline,
        verify_indexing=not args.no_verify,
        scan_websites=not args.no_scan,
        exclude_high_risk=not args.allow_high_risk,
        min_scope_score=args.min_scope,
        metrics_overrides=overrides,
    )

    if len(manuscripts) == 1:
        results = [run_pipeline(manuscripts[0], settings, output_dir=args.out)]
    else:
        results = run_batch(manuscripts, settings, output_dir=args.out)

    for result in results:
        print(f"\n=== {result.manuscript.title[:90]} ===")
        print(f"Saved: {result.output_path}")
        print(f"Candidates screened: {result.candidates_screened}")
        for warning in result.warnings:
            print(f"Note: {warning}")
        for idx, journal in enumerate(result.journals, start=1):
            print(
                f"  {idx}. {journal.name} — fit {journal.fit_score:.0f}/100 ({journal.fit_out_of_five()}/5) | "
                f"APC {journal.apc_usd if journal.apc_usd is not None else 'verify'} | "
                f"quartile: {quartile_summary(journal)[:60]} | {metric_summary(journal)[:70]}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
