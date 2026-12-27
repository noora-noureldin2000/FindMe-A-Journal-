# 🧭 FindMe — Research-to-Journal Fit Finder

Give FindMe a manuscript **title + abstract**, and it will:

1. **Discover candidate journals** from recent OpenAlex articles on similar topics (plus a curated seed catalog).
2. **Compare journals on six criteria** — scope fit, indexing, acceptance/selectivity evidence, review time, APC, and language/audience.
3. **Check indexing** against PubMed/MEDLINE (NLM Catalog), DOAJ, optional Scopus API, and Web of Science (curated/manual).
4. **Screen for predatory-journal red flags** — metadata signals plus optional journal-website scanning, with a full manual checklist.
5. **Generate one Word report (.docx) per manuscript** with **4 best-fit journal recommendations**, shortlist comparison, cost table, submission ladder, notes, sources, and Think.Check.Submit / Beall’s / editorial-board checklist.
6. **Use the browser app** — a static GitHub Pages edition (`docs/`) that runs the full pipeline client-side (single paper or batch CSV/JSON, one DOCX per paper, ZIP download) with no server required. The Streamlit UI (`app.py`) and CLI remain available for local use.

### Live GitHub Pages edition

**🌐 <https://noora-noureldin2000.github.io/FindMe-A-Journal-/>**

The GitHub Pages version is a self-contained static site in `docs/` (vanilla HTML/CSS/JS, no build step, no CDN dependencies):

- Runs discovery (OpenAlex), indexing checks (DOAJ, NLM Catalog/PubMed, optional Elsevier Scopus) and TF-IDF scoring **directly in the browser** — the same free APIs all send CORS headers.
- Generates the Word report **client-side** (no Python server) and supports batch ZIP downloads.
- Works offline using only the bundled curated catalog.
- API keys and manuscripts stay in the browser; keys are never stored or committed. In live mode the title/abstract terms are sent to OpenAlex and ISSNs to DOAJ/NLM; use offline mode if text must not leave the machine.
- Website red-flag scanning is best-effort: many publisher sites block browser cross-origin requests, so metadata screening always runs and the manual checklist remains essential.

---

## Why scope comes first

A large share of rejections happen before an editor reads the paper: the manuscript is simply **out of scope** for the journal. FindMe therefore puts scope fit first (40% weight by default), then indexing, cost, speed, transparency and language fit. Aims & Scope pages are marketing; read the **titles of the latest three issues** before submitting.

---

## Quick start

```bash
# 1) clone / open the repo
cd "D:\GitHub\FindMe(A Journal)"

# 2) (recommended) create a virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows PowerShell: .venv\Scripts\Activate.ps1

# 3) install
pip install -r requirements.txt

# 4) run the Streamlit app
streamlit run app.py
```

### CLI

```bash
# Offline demo using the curated catalog (no network calls)
python -m findme.cli --offline --no-scan --title "Your title" --abstract "Your abstract"

# Live discovery + verification (default)
python -m findme.cli --title "Your title" --abstract "Your abstract" --budget 2500 --required-indexing scopus

# Cost-first, zero-APC search, 4 recommendations, batch from CSV/JSON
python -m findme.cli --input examples/sample_manuscripts.csv --budget 0 --preset cost_first --out outputs

# Upload verified JIF/CiteScore/quartile/indexing values keyed by ISSN
python -m findme.cli --title "..." --abstract "..." --overrides examples/metrics_overrides_example.csv
```

Reports are saved to `outputs/` by default. Batch mode produces one DOCX per manuscript.

### Preview the GitHub Pages site locally

```bash
# serve the static site (do not open docs/index.html via file://)
python -m http.server 8000 -d docs
# then open http://localhost:8000
```

---

## Deploy to GitHub Pages

The static edition lives in `docs/` and needs no build:

1. Push this repo to GitHub (`main` branch).
2. In the repository: **Settings → Pages → Build and deployment**.
3. Set **Source** to **Deploy from a branch**.
4. Choose branch **`main`** and folder **`/docs`**, then **Save**.
5. GitHub publishes the site at <https://noora-noureldin2000.github.io/FindMe-A-Journal-/> (usually within 1–2 minutes).

No secrets, server, database or workflow are needed for the static site. If you update `data/seed_journals.json`, copy it to `docs/seed_journals.json` so the browser app uses the same curated catalog.

---

## Deploy to Streamlit Community Cloud (optional)

1. Push this repo to GitHub (`D:\GitHub\FindMe(A Journal)`).
2. Go to <https://share.streamlit.io/> → **New app** → choose the repo and branch.
3. Set **Main file path** to `app.py`.
4. Optional: in **App settings → Secrets**, add API keys:

```toml
CONTACT_EMAIL = "you@example.com"
OPENALEX_API_KEY = ""
ELSEVIER_API_KEY = ""
NCBI_API_KEY = ""
```

5. Deploy. Streamlit installs `requirements.txt` automatically. No database or external service is required.

> On Streamlit Cloud the app writes DOCX reports to the system temp directory and serves them via download buttons; nothing is stored permanently.

---

## How scoring works

Candidate discovery and scoring are transparent and deterministic:

| Criterion | Default weight | What is checked |
|---|---:|---|
| **Scope fit** | 40% | TF-IDF similarity of title/abstract to journal scope, topics/keywords and recent matched articles; OpenAlex venue frequency; overlapping terms |
| **Indexing** | 20% | PubMed/MEDLINE (NLM Catalog), Scopus (Elsevier API if key set, else manual), Web of Science (curated/overrides or manual), DOAJ, OpenAlex identity |
| **Cost / APC** | 15% | Mandatory APC against your USD budget; USD 0 preferred; unknown APC is neutral and flagged |
| **Review speed** | 10% | Curated or publisher-reported review days; unknown is neutral and flagged |
| **Transparency / predatory screen** | 10% | Verified metadata, ISSN checksum, DOAJ/Scopus/PubMed/WoS signals, optional website red-flag scan |
| **Language / audience** | 5% | Direct manuscript-language match preferred; translation-only venues penalised and flagged |

Presets: `balanced`, `cost_first`, `scope_first`, `speed_first`, `indexing_first`. Weights are normalised defensively.

### Shortlist filters
- **Scope floor**: journals with zero/no meaningful overlap (scope score below 10/100) are excluded so a cheap but irrelevant journal cannot rank on cost alone. If fewer than 4 journals remain, the report states this honestly instead of padding with out-of-scope titles.
- High predatory-screen risk is excluded by default (toggle in UI/CLI).
- **Required indexing**: verified-negative journals are excluded; unverified indexes are kept with a warning unless **strict indexing** is on (because free APIs cannot verify Scopus/WoS without keys).
- Default **4 recommendations per paper** (configurable 1–8).

---

## Indexing checks & what is free

| Database | How it is checked | Automatic out of the box? |
|---|---|---|
| **PubMed / MEDLINE** | NCBI NLM Catalog (`currentindexingstatus` Y/N) | ✅ yes, free |
| **DOAJ** | DOAJ Journals API (OA status, APC, languages, editorial links) | ✅ yes, free |
| **OpenAlex** | OpenAlex Sources API (identity, topics, metrics) | ✅ yes, free (shared daily budget; key recommended) |
| **Scopus** | Elsevier Serial Title API when `ELSEVIER_API_KEY` is set; otherwise manual link | ⚠️ key required |
| **Web of Science / JIF** | No free public API; curated seed values or manual Clarivate MJL/JCR check; override CSV supported | ⚠️ manual/overrides |
| **Scopus/JIF quartiles** | Not provided by free APIs; curated seed values or your verified override CSV | ⚠️ manual/overrides |

FindMe never invents JIF or quartile numbers for live discoveries: missing values are labelled **“verify”** and linked to official checks.

### Metrics / indexing override CSV

Use the sidebar uploader or `--overrides file.csv`. Columns (all optional except `issn`):

```csv
issn,jif,jcr_quartile,citescore,scopus_quartiles,sjr,apc_usd,acceptance_rate,review_time,review_days,pubmed,scopus,wos,doaj
1551-7411,3.4,Q1,7.0,Q1 History,0.99,4450,Competitive,8 weeks,56,verified,verified,verified,not_found
```

Indexing status values: `verified`, `verified_esci`, `verified_pmc`, `listed_not_indexed`, `not_found`, `manual`, `unknown`.

---

## Predatory-journal screening

FindMe checks:

- ISSN checksum validity
- OpenAlex `is_suspected_hijacked` flag and presence in DOAJ/PubMed/Scopus/WoS
- Missing homepage/ISSN/APC warnings
- Optional website scan for red-flag phrases such as “guaranteed publication”, “accepted within 72 hours”, “accept all papers”, “no revisions needed”, site-only impact-factor claims, free-provider emails, and missing editorial-board/peer-review statements

Every report includes a **predatory-journal pre-submission checklist**:

- **Beall’s List / Cabells** — warning signal, not a final verdict
- **Search PubMed / NLM Catalog directly** — not only the journal site
- **Clarivate Master Journal List / JCR** — verify WoS index and JIF
- **Scopus Sources** — verify active coverage and quartile
- **Think.Check.Submit** — free questions before paying/signing
- **Email a random editorial board member** — ask whether they actually serve on the board

Automated screening is **advisory, not a verdict**. Red flags: guaranteed 72-hour publication, “accept all papers”, unsolicited editorial-board invitations, JIF shown on site but absent from JCR, one-letter-lookalike journal names, Gmail addresses, hidden fees, no physical address, fake metrics. **Rule: if an offer sounds too good to be true, something is wrong.**

---

## Batch format

CSV columns (required: `title`, `abstract`):

```csv
title,abstract,author,field,keywords,language,notes,filename
"Example title","Full abstract...","Author","History","baraka; moral economy; Syria","en","","paper1"
```

Or JSON: a list of objects, or `{"manuscripts": [...]}`, with the same keys. Example files are in `examples/`.

In the UI, batch mode generates one DOCX per paper and offers a ZIP download.

---

## The Word report

Each report contains:

1. Manuscript snapshot (title, author, field, keywords, language, abstract)
2. How the shortlist was built (criteria, weights, configuration, screening notes)
3. Shortlist at a glance (indexing, metrics/quartile, mandatory APC, fit, screen)
4. Detailed profiles (why it fits, scope evidence, metrics, indexing checks, APC, language, selectivity, review time, predatory check, risks, verdict)
5. Side-by-side comparison and cost table
6. Recommended order
7. When to change the order (priority ladder: scope, cost, indexing, speed, language, WoS, PubMed)
8. Notes and caveats
9. Predatory-journal pre-submission checklist + red flags + per-journal screen summary
10. Decision checklist for the author/supervisor
11. Sources consulted

Styled after the Journal Options Report format (navy/green, Calibri, comparison tables).

---

## Project structure

```text
FindMe(A Journal)/
├── app.py                      # Streamlit UI (local / Streamlit Cloud)
├── docs/                       # Static GitHub Pages edition (browser app)
│   ├── index.html              # UI shell
│   ├── assets/
│   │   ├── styles.css          # responsive styling
│   │   ├── engine.js           # text matching, scoring, API clients, pipeline
│   │   ├── docx.js             # client-side DOCX + ZIP writer (report)
│   │   └── app.js              # UI controller (single, batch, settings)
│   ├── seed_journals.json      # copy of data/seed_journals.json
│   ├── favicon.svg
│   └── .nojekyll
├── findme/
│   ├── cli.py                  # CLI
│   ├── pipeline.py             # discovery → checks → ranking → report
│   ├── matching.py             # TF-IDF scope fit + 6-criteria scoring
│   ├── report.py               # python-docx report builder
│   ├── models.py               # dataclasses
│   ├── catalog.py              # seed catalog + overrides
│   ├── batch.py                # CSV/JSON batch loading + ZIP
│   ├── textutil.py             # bilingual tokeniser/normaliser + TF-IDF
│   ├── config.py               # weights, env/secrets, constants
│   ├── cache.py                # disk JSON cache
│   ├── providers/              # openalex, doaj, ncbi, elsevier, http
│   └── checks/                 # indexing.py, predatory.py
├── data/seed_journals.json     # 12 curated journals (history, Islamic studies, pharmacy/health)
├── examples/                   # sample manuscripts + override CSV + sample report
├── tests/                      # pytest suite
├── requirements.txt
├── requirements-dev.txt
├── .streamlit/config.toml
├── .env.example
└── .streamlit/secrets.toml.example
```

---

## Configuration / environment

| Variable | Purpose |
|---|---|
| `CONTACT_EMAIL` | Polite user-agent for OpenAlex/NCBI; recommended |
| `OPENALEX_API_KEY` | Own OpenAlex daily budget (recommended for heavier use) |
| `ELSEVIER_API_KEY` | Enables automatic Scopus active-coverage verification |
| `NCBI_API_KEY` | Raises NCBI E-utilities rate limit |
| `FINDME_CACHE_DIR` | Override disk cache directory (default OS cache dir) |
| `FINDME_OUTPUT_DIR` | Output directory for the Streamlit app |

On Streamlit Cloud, put these in **App settings → Secrets** (see `.streamlit/secrets.toml.example`).

---

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The test suite mocks network calls and verifies text matching, scoring, ISSN validation, predatory red-flag detection, NLM/DOAJ parsing, CSV overrides, pipeline selection and DOCX generation.

---

## Honest limitations

- **Scope matching is a screening aid.** Always read the latest three issues’ titles and confirm the journal’s scope; editorial judgement wins.
- **Free APIs do not provide official JCR JIF or Scopus quartiles.** Verify in Clarivate JCR / Scopus Sources, or upload a verified override CSV.
- **Scopus/WoS are not automatically verifiable without institutional API access.** The app marks these as manual checks and provides direct links.
- **Predatory screening is advisory.** It cannot prove legitimacy or predation; complete the manual checklist, especially before paying any fee.
- **Review times, fees and indexing change.** Re-check official pages before submission and keep a dated screenshot.
- **Live mode sends the manuscript title/abstract as a search query to OpenAlex.** Use **Offline curated catalog only** if you do not want text leaving your machine.
- **OpenAlex without a key uses a small shared free daily budget.** Caching is enabled; add `OPENALEX_API_KEY` for regular use.
- **APC values** are nominal USD from DOAJ/OpenAlex/curated data; confirm currency, VAT, waivers and subscription/no-APC routes.
- **Seed metrics** (`data/seed_journals.json`) are curated from publisher/Scopus/NLM/DOAJ checks on the dates shown; they can become outdated.
