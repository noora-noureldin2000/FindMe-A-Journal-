"""Word (.docx) report builder styled like the journal-options reference reports."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from .checks.indexing import indexing_summary, status_label, unverified_databases
from .checks.predatory import risk_label
from .config import INDEXING_LABELS, LANGUAGE_NAMES, PREDATORY_CHECKLIST, RED_FLAG_PHRASES
from .matching import metric_summary, quartile_summary
from .models import JournalCandidate, Manuscript, SearchSettings
from .textutil import extract_terms, truncate

NAVY = "1F3B57"
GREEN = "0B6E4F"
GRAY = "555555"
BORDER = "C9D3DD"
BOX = "EAF1F7"
ROWALT = "F7F9FC"
WHITE = "FFFFFF"

_USABLE_WIDTH = 7.2  # Letter width 8.5in minus 0.65in margins on each side.

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def _is_rtl(text: str) -> bool:
    arabic = len(_ARABIC_RE.findall(text or ""))
    latin = len(_LATIN_RE.findall(text or ""))
    return arabic >= 3 and arabic > latin * 0.6


def _rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(hex_color)


def _set_run_font(run, size: float | None = None, bold: bool = False, color: str | None = None, rtl: bool = False, italic: bool = False) -> None:
    run.font.name = "Calibri"
    if size:
        run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = _rgb(color)
    if rtl:
        rpr = run._element.get_or_add_rPr()
        rtl_el = OxmlElement("w:rtl")
        rpr.append(rtl_el)


def _para_rtl(paragraph) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    ppr.append(bidi)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT


def _set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def _set_cell_borders(cell, color: str = BORDER, size: int = 4) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(size))
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)
        borders.append(element)
    tc_pr.append(borders)


def _set_cell_margins(cell, top: int = 55, bottom: int = 55, left: int = 85, right: int = 85) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = OxmlElement("w:tcMar")
    for side, value in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:w"), str(value))
        element.set(qn("w:type"), "dxa")
        margins.append(element)
    tc_pr.append(margins)


def _set_table_fixed(table, widths: list[float]) -> None:
    table.autofit = False
    table.allow_autofit = False
    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            if idx < len(widths):
                cell.width = Inches(widths[idx])
    for idx, column in enumerate(table.columns):
        if idx < len(widths):
            column.width = Inches(widths[idx])


def _repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    element = OxmlElement("w:tblHeader")
    element.set(qn("w:val"), "true")
    tr_pr.append(element)


def _cell_text(cell, text: Any, *, size: float = 8.5, bold: bool = False, color: str | None = None) -> None:
    """Write text (string or list of paragraph strings) into a table cell."""

    items = text if isinstance(text, list) else str(text if text is not None else "").split("\n")
    # Clear the default empty paragraph.
    first = cell.paragraphs[0]
    for idx, item in enumerate(items):
        paragraph = first if idx == 0 else cell.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(1.5)
        paragraph.paragraph_format.line_spacing = 1.02
        text_value = str(item)
        rtl = _is_rtl(text_value)
        if rtl:
            _para_rtl(paragraph)
        run = paragraph.add_run(text_value)
        _set_run_font(run, size=size, bold=bold, color=color, rtl=rtl)


def add_table(
    doc: Document,
    headers: list[str],
    rows: list[list[Any]],
    widths: list[float],
    *,
    size: float = 8.3,
    header_size: float | None = None,
    first_col_bold: bool = False,
    total_width: float = _USABLE_WIDTH,
) -> Any:
    if sum(widths) > 0:
        widths = [w * (total_width / sum(widths)) for w in widths]
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    header_cells = table.rows[0].cells
    _repeat_header(table.rows[0])
    for idx, header in enumerate(headers):
        cell = header_cells[idx]
        _set_cell_shading(cell, NAVY)
        _set_cell_borders(cell, color=NAVY)
        _set_cell_margins(cell, top=55, bottom=55)
        _cell_text(cell, header, size=header_size or size, bold=True, color=WHITE)
    for r_idx, row in enumerate(rows):
        cells = table.add_row().cells
        for c_idx, value in enumerate(row):
            cell = cells[c_idx]
            _set_cell_shading(cell, ROWALT if r_idx % 2 == 1 else WHITE)
            _set_cell_borders(cell)
            _set_cell_margins(cell)
            _cell_text(cell, value, size=size, bold=(first_col_bold and c_idx == 0))
    _set_table_fixed(table, widths)
    return table


def add_info_box(doc: Document, text: Any, *, size: float = 8.6, fill: str = BOX, border_color: str = "BFD1E3") -> Any:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)
    cell = table.rows[0].cells[0]
    _set_cell_shading(cell, fill)
    _set_cell_borders(cell, color=border_color)
    _set_cell_margins(cell, top=90, bottom=90, left=120, right=120)
    _cell_text(cell, text, size=size, color="1B2B3A")
    _set_table_fixed(table, [_USABLE_WIDTH])
    return table


def add_bullet(doc: Document, label: str, text: str, *, size: float = 9.1) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(2.5)
    paragraph.paragraph_format.line_spacing = 1.05
    if label:
        r1 = paragraph.add_run(label + ": ")
        _set_run_font(r1, size=size, bold=True)
    paragraph.add_run(text)
    for run in paragraph.runs[1:]:
        _set_run_font(run, size=size)


def add_plain_bullet(doc: Document, text: str, *, size: float = 8.6) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.05
    run = paragraph.add_run(text)
    _set_run_font(run, size=size)


def _add_page_field(paragraph) -> None:
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)
    _set_run_font(run, size=7.5, color="777777")


def _configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.65)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(9.5)
    normal.font.color.rgb = _rgb("1B1B1B")
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.line_spacing = 1.05

    for style_name, size, before, after in (
        ("Heading 1", 14.5, 11, 4),
        ("Heading 2", 11.2, 8, 2),
    ):
        style = doc.styles[style_name]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = _rgb(NAVY)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.line_spacing = 1.0


def _section(doc: Document, text: str) -> None:
    heading = doc.add_heading(text, level=1)
    for run in heading.runs:
        _set_run_font(run, size=14.5, bold=True, color=NAVY)


def _profile_heading(doc: Document, text: str) -> None:
    heading = doc.add_heading(text, level=2)
    for run in heading.runs:
        _set_run_font(run, size=11.2, bold=True, color=NAVY)


def _fmt_apc(apc: float | None) -> str:
    if apc is None:
        return "Verify"
    if float(apc) <= 0:
        return "USD 0"
    return f"USD {float(apc):,.0f}"


def _short_name(candidate: JournalCandidate, limit: int = 58) -> str:
    return truncate(candidate.name, limit)


def _why_it_fits(candidate: JournalCandidate) -> str:
    scope = candidate.scope.strip() if candidate.scope else ""
    if scope:
        text = scope
    else:
        text = (
            "Scope description was not available from the free metadata APIs. "
            "Read the journal's Aims & Scope and the titles of its latest three issues before submitting."
        )
    if candidate.scope_terms:
        text += " Overlapping terms with your manuscript: " + ", ".join(candidate.scope_terms[:8]) + "."
    return text


def _scope_evidence(candidate: JournalCandidate, settings: SearchSettings) -> str:
    bits: list[str] = []
    if candidate.evidence_titles:
        shown = "”; “".join(truncate(t, 120) for t in candidate.evidence_titles[:4])
        bits.append(f"Recent OpenAlex-indexed articles in this journal with related titles: “{shown}”.")
    elif not settings.live:
        bits.append("Curated catalog entry: live OpenAlex similar-article evidence was not requested (offline mode). Confirm scope by reading the latest three issues.")
    else:
        bits.append("OpenAlex returned no matched recent articles for this venue in the searched window; confirm scope by reading the latest three issues.")
    if candidate.topics:
        bits.append("OpenAlex topics: " + "; ".join(candidate.topics[:6]) + ".")
    if candidate.subjects:
        bits.append("Subject areas: " + "; ".join(candidate.subjects[:5]) + ".")
    return " ".join(bits)


def _metrics_detail(candidate: JournalCandidate) -> str:
    m = candidate.metrics or {}
    bits: list[str] = []
    if m.get("jif") not in (None, ""):
        year = f" ({m.get('jif_year')})" if m.get("jif_year") else ""
        q = f"; {m.get('jcr_quartile')}" if m.get("jcr_quartile") else ""
        bits.append(f"JIF {m.get('jif')}{year}{q}.")
    else:
        bits.append("JIF/JCR quartile: not available from free APIs (not in JCR or not verified) — confirm in Clarivate JCR.")
    if m.get("citescore") not in (None, ""):
        year = f" ({m.get('citescore_year')})" if m.get("citescore_year") else ""
        bits.append(f"CiteScore {m.get('citescore')}{year}.")
    else:
        bits.append("CiteScore: not fetched automatically — verify in Scopus Sources.")
    if m.get("scopus_quartiles"):
        bits.append("Scopus/Scimago quartile information: " + str(m["scopus_quartiles"]) + ".")
    if m.get("sjr") not in (None, ""):
        bits.append(f"SJR {m.get('sjr')}.")
    oa_bits = []
    if m.get("two_year_citedness") not in (None, ""):
        oa_bits.append(f"2-year mean citedness {round(float(m['two_year_citedness']), 2)}")
    if m.get("h_index") not in (None, ""):
        oa_bits.append(f"H-index {m['h_index']}")
    if m.get("works_count") not in (None, ""):
        oa_bits.append(f"works indexed {m['works_count']}")
    if oa_bits:
        bits.append("OpenAlex metrics: " + "; ".join(oa_bits) + ".")
    bits.append("Verify JIF/quartiles in the official Clarivate JCR and Scopus Sources before relying on them for promotion or funding.")
    return " ".join(bits)


def _indexing_detail(candidate: JournalCandidate) -> str:
    bits: list[str] = []
    for db in ("pubmed", "scopus", "wos", "doaj"):
        item = candidate.indexing.get(db) or {}
        status = item.get("status", "unknown")
        text = f"{INDEXING_LABELS[db]}: {status_label(status)}"
        evidence = (item.get("evidence") or "").strip().rstrip(".")
        if evidence:
            text += f" — {truncate(evidence, 210).rstrip('.')}"
        checked = item.get("checked_at")
        if checked and status in {"verified", "verified_esci", "verified_pmc", "listed_not_indexed", "not_found"}:
            text += f" (checked {checked})"
        bits.append(text + ".")
    return " ".join(bits)


def _apc_detail(candidate: JournalCandidate, settings: SearchSettings) -> str:
    if candidate.apc_usd is None:
        base = "Mandatory APC not confirmed automatically. Check the journal's official fee page before submitting."
    elif float(candidate.apc_usd) <= 0:
        base = "USD 0 mandatory APC — no mandatory article processing charge."
    else:
        base = f"Mandatory APC: USD {float(candidate.apc_usd):,.0f}."
        if float(candidate.apc_usd) > settings.apc_budget_usd:
            base += f" This is above the stated budget of USD {settings.apc_budget_usd:,.0f}."
        else:
            base += f" Within the stated budget of USD {settings.apc_budget_usd:,.0f}."
    if candidate.apc_note:
        base += " " + candidate.apc_note
    base += " Confirm currency, VAT, waivers and any subscription/no-APC route at acceptance."
    return base


def _language_detail(manuscript: Manuscript, candidate: JournalCandidate) -> str:
    ms_code = (manuscript.language or "en").lower()
    ms_name = LANGUAGE_NAMES.get(ms_code, ms_code.upper())
    langs = ", ".join(candidate.languages) if candidate.languages else "Not verified automatically — check the journal's author guidelines"
    text = f"Manuscript language: {ms_name}. Journal languages: {langs}."
    if candidate.language_fit >= 0.95:
        text += " Direct language match."
    elif candidate.language_fit <= 0.45:
        text += " The manuscript language is not accepted directly; translation and academic editing are required before submission (a separate cost and time commitment)."
    elif candidate.language_fit < 0.9:
        text += " Language fit is not confirmed automatically; verify the journal's language policy."
    return text


def _predatory_detail(candidate: JournalCandidate) -> str:
    risk = candidate.risk or {}
    level = risk.get("risk", "moderate")
    bits = [f"Automated risk screen: {risk_label(level)}."]
    positives = [str(p).rstrip(".") for p in (risk.get("positives") or [])]
    if positives:
        bits.append("Positive signals: " + "; ".join(positives[:4]) + ".")
    flags = [str(f).rstrip(".") for f in (risk.get("flags") or [])]
    if flags:
        bits.append("RED FLAGS: " + "; ".join(flags[:4]) + ".")
    warnings = [str(w).rstrip(".") for w in (risk.get("warnings") or [])]
    if warnings:
        bits.append("Warnings / gaps: " + "; ".join(warnings[:4]) + ".")
    website = risk.get("website") or {}
    if website.get("scanned"):
        bits.append(
            f"Website scan of {website.get('url', candidate.homepage)} returned {len(website.get('flags') or [])} red-flag phrase(s) and {len(website.get('warnings') or [])} warning(s)."
        )
    elif website.get("error"):
        bits.append("Website scan was not completed (" + truncate(website["error"], 100) + ").")
    bits.append("Automated screening is advisory; complete the manual checks in Section 9 before submitting or paying any fee.")
    return " ".join(bits)


def _risks_detail(candidate: JournalCandidate, settings: SearchSettings) -> str:
    risks: list[str] = []
    for warning in candidate.warnings:
        if warning not in risks:
            risks.append(warning)
    if candidate.language_fit <= 0.45:
        risks.append("Language barrier: translation/editing required; budget time and cost.")
    if candidate.apc_usd is None:
        risks.append("APC not confirmed; do not assume it is free.")
    elif float(candidate.apc_usd) > settings.apc_budget_usd:
        risks.append(f"APC (USD {float(candidate.apc_usd):,.0f}) exceeds your stated budget of USD {settings.apc_budget_usd:,.0f}.")
    if isinstance(candidate.review_days, (int, float)) and candidate.review_days >= 240:
        risks.append("Long review/publication cycle (estimate); plan for several months.")
    if not candidate.metrics.get("scopus_quartiles") and not candidate.metrics.get("jcr_quartile"):
        risks.append("Quartile not verified automatically; confirm in JCR/Scopus before relying on it.")
    missing_index = unverified_databases(candidate)
    if missing_index:
        risks.append("Indexing not automatically verified for: " + ", ".join(missing_index) + ".")
    if (candidate.risk or {}).get("risk") == "moderate":
        risks.append("Predatory screen is moderate/unclear; complete manual checks before submitting.")
    if settings.live and not candidate.evidence_titles:
        risks.append("No similar recent articles matched in OpenAlex; confirm scope by reading the latest three issues.")
    if candidate.source == "seed":
        risks.append("Some metadata comes from the curated seed catalog; re-verify fees, quartiles and indexing on official pages.")
    if not risks:
        risks.append("No major risk found by automated screening; manual verification is still required before submission.")
    cleaned = [str(r).strip().rstrip(".") for r in risks[:7] if str(r).strip()]
    return " ".join(r + "." for r in cleaned)


def _verdict(candidate: JournalCandidate, rank: int, selected: list[JournalCandidate], settings: SearchSettings) -> str:
    labels = {
        "scope": "scope fit",
        "indexing": "indexing strength",
        "cost": "low cost",
        "speed": "faster review",
        "transparency": "transparency/predatory-screen signals",
        "language": "language fit",
    }
    ordered = sorted(candidate.score_parts.items(), key=lambda kv: kv[1], reverse=True)
    strengths = ", ".join(labels.get(k, k) for k, _ in ordered[:2])
    if rank == 1:
        text = (
            f"Best overall fit in this shortlist (fit {candidate.fit_score}/100; {candidate.fit_out_of_five()}/5). "
            "Submit first if the manuscript meets the journal's language and formatting requirements."
        )
    else:
        text = (
            f"Alternative ranked #{rank} (fit {candidate.fit_score}/100; {candidate.fit_out_of_five()}/5). "
            f"Relative strengths: {strengths}."
        )
    if candidate.language_fit <= 0.45:
        text += " Requires translation into an accepted language before submission."
    if candidate.apc_usd is not None and float(candidate.apc_usd) > settings.apc_budget_usd:
        text += " APC is above the stated budget."
    if (candidate.risk or {}).get("risk") == "high":
        text += " High predatory-screen risk: do not submit until resolved."
    return text


def _budget_out_of_pocket(candidate: JournalCandidate, budget: float) -> str:
    if candidate.apc_usd is None:
        return "Verify"
    apc = float(candidate.apc_usd)
    if apc <= 0:
        return "USD 0"
    if apc <= budget:
        return f"USD {apc:,.0f} (within budget)"
    return f"USD {apc:,.0f} (above budget by USD {apc - budget:,.0f})"


def _build_shortlist_rows(journals: list[JournalCandidate]) -> list[list[str]]:
    rows: list[list[str]] = []
    for idx, cand in enumerate(journals, start=1):
        metrics = quartile_summary(cand)
        metric_line = metric_summary(cand)
        rows.append(
            [
                str(idx),
                cand.name,
                indexing_summary(cand),
                metrics + "\n" + metric_line,
                _fmt_apc(cand.apc_usd),
                f"{cand.fit_out_of_five()}/5 ({cand.fit_score:.0f})",
                risk_label((cand.risk or {}).get("risk", "moderate")).split(" (")[0],
            ]
        )
    return rows


def _best_candidate(journals: list[JournalCandidate], key, *, choose_max: bool = True) -> JournalCandidate | None:
    if not journals:
        return None
    scored = []
    for cand in journals:
        try:
            value = key(cand)
        except Exception:  # noqa: BLE001
            value = None
        if value is None:
            continue
        scored.append((value, cand.fit_score, cand))
    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1]), reverse=choose_max)
    return scored[0][2]


def _ladder_rows(manuscript: Manuscript, journals: list[JournalCandidate], settings: SearchSettings) -> list[list[str]]:
    if not journals:
        return []
    rows: list[list[str]] = []

    best_scope = max(journals, key=lambda c: c.scope_score)
    rows.append([
        "Best scope fit",
        best_scope.name,
        f"Scope fit {best_scope.score_parts.get('scope', 0):.0f}/100"
        + (f"; overlapping terms: {', '.join(best_scope.scope_terms[:4])}" if best_scope.scope_terms else "")
        + ".",
    ])

    cost_candidates = [c for c in journals if c.apc_usd is not None]
    if cost_candidates:
        cheapest = min(cost_candidates, key=lambda c: (float(c.apc_usd), -c.fit_score))
        rows.append([
            "Lowest out-of-pocket APC",
            cheapest.name,
            f"APC {_fmt_apc(cheapest.apc_usd)}; {cheapest.apc_note or 'verify fee route'}."
            if cheapest.apc_usd not in (None, 0)
            else "Zero mandatory APC.",
        ])

    best_index = max(journals, key=lambda c: c.score_parts.get("indexing", 0))
    rows.append([
        "Strongest verified indexing",
        best_index.name,
        indexing_summary(best_index) + ".",
    ])

    speed_candidates = [c for c in journals if isinstance(c.review_days, (int, float)) and c.review_days > 0]
    if speed_candidates:
        fastest = min(speed_candidates, key=lambda c: (c.review_days, -c.fit_score))
        rows.append([
            "Fastest review / publication timeline",
            fastest.name,
            fastest.review_time,
        ])

    ms_code = (manuscript.language or "en").lower()
    direct = [c for c in journals if c.language_fit >= 0.95]
    if direct:
        best_lang = max(direct, key=lambda c: c.fit_score)
        rows.append([
            "No translation required (direct language match)",
            best_lang.name,
            "Direct language match for " + LANGUAGE_NAMES.get(ms_code, ms_code.upper()) + ".",
        ])
    else:
        rows.append([
            "No translation required (direct language match)",
            "None in this shortlist",
            "No shortlisted journal accepts the manuscript language directly; translation is required for the listed options.",
        ])

    wos_ok = [c for c in journals if (c.indexing.get("wos") or {}).get("status") in {"verified", "verified_esci"}]
    if wos_ok:
        best_wos = max(wos_ok, key=lambda c: c.fit_score)
        rows.append([
            "Web of Science–indexed route",
            best_wos.name,
            "WoS status: " + status_label((best_wos.indexing.get("wos") or {}).get("status", "")) + ".",
        ])
    else:
        rows.append([
            "Web of Science–indexed route",
            "None verified — check manually",
            "No shortlisted journal has verified WoS indexing; use Clarivate MJL by ISSN or enable an override.",
        ])

    pubmed_ok = [c for c in journals if (c.indexing.get("pubmed") or {}).get("status") in {"verified", "verified_pmc"}]
    if pubmed_ok:
        best_pubmed = max(pubmed_ok, key=lambda c: c.fit_score)
        rows.append([
            "PubMed/MEDLINE route",
            best_pubmed.name,
            "PubMed status: " + status_label((best_pubmed.indexing.get("pubmed") or {}).get("status", "")) + ".",
        ])

    return rows


def build_report(
    *,
    manuscript: Manuscript,
    journals: list[JournalCandidate],
    settings: SearchSettings,
    output_path: str | Path,
    generated_at: str,
    candidates_screened: int = 0,
    warnings: list[str] | None = None,
    other_candidates: list[dict[str, Any]] | None = None,
) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    warnings = warnings or []
    doc = Document()
    _configure_document(doc)
    doc.core_properties.title = f"Journal Options Report — {manuscript.title}"
    doc.core_properties.author = "FindMe Journal Fit Finder"
    doc.core_properties.subject = "Scope-first journal recommendations with indexing and predatory-journal screening"

    # Footer with page number.
    footer_p = doc.sections[0].footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_run = footer_p.add_run(f"Journal Options Report  |  {generated_at}  |  Verify all metrics on Scopus/JCR before submission  |  Page ")
    _set_run_font(footer_run, size=7.5, color="777777")
    _add_page_field(footer_p)

    # -------------------- Title block --------------------
    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(2)
    title_run = title_p.add_run("Journal Options Report")
    _set_run_font(title_run, size=21, bold=True, color=NAVY)

    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(1)
    sub_run = subtitle.add_run("Manuscript: " + truncate(manuscript.title, 220))
    _set_run_font(sub_run, size=12.5, bold=True, color=GREEN)

    byline = doc.add_paragraph()
    byline.paragraph_format.space_after = Pt(6)
    prepared_for = manuscript.author.strip() or "the author(s)"
    byline_run = byline.add_run(
        f"Prepared for {prepared_for}  |  Prepared {generated_at}  |  {len(journals)} journal recommendation(s)  |  Scope-first · indexing-checked · predatory-screen included"
    )
    _set_run_font(byline_run, size=8.3, color=GRAY)

    # -------------------- 1. Manuscript snapshot --------------------
    _section(doc, "1. Manuscript snapshot")
    abstract_text = manuscript.abstract.strip()
    if not abstract_text:
        abstract_text = "No abstract supplied."
    keywords = manuscript.keywords or extract_terms(manuscript.full_text(), top_n=10)
    snapshot_rows: list[list[str]] = [
        ["Full title", manuscript.title],
        ["Author / prepared for", manuscript.author.strip() or "Not provided"],
        ["Field / focus", manuscript.field.strip() or "Not provided"],
        ["Keywords", ", ".join(keywords) if keywords else "Not provided"],
        ["Language", LANGUAGE_NAMES.get((manuscript.language or "en").lower(), manuscript.language or "English")],
        ["Abstract", abstract_text],
    ]
    if manuscript.notes.strip():
        snapshot_rows.append(["Author notes", manuscript.notes.strip()])
    add_table(doc, ["Item", "Detail"], snapshot_rows, [1.25, 5.95], size=8.3, first_col_bold=True)

    # -------------------- 2. Method / screening rule --------------------
    _section(doc, "2. How the shortlist was built")
    weights = settings.weights
    method_text = (
        "This is a scope-first, cost-aware comparison — not a citation-count ranking. "
        + (
            "Candidates came from recent OpenAlex articles semantically similar to this manuscript and from a curated seed catalog. "
            if settings.live
            else "Candidates came from the curated seed catalog only (live OpenAlex discovery was off). "
        )
        + "Each candidate was assessed on six criteria: (1) scope fit from title/abstract similarity, overlapping terms and similar recent articles; "
        "(2) indexing verified where possible against PubMed/MEDLINE, Scopus, Web of Science and DOAJ; "
        "(3) selectivity/acceptance evidence; (4) review time; (5) APC against your budget; and (6) language and audience fit. "
        "A predatory-journal screen checked metadata signals"
        + (" and journal website text" if settings.scan_websites and settings.live else "")
        + f". Journals with no meaningful overlap (scope score below {settings.min_scope_score:.0f}/100) are excluded rather than padded in on cost alone. "
        "Read the latest three issues' titles before submitting — a scope label alone can be marketing."
    )
    add_info_box(doc, method_text)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    weights_rows = [
        ["Scope fit", f"{weights.get('scope', 0) * 100:.0f}%", "TF-IDF similarity of title/abstract to scope, keywords/topics and recent matched articles; OpenAlex venue frequency."],
        ["Indexing", f"{weights.get('indexing', 0) * 100:.0f}%", "PubMed/MEDLINE (NLM Catalog), Scopus (Elsevier API if key set, otherwise manual), Web of Science (curated/manual), DOAJ (API), OpenAlex identity."],
        ["Cost / APC", f"{weights.get('cost', 0) * 100:.0f}%", f"Mandatory APC against your stated budget of USD {settings.apc_budget_usd:,.0f}; unknown APC is scored neutrally and flagged."],
        ["Review speed", f"{weights.get('speed', 0) * 100:.0f}%", "Published or curated acceptance/review timelines; unknown is neutral and flagged."],
        ["Transparency / predatory screen", f"{weights.get('transparency', 0) * 100:.0f}%", "Metadata verification plus optional website red-flag scan; high risk is excluded by default."],
        ["Language / audience", f"{weights.get('language', 0) * 100:.0f}%", "Direct language match is preferred; translation-required options are penalised and flagged."],
    ]
    add_table(doc, ["Criterion", "Weight", "What was checked"], weights_rows, [1.55, 0.6, 5.05], size=8.1, first_col_bold=True)
    filter_bits = [
        f"Candidates screened: {candidates_screened}",
        "Required indexing: " + (", ".join(x.upper() for x in settings.required_indexing) if settings.required_indexing else "none"),
        "Strict indexing filter: " + ("on" if settings.strict_indexing else "off"),
        "Live discovery: " + ("on" if settings.live else "off"),
        "Website red-flag scan: " + ("on" if settings.scan_websites and settings.live else "off"),
        "High predatory risk excluded: " + ("yes" if settings.exclude_high_risk else "no"),
    ]
    add_info_box(doc, "Configuration — " + "; ".join(filter_bits) + ".", size=8.1, fill="F7F9FC", border_color=BORDER)
    if warnings:
        warning_text = "Screening notes: " + " ".join(warnings)
        note_p = doc.add_paragraph()
        note_p.paragraph_format.space_before = Pt(3)
        note_p.paragraph_format.space_after = Pt(2)
        run = note_p.add_run(warning_text)
        _set_run_font(run, size=8.1, color=GRAY)

    # -------------------- 3. Shortlist at a glance --------------------
    _section(doc, "3. Shortlist at a glance")
    if journals:
        add_table(
            doc,
            ["#", "Journal", "Indexing", "Metrics & quartile", "Mandatory APC", "Fit", "Screen"],
            _build_shortlist_rows(journals),
            [0.3, 1.52, 1.32, 1.76, 0.68, 0.66, 0.96],
            size=7.5,
            header_size=7.8,
        )
    else:
        add_info_box(doc, "No journal passed the active filters. Relax the required-indexing rule or strict mode, or verify indexing manually and upload an override CSV.", size=8.6)

    # -------------------- 4. Detailed profiles --------------------
    _section(doc, "4. Detailed profiles")
    for idx, cand in enumerate(journals, start=1):
        _profile_heading(doc, f"{idx}. {cand.name}")
        meta_bits = [
            cand.publisher or "Publisher not listed",
            cand.display_issn(),
            "; ".join(cand.subjects[:3] or cand.topics[:3]) or "Field not listed",
        ]
        meta_p = doc.add_paragraph()
        meta_p.paragraph_format.space_after = Pt(2)
        meta_run = meta_p.add_run("  |  ".join(meta_bits))
        _set_run_font(meta_run, size=8.0, color=GRAY)

        add_bullet(doc, "Why it fits", _why_it_fits(cand))
        add_bullet(doc, "Scope evidence", _scope_evidence(cand, settings))
        add_bullet(doc, "Metrics", _metrics_detail(cand))
        add_bullet(doc, "Indexing", _indexing_detail(cand))
        add_bullet(doc, "APC / cost", _apc_detail(cand, settings))
        add_bullet(doc, "Language & audience", _language_detail(manuscript, cand))
        add_bullet(doc, "Selectivity / acceptance", (cand.acceptance_rate or "Not published") + ". Rejection rates are often unpublished; a selective journal is not automatically a better fit, and a high acceptance rate is not a benefit if peer review is weak.")
        add_bullet(doc, "Review time", (cand.review_time or "Not published") + " Figures are estimates or publisher-reported; confirm with the editor.")
        add_bullet(doc, "Predatory-journal check", _predatory_detail(cand))
        add_bullet(doc, "Risks / caveats", _risks_detail(cand, settings))
        add_bullet(doc, "Verdict", _verdict(cand, idx, journals, settings))

    # -------------------- 5. Side-by-side comparison and cost --------------------
    _section(doc, "5. Side-by-side comparison and cost")
    if journals:
        score_rows = []
        for idx, cand in enumerate(journals, start=1):
            p = cand.score_parts
            score_rows.append([
                f"{idx}. {_short_name(cand, 46)}",
                f"{p.get('scope', 0):.0f}",
                f"{p.get('indexing', 0):.0f}",
                f"{p.get('cost', 0):.0f}",
                f"{p.get('speed', 0):.0f}",
                f"{p.get('transparency', 0):.0f}",
                f"{p.get('language', 0):.0f}",
                f"{cand.fit_score:.0f} / {cand.fit_out_of_five()}/5",
            ])
        add_table(
            doc,
            ["Journal", "Scope", "Index", "Cost", "Speed", "Screen", "Lang.", "Overall"],
            score_rows,
            [2.35, 0.55, 0.55, 0.55, 0.55, 0.62, 0.55, 1.03],
            size=7.9,
        )
        cost_rows = []
        for cand in journals:
            route = cand.apc_note or ("Open access" if cand.is_oa else "Check subscription/no-APC route")
            cost_rows.append([
                _short_name(cand, 42),
                _fmt_apc(cand.apc_usd),
                route,
                _budget_out_of_pocket(cand, settings.apc_budget_usd),
            ])
        doc.add_paragraph().paragraph_format.space_after = Pt(1)
        add_table(
            doc,
            ["Journal", "Mandatory APC", "Fee route / notes", f"Out-of-pocket vs USD {settings.apc_budget_usd:,.0f} budget"],
            cost_rows,
            [1.55, 0.82, 3.05, 1.78],
            size=7.8,
        )
        cost_note = doc.add_paragraph()
        cost_note.paragraph_format.space_before = Pt(3)
        cost_note.paragraph_format.space_after = Pt(2)
        note_run = cost_note.add_run(
            "Criterion scores are 0–100 and are relative to this run's candidate pool. APC figures are nominal USD from DOAJ/OpenAlex/curated data; "
            "currency, VAT, waivers and subscription routes must be confirmed with the publisher. Translation/editing is a separate author cost and is not a journal APC."
        )
        _set_run_font(note_run, size=7.9, color=GRAY)
    else:
        add_info_box(doc, "No comparison available because no journal passed the filters.", size=8.4)

    # -------------------- 6. Recommended order --------------------
    _section(doc, "6. Recommended order")
    if journals:
        for idx, cand in enumerate(journals, start=1):
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.22)
            paragraph.paragraph_format.first_line_indent = Inches(-0.22)
            paragraph.paragraph_format.space_after = Pt(2.5)
            paragraph.paragraph_format.line_spacing = 1.05
            num_run = paragraph.add_run(f"{idx}.  ")
            _set_run_font(num_run, size=9.0, bold=True, color=NAVY)
            name_run = paragraph.add_run(cand.name)
            _set_run_font(name_run, size=9.0, bold=True)
            detail_bits = [
                f"fit {cand.fit_score:.0f}/100 ({cand.fit_out_of_five()}/5)",
                f"APC {_fmt_apc(cand.apc_usd)}",
                indexing_summary(cand),
                truncate(cand.review_time, 120).rstrip("."),
            ]
            detail_run = paragraph.add_run(" — " + "; ".join(detail_bits) + ".")
            _set_run_font(detail_run, size=9.0)
    else:
        add_plain_bullet(doc, "No recommendation to order.")

    # -------------------- 7. When to change the order --------------------
    _section(doc, "7. When to change the order")
    ladder = _ladder_rows(manuscript, journals, settings)
    if ladder:
        add_table(doc, ["If the priority is…", "Submit next to…", "Why"], ladder, [1.55, 1.85, 3.8], size=7.9, first_col_bold=True)
    else:
        add_plain_bullet(doc, "No priority ladder available.")

    # -------------------- 8. Notes and caveats --------------------
    _section(doc, "8. Notes and caveats")
    notes = [
        "Scope rule. Read the titles of the latest three issues, not only the Aims & Scope page. Automated similarity is a screening aid; the final scope judgement is editorial. If the titles look distant from your paper, do not submit there.",
        "Indexing rule. Verify by ISSN on the official portal: NLM Catalog/PubMed for MEDLINE status (status Y = currently MEDLINE-indexed), Scopus Sources for active coverage, and Clarivate Master Journal List/JCR for WoS and JIF. ESCI is part of WoS Core Collection, but some committees accept only SCIE/SSCI/AHCI. Free APIs do not provide official JCR/Scopus quartiles; upload an override CSV or verify manually.",
        "Selectivity rule. A journal rejecting 80–95% is selective, not necessarily a better fit; a journal accepting everything is a red flag, not a benefit. Published acceptance rates are rare; treat the field as context, not a guarantee.",
        "Review-time rule. Figures come from journal sites, DOAJ, curated seed data or published estimates. They are not guarantees; free journals often have smaller editorial teams and longer queues. Confirm with the editor before planning.",
        "APC rule. Confirm currency, VAT, waivers and whether a subscription/no-APC route exists before submission. An acceptance without funding is a problem; ask early. Translation/editing for language-mismatched journals is a separate cost.",
        "Predatory-journal rule. Automated screening is advisory, not a verdict. Complete Section 9: check Beall's List/Cabells, search PubMed/NLM directly, run Think.Check.Submit, verify editorial board members and institutional contacts, and email a randomly selected board member if in doubt.",
        "No simultaneous submission. Submit to one journal at a time; prepare the next journal's formatting while waiting, but do not submit elsewhere until a formal decision is received.",
        "Indexing and fees are dynamic. Journals are re-evaluated; a title can change quartile, APC or coverage. Re-check the official pages immediately before submission and keep a dated screenshot.",
        "Metrics are not a quality verdict. A Q3/Q4 label describes one citation category; it does not validate the article. The best submission is the one whose recent issues publish work close to this paper's method, sources and argument.",
    ]
    for note in notes:
        add_plain_bullet(doc, note, size=8.6)

    # -------------------- 9. Predatory-journal pre-submission checklist --------------------
    _section(doc, "9. Predatory-journal pre-submission checklist")
    checklist_intro = (
        "Use this checklist for the rank-1 journal (and any journal before paying a fee). "
        "A legitimate journal has a clear peer-review process with timelines, real named editors with verifiable affiliations, "
        "verifiable indexing, physical contact details and fees disclosed up front. Predatory venues promise 24–72-hour acceptance, "
        "hide fees until acceptance, list editors without consent, use Gmail/contact forms only, and display metrics absent from JCR."
    )
    add_info_box(doc, checklist_intro, size=8.2)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    add_table(
        doc,
        ["Check", "How to do it", "Link / why"],
        [[item["check"], item["how"], item["url"] or "Manual step — protects you from fake editorial boards"] for item in PREDATORY_CHECKLIST],
        [1.45, 3.55, 2.2],
        size=7.8,
        first_col_bold=True,
    )
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    red_flags = [
        "“Guaranteed publication within 72 hours” — science does not work that way.",
        "“No revisions needed / we accept all papers” — that is a printing press, not a journal.",
        "Unsolicited emails inviting you to publish or join the editorial board — legitimate journals do not cold-call you.",
        "Impact factor shown on the website but absent from Clarivate JCR — if you cannot find it in Clarivate, treat it as unreal.",
        "Journal name nearly identical to a reputable title (one-letter swap) — a hijacked reputation.",
        "Free-provider email, no physical address, hidden fees, typos and fake metrics on the website.",
    ]
    add_info_box(
        doc,
        "Red flags — run if you see them:\n• " + "\n• ".join(red_flags) + "\nRule: if an offer sounds too good to be true, something is wrong.",
        size=8.1,
        fill="FFF7E8",
        border_color="E7CF9E",
    )
    if journals:
        doc.add_paragraph().paragraph_format.space_after = Pt(0)
        screening_rows = []
        for idx, cand in enumerate(journals, start=1):
            risk = cand.risk or {}
            website = risk.get("website") or {}
            scan_status = "Scanned" if website.get("scanned") else ("Not run" if not settings.live or not settings.scan_websites else "Failed/not available")
            screening_rows.append([
                f"{idx}. {_short_name(cand, 42)}",
                risk_label(risk.get("risk", "moderate")),
                f"{len(risk.get('flags') or [])} red flag(s); {len(risk.get('warnings') or [])} warning(s)",
                scan_status,
            ])
        add_table(doc, ["Journal", "Metadata screen result", "Signals", "Website scan"], screening_rows, [2.15, 2.25, 1.65, 1.15], size=7.8)

    # -------------------- 10. Decision checklist for author / supervisor --------------------
    _section(doc, "10. Decision checklist for the author / supervisor")
    decision_rows = [
        ["Quartile rule", "Scopus CiteScore / SJR / JCR JIF / any Q1–Q4", "Confirm in writing which system your university uses and whether it uses the journal's “best” quartile or the quartile in your paper's category. Do not rely on unverified live-API quartiles."],
        ["Index requirement", "Scopus / WoS SCIE-SSCI-AHCI / ESCI accepted / PubMed-MEDLINE", "ESCI is WoS Core for some committees but not all; confirm. Verify indexing by ISSN on official portals and keep a dated screenshot."],
        ["Language & translation", "Arabic only / Arabic+English / translation possible", "Check which shortlisted journals accept your language directly. Translation/editing is a separate cost and timeline."],
        ["Speed vs safety", "Under 3 months / 3–6 months / 6–12 months", "Use the priority ladder in Section 7; do not assume a free journal is fast."],
        ["Budget", "USD 0 / within budget / above budget", "Confirm currency, VAT, waivers and subscription/no-APC routes. Never rely on a fee quoted only on a third-party site."],
        ["Predatory screen", "Low / moderate / high risk", "Complete Section 9 for the rank-1 journal before submitting or paying any fee; email an editorial board member if in doubt."],
        ["Formatting", "Journal template / reference style / word limit", "Poor formatting and scope mismatch are common desk-rejection triggers. Read the latest three issues and author instructions."],
        ["No simultaneous submission", "One journal at a time", "Keep a dated log; prepare the next format while waiting, but do not submit elsewhere until a decision arrives."],
    ]
    add_table(doc, ["Decision", "Options", "What to confirm / why"], decision_rows, [1.3, 2.15, 3.75], size=7.8, first_col_bold=True)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    add_info_box(
        doc,
        "Recommended next action: read the latest three issues of the rank-1 journal, complete the Section 9 checks, then submit one journal at a time. "
        "If the first choice is too slow or too competitive, use the Section 7 ladder rather than submitting simultaneously.",
        size=8.2,
    )

    # -------------------- 11. Sources consulted --------------------
    _section(doc, "11. Sources consulted")
    sources: list[str] = [
        f"OpenAlex API — similar-work discovery and journal metadata (retrieved {generated_at}; https://api.openalex.org). OpenAlex is a free index, not an official JCR/Scopus ranking.",
        "DOAJ API — open-access status, APC, languages and editorial links (https://doaj.org/api; retrieved/search date " + generated_at + ").",
        "NCBI E-utilities / NLM Catalog — PubMed/MEDLINE current indexing status by ISSN (https://www.ncbi.nlm.nih.gov/nlmcatalog/; checked " + generated_at + ").",
        "Elsevier Scopus Sources / Serial Title API — active coverage verification (https://www.scopus.com/sources; automatic check only when ELSEVIER_API_KEY is set).",
        "Clarivate Master Journal List / Journal Citation Reports — Web of Science index and JIF verification (https://mjl.clarivate.com/; https://jcr.clarivate.com/).",
        "Think.Check.Submit (https://thinkchecksubmit.org/), Beall's List (https://beallslist.net/) and Cabells (https://www.cabells.com/) — predatory-journal checks.",
        "Curated seed catalog (data/seed_journals.json) and publisher/author-instruction pages for shortlisted journals; where listed for a journal, its homepage, author guidelines, Scopus/DOAJ/NLM links are shown in the profile.",
    ]
    for cand in journals:
        refs = [cand.homepage] if cand.homepage else []
        for key in ("author_instructions", "scopus", "wos", "nlm", "doaj"):
            if cand.links.get(key):
                refs.append(cand.links[key])
        if refs:
            unique_refs = list(dict.fromkeys(r for r in refs if r))
            sources.append(f"{cand.name}: " + " | ".join(unique_refs[:5]))
    if other_candidates:
        other_names = "; ".join(f"{item.get('name', '')} ({item.get('reason', '')})" for item in other_candidates[:6] if item.get("name"))
        if other_names:
            sources.append("Other candidates screened but not selected: " + other_names + ".")
    for source in sources:
        add_plain_bullet(doc, source, size=7.9)

    disclaimer = doc.add_paragraph()
    disclaimer.paragraph_format.space_before = Pt(5)
    disclaimer.paragraph_format.space_after = Pt(0)
    disclaimer_run = disclaimer.add_run(
        "Disclaimer: This report is a decision-support screening tool. Journal metrics, indexing, fees and editorial policies change; "
        "verify every detail on official publisher, Scopus, Clarivate and NLM pages before submission. Automated predatory-journal screening is advisory only and is not a legal or institutional verdict."
    )
    _set_run_font(disclaimer_run, size=7.5, italic=True, color=GRAY)

    doc.save(str(output_path))
    return output_path
