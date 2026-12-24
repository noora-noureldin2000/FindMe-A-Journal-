"""FindMe — Streamlit UI for scope-first journal discovery, comparison and DOCX reports."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import streamlit as st

from findme.batch import load_manuscripts, write_results_zip
from findme.cache import clear_cache
from findme.catalog import load_overrides_csv
from findme.checks.indexing import status_label
from findme.checks.predatory import risk_label
from findme.config import (
    INDEXING_LABELS,
    LANGUAGE_NAMES,
    PREDATORY_CHECKLIST,
    RED_FLAG_PHRASES,
    WEIGHT_PRESETS,
    get_elsevier_key,
    get_openalex_key,
)
from findme.matching import metric_summary, quartile_summary
from findme.models import JournalCandidate, Manuscript, PipelineResult, SearchSettings
from findme.pipeline import result_to_row, run_pipeline
from findme.textutil import slugify, truncate

APP_OUTPUT_DIR = Path(os.getenv("FINDME_OUTPUT_DIR", str(Path(tempfile.gettempdir()) / "findme_outputs")))
OVERRIDE_TEMPLATE = (
    "issn,jif,jcr_quartile,citescore,scopus_quartiles,sjr,apc_usd,acceptance_rate,review_time,review_days,pubmed,scopus,wos,doaj\n"
    "0000-0000,3.4,Q1,7.0,Q1 History,0.99,4450,Competitive,8 weeks,56,verified,verified,verified,not_found\n"
)
BATCH_TEMPLATE = (
    "title,abstract,author,field,keywords,language,notes,filename\n"
    "\"Example manuscript title\",\"Full abstract text goes here.\",\"Author name\",\"Field\",\"keyword1; keyword2\",\"en\",\"\",\"paper1\"\n"
)

st.set_page_config(
    page_title="FindMe — Journal Fit Finder",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.7rem; padding-bottom: 2.5rem;}
    .fm-hero {background: linear-gradient(135deg, #1F3B57 0%, #0B6E4F 100%); padding: 1.25rem 1.5rem; border-radius: 14px; color: white; margin-bottom: 1rem;}
    .fm-hero h1 {margin: 0; font-size: 2rem; color: white;}
    .fm-hero p {margin: 0.35rem 0 0; color: #EAF1F7; font-size: 0.98rem;}
    .fm-pill {display:inline-block; background:#EAF1F7; color:#1F3B57; border-radius:999px; padding:0.15rem 0.6rem; margin:0 0.25rem 0.25rem 0; font-size:0.8rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


def _preset_labels() -> dict[str, str]:
    return {
        "balanced": "Balanced (scope 40%, indexing 20%, cost 15%)",
        "cost_first": "Cost-first (scope 35%, cost 30%, indexing 15%)",
        "scope_first": "Scope-first (scope 55%)",
        "speed_first": "Speed-first (scope 35%, speed 25%)",
        "indexing_first": "Indexing-first (scope 35%, indexing 30%)",
    }


def sidebar_settings() -> SearchSettings:
    st.sidebar.title("⚙️ Search settings")
    mode_label = st.sidebar.radio(
        "Data mode",
        ["Live discovery + verification", "Offline curated catalog only"],
        help="Live mode queries OpenAlex for similar recent articles and checks DOAJ/NLM/Scopus when possible. Offline mode uses only data/seed_journals.json.",
    )
    live = mode_label.startswith("Live")

    budget = st.sidebar.number_input(
        "APC budget (USD)",
        min_value=0.0,
        max_value=50000.0,
        value=2500.0,
        step=100.0,
        help="APC is scored against this budget. Set 0 for a zero-APC-only search preference; use 2500–4000 for typical OA options.",
    )
    max_journals = st.sidebar.number_input(
        "Recommendations per paper", min_value=1, max_value=8, value=4, step=1,
        help="The report default is 4 best-fit journals per manuscript.",
    )
    preset_label = st.sidebar.selectbox("Scoring preset", list(_preset_labels().values()), index=0)
    preset = next(k for k, v in _preset_labels().items() if v == preset_label)

    required_labels = {
        INDEXING_LABELS["pubmed"]: "pubmed",
        INDEXING_LABELS["scopus"]: "scopus",
        INDEXING_LABELS["wos"]: "wos",
        INDEXING_LABELS["doaj"]: "doaj",
    }
    required_selected = st.sidebar.multiselect(
        "Required indexing (filter)",
        list(required_labels.keys()),
        default=[],
        help="Unverified required indexes are kept with a warning unless strict mode is on; verified-negative journals are excluded.",
    )
    required = [required_labels[label] for label in required_selected]
    strict = st.sidebar.checkbox(
        "Strict indexing filter",
        value=False,
        help="If on, only journals whose required index is verified are kept. Without API keys this can remove live discoveries.",
    )

    with st.sidebar.expander("Verification & screening", expanded=True):
        verify_indexing = st.checkbox("Verify indexing live (NLM catalog, DOAJ, Scopus if key)", value=True)
        scan_websites = st.checkbox("Scan journal websites for red-flag phrases", value=True,
                                    help="Fetches each top journal homepage and checks for phrases such as 'guaranteed publication' and 'no revisions needed'.")
        exclude_high_risk = st.checkbox("Exclude high predatory-screen risk", value=True)

    overrides: dict = {}
    with st.sidebar.expander("Manual metrics overrides (CSV)", expanded=False):
        st.caption("Optional: upload verified JIF/CiteScore/quartile/indexing rows keyed by ISSN. Your values override live/seed data.")
        uploaded = st.file_uploader("Upload overrides CSV", type=["csv"], key="overrides_upload", label_visibility="collapsed")
        if uploaded is not None:
            try:
                overrides = load_overrides_csv(uploaded)
                st.success(f"Loaded {len(overrides)} override row(s).")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not read overrides: {exc}")

    with st.sidebar.expander("Active scoring weights", expanded=False):
        weights = WEIGHT_PRESETS[preset]
        for key, value in weights.items():
            st.write(f"**{key.title()}**: {value * 100:.0f}%")

    with st.sidebar.expander("API keys & cache", expanded=False):
        st.write("OpenAlex key:", "✅ set" if get_openalex_key() else "not set (shared free budget)")
        st.write("Elsevier Scopus key:", "✅ set" if get_elsevier_key() else "not set (Scopus = manual check)")
        st.caption("Set OPENALEX_API_KEY, ELSEVIER_API_KEY, NCBI_API_KEY and CONTACT_EMAIL in Streamlit secrets or environment variables for best results.")
        if st.button("Clear local API cache"):
            removed = clear_cache()
            st.success(f"Cleared {removed} cached response(s).")

    return SearchSettings(
        max_journals=int(max_journals),
        apc_budget_usd=float(budget),
        weights=dict(WEIGHT_PRESETS[preset]),
        required_indexing=required,
        strict_indexing=strict,
        live=live,
        verify_indexing=verify_indexing,
        scan_websites=scan_websites,
        exclude_high_risk=exclude_high_risk,
        metrics_overrides=overrides,
    )


def _fmt_apc(apc: float | None) -> str:
    if apc is None:
        return "Verify"
    return "USD 0" if float(apc) <= 0 else f"USD {float(apc):,.0f}"


def render_journal_card(idx: int, cand: JournalCandidate, manuscript: Manuscript, settings: SearchSettings) -> None:
    risk = (cand.risk or {}).get("risk", "moderate")
    title = f"#{idx}  {cand.name}  —  Fit {cand.fit_out_of_five()}/5 ({cand.fit_score:.0f}/100)  ·  APC {_fmt_apc(cand.apc_usd)}  ·  {risk_label(risk).split(' (')[0]}"
    with st.expander(title, expanded=idx == 1):
        left, right = st.columns([1.55, 1.0], gap="large")
        with left:
            st.markdown("**Why it fits**")
            st.write(cand.scope or "Scope description not available — read the journal's Aims & Scope and latest three issues.")
            if cand.scope_terms:
                st.markdown(" ".join(f"<span class='fm-pill'>{term}</span>" for term in cand.scope_terms[:8]), unsafe_allow_html=True)
            if cand.evidence_titles:
                st.markdown("**Recent related articles indexed in OpenAlex**")
                for title_text in cand.evidence_titles[:4]:
                    st.markdown(f"- {truncate(title_text, 150)}")
            if cand.topics:
                st.caption("OpenAlex topics: " + "; ".join(cand.topics[:6]))

            st.markdown("**Metrics**")
            st.write(
                f"JIF: **{cand.metrics.get('jif', '—')}**"
                + (f" ({cand.metrics.get('jif_year')})" if cand.metrics.get("jif_year") else "")
                + f" · CiteScore: **{cand.metrics.get('citescore', '—')}**"
                + f" · SJR: **{cand.metrics.get('sjr', '—')}**"
            )
            st.write("Quartile: " + quartile_summary(cand))
            st.caption(metric_summary(cand) + ". Verify JIF/quartiles in Clarivate JCR and Scopus Sources before quoting.")

            st.markdown("**Indexing checks**")
            for db, label in (("pubmed", "PubMed / MEDLINE"), ("scopus", "Scopus"), ("wos", "Web of Science"), ("doaj", "DOAJ")):
                item = cand.indexing.get(db) or {}
                status = item.get("status", "unknown")
                icon = "✅" if status in {"verified", "verified_esci", "verified_pmc"} else ("⚠️" if status in {"manual", "unknown", "listed_not_indexed"} else "❌")
                st.markdown(
                    f"{icon} **{label}:** {status_label(status)}"
                    + (f" — {truncate(item.get('evidence', ''), 160)}" if item.get("evidence") else "")
                    + (f" — [verify]({item.get('url')})" if item.get("url") else "")
                )

        with right:
            st.markdown("**Cost & speed**")
            st.write(f"Mandatory APC: **{_fmt_apc(cand.apc_usd)}**")
            if cand.apc_note:
                st.caption(cand.apc_note)
            st.write(f"Languages: **{', '.join(cand.languages) if cand.languages else 'verify'}**")
            if cand.language_fit <= 0.45:
                st.warning("Manuscript language is not accepted directly — translation/editing required.")
            st.write(f"Review time: {cand.review_time}")
            st.write(f"Acceptance / selectivity: {cand.acceptance_rate}")

            st.markdown("**Predatory-journal screen**")
            risk_color = {"low": "green", "moderate": "orange", "high": "red"}.get(risk, "orange")
            st.markdown(f"**Risk:** :{risk_color}[{risk_label(risk)}]")
            for positive in (cand.risk.get("positives") or [])[:3]:
                st.caption("✅ " + positive)
            for flag in (cand.risk.get("flags") or [])[:3]:
                st.error(flag)
            for warning in (cand.risk.get("warnings") or [])[:4]:
                st.caption("⚠️ " + warning)
            website = cand.risk.get("website") or {}
            if website.get("scanned"):
                st.caption(f"Website scan: {len(website.get('flags') or [])} red-flag phrase(s), {len(website.get('warnings') or [])} warning(s).")
            elif website.get("error"):
                st.caption("Website scan: " + website["error"])

            st.markdown("**Risks / caveats**")
            if cand.warnings:
                for warning in cand.warnings[:4]:
                    st.caption("• " + warning)
            else:
                st.caption("No additional automated warnings.")

            links = []
            if cand.homepage:
                links.append(f"[Journal site]({cand.homepage})")
            if cand.links.get("author_instructions"):
                links.append(f"[Author guidelines]({cand.links['author_instructions']})")
            if cand.links.get("scopus"):
                links.append(f"[Scopus check]({cand.links['scopus']})")
            if cand.links.get("wos"):
                links.append(f"[Clarivate MJL]({cand.links['wos']})")
            if cand.links.get("nlm"):
                links.append(f"[NLM Catalog]({cand.links['nlm']})")
            st.markdown(" · ".join(links))


def render_result(result: PipelineResult) -> None:
    st.success(f"Report ready — {len(result.journals)} journal recommendation(s) for: {truncate(result.manuscript.title, 110)}")
    cols = st.columns(4)
    cols[0].metric("Candidates screened", result.candidates_screened)
    cols[1].metric("Shortlisted", len(result.journals))
    cols[2].metric("Top fit", f"{result.journals[0].fit_score:.0f}/100" if result.journals else "—")
    top = result.journals[0] if result.journals else None
    cols[3].metric("Top journal APC", _fmt_apc(top.apc_usd) if top else "—")

    for warning in result.warnings:
        st.info(warning)

    st.download_button(
        "⬇️ Download Word report (.docx)",
        data=result.docx_bytes,
        file_name=Path(result.output_path).name,
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        type="primary",
        width="content",
    )

    rows = result_to_row(result)
    if rows:
        st.subheader("Shortlist at a glance")
        st.dataframe(
            rows,
            width="stretch",
            hide_index=True,
            column_config={
                "Homepage": st.column_config.LinkColumn("Homepage", display_text="Open site"),
                "Fit /5": st.column_config.NumberColumn("Fit /5", format="%.1f"),
                "Fit /100": st.column_config.NumberColumn("Fit /100", format="%.0f"),
                "Scope /100": st.column_config.NumberColumn("Scope", format="%.0f"),
                "Indexing /100": st.column_config.NumberColumn("Indexing", format="%.0f"),
            },
        )

    st.subheader("Detailed comparison")
    for idx, cand in enumerate(result.journals, start=1):
        render_journal_card(idx, cand, result.manuscript, result.settings)

    if result.other_candidates:
        with st.expander("Other candidates screened but not selected", expanded=False):
            st.dataframe(
                [
                    {
                        "Journal": item.get("name"),
                        "ISSN": item.get("issn"),
                        "Fit /100": item.get("fit_score"),
                        "Scope /100": item.get("scope_score"),
                        "Status": item.get("reason"),
                        "Risk": item.get("risk"),
                    }
                    for item in result.other_candidates
                ],
                width="stretch",
                hide_index=True,
            )

    st.caption(
        "Automated screening is decision support, not a verdict. Read the latest three issues, verify indexing/fees on official portals, "
        "and complete the Think.Check.Submit / Beall's / editorial-board checks before submitting or paying any fee. The Word report contains the full checklist."
    )


def tab_single(settings: SearchSettings) -> None:
    st.markdown("### 1. Describe one manuscript")
    st.caption("Enter the title and abstract. FindMe discovers similar recent articles, scores journals on scope, indexing, cost, speed, transparency and language, checks predatory signals, and builds a 4-journal Word report.")
    with st.form("single_manuscript_form"):
        title = st.text_input("Manuscript title *", placeholder="e.g. Medication adherence among Iraqi adults with type 2 diabetes…")
        abstract = st.text_area("Abstract *", height=190, placeholder="Paste the full abstract (background, methods, results, conclusion)…")
        c1, c2, c3 = st.columns([1, 1, 1])
        author = c1.text_input("Author / prepared for", placeholder="Optional")
        field = c2.text_input("Field / focus", placeholder="Optional, e.g. medical education")
        keywords = c3.text_input("Keywords (comma-separated)", placeholder="Optional")
        c4, c5 = st.columns([1, 2])
        language = c4.selectbox(
            "Manuscript language",
            list(LANGUAGE_NAMES.keys()),
            format_func=lambda code: LANGUAGE_NAMES[code],
            index=0,
        )
        notes = c5.text_input("Notes (optional)", placeholder="e.g. target is a Q3/Q4 journal with no APC")
        submitted = st.form_submit_button("🔍 Find & compare journals", type="primary", width="stretch")

    if submitted:
        if not title.strip() or not abstract.strip():
            st.error("Please provide both a title and an abstract.")
        else:
            manuscript = Manuscript(
                title=title.strip(),
                abstract=abstract.strip(),
                author=author.strip(),
                field=field.strip(),
                keywords=[k.strip() for k in keywords.split(",") if k.strip()],
                language=language,
                notes=notes.strip(),
            )
            with st.spinner("Discovering similar articles, verifying indexing, screening predatory signals and building the report…"):
                try:
                    result = run_pipeline(manuscript, settings, output_dir=APP_OUTPUT_DIR)
                    st.session_state["single_result"] = result
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Screening failed: {exc}")
    result = st.session_state.get("single_result")
    if result is not None:
        render_result(result)


def tab_batch(settings: SearchSettings) -> None:
    st.markdown("### 2. Batch: one Word report per manuscript")
    st.caption("Upload a CSV or JSON file with one row/object per paper. Each paper gets its own DOCX report in a ZIP, plus individual downloads.")
    c1, c2 = st.columns(2)
    c1.download_button("⬇️ CSV template", data=BATCH_TEMPLATE.encode("utf-8"), file_name="findme_batch_template.csv", mime="text/csv", width="stretch")
    c2.download_button(
        "⬇️ Overrides CSV template",
        data=OVERRIDE_TEMPLATE.encode("utf-8"),
        file_name="findme_metrics_overrides_template.csv",
        mime="text/csv",
        width="stretch",
    )
    uploaded = st.file_uploader("Upload manuscripts (CSV or JSON)", type=["csv", "json"])
    manuscripts: list[Manuscript] = []
    if uploaded is not None:
        try:
            manuscripts = load_manuscripts(uploaded, filename=uploaded.name)
            st.success(f"Loaded {len(manuscripts)} manuscript(s).")
            st.dataframe(
                [{"#": i, "Title": truncate(m.title, 110), "Language": m.language, "Abstract words": len(m.abstract.split())} for i, m in enumerate(manuscripts, start=1)],
                width="stretch",
                hide_index=True,
            )
        except Exception as exc:  # noqa: BLE001
            st.error(f"Could not read the file: {exc}")

    if manuscripts and st.button("📚 Generate one report per manuscript", type="primary"):
        if len(manuscripts) > 25:
            st.error("Please limit a batch to 25 manuscripts per run so API budgets and journal websites are respected.")
        else:
            progress = st.progress(0)
            status = st.empty()
            results: list[PipelineResult] = []
            for idx, manuscript in enumerate(manuscripts, start=1):
                status.write(f"Processing {idx}/{len(manuscripts)}: {truncate(manuscript.title, 90)}…")
                try:
                    single = run_pipeline(
                        manuscript,
                        settings,
                        output_dir=APP_OUTPUT_DIR,
                        output_name=f"{idx:02d}_Journal_Options_{slugify(manuscript.filename or manuscript.title)}.docx",
                    )
                    results.append(single)
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Paper {idx} failed: {exc}")
                progress.progress(idx / len(manuscripts))
            status.empty()
            st.session_state["batch_results"] = results

    results: list[PipelineResult] = st.session_state.get("batch_results", [])
    if results:
        st.success(f"Generated {len(results)} report(s).")
        st.download_button(
            "⬇️ Download all reports (ZIP)",
            data=write_results_zip(results),
            file_name="findme_journal_reports.zip",
            mime="application/zip",
            type="primary",
        )
        for result in results:
            with st.expander(f"{Path(result.output_path).name} — {truncate(result.manuscript.title, 90)}"):
                st.write("Top recommendations: " + ", ".join(f"{c.name} ({c.fit_score:.0f}/100)" for c in result.journals))
                for warning in result.warnings:
                    st.info(warning)
                st.download_button(
                    "Download this report (.docx)",
                    data=result.docx_bytes,
                    file_name=Path(result.output_path).name,
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    key=f"dl_{result.output_path}",
                )


def tab_guide() -> None:
    st.markdown("### 3. How journals are compared and checked")
    left, right = st.columns([1.15, 1.0], gap="large")
    with left:
        st.markdown(
            """**The six criteria**
1. **Scope** — similarity of your title/abstract to journal scope, keywords/topics and recent matched articles. Read the latest three issues' *titles* before submitting; Aims & Scope pages are marketing too.
2. **Indexing** — PubMed/MEDLINE (NLM Catalog), Scopus, Web of Science, DOAJ; verified by ISSN where an API exists, otherwise flagged manual.
3. **Acceptance / selectivity** — low acceptance means selective, not automatically the right home; accepting everything is a red flag, not a benefit.
4. **Review time** — receive-to-accept timelines where published; treated as estimates, never guarantees.
5. **APC** — mandatory article processing charge compared with your budget; USD 0 / subscription routes are preferred.
6. **Audience** — language and readership fit; translation-required venues are penalised and flagged.
"""
        )
        st.markdown("**Scoring weights (active preset shown in sidebar)**")
        st.dataframe(
            [{"Criterion": k.title(), "Weight": f"{v * 100:.0f}%"} for k, v in WEIGHT_PRESETS["balanced"].items()],
            hide_index=True,
            width="stretch",
        )
        st.markdown("**Can I trust a ‘free’ journal?**")
        st.caption("Legitimate journals have clear peer review with timelines, named editors with verifiable affiliations, verifiable indexing, physical contact details and fees disclosed up front. Long queues at free journals are normal; prepare the next journal's formatting while waiting, but never submit simultaneously. FindMe also drops journals with no meaningful scope overlap (score < 10/100) so cheap but irrelevant venues cannot rank on cost alone.")
    with right:
        st.markdown("**Predatory-journal pre-submission checklist**")
        st.dataframe(
            [{"Check": item["check"], "How": item["how"], "Link": item["url"]} for item in PREDATORY_CHECKLIST],
            hide_index=True,
            width="stretch",
            column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open")},
        )
        st.markdown("**Red flags — run if you see them**")
        st.markdown(
            "- “Guaranteed publication within 72 hours”\n"
            "- “No revisions needed / we accept all papers”\n"
            "- Unsolicited email inviting you to publish or join an editorial board\n"
            "- Impact factor on the website but not in Clarivate JCR\n"
            "- Journal name one letter away from a reputable title\n"
            "- Gmail/free-provider email, no physical address, hidden fees, typos, fake metrics"
        )
        st.info("Rule: if an offer sounds too good to be true, something is wrong. Run Think.Check.Submit (thinkchecksubmit.org) before paying any fee.")
    st.divider()
    st.markdown("**Data sources & honest limitations**")
    st.markdown(
        "- **OpenAlex** (free): similar-work discovery, journal identity, OpenAlex metrics; free daily budget is small without `OPENALEX_API_KEY`.\n"
        "- **DOAJ**: open-access status, APC, languages, editorial links.\n"
        "- **NLM Catalog / NCBI E-utilities**: current MEDLINE indexing status (Y = indexed; N = listed but not MEDLINE).\n"
        "- **Scopus**: automatic only with `ELSEVIER_API_KEY`; otherwise a manual Scopus Sources check link. **Web of Science/JIF**: no free public API — check Clarivate MJL/JCR or upload an override CSV from your institutional access.\n"
        "- **Automated predatory screening is advisory**, not a verdict. Website scans can miss context; always complete the manual checklist."
    )
    st.warning("Metrics, fees, indexing and quartiles change. Verify every detail on official publisher, Scopus, Clarivate and NLM pages before submission.")


def main() -> None:
    settings = sidebar_settings()
    st.markdown(
        """
        <div class="fm-hero">
          <h1>🧭 FindMe — Journal Fit Finder</h1>
          <p>Find the right home for your paper: scope-first journal discovery, transparent comparison, indexing checks, predatory-journal screening, and a ready Word report with 4 best-fit options per manuscript.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    tab1, tab2, tab3 = st.tabs(["🔎 Find journals", "📚 Batch reports", "🛡️ Scoring & checks"])
    with tab1:
        tab_single(settings)
    with tab2:
        tab_batch(settings)
    with tab3:
        tab_guide()


if __name__ == "__main__":
    main()
