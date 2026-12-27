/* FindMe static engine — browser port of the Python pipeline.
 * No dependencies. Works in browsers (window.FindMeEngine) and Node (module.exports) for tests.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.FindMeEngine = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // ---------------------------------------------------------------------------
  // Configuration / constants (mirrors findme/config.py)
  // ---------------------------------------------------------------------------
  const WEIGHT_PRESETS = {
    balanced: { scope: 0.40, indexing: 0.20, cost: 0.15, speed: 0.10, transparency: 0.10, language: 0.05 },
    cost_first: { scope: 0.35, indexing: 0.15, cost: 0.30, speed: 0.08, transparency: 0.07, language: 0.05 },
    scope_first: { scope: 0.55, indexing: 0.15, cost: 0.08, speed: 0.07, transparency: 0.10, language: 0.05 },
    speed_first: { scope: 0.35, indexing: 0.15, cost: 0.10, speed: 0.25, transparency: 0.10, language: 0.05 },
    indexing_first: { scope: 0.35, indexing: 0.30, cost: 0.10, speed: 0.08, transparency: 0.12, language: 0.05 },
  };

  const LANGUAGE_NAMES = {
    en: "English", ar: "Arabic", fr: "French", es: "Spanish", tr: "Turkish",
    de: "German", pt: "Portuguese", id: "Indonesian", ms: "Malay", ur: "Urdu", fa: "Persian",
  };
  const NAME_TO_LANGUAGE_CODE = {};
  Object.entries(LANGUAGE_NAMES).forEach(([code, name]) => { NAME_TO_LANGUAGE_CODE[name.toLowerCase()] = code; });

  const INDEXING_LABELS = {
    pubmed: "PubMed / MEDLINE", scopus: "Scopus", wos: "Web of Science", doaj: "DOAJ", openalex: "OpenAlex",
  };

  const PREDATORY_CHECKLIST = [
    { check: "Beall's List / Cabells", how: "Search the journal name and publisher; treat hits as a warning, not a final verdict.", url: "https://beallslist.net/" },
    { check: "Search PubMed / NLM Catalog", how: "Search the title or ISSN directly on PubMed/NLM; do not rely only on the journal website claim.", url: "https://www.ncbi.nlm.nih.gov/nlmcatalog/" },
    { check: "Clarivate Master Journal List (WoS)", how: "Confirm the ISSN, index (SCIE/SSCI/AHCI/ESCI) and JIF directly in Clarivate.", url: "https://mjl.clarivate.com/" },
    { check: "Scopus Sources", how: "Confirm active coverage and CiteScore quartile by ISSN on Scopus Sources.", url: "https://www.scopus.com/sources" },
    { check: "Think.Check.Submit", how: "Run the free Think.Check.Submit questions before paying any fee or signing copyright.", url: "https://thinkchecksubmit.org/" },
    { check: "Email a random editorial board member", how: "Politely ask whether they actually serve on the board; predatory venues often list names without consent.", url: "" },
  ];

  const RED_FLAG_PHRASES = [
    "guaranteed publication", "guaranteed acceptance", "guaranteed fast publication",
    "publication within 72 hours", "publication within 24 hours", "accepted within 72 hours",
    "accept all papers", "accept all manuscripts", "no revisions needed", "no peer review",
    "100% acceptance", "fast track publication", "pay to publish",
  ];

  const STATUS_LABELS = {
    verified: "Verified",
    verified_esci: "Verified (ESCI)",
    verified_pmc: "Verified (PubMed/PMC, not MEDLINE)",
    listed_not_indexed: "Listed, not currently indexed",
    not_found: "Not found",
    manual: "Manual check required",
    unknown: "Not checked",
  };

  const RISK_SCORES = { low: 1.0, moderate: 0.55, high: 0.0 };
  const FREE_EMAIL_DOMAINS = ["gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com", "protonmail.com"];
  const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
  const VERIFIED_STATUSES = new Set(["verified", "verified_esci", "verified_pmc"]);
  const NEGATIVE_STATUSES = new Set(["not_found", "listed_not_indexed"]);

  // ---------------------------------------------------------------------------
  // Text utilities (mirrors findme/textutil.py)
  // ---------------------------------------------------------------------------
  const EN_STOPWORDS = new Set(("a an and are as at be been being between by can could did do does doing for from had has have having he her here hers herself him himself his how i if in into is it its itself just may me might more most must my myself no nor not of off on once only or other our ours ourselves out over own same she should so some such than that the their theirs them themselves then there these they this those through to too under until up very was we were what when where which while who whom why will with would you your yours yourself yourselves based study paper article research results conclusion background objective objectives method methods methodology aim aims using used use also however therefore within across among during after before both each new one two three four five analysis analytical data approach finding findings significant associated association purpose").split(/\s+/));
  const FR_STOPWORDS = new Set(("le la les un une des de du dans et en sur pour par avec sans au aux ce cet cette ces est sont été être qui que quoi dont où mais ou donc or ni car ne pas plus moins se sa son ses leur leurs nous vous ils elles entre comme tout tous toute toutes étude recherche").split(/\s+/));
  const AR_STOPWORDS = new Set(("في من إلى الى على عن مع هذا هذه ذلك تلك التي الذي الذين اللاتي كما أن إن كان كانت يكون هو هي هم هن نحن أنا أنت قد لقد لا لم لن ما ماذا حيث بين بعد قبل عند كل بعض غير أو او ثم حتى إذا اذا إذ لدى وفق خلال حول ضد دون سوى نحو منذ أي اي فيه فيها عليه عليها إليه إليها منه منها له لها بها به و ف ب ل ك دراسة البحث بحث مقال مقالة نتائج النتائج الهدف أهداف منهج منهجية المنهج المقدمة الخاتمة").split(/\s+/));
  const STOPWORDS = new Set([...EN_STOPWORDS, ...FR_STOPWORDS, ...AR_STOPWORDS]);

  const ARABIC_DIACRITICS_RE = /[\u0617-\u061A\u064B-\u0652\u0670\u06D6-\u06ED]/g;
  const TOKEN_RE = /[A-Za-zÀ-ÖØ-öø-ÿ\u0600-\u06FF]+|\d+/g;

  function roundTo(value, digits) {
    // Match Python's round-half-to-even behavior on decimal boundaries.
    const factor = Math.pow(10, digits);
    const scaled = Number(value) * factor;
    const lower = Math.floor(scaled);
    const frac = scaled - lower;
    if (Math.abs(frac - 0.5) < 1e-9) {
      return (lower % 2 === 0 ? lower : lower + 1) / factor;
    }
    return Math.round(scaled) / factor;
  }
  function round1(value) { return roundTo(value, 1); }

  function normalizeText(text) {
    if (!text) return "";
    let out = String(text).normalize("NFKC");
    out = out.replace(ARABIC_DIACRITICS_RE, "");
    out = out.replace(/أ|إ|آ/g, "ا");
    out = out.replace(/ى/g, "ي").replace(/ؤ/g, "و").replace(/ئ/g, "ي").replace(/ة/g, "ه");
    return out.toLowerCase();
  }

  function tokenize(text, keepStopwords) {
    const tokens = normalizeText(text).match(TOKEN_RE) || [];
    const filtered = tokens.filter((t) => t.length > 1 || /^\d+$/.test(t));
    if (keepStopwords) return filtered;
    return filtered.filter((t) => !STOPWORDS.has(t));
  }

  function extractTerms(text, topN) {
    topN = topN || 12;
    const tokens = tokenize(text);
    if (!tokens.length) return [];
    const counts = new Map();
    const bump = (key) => counts.set(key, (counts.get(key) || 0) + 1);
    tokens.forEach(bump);
    for (let i = 0; i < tokens.length - 1; i++) bump(`${tokens[i]} ${tokens[i + 1]}`);
    const ranked = Array.from(counts.entries()).sort((a, b) => {
      const scoreA = a[1] * (a[0].includes(" ") ? 1.6 : 1.0);
      const scoreB = b[1] * (b[0].includes(" ") ? 1.6 : 1.0);
      if (scoreB !== scoreA) return scoreB - scoreA;
      return b[0].length - a[0].length;
    });
    const result = [];
    for (const [term, count] of ranked) {
      if (count < 2 && result.length >= Math.max(4, Math.floor(topN / 2))) break;
      if (!result.includes(term)) result.push(term);
      if (result.length >= topN) break;
    }
    return result;
  }

  function features(text) {
    const tokens = tokenize(text);
    const result = tokens.slice();
    for (let i = 0; i < tokens.length - 1; i++) result.push(`${tokens[i]} ${tokens[i + 1]}`);
    return result;
  }

  function counterFrom(list) {
    const map = new Map();
    for (const item of list) map.set(item, (map.get(item) || 0) + 1);
    return map;
  }

  function tfidfCosine(query, documents) {
    const qFeats = features(query);
    const docFeats = documents.map(features);
    if (!qFeats.length || !docFeats.length) return documents.map(() => 0.0);

    const df = new Map();
    for (const feats of docFeats) {
      for (const term of new Set(feats)) df.set(term, (df.get(term) || 0) + 1);
    }
    const nDocs = documents.length + 1;
    const idf = new Map();
    for (const [term, count] of df.entries()) {
      idf.set(term, Math.log((nDocs + 1) / (count + 1)) + 1.0);
    }
    const fallbackIdf = Math.log(nDocs + 1) + 1.0;
    const vectorize = (feats) => {
      const counts = counterFrom(feats);
      const vec = new Map();
      for (const [term, count] of counts.entries()) {
        vec.set(term, (1.0 + Math.log(count)) * (idf.has(term) ? idf.get(term) : fallbackIdf));
      }
      return vec;
    };
    const qVec = vectorize(qFeats);
    let qSq = 0.0;
    for (const v of qVec.values()) qSq += v * v;
    const qNorm = Math.sqrt(qSq) || 1.0;
    const sims = [];
    for (const feats of docFeats) {
      const dVec = vectorize(feats);
      let dSq = 0.0;
      let dot = 0.0;
      for (const [term, v] of dVec.entries()) {
        dSq += v * v;
        if (qVec.has(term)) dot += qVec.get(term) * v;
      }
      const dNorm = Math.sqrt(dSq) || 1.0;
      sims.push(dot / (qNorm * dNorm));
    }
    return sims;
  }

  function overlapTerms(queryTerms, referenceText, limit) {
    limit = limit || 10;
    const ref = normalizeText(referenceText);
    const refTokens = new Set(tokenize(referenceText, true));
    const hits = [];
    for (const term of queryTerms) {
      const norm = normalizeText(term);
      if (!norm) continue;
      if (norm.includes(" ")) {
        if (ref.includes(norm)) hits.push(term);
      } else if (refTokens.has(norm)) {
        hits.push(term);
      }
      if (hits.length >= limit) break;
    }
    return hits;
  }

  function slugify(text, maxLen) {
    maxLen = maxLen || 60;
    let out = normalizeText(text);
    out = out.replace(/[^a-z0-9\u0600-\u06FF]+/g, "-").replace(/^-+|-+$/g, "");
    if (!out) return "manuscript";
    out = out.slice(0, maxLen).replace(/-+$/g, "");
    return out || "manuscript";
  }

  function truncate(text, limit) {
    const value = String(text || "").replace(/\s+/g, " ").trim();
    if (value.length <= limit) return value;
    return value.slice(0, limit - 1).replace(/\s+$/g, "") + "…";
  }

  function normalizeIssnDigits(issn) {
    return String(issn || "").toUpperCase().split("").filter((ch) => /\d/.test(ch) || ch === "X").join("");
  }

  function validateIssn(issn) {
    const digits = normalizeIssnDigits(issn);
    if (digits.length !== 8) return false;
    let total = 0;
    for (let i = 0; i < 7; i++) total += Number(digits[i]) * (8 - i);
    const remainder = total % 11;
    const check = (11 - remainder) % 11;
    const expected = check === 10 ? "X" : String(check);
    return expected === digits[7];
  }

  function todayIso() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function makeGeneratedAt() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  // ---------------------------------------------------------------------------
  // Models & catalog (mirrors findme/models.py + catalog.py)
  // ---------------------------------------------------------------------------
  function parseKeywords(value) {
    if (Array.isArray(value)) return value.map((v) => String(v).trim()).filter(Boolean);
    if (!value) return [];
    return String(value).replace(/;/g, ",").split(",").map((v) => v.trim()).filter(Boolean);
  }

  function makeManuscript(input) {
    const data = input || {};
    return {
      title: String(data.title || "").trim(),
      abstract: String(data.abstract || "").trim(),
      author: String(data.author || "").trim(),
      field: String(data.field || "").trim(),
      keywords: parseKeywords(data.keywords),
      language: String(data.language || "en").trim() || "en",
      notes: String(data.notes || "").trim(),
      filename: String(data.filename || "").trim(),
    };
  }

  function manuscriptFullText(m) {
    return [m.title, m.abstract, m.field, (m.keywords || []).join(" ")].filter(Boolean).join(" ");
  }

  function makeSettings(input) {
    const data = input || {};
    const base = {
      max_journals: 4,
      apc_budget_usd: 2500.0,
      weights: Object.assign({}, WEIGHT_PRESETS.balanced),
      required_indexing: [],
      strict_indexing: false,
      live: true,
      verify_indexing: true,
      scan_websites: true,
      exclude_high_risk: true,
      candidate_pool: 12,
      min_scope_score: 10.0,
      metrics_overrides: {},
    };
    if (data.weights && Object.keys(data.weights).length) base.weights = Object.assign({}, data.weights);
    const settings = Object.assign(base, data);
    settings.max_journals = Math.max(1, parseInt(settings.max_journals, 10) || 4);
    settings.apc_budget_usd = Number(settings.apc_budget_usd) || 0;
    settings.candidate_pool = Math.max(1, parseInt(settings.candidate_pool, 10) || 12);
    settings.min_scope_score = Number(settings.min_scope_score ?? 10);
    settings.required_indexing = Array.isArray(settings.required_indexing) ? settings.required_indexing.slice() : [];
    settings.metrics_overrides = settings.metrics_overrides || {};
    const total = Object.values(settings.weights).reduce((a, b) => a + Number(b || 0), 0);
    if (total > 0) {
      const normalized = {};
      Object.entries(settings.weights).forEach(([k, v]) => { normalized[k] = Number(v) / total; });
      settings.weights = normalized;
    }
    return settings;
  }

  function defaultCandidate(partial) {
    const base = {
      key: "", name: "", issn: "", eissn: "", publisher: "", homepage: "", scope: "",
      subjects: [], keywords: [], languages: [], apc_usd: null, apc_note: "", is_oa: null,
      metrics: {}, indexing: {}, acceptance_rate: "Not published", review_time: "Not published",
      review_days: null, source: "openalex", openalex_id: "", evidence_titles: [], topics: [],
      match_count: 0, scope_score: 0.0, scope_terms: [], scope_rationale: "", fit_score: 0.0,
      score_parts: {}, risk: {}, language_fit: 0.6, warnings: [], links: {}, last_verified: "", extra: {},
    };
    return Object.assign(base, partial || {});
  }

  function candidateIssns(candidate) {
    const values = [candidate.issn, candidate.eissn];
    return Array.from(new Set(values.filter(Boolean)));
  }

  function displayIssn(candidate) {
    if (candidate.issn && candidate.eissn && candidate.issn !== candidate.eissn) {
      return `${candidate.issn} (print); ${candidate.eissn} (online)`;
    }
    return candidate.issn || candidate.eissn || "ISSN not available";
  }

  function primaryIssn(candidate) {
    return candidate.issn || candidate.eissn || "";
  }

  function fitOutOfFive(candidate) {
    return round1((Number(candidate.fit_score) || 0) / 20.0);
  }

  function normaliseIndexing(raw) {
    const result = {};
    for (const db of ["pubmed", "scopus", "wos", "doaj", "openalex"]) {
      const entry = raw ? raw[db] : null;
      if (typeof entry === "string") {
        result[db] = { status: entry, evidence: "", url: "", checked_at: "" };
      } else if (entry && typeof entry === "object") {
        result[db] = {
          status: String(entry.status ?? "unknown"),
          evidence: String(entry.evidence ?? ""),
          url: String(entry.url ?? ""),
          checked_at: String(entry.checked_at ?? ""),
        };
      } else {
        result[db] = { status: "unknown", evidence: "", url: "", checked_at: "" };
      }
    }
    return result;
  }

  function loadSeedJournals(payload) {
    const journals = [];
    if (!payload || !Array.isArray(payload.journals)) return journals;
    for (const item of payload.journals) {
      const links = Object.assign({}, item.links || {});
      const cand = defaultCandidate({
        key: item.key || normalizeText(item.name || "").replace(/ /g, "-"),
        name: item.name || "",
        issn: item.issn || "",
        eissn: item.eissn || "",
        publisher: item.publisher || "",
        homepage: item.homepage || "",
        scope: item.scope || "",
        subjects: (item.subjects || []).slice(),
        keywords: (item.keywords || []).slice(),
        languages: (item.languages || []).slice(),
        apc_usd: item.apc_usd === undefined ? null : item.apc_usd,
        apc_note: item.apc_note || "",
        is_oa: item.is_oa === undefined ? null : item.is_oa,
        metrics: Object.assign({}, item.metrics || {}),
        indexing: normaliseIndexing(item.indexing),
        acceptance_rate: item.acceptance_rate || "Not published",
        review_time: item.review_time || "Not published",
        review_days: item.review_days ?? null,
        source: "seed",
        links,
        last_verified: item.last_verified || "",
      });
      const primary = primaryIssn(cand);
      if (!cand.links.scopus) cand.links.scopus = `https://www.scopus.com/sources.uri?issn=${primary}`;
      if (!cand.links.wos) cand.links.wos = `https://mjl.clarivate.com/search-results?issn=${primary}`;
      if (!cand.links.nlm) cand.links.nlm = `https://www.ncbi.nlm.nih.gov/nlmcatalog/?term=${primary}`;
      journals.push(cand);
    }
    return journals;
  }

  // Robust CSV parser (quoted fields, embedded commas/newlines, BOM).
  function parseCsv(text) {
    const src = String(text || "").replace(/^\uFEFF/, "");
    const rows = [];
    let row = [];
    let field = "";
    let inQuotes = false;
    for (let i = 0; i < src.length; i++) {
      const ch = src[i];
      if (inQuotes) {
        if (ch === '"') {
          if (src[i + 1] === '"') { field += '"'; i++; }
          else inQuotes = false;
        } else {
          field += ch;
        }
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === ",") {
        row.push(field); field = "";
      } else if (ch === "\n") {
        row.push(field); rows.push(row); row = []; field = "";
      } else if (ch === "\r") {
        if (src[i + 1] === "\n") { i++; }
        row.push(field); rows.push(row); row = []; field = "";
      } else {
        field += ch;
      }
    }
    if (field.length || row.length) { row.push(field); rows.push(row); }
    const headerRow = rows.shift() || [];
    const headers = headerRow.map((h) => String(h).trim().toLowerCase());
    const objects = rows
      .filter((r) => r.some((v) => String(v).trim() !== ""))
      .map((r) => {
        const obj = {};
        headers.forEach((h, idx) => { if (h) obj[h] = String(r[idx] ?? "").trim(); });
        return obj;
      });
    return { headers, rows: objects };
  }

  function loadOverridesCsv(text) {
    const { rows } = parseCsv(text);
    const overrides = {};
    for (const row of rows) {
      const issn = normalizeIssnDigits(row.issn || "");
      if (!issn) continue;
      const cleaned = {};
      for (const rawKey of Object.keys(row)) {
        const key = rawKey.trim().toLowerCase();
        const value = String(row[rawKey] ?? "").trim();
        if (!value || key === "issn") continue;
        if (["jif", "citescore", "sjr", "apc_usd"].includes(key)) {
          const num = Number(value);
          cleaned[key] = Number.isFinite(num) ? num : value;
        } else if (key === "review_days") {
          const num = parseInt(Number(value), 10);
          if (Number.isFinite(num)) cleaned[key] = num;
        } else if (["pubmed", "scopus", "wos", "doaj"].includes(key)) {
          if (!cleaned.indexing) cleaned.indexing = {};
          cleaned.indexing[key] = { status: value, evidence: "User-supplied override (verify source).", url: "" };
        } else {
          cleaned[key] = value;
        }
      }
      overrides[issn] = cleaned;
    }
    return overrides;
  }

  function applyOverrides(candidates, overrides) {
    if (!overrides || !Object.keys(overrides).length) return;
    const normalised = {};
    for (const [key, value] of Object.entries(overrides)) normalised[normalizeIssnDigits(key)] = value;
    for (const candidate of candidates) {
      const matched = {};
      for (const issn of candidateIssns(candidate)) {
        const norm = normalizeIssnDigits(issn);
        if (norm && normalised[norm]) Object.assign(matched, normalised[norm]);
      }
      if (!Object.keys(matched).length) continue;
      for (const [key, value] of Object.entries(matched)) {
        if (key === "indexing") {
          for (const [db, entry] of Object.entries(value)) {
            candidate.indexing[db] = Object.assign({}, entry);
          }
        } else if (["scopus_quartiles", "citescore_quartile"].includes(key)) {
          candidate.metrics.scopus_quartiles = value;
        } else if (["jif", "citescore", "sjr", "jcr_quartile", "citescore_year"].includes(key)) {
          candidate.metrics[key] = value;
        } else if (["apc_usd", "acceptance_rate", "review_time", "review_days"].includes(key)) {
          candidate[key] = value;
        } else if (key === "languages") {
          if (typeof value === "string") {
            candidate.languages = value.split(";").map((v) => v.trim()).filter(Boolean);
          }
        } else {
          candidate.extra[`override_${key}`] = value;
        }
      }
      candidate.extra.has_user_overrides = true;
    }
  }

  function loadManuscriptsFromText(text, filename) {
    const name = String(filename || "").toLowerCase();
    const stripped = String(text || "").replace(/^\uFEFF/, "").trimStart();
    let items;
    if (name.endsWith(".json") || stripped.startsWith("[") || stripped.startsWith("{")) {
      const payload = JSON.parse(String(text || "").replace(/^\uFEFF/, ""));
      if (payload && typeof payload === "object" && !Array.isArray(payload) && Array.isArray(payload.manuscripts)) {
        items = payload.manuscripts;
      } else if (payload && typeof payload === "object" && !Array.isArray(payload) && "title" in payload) {
        items = [payload];
      } else if (Array.isArray(payload)) {
        items = payload;
      } else {
        throw new Error("JSON must be a list of manuscripts or {'manuscripts': [...]}");
      }
    } else {
      const { rows } = parseCsv(text);
      items = [];
      for (const row of rows) {
        if (!row.title && !row.abstract) continue;
        items.push(row);
      }
    }
    const manuscripts = [];
    let idx = 0;
    for (const item of items) {
      if (!item || typeof item !== "object") continue;
      idx += 1;
      const clean = {};
      for (const [k, v] of Object.entries(item)) clean[String(k).trim().toLowerCase()] = v;
      const manuscript = makeManuscript({
        title: clean.title ?? "",
        abstract: clean.abstract ?? "",
        author: clean.author ?? "",
        field: clean.field ?? "",
        keywords: parseKeywords(clean.keywords),
        language: clean.language || "en",
        notes: clean.notes ?? "",
        filename: clean.filename || `paper_${idx}`,
      });
      if (manuscript.title && manuscript.abstract) manuscripts.push(manuscript);
    }
    if (!manuscripts.length) {
      throw new Error("No valid manuscripts found (each needs a non-empty title and abstract).");
    }
    return manuscripts;
  }

  // ---------------------------------------------------------------------------
  // Matching & scoring (mirrors findme/matching.py)
  // ---------------------------------------------------------------------------
  function buildJournalDocument(candidate) {
    const parts = [
      candidate.name,
      candidate.scope,
      (candidate.subjects || []).join(" "),
      (candidate.keywords || []).join(" "),
      (candidate.topics || []).join(" "),
      (candidate.evidence_titles || []).join(" "),
    ];
    return parts.filter(Boolean).join("\n");
  }

  function queryTerms(manuscript) {
    const terms = [];
    const seen = new Set();
    const candidates = [...(manuscript.keywords || []), ...extractTerms(manuscriptFullText(manuscript), 14)];
    for (const raw of candidates) {
      const term = String(raw || "").trim();
      if (term && !seen.has(term.toLowerCase())) {
        seen.add(term.toLowerCase());
        terms.push(term);
      }
    }
    return terms.slice(0, 18);
  }

  function computeScopeScores(manuscript, candidates) {
    if (!candidates.length) return;
    const query = manuscriptFullText(manuscript);
    const docs = candidates.map(buildJournalDocument);
    const sims = tfidfCosine(query, docs);
    let maxSim = sims.length ? Math.max(...sims) : 0.0;
    if (!maxSim) maxSim = 1.0;

    const terms = queryTerms(manuscript);
    const maxCount = Math.max(0, ...candidates.map((c) => Number(c.match_count) || 0));
    const liveEvidence = maxCount > 0;

    candidates.forEach((candidate, idx) => {
      const sim = sims[idx] || 0;
      const doc = buildJournalDocument(candidate);
      const hits = overlapTerms(terms, doc, 10);
      const keywordNorm = terms.length ? Math.min(1.0, hits.length / Math.max(1, Math.min(8, terms.length))) : 0.0;
      const semNorm = maxSim ? Math.min(1.0, sim / maxSim) : 0.0;
      let raw;
      if (liveEvidence && maxCount > 1) {
        const venueNorm = Math.min(1.0, Math.max(0.0, ((Number(candidate.match_count) || 0) - 1) / (maxCount - 1)));
        raw = 0.65 * semNorm + 0.25 * venueNorm + 0.10 * keywordNorm;
      } else {
        raw = 0.80 * semNorm + 0.20 * keywordNorm;
      }
      candidate.scope_score = round1(100.0 * Math.max(0.0, Math.min(1.0, raw)));
      candidate.scope_terms = hits;

      const bits = [];
      if (hits.length) {
        bits.push("Top overlapping terms: " + hits.slice(0, 8).join(", ") + ".");
      } else if (candidate.scope) {
        bits.push("No strong keyword overlap; scope assessed from the journal description and topics.");
      }
      if (candidate.evidence_titles && candidate.evidence_titles.length) {
        const shown = candidate.evidence_titles.slice(0, 3).map((t) => truncate(t, 110)).join("”; “");
        bits.push(`Related recent articles indexed in OpenAlex include: “${shown}”.`);
      }
      if (candidate.topics && candidate.topics.length) {
        bits.push("OpenAlex topics: " + candidate.topics.slice(0, 5).join("; ") + ".");
      }
      if (!candidate.scope && candidate.subjects && candidate.subjects.length) {
        bits.push("Subject areas: " + candidate.subjects.slice(0, 4).join("; ") + ".");
      }
      candidate.scope_rationale = bits.join(" ");
    });
  }

  function indexingScore(candidate) {
    const weights = { pubmed: 0.30, scopus: 0.25, wos: 0.25, doaj: 0.10, openalex: 0.10 };
    const statusValues = {
      verified: 1.0, verified_esci: 0.9, verified_pmc: 0.75, listed_not_indexed: 0.25,
      not_found: 0.0, manual: 0.25, unknown: 0.25, "": 0.25,
    };
    let total = 0.0;
    for (const [db, weight] of Object.entries(weights)) {
      const status = (candidate.indexing[db] || {}).status ?? "unknown";
      total += weight * (statusValues[status] ?? 0.25);
    }
    return round1(100.0 * total);
  }

  function costScore(candidate, budgetUsd) {
    const apc = candidate.apc_usd;
    if (apc === null || apc === undefined) return 0.5;
    if (Number(apc) <= 0) return 1.0;
    const budget = Number(budgetUsd || 0.0);
    if (budget <= 0) return 0.05;
    return roundTo(Math.max(0.05, 1.0 - 0.9 * Math.min(1.0, Number(apc) / budget)), 3);
  }

  function speedScore(candidate) {
    const days = candidate.review_days;
    if (typeof days !== "number" || !Number.isFinite(days) || days <= 0) return 0.5;
    return roundTo(Math.max(0.10, Math.min(1.0, 1.0 - (days - 30.0) / 365.0)), 3);
  }

  function languageScore(manuscript, candidate) {
    const langCode = String(manuscript.language || "").trim().toLowerCase();
    if (["auto", "other", ""].includes(langCode)) return 0.75;
    const wanted = (LANGUAGE_NAMES[langCode] || langCode).toLowerCase();
    const journalLangs = (candidate.languages || []).map((l) => String(l || "").trim().toLowerCase()).filter(Boolean);
    if (!journalLangs.length) return 0.55;
    if (journalLangs.includes(wanted) || journalLangs.includes(langCode)) return 1.0;
    const journalCodes = new Set(journalLangs.map((l) => NAME_TO_LANGUAGE_CODE[l] || l));
    if (journalCodes.has(langCode)) return 1.0;
    if (journalLangs.includes("english") || journalCodes.has("en")) return 0.35;
    return 0.25;
  }

  function requiredIndexingOk(candidate, settings) {
    const warnings = [];
    for (const db of settings.required_indexing || []) {
      const status = (candidate.indexing[db] || {}).status ?? "unknown";
      const okStatuses = db === "wos" ? new Set(["verified", "verified_esci"]) : new Set(["verified"]);
      if (okStatuses.has(status)) continue;
      if (NEGATIVE_STATUSES.has(status) || settings.strict_indexing) return { ok: false, warnings };
      warnings.push(`Required index not automatically verified: ${db.toUpperCase()} (${statusLabel(status)}). Confirm manually.`);
    }
    return { ok: true, warnings };
  }

  function scoreAndRank(manuscript, candidates, settings) {
    if (!candidates.length) return { kept: [], excluded: [] };
    computeScopeScores(manuscript, candidates);
    const weights = settings.weights;
    const kept = [];
    const excluded = [];
    const autoPrefixes = [
      "Required index not automatically verified",
      "Excluded automatically because",
      "Excluded because a required",
      "Excluded: scope fit",
    ];
    for (const cand of candidates) {
      cand.warnings = (cand.warnings || []).filter((w) => !autoPrefixes.some((p) => w.startsWith(p)));
      if (cand.scope_score < settings.min_scope_score) {
        cand.warnings.push("Excluded: scope fit below the minimum threshold (no meaningful overlap with the manuscript).");
        excluded.push(cand);
        continue;
      }
      const risk = (cand.risk || {}).risk || "moderate";
      const req = requiredIndexingOk(cand, settings);
      cand.warnings.push(...req.warnings);

      const langFit = languageScore(manuscript, cand);
      const parts = {
        scope: cand.scope_score,
        indexing: indexingScore(cand),
        cost: 100.0 * costScore(cand, settings.apc_budget_usd),
        speed: 100.0 * speedScore(cand),
        transparency: 100.0 * (RISK_SCORES[risk] ?? 0.55),
        language: 100.0 * langFit,
      };
      cand.score_parts = {};
      for (const [k, v] of Object.entries(parts)) cand.score_parts[k] = round1(v);
      cand.language_fit = langFit;
      const totalWeight = Object.values(weights).reduce((a, b) => a + b, 0) || 1.0;
      cand.fit_score = round1(Object.keys(parts).reduce((sum, key) => sum + (weights[key] || 0) * parts[key], 0) / totalWeight);

      if (settings.exclude_high_risk && risk === "high") {
        cand.warnings.push("Excluded automatically because the predatory-risk screen returned high risk.");
        excluded.push(cand);
      } else if (!req.ok) {
        cand.warnings.push("Excluded because a required indexing check failed.");
        excluded.push(cand);
      } else {
        kept.push(cand);
      }
    }
    kept.sort((a, b) => {
      if (b.fit_score !== a.fit_score) return b.fit_score - a.fit_score;
      if (b.scope_score !== a.scope_score) return b.scope_score - a.scope_score;
      return (b.score_parts.indexing || 0) - (a.score_parts.indexing || 0);
    });
    return { kept, excluded };
  }

  function metricSummary(candidate) {
    const m = candidate.metrics || {};
    const bits = [];
    if (m.jif !== null && m.jif !== undefined && m.jif !== "") {
      const q = m.jcr_quartile ? ` / ${m.jcr_quartile}` : "";
      bits.push(`JIF ${m.jif}${q}`);
    }
    if (m.citescore !== null && m.citescore !== undefined && m.citescore !== "") bits.push(`CiteScore ${m.citescore}`);
    if (m.sjr !== null && m.sjr !== undefined && m.sjr !== "") bits.push(`SJR ${m.sjr}`);
    if (m.two_year_citedness !== null && m.two_year_citedness !== undefined && m.two_year_citedness !== "") {
      bits.push(`2-yr citedness ${roundTo(Number(m.two_year_citedness), 2)}`);
    }
    if (m.h_index !== null && m.h_index !== undefined && m.h_index !== "") bits.push(`H-index ${m.h_index}`);
    return bits.length ? bits.join("; ") : "No citation metrics available — verify in JCR/Scopus";
  }

  function quartileSummary(candidate) {
    const m = candidate.metrics || {};
    if (m.scopus_quartiles) return String(m.scopus_quartiles);
    if (m.jcr_quartile) return String(m.jcr_quartile);
    return "Quartile not available from free APIs — verify in JCR/Scopus";
  }

  function statusLabel(status) {
    return STATUS_LABELS[status] || String(status || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function indexingSummary(candidate) {
    const idx = candidate.indexing || {};
    const parts = [];
    const wosStatus = (idx.wos || {}).status;
    if (wosStatus === "verified_esci") parts.push("WoS ESCI");
    else if (wosStatus === "verified") parts.push("WoS");
    const pubmedStatus = (idx.pubmed || {}).status;
    if (pubmedStatus === "verified") parts.push("PubMed/MEDLINE");
    else if (pubmedStatus === "verified_pmc") parts.push("PubMed/PMC");
    else if (pubmedStatus === "listed_not_indexed") parts.push("NLM-listed only (not MEDLINE)");
    const scopusStatus = (idx.scopus || {}).status;
    if (scopusStatus === "verified") parts.push("Scopus");
    else if (scopusStatus === "manual") parts.push("Scopus: verify");
    if ((idx.doaj || {}).status === "verified") parts.push("DOAJ");
    if (!parts.length) return "No major index verified — check manually";
    return parts.join("; ");
  }

  function unverifiedDatabases(candidate) {
    const missing = [];
    const pairs = [
      ["pubmed", "PubMed/MEDLINE"], ["scopus", "Scopus"], ["wos", "Web of Science"], ["doaj", "DOAJ"],
    ];
    for (const [db, label] of pairs) {
      const status = (candidate.indexing[db] || {}).status;
      if (["unknown", "manual", "", undefined, null].includes(status)) missing.push(label);
    }
    return missing;
  }

  function fmtApc(apc) {
    if (apc === null || apc === undefined) return "Verify";
    if (Number(apc) <= 0) return "USD 0";
    return `USD ${Math.round(Number(apc)).toLocaleString("en-US")}`;
  }

  function resultToRow(result) {
    return result.journals.map((cand, index) => ({
      Rank: index + 1,
      Journal: cand.name,
      ISSN: displayIssn(cand),
      "Fit /5": fitOutOfFive(cand),
      "Fit /100": cand.fit_score,
      "Scope /100": cand.score_parts.scope || 0,
      "Indexing /100": cand.score_parts.indexing || 0,
      "APC (USD)": cand.apc_usd !== null && cand.apc_usd !== undefined ? cand.apc_usd : "Verify",
      Indexing: indexingSummary(cand),
      Metrics: metricSummary(cand),
      Quartile: quartileSummary(cand),
      "Predatory screen": riskLabel((cand.risk || {}).risk || "moderate"),
      Homepage: cand.homepage || "",
    }));
  }

  // ---------------------------------------------------------------------------
  // Indexing + predatory checks (mirrors findme/checks/*.py)
  // ---------------------------------------------------------------------------
  function ensureLinks(candidate) {
    const primary = primaryIssn(candidate);
    if (primary) {
      if (!candidate.links.scopus) candidate.links.scopus = `https://www.scopus.com/sources.uri?issn=${primary}`;
      if (!candidate.links.wos) candidate.links.wos = `https://mjl.clarivate.com/search-results?issn=${primary}`;
      if (!candidate.links.nlm) candidate.links.nlm = `https://www.ncbi.nlm.nih.gov/nlmcatalog/?term=${primary}`;
      if (!candidate.links.doaj) candidate.links.doaj = `https://doaj.org/search/journals?source=%7B%22query%22%3A%7B%22query_string%22%3A%7B%22query%22%3A%22${primary}%22%7D%7D%7D`;
    }
  }

  function scanTextForRedFlags(text) {
    const lower = String(text || "").replace(/\s+/g, " ").trim().toLowerCase();
    const flags = [];
    const warnings = [];
    const positives = [];
    for (const phrase of RED_FLAG_PHRASES) {
      if (lower.includes(phrase)) flags.push(`Website contains the phrase “${phrase}”.`);
    }
    if (lower.includes("impact factor")) {
      warnings.push("Website mentions an impact factor; confirm the exact value in Clarivate JCR — do not trust a site-only metric.");
    }
    if (lower.includes("indexed in pubmed") || lower.includes("pubmed indexed")) {
      positives.push("Website claims PubMed indexing; verify independently in NLM Catalog.");
    }
    if (lower.includes("scopus")) {
      positives.push("Website mentions Scopus; verify active coverage in Scopus Sources.");
    }
    if (lower.includes("editorial board")) {
      positives.push("Editorial board information is present on the page.");
    } else {
      warnings.push("No “editorial board” mention found on the page; check that named editors and affiliations are real.");
    }
    if (lower.includes("peer review") || lower.includes("peer-reviewed")) {
      positives.push("Peer-review information is present on the page.");
    } else {
      warnings.push("No peer-review statement found on the page.");
    }
    if (lower.includes("aims and scope") || lower.includes("aims & scope") || lower.includes("scope")) {
      positives.push("Aims/scope information is present on the page.");
    }
    const emails = lower.match(EMAIL_RE) || [];
    const freeEmails = Array.from(new Set(emails.filter((e) => FREE_EMAIL_DOMAINS.includes(e.split("@").pop()))));
    if (freeEmails.length) {
      warnings.push(`Free-provider contact email detected (${freeEmails.slice(0, 3).join(", ")}); legitimate journals normally use an institutional domain.`);
    }
    return { flags, warnings, positives, emails: emails.slice(0, 8) };
  }

  function computeRisk(flags, warnings, positives) {
    if (flags.length) return "high";
    let score = 0.0;
    const low = positives.join(" ").toLowerCase();
    if (low.includes("pubmed/medline") || low.includes("medline (status y)") || low.includes("indexed in pubmed/medline")) score += 2.0;
    if (low.includes("scopus")) score += 1.5;
    if (low.includes("web of science") || low.includes("wos")) score += 1.5;
    if (low.includes("doaj")) score += 1.0;
    if (low.includes("openalex") || low.includes("core")) score += 0.5;
    if (low.includes("issn")) score += 0.3;
    if (low.includes("homepage")) score += 0.2;
    if (warnings.length >= 4) score -= 1.0;
    if (score >= 2.5) return "low";
    if (score >= 0.8) return "moderate";
    return "moderate";
  }

  function metadataScreen(candidate) {
    const flags = [];
    const warnings = [];
    const positives = [];
    const extra = candidate.extra || {};
    if (extra.is_suspected_hijacked) flags.push("OpenAlex flags this source as suspected hijacked.");
    if (extra.is_in_doaj) positives.push("DOAJ: listed (editorial transparency evidence).");
    const idx = candidate.indexing || {};
    if ((idx.pubmed || {}).status === "verified") positives.push("PubMed/MEDLINE: verified in NLM Catalog (current indexing status Y).");
    else if ((idx.pubmed || {}).status === "verified_pmc") positives.push("PubMed/PMC: curated evidence (not MEDLINE).");
    if ((idx.scopus || {}).status === "verified") positives.push("Scopus: verified active coverage.");
    else if ((idx.scopus || {}).status === "manual") warnings.push("Scopus: not verified automatically (no Elsevier API key configured).");
    const wosStatus = (idx.wos || {}).status;
    if (["verified", "verified_esci"].includes(wosStatus)) {
      positives.push(`Web of Science: verified (${wosStatus === "verified_esci" ? "ESCI" : "Core Collection"}).`);
    } else if (wosStatus === "manual") {
      warnings.push("Web of Science: not verified automatically; check Clarivate MJL by ISSN.");
    }
    if ((idx.doaj || {}).status === "verified" && !extra.is_in_doaj) positives.push("DOAJ: verified.");
    if (candidate.openalex_id) {
      positives.push(`OpenAlex: journal source record present (${candidate.openalex_id}).`);
      if (extra.is_core) positives.push("OpenAlex: marked as a core scholarly source.");
    } else if (candidate.source === "seed") {
      warnings.push("OpenAlex: source not matched (curated catalog entry; verify identity on the journal site).");
    } else {
      warnings.push("OpenAlex: no source record found (could not verify identity through OpenAlex).");
    }
    const issns = candidateIssns(candidate);
    if (issns.length) {
      const valid = issns.filter(validateIssn);
      if (valid.length) positives.push(`ISSN: checksum valid (${valid.join(", ")}).`);
      else warnings.push("ISSN: checksum invalid for the supplied ISSN(s).");
    } else {
      warnings.push("ISSN: missing.");
    }
    if (candidate.homepage) positives.push("Homepage: present.");
    else warnings.push("Homepage: missing.");
    const strongIndex = ["pubmed", "scopus", "wos", "doaj"].filter((db) =>
      VERIFIED_STATUSES.has((idx[db] || {}).status)
    ).length;
    if (strongIndex === 0) {
      warnings.push("No verified indexing in PubMed, Scopus, WoS or DOAJ yet — complete the manual checks before submitting or paying any fee.");
    }
    if (candidate.apc_usd === null || candidate.apc_usd === undefined) {
      warnings.push("APC: not confirmed automatically; check the journal's official fee page.");
    }
    const risk = computeRisk(flags, warnings, positives);
    return {
      risk,
      risk_score: RISK_SCORES[risk] ?? 0.5,
      flags,
      warnings,
      positives,
      website: { scanned: false, url: candidate.homepage || "", flags: [], warnings: [], positives: [], error: "" },
      manual_checks: PREDATORY_CHECKLIST,
      checked_at: todayIso(),
      disclaimer: "Automated screening is advisory. It does not prove a journal is predatory or legitimate; complete the manual checks before submitting.",
    };
  }

  async function runPredatoryCheck(candidate, opts) {
    opts = opts || {};
    const ctx = opts.ctx || {};
    const result = metadataScreen(candidate);
    if (opts.scanWebsite && candidate.homepage) {
      const web = await fetchWebsite(candidate.homepage, ctx);
      result.website = web;
      result.flags = Array.from(new Set([...result.flags, ...(web.flags || [])]));
      result.warnings = Array.from(new Set([...result.warnings, ...(web.warnings || [])]));
      result.positives = Array.from(new Set([...result.positives, ...(web.positives || [])]));
      if (result.flags.length) result.risk = "high";
      result.risk_score = RISK_SCORES[result.risk] ?? 0.5;
    }
    if (opts.today) result.checked_at = opts.today;
    return result;
  }

  function riskLabel(risk) {
    return {
      low: "Low risk (metadata checks passed)",
      moderate: "Moderate / complete manual checks",
      high: "High risk — do not submit until resolved",
    }[risk] || "Unclear";
  }

  // ---------------------------------------------------------------------------
  // Cache + HTTP helpers
  // ---------------------------------------------------------------------------
  const memoryCache = new Map();

  async function cachedJson(ctx, namespace, key, fetchFn, ttlSeconds) {
    const cacheKey = `${namespace}::${key}`;
    let store = null;
    if (ctx && ctx.cache && typeof ctx.cache.get === "function") {
      try {
        const hit = await ctx.cache.get(cacheKey);
        if (hit && hit.data !== undefined && (!hit.expiresAt || hit.expiresAt > Date.now())) return hit.data;
      } catch (_) { /* ignore storage errors */ }
      store = ctx.cache;
    } else {
      const hit = memoryCache.get(cacheKey);
      if (hit && hit.expiresAt > Date.now()) return hit.data;
    }
    const data = await fetchFn();
    const entry = { data, expiresAt: Date.now() + (ttlSeconds || 0) * 1000 };
    if (store && typeof store.set === "function") {
      try { await store.set(cacheKey, entry); } catch (_) { /* quota / privacy mode */ }
    } else if (!store) {
      memoryCache.set(cacheKey, entry);
    }
    return data;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function buildUrl(url, params) {
    if (!params) return url;
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === "") continue;
      query.set(key, String(value));
    }
    const qs = query.toString();
    return qs ? `${url}?${qs}` : url;
  }

  async function fetchJson(url, params, ctx, options) {
    ctx = ctx || {};
    options = options || {};
    const doFetch = ctx.fetchImpl || (typeof fetch !== "undefined" ? fetch.bind(globalThis) : null);
    if (!doFetch) throw new Error("fetch is not available in this environment");
    const fullUrl = buildUrl(url, params);
    const retries = options.retries ?? 2;
    const timeoutMs = (options.timeout || 35) * 1000;
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    let lastError = null;
    for (let attempt = 0; attempt <= retries; attempt++) {
      let controller = null;
      let timer = null;
      try {
        if (typeof AbortController !== "undefined") {
          controller = new AbortController();
          timer = setTimeout(() => controller.abort(), timeoutMs);
        }
        const response = await doFetch(fullUrl, {
          method: "GET",
          headers,
          signal: controller ? controller.signal : undefined,
        });
        if ([429, 500, 502, 503, 504].includes(response.status) && attempt < retries) {
          if (timer) clearTimeout(timer);
          await sleep(1500 * (attempt + 1));
          continue;
        }
        if (!response.ok) throw new Error(`HTTP ${response.status} ${response.statusText || ""}`.trim());
        if (timer) clearTimeout(timer);
        return await response.json();
      } catch (err) {
        if (timer) clearTimeout(timer);
        lastError = err;
        if (attempt < retries) await sleep(1000 * (attempt + 1));
      }
    }
    throw new Error(`HTTP request failed: ${url} (${lastError && lastError.message ? lastError.message : lastError})`);
  }

  // ---------------------------------------------------------------------------
  // Providers: OpenAlex, DOAJ, NCBI NLM, Elsevier (browser fetch; CORS-friendly)
  // ---------------------------------------------------------------------------
  function shortId(value) {
    if (!value) return "";
    return String(value).replace(/\/+$/g, "").split("/").pop();
  }

  function openalexRequest(endpoint, params, ctx) {
    ctx = ctx || {};
    const p = Object.assign({}, params);
    if (ctx.openalexKey) p.api_key = ctx.openalexKey;
    if (ctx.contactEmail) p.mailto = ctx.contactEmail;
    const url = `https://api.openalex.org/${String(endpoint).replace(/^\/+/, "")}`;
    const key = buildUrl(url, p);
    return cachedJson(ctx, "openalex", key, () => fetchJson(url, p, ctx, { timeout: 35 }), 7 * 24 * 3600);
  }

  function countTokens(tokens) {
    const map = new Map();
    for (const t of tokens) map.set(t, (map.get(t) || 0) + 1);
    return map;
  }
  function mostCommon(map, n) {
    return Array.from(map.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, n)
      .map(([k]) => k);
  }

  function buildSearchQueries(title, abstract, keywords) {
    const titleTokens = tokenize(title).filter((t) => !/^\d+$/.test(t) && t.length >= 3);
    const kwTokens = tokenize((keywords || []).join(" ")).filter((t) => !/^\d+$/.test(t) && t.length >= 3);
    const abstractCounts = countTokens(tokenize(abstract).filter((t) => !/^\d+$/.test(t) && t.length >= 3));
    const abstractTop = mostCommon(abstractCounts, 12);
    const variants = [];
    const titleUnique = Array.from(new Set(titleTokens));
    if (titleUnique.length) variants.push(titleUnique.slice(0, 4).join(" "));
    if (titleUnique.length > 4) variants.push(titleUnique.slice(0, 3).join(" "));
    if (kwTokens.length) variants.push(Array.from(new Set(kwTokens)).slice(0, 3).join(" "));
    if (abstractTop.length) {
      variants.push(abstractTop.slice(0, 4).join(" "));
      variants.push(abstractTop.slice(0, 3).join(" "));
    }
    const clean = [];
    for (let item of variants) {
      item = item.replace(/\s+/g, " ").trim();
      if (item && !clean.includes(item) && item.split(" ").length >= 2) clean.push(item);
    }
    return clean.slice(0, 5);
  }

  async function searchOne(query, years, perPage, ctx) {
    const fromDate = `${new Date().getFullYear() - years}-01-01`;
    const params = {
      search: query.slice(0, 520),
      filter: `primary_location.source.type:journal,type:article,from_publication_date:${fromDate}`,
      "per-page": perPage,
      select: "id,title,publication_year,language,primary_location,doi",
    };
    const payload = await openalexRequest("works", params, ctx);
    const venues = new Map();
    const results = payload && Array.isArray(payload.results) ? payload.results : [];
    results.forEach((work, rank) => {
      const source = (work.primary_location || {}).source || {};
      if (!source || source.type !== "journal") return;
      const issnList = Array.isArray(source.issn) ? source.issn : [];
      if (!issnList.length && !source.issn_l) return;
      const sid = shortId(source.id);
      if (!sid) return;
      const weight = 1.0 / Math.pow(rank + 1, 0.45);
      let entry = venues.get(sid);
      if (!entry) {
        entry = {
          openalex_id: sid,
          display_name: source.display_name || "",
          issn: (issnList.length ? issnList : (source.issn_l ? [source.issn_l] : [])).slice(),
          issn_l: source.issn_l || "",
          publisher: source.host_organization_name || "",
          is_oa: source.is_oa,
          is_in_doaj: source.is_in_doaj,
          is_core: source.is_core,
          is_suspected_hijacked: Boolean(source.is_suspected_hijacked),
          listed_in: source.listed_in || [],
          match_count: 0,
          venue_weight: 0.0,
          evidence_titles: [],
          example_doi: "",
          publication_year: null,
        };
        venues.set(sid, entry);
      }
      entry.match_count += 1;
      entry.venue_weight += weight;
      const title = String(work.title || "").trim();
      if (title && !entry.evidence_titles.includes(title) && entry.evidence_titles.length < 8) {
        entry.evidence_titles.push(title);
      }
      if (!entry.example_doi && work.doi) {
        entry.example_doi = work.doi;
        entry.publication_year = work.publication_year;
      }
    });
    return {
      sources: Array.from(venues.values()),
      total_works: Number((payload && payload.meta && payload.meta.count) || results.length),
      result_count: results.length,
    };
  }

  async function searchSimilarWorksForManuscript(title, abstract, keywords, ctx, options) {
    ctx = ctx || {};
    options = options || {};
    const years = options.years || 6;
    const perPage = options.perPage || 100;
    const queries = buildSearchQueries(title, abstract, keywords);
    if (!queries.length) return { ok: true, sources: [], total_works: 0, queries: [] };
    const combined = new Map();
    let totalUnique = 0;
    const used = [];
    let lastError = null;
    let resultCount = 0;
    for (const query of queries.slice(0, 3)) {
      let one;
      try {
        one = await searchOne(query, years, perPage, ctx);
      } catch (err) {
        lastError = err;
        continue;
      }
      used.push(query);
      resultCount = Math.max(resultCount, one.result_count);
      for (const entry of one.sources) {
        const sid = entry.openalex_id;
        if (combined.has(sid)) {
          const target = combined.get(sid);
          target.match_count += entry.match_count;
          target.venue_weight += entry.venue_weight;
          for (const titleText of entry.evidence_titles) {
            if (!target.evidence_titles.includes(titleText) && target.evidence_titles.length < 8) {
              target.evidence_titles.push(titleText);
            }
          }
        } else {
          combined.set(sid, entry);
        }
      }
      totalUnique = combined.size;
      if (totalUnique >= 12) break;
    }
    if (!used.length && lastError) {
      return { ok: false, sources: [], total_works: 0, error: lastError.message || String(lastError), queries };
    }
    return {
      ok: true,
      sources: Array.from(combined.values()).sort((a, b) => {
        if (b.venue_weight !== a.venue_weight) return b.venue_weight - a.venue_weight;
        return b.match_count - a.match_count;
      }),
      total_works: resultCount,
      queries: used,
    };
  }

  function parseTopics(source) {
    const topics = [];
    for (const topic of source.topics || []) {
      const name = topic && topic.display_name;
      if (name && !topics.includes(name)) topics.push(name);
      if (topics.length >= 12) break;
    }
    return topics;
  }

  async function getSourcesByIssns(issns, ctx) {
    const clean = Array.from(new Set((issns || []).filter(Boolean)));
    if (!clean.length) return {};
    const mapping = {};
    for (let start = 0; start < clean.length; start += 40) {
      const chunk = clean.slice(start, start + 40);
      const params = { filter: "issn:" + chunk.join("|"), "per-page": 50 };
      let payload;
      try {
        payload = await openalexRequest("sources", params, ctx);
      } catch (_) {
        continue;
      }
      for (const source of (payload && Array.isArray(payload.results) ? payload.results : [])) {
        source._topics = parseTopics(source);
        for (const issn of source.issn || []) mapping[issn] = source;
        if (source.issn_l && !mapping[source.issn_l]) mapping[source.issn_l] = source;
      }
    }
    return mapping;
  }

  function sourceToCandidateFields(source) {
    const issnList = source.issn || [];
    const issnL = source.issn_l || "";
    const issn = issnL || (issnList.length ? issnList[0] : "");
    let eissn = "";
    for (const candidate of issnList) {
      if (candidate !== issn) { eissn = candidate; break; }
    }
    let apcUsd = source.apc_usd;
    if (apcUsd === null || apcUsd === undefined) {
      for (const price of source.apc_prices || []) {
        if (String(price.currency || "").toUpperCase() === "USD") { apcUsd = price.price; break; }
      }
    }
    const summary = source.summary_stats || {};
    const topics = source._topics || parseTopics(source);
    const subjects = [];
    for (const topic of source.topics || []) {
      for (const key of ["field", "subfield", "domain"]) {
        const name = (topic[key] || {}).display_name;
        if (name && !subjects.includes(name)) subjects.push(name);
      }
    }
    return {
      openalex_id: shortId(source.id),
      name: source.display_name || "",
      issn,
      eissn,
      publisher: source.host_organization_name || "",
      homepage: source.homepage_url || "",
      is_oa: source.is_oa,
      is_in_doaj: source.is_in_doaj,
      is_core: source.is_core,
      is_suspected_hijacked: Boolean(source.is_suspected_hijacked),
      listed_in: source.listed_in || [],
      apc_usd: typeof apcUsd === "number" && Number.isFinite(apcUsd) ? apcUsd : null,
      topics,
      subjects,
      metrics: {
        two_year_citedness: summary["2yr_mean_citedness"],
        h_index: summary.h_index,
        works_count: source.works_count,
        apc_usd_openalex: apcUsd,
      },
    };
  }

  async function lookupDoaj(issn, ctx) {
    issn = String(issn || "").trim();
    if (!issn) return { ok: true, found: false, data: null };
    const url = `https://doaj.org/api/search/journals/issn:${encodeURIComponent(issn)}`;
    const fetchOne = async () => {
      const payload = await fetchJson(url, null, ctx, { timeout: 30 });
      const results = (payload && payload.results) || [];
      if (!results.length) return { found: false, data: null };
      const bj = results[0].bibjson || {};
      const apc = bj.apc || {};
      const hasApc = apc.has_apc;
      const apcPrices = apc.max || [];
      let usdPrice = null;
      for (const item of apcPrices) {
        if (String(item.currency || "").toUpperCase() === "USD") { usdPrice = item.price; break; }
      }
      const languages = [];
      for (const code of bj.language || []) {
        const name = LANGUAGE_NAMES[String(code).toLowerCase()];
        if (name && !languages.includes(name)) languages.push(name);
      }
      const editorial = bj.editorial || {};
      const ref = bj.ref || {};
      return {
        found: true,
        data: {
          title: bj.title || "",
          publisher: (bj.publisher || {}).name || "",
          languages,
          has_apc: hasApc,
          apc_usd: hasApc === false ? 0.0 : (typeof usdPrice === "number" ? Number(usdPrice) : null),
          apc_prices: apcPrices,
          apc_url: apc.url || "",
          review_process: editorial.review_process || [],
          review_url: editorial.review_url || "",
          board_url: editorial.board_url || "",
          aims_scope: ref.aims_scope || "",
          journal_url: ref.journal || "",
          author_instructions: ref.author_instructions || "",
          oa_start: bj.oa_start,
          license: (bj.license || []).map((item) => item.type),
        },
      };
    };
    try {
      const result = await cachedJson(ctx, "doaj", issn, fetchOne, 14 * 24 * 3600);
      return Object.assign({ ok: true }, result);
    } catch (err) {
      return { ok: false, found: false, data: null, error: err.message || String(err) };
    }
  }

  let nlmLastCall = 0.0;
  let nlmQueue = Promise.resolve();

  function politeWaitNlm(ctx) {
    const minimum = ctx && ctx.ncbiKey ? 0.12 : 0.36;
    const task = nlmQueue.then(async () => {
      const now = Date.now() / 1000;
      const wait = minimum - (now - nlmLastCall);
      if (wait > 0) await sleep(wait * 1000);
      nlmLastCall = Date.now() / 1000;
    });
    nlmQueue = task.catch(() => {});
    return task;
  }

  function ncbiParams(extra, ctx) {
    const params = Object.assign({}, extra);
    if (ctx && ctx.ncbiKey) params.api_key = ctx.ncbiKey;
    return params;
  }

  async function lookupMedline(issn, ctx) {
    issn = String(issn || "").trim();
    if (!issn) return { ok: true, status: "unknown", evidence: "No ISSN available", url: "" };
    const url = `https://www.ncbi.nlm.nih.gov/nlmcatalog/?term=${issn}`;
    const eutils = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils";
    const fetchOne = async () => {
      await politeWaitNlm(ctx);
      const search = await fetchJson(`${eutils}/esearch.fcgi`, ncbiParams({ db: "nlmcatalog", term: `${issn}[ISSN]`, retmode: "json" }, ctx), ctx, { timeout: 30 });
      const ids = (search && search.esearchresult && search.esearchresult.idlist) || [];
      if (!ids.length) {
        return {
          status: "not_found",
          evidence: `No NLM Catalog record found for ISSN ${issn}.`,
          title: "", medline_ta: "", url,
        };
      }
      await politeWaitNlm(ctx);
      const summary = await fetchJson(`${eutils}/esummary.fcgi`, ncbiParams({ db: "nlmcatalog", id: ids.slice(0, 3).join(","), retmode: "json" }, ctx), ctx, { timeout: 30 });
      const result = (summary && summary.result) || {};
      const record = result[ids[0]] || {};
      const current = String(record.currentindexingstatus ?? "").trim().toUpperCase();
      const titles = record.titlemainlist || [];
      const title = Array.isArray(titles) && titles.length ? (titles[0].title || "") : "";
      const medlineTa = record.medlineta || "";
      if (current === "Y") {
        return {
          status: "verified",
          evidence: `NLM Catalog: currently indexed for MEDLINE (status Y). MEDLINE title: ${medlineTa || title}.`,
          title, medline_ta: medlineTa, url,
        };
      }
      if (current === "N") {
        return {
          status: "listed_not_indexed",
          evidence: `NLM Catalog record exists (${medlineTa || title}) but current MEDLINE indexing status is N. Not currently MEDLINE-indexed; check whether the journal is in PubMed Central separately.`,
          title, medline_ta: medlineTa, url,
        };
      }
      return {
        status: "unknown",
        evidence: `NLM Catalog record found but indexing status was '${current || "blank"}'.`,
        title, medline_ta: medlineTa, url,
      };
    };
    try {
      return Object.assign({ ok: true }, await cachedJson(ctx, "nlm", issn, fetchOne, 30 * 24 * 3600));
    } catch (err) {
      return { ok: false, status: "unknown", evidence: `NLM lookup failed: ${err.message || err}`, url };
    }
  }

  async function lookupScopus(issn, ctx) {
    issn = String(issn || "").trim();
    const url = issn ? `https://www.scopus.com/sources.uri?issn=${issn}` : "https://www.scopus.com/sources";
    const key = ctx && ctx.elsevierKey;
    if (!key) {
      return {
        ok: true, status: "manual",
        evidence: "No ELSEVIER_API_KEY configured; verify active coverage and quartile in Scopus Sources.", url,
      };
    }
    if (!issn) return { ok: true, status: "manual", evidence: "No ISSN available.", url };
    const apiUrl = `https://api.elsevier.com/content/serial/title/issn/${issn}`;
    const fetchOne = async () => {
      const payload = await fetchJson(apiUrl, null, ctx, {
        timeout: 30,
        headers: { "X-ELS-APIKey": key },
      });
      const response = (payload && payload["serial-metadata-response"]) || {};
      const entries = response.entry || [];
      if (!entries.length) return { status: "not_found", evidence: "No serial record returned by Elsevier API." };
      const entry = entries[0];
      const activeBool = ["true", "1", "yes"].includes(String(entry.active ?? "").trim().toLowerCase());
      const title = entry["dc:title"] || entry.title || "";
      return {
        status: activeBool ? "verified" : "listed_not_indexed",
        evidence: `Elsevier Serial Title API: ${activeBool ? "active" : "inactive"} Scopus source (${title}).`,
        title,
        raw_keys: Object.keys(entry).sort(),
      };
    };
    try {
      const data = await cachedJson(ctx, "elsevier", issn, fetchOne, 30 * 24 * 3600);
      return Object.assign({ ok: true, url }, data);
    } catch (err) {
      return {
        ok: false, status: "manual",
        evidence: `Elsevier API check failed (${err.message || err}); verify in Scopus Sources.`, url,
      };
    }
  }

  function manualWosCheck(issn) {
    return {
      status: "manual",
      evidence: "Web of Science has no free public API; verify index and JIF in Clarivate Master Journal List/JCR.",
      url: "https://mjl.clarivate.com/search-results?issn=" + (issn || ""),
    };
  }

  async function enrichIndexing(candidate, options) {
    options = options || {};
    const live = options.live ?? true;
    const verifyIndexing = options.verify_indexing ?? true;
    const ctx = options.ctx || {};
    const checkedAt = options.today || todayIso();
    ensureLinks(candidate);
    const indexing = candidate.indexing;
    for (const db of ["pubmed", "scopus", "wos", "doaj", "openalex"]) {
      if (!indexing[db]) indexing[db] = { status: "unknown", evidence: "", url: "" };
    }
    if (candidate.openalex_id) {
      indexing.openalex = {
        status: "verified",
        evidence: `OpenAlex source ${candidate.openalex_id}.`,
        url: `https://openalex.org/${candidate.openalex_id}`,
        checked_at: checkedAt,
      };
    } else if (!indexing.openalex.evidence) {
      indexing.openalex.evidence = "No OpenAlex source match (curated catalog entry).";
    }
    const linkMap = { pubmed: "nlm", scopus: "scopus", wos: "wos", doaj: "doaj" };
    for (const [db, linkKey] of Object.entries(linkMap)) {
      if (!indexing[db].url) indexing[db].url = candidate.links[linkKey] || "";
    }
    if (!live || !verifyIndexing) return candidate;

    // --- DOAJ ---
    const primaryIssns = candidateIssns(candidate);
    let doajResult = { ok: true, found: false, data: null };
    for (const issn of primaryIssns.slice(0, 2)) {
      doajResult = await lookupDoaj(issn, ctx);
      if (doajResult.ok && doajResult.found) break;
    }
    if (doajResult.ok) {
      if (doajResult.found) {
        const data = doajResult.data || {};
        indexing.doaj = {
          status: "verified",
          evidence: "Listed in DOAJ" + ((data.review_process || []).length ? ` (review: ${data.review_process.join(", ")})` : ""),
          url: candidate.links.doaj || "https://doaj.org",
          checked_at: checkedAt,
        };
        candidate.is_oa = true;
        if (data.has_apc === false) {
          candidate.apc_usd = 0.0;
          candidate.apc_note = "No publication fees (APC) reported by DOAJ.";
        } else if (data.has_apc === true && typeof data.apc_usd === "number") {
          candidate.apc_usd = Number(data.apc_usd);
          if (!candidate.apc_note) candidate.apc_note = "DOAJ reports an APC; confirm currency and waivers on the journal site.";
        }
        if (data.languages && data.languages.length && !(candidate.languages && candidate.languages.length)) {
          candidate.languages = data.languages.slice();
        }
        if (data.journal_url && !candidate.homepage) candidate.homepage = data.journal_url;
        for (const key of ["aims_scope", "author_instructions", "board_url", "review_url", "apc_url"]) {
          if (data[key]) candidate.links[key] = data[key];
        }
      } else if (["unknown", "manual", ""].includes(indexing.doaj.status)) {
        indexing.doaj = {
          status: "not_found",
          evidence: "No DOAJ record found for this ISSN.",
          url: candidate.links.doaj || "https://doaj.org",
          checked_at: checkedAt,
        };
      }
    }

    // --- PubMed / MEDLINE via NLM Catalog ---
    if (verifyIndexing && primaryIssn(candidate)) {
      const nlm = await lookupMedline(primaryIssn(candidate), ctx);
      if (nlm.ok && nlm.status !== "unknown") {
        const existing = indexing.pubmed.status;
        if (existing === "verified_pmc" && nlm.status === "listed_not_indexed") {
          indexing.pubmed.evidence = (indexing.pubmed.evidence || "PubMed/PMC indexed (not MEDLINE).") + " NLM Catalog current MEDLINE status: N.";
        } else {
          indexing.pubmed = {
            status: nlm.status,
            evidence: nlm.evidence || "",
            url: nlm.url || candidate.links.nlm || "",
            checked_at: checkedAt,
          };
        }
      } else if (!indexing.pubmed.checked_at) {
        indexing.pubmed.checked_at = checkedAt;
      }
    }

    // --- Scopus ---
    if (primaryIssn(candidate)) {
      const scopus = await lookupScopus(primaryIssn(candidate), ctx);
      const current = indexing.scopus.status;
      if (["verified", "not_found", "listed_not_indexed"].includes(scopus.status)) {
        indexing.scopus = {
          status: scopus.status,
          evidence: scopus.evidence || "",
          url: scopus.url || candidate.links.scopus || "",
          checked_at: checkedAt,
        };
      } else if (current === "verified") {
        indexing.scopus.url = scopus.url || candidate.links.scopus || "";
      } else {
        indexing.scopus = {
          status: "manual",
          evidence: scopus.evidence || "Verify in Scopus Sources.",
          url: scopus.url || candidate.links.scopus || "",
          checked_at: checkedAt,
        };
      }
    }

    // --- Web of Science ---
    const currentWos = indexing.wos.status;
    if (["unknown", "manual", ""].includes(currentWos) && primaryIssn(candidate)) {
      const manual = manualWosCheck(primaryIssn(candidate));
      indexing.wos = { status: "manual", evidence: manual.evidence, url: manual.url, checked_at: checkedAt };
    } else if (primaryIssn(candidate)) {
      if (!indexing.wos.url) indexing.wos.url = candidate.links.wos || "";
      if (!indexing.wos.checked_at) indexing.wos.checked_at = checkedAt;
    }
    candidate.last_verified = checkedAt;
    return candidate;
  }

  // Website scan (browser fetch; many publisher sites block CORS — that is handled gracefully).
  async function fetchWebsite(url, ctx) {
    if (!/^https?:\/\//i.test(url)) url = "https://" + url;
    const doFetch = (ctx && ctx.fetchImpl) || (typeof fetch !== "undefined" ? fetch.bind(globalThis) : null);
    const scanOne = async () => {
      if (!doFetch) throw new Error("fetch unavailable");
      let controller = null;
      let timer = null;
      if (typeof AbortController !== "undefined") {
        controller = new AbortController();
        timer = setTimeout(() => controller.abort(), 15000);
      }
      try {
        const response = await doFetch(url, {
          method: "GET",
          redirect: "follow",
          headers: { Accept: "text/html,application/xhtml+xml" },
          signal: controller ? controller.signal : undefined,
        });
        const html = await response.text();
        let title = "";
        let visible = "";
        if (typeof DOMParser !== "undefined") {
          const doc = new DOMParser().parseFromString(html, "text/html");
          if (doc.title) title = doc.title;
          doc.querySelectorAll("script,style,noscript").forEach((el) => el.remove());
          visible = ((doc.body && doc.body.textContent) || "").replace(/\s+/g, " ").trim().slice(0, 20000);
        } else {
          const titleMatch = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
          title = titleMatch ? titleMatch[1].replace(/\s+/g, " ").trim() : "";
          visible = html
            .replace(/<script[\s\S]*?<\/script>/gi, " ")
            .replace(/<style[\s\S]*?<\/style>/gi, " ")
            .replace(/<noscript[\s\S]*?<\/noscript>/gi, " ")
            .replace(/<[^>]+>/g, " ")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 20000);
        }
        const scan = scanTextForRedFlags(visible);
        return {
          scanned: true,
          url: response.url || url,
          status_code: response.status,
          title: title.slice(0, 200),
          flags: scan.flags,
          warnings: scan.warnings,
          positives: scan.positives,
          error: "",
        };
      } finally {
        if (timer) clearTimeout(timer);
      }
    };
    try {
      const data = await cachedJson(ctx, "website", url, scanOne, 7 * 24 * 3600);
      return data || { scanned: false, url, flags: [], warnings: [], positives: [], error: "Empty scan result" };
    } catch (err) {
      return {
        scanned: false, url, flags: [], warnings: [], positives: [],
        error: `Website scan failed: ${err && err.message ? err.message : err}`,
      };
    }
  }

  // ---------------------------------------------------------------------------
  // Pipeline (mirrors findme/pipeline.py)
  // ---------------------------------------------------------------------------
  function mergeOpenAlexIntoSeed(seed, source, fields, matched) {
    seed.openalex_id = fields.openalex_id || seed.openalex_id;
    seed.topics = Array.from(new Set([...(seed.topics || []), ...(fields.topics || [])]));
    seed.evidence_titles = (matched.evidence_titles || []).slice();
    seed.match_count = Number(matched.match_count || 0);
    if (!seed.scope && fields.scope) seed.scope = fields.scope;
    if (!(seed.subjects || []).length) seed.subjects = (fields.subjects || []).slice();
    if (!(seed.keywords || []).length) seed.keywords = (seed.topics || []).slice();
    if ((seed.apc_usd === null || seed.apc_usd === undefined) && fields.apc_usd !== null && fields.apc_usd !== undefined) {
      seed.apc_usd = fields.apc_usd;
      if (!seed.apc_note) seed.apc_note = `OpenAlex reports APC USD ${fields.apc_usd}; verify on the journal site.`;
    }
    const metrics = seed.metrics || (seed.metrics = {});
    for (const key of ["two_year_citedness", "h_index", "works_count"]) {
      const incoming = (fields.metrics || {})[key];
      if ((metrics[key] === null || metrics[key] === undefined || metrics[key] === "") && incoming !== null && incoming !== undefined && incoming !== "") {
        metrics[key] = incoming;
      }
    }
    seed.extra.is_suspected_hijacked = Boolean(fields.is_suspected_hijacked);
    seed.extra.is_core = fields.is_core;
    seed.extra.is_in_doaj = fields.is_in_doaj;
    seed.extra.openalex_match = true;
  }

  function candidateFromOpenAlex(source, matched, fields) {
    const apc = fields.apc_usd;
    let apcNote;
    if (apc === null || apc === undefined) {
      apcNote = "APC not confirmed automatically; check the journal's official fee page.";
    } else if (Number(apc) === 0) {
      apcNote = "OpenAlex reports no APC; confirm on the journal website/DOAJ.";
    } else {
      apcNote = `OpenAlex reports APC USD ${apc}; confirm currency, waivers and subscription options.`;
    }
    const topics = (fields.topics || []).slice();
    const candidate = defaultCandidate({
      key: "oa-" + (fields.openalex_id || slugify(fields.name || "")),
      name: fields.name || matched.display_name || "Unknown journal",
      issn: fields.issn || "",
      eissn: fields.eissn || "",
      publisher: fields.publisher || "",
      homepage: fields.homepage || "",
      scope: "",
      subjects: (fields.subjects || []).slice(),
      keywords: topics.slice(),
      languages: [],
      apc_usd: typeof apc === "number" ? Number(apc) : null,
      apc_note: apcNote,
      is_oa: fields.is_oa,
      metrics: Object.assign({}, fields.metrics || {}),
      indexing: {
        openalex: { status: "verified", evidence: `OpenAlex source ${fields.openalex_id || ""}.`, url: `https://openalex.org/${fields.openalex_id || ""}` },
        pubmed: { status: "unknown", evidence: "", url: "" },
        scopus: { status: "unknown", evidence: "", url: "" },
        wos: { status: "unknown", evidence: "", url: "" },
        doaj: { status: "unknown", evidence: "", url: "" },
      },
      source: "openalex",
      openalex_id: fields.openalex_id || "",
      evidence_titles: (matched.evidence_titles || []).slice(),
      topics,
      match_count: Number(matched.match_count || 0),
      extra: {
        is_suspected_hijacked: Boolean(fields.is_suspected_hijacked),
        is_core: fields.is_core,
        is_in_doaj: fields.is_in_doaj,
        listed_in: fields.listed_in || [],
        openalex_match: true,
      },
    });
    if (fields.is_in_doaj) {
      candidate.indexing.doaj = { status: "verified", evidence: "OpenAlex marks the source as in DOAJ; DOAJ API check will confirm.", url: "" };
    }
    return candidate;
  }

  function reportProgress(ctx, payload) {
    if (ctx && typeof ctx.onProgress === "function") {
      try { ctx.onProgress(payload); } catch (_) { /* UI callback must not break pipeline */ }
    }
  }

  async function gatherCandidates(manuscript, settings, ctx) {
    const warnings = [];
    const seeds = loadSeedJournals(ctx.seedPayload);
    applyOverrides(seeds, settings.metrics_overrides);
    const seedByIssn = {};
    for (const seed of seeds) {
      seed.source = "seed";
      seed.extra.curated = true;
      for (const issn of candidateIssns(seed)) {
        const norm = normalizeIssnDigits(issn);
        if (norm) seedByIssn[norm] = seed;
      }
    }
    const candidates = seeds.slice();
    if (!settings.live) {
      warnings.push("Offline/curated-catalog mode: only seed journals were considered. Enable live mode to discover journals from OpenAlex.");
      return { candidates, warnings };
    }
    reportProgress(ctx, { phase: "discover", message: "Searching OpenAlex for similar recent articles…" });
    const result = await searchSimilarWorksForManuscript(
      manuscript.title, manuscript.abstract, manuscript.keywords, ctx
    );
    if (!result.ok) {
      warnings.push(`OpenAlex discovery failed (${result.error}); only the curated catalog was screened.`);
      return { candidates, warnings };
    }
    const sources = (result.sources || []).slice(0, 30);
    if (!sources.length) {
      warnings.push("OpenAlex returned no similar journal articles for the query variants; only the curated catalog was screened.");
      return { candidates, warnings };
    }
    reportProgress(ctx, { phase: "sources", message: `Found ${sources.length} candidate venues; fetching journal metadata…` });
    const issns = [];
    for (const src of sources) {
      for (const issn of src.issn || []) if (issn) issns.push(issn);
    }
    const fullMap = await getSourcesByIssns(issns, ctx);
    const seenOa = new Set();
    for (const src of sources) {
      const issnList = (src.issn || []).slice();
      if (src.issn_l && !issnList.includes(src.issn_l)) issnList.unshift(src.issn_l);
      let fullSource = null;
      for (const issn of issnList) {
        if (fullMap[issn]) { fullSource = fullMap[issn]; break; }
      }
      let fields;
      if (fullSource) {
        fields = sourceToCandidateFields(fullSource);
        fields.is_core = fullSource.is_core;
        fields.listed_in = fullSource.listed_in || [];
      } else {
        fields = {
          openalex_id: src.openalex_id || "",
          name: src.display_name || "",
          issn: issnList.length ? issnList[0] : "",
          eissn: issnList.length > 1 ? issnList[1] : "",
          publisher: src.publisher || "",
          homepage: "",
          is_oa: src.is_oa,
          is_in_doaj: src.is_in_doaj,
          is_core: src.is_core,
          is_suspected_hijacked: Boolean(src.is_suspected_hijacked),
          listed_in: src.listed_in || [],
          apc_usd: null,
          topics: [],
          subjects: [],
          metrics: {},
        };
      }
      fields.name = fields.name || src.display_name || "";
      if (!fields.issn && issnList.length) fields.issn = issnList[0];
      if (!fields.publisher) fields.publisher = src.publisher || "";

      let seed = null;
      for (const issn of [fields.issn, fields.eissn, ...issnList]) {
        const norm = normalizeIssnDigits(issn || "");
        if (norm && seedByIssn[norm]) { seed = seedByIssn[norm]; break; }
      }
      if (seed) {
        mergeOpenAlexIntoSeed(seed, fullSource || src, fields, src);
        continue;
      }
      const oaId = fields.openalex_id || src.openalex_id || "";
      if (!oaId || seenOa.has(oaId)) continue;
      seenOa.add(oaId);
      candidates.push(candidateFromOpenAlex(fullSource || src, src, fields));
    }
    return { candidates, warnings };
  }

  async function runPipeline(manuscript, settingsInput, ctx) {
    ctx = ctx || {};
    const settings = makeSettings(settingsInput || {});
    if (!String(manuscript.title || "").trim() || !String(manuscript.abstract || "").trim()) {
      throw new Error("Both a manuscript title and abstract are required.");
    }
    const warnings = [];
    const gathered = await gatherCandidates(manuscript, settings, ctx);
    const allCandidates = gathered.candidates;
    warnings.push(...gathered.warnings);

    reportProgress(ctx, { phase: "rank", message: "Scoring scope fit and preparing checks…" });
    computeScopeScores(manuscript, allCandidates);
    allCandidates.sort((a, b) => {
      if (b.scope_score !== a.scope_score) return b.scope_score - a.scope_score;
      return (Number(b.match_count) || 0) - (Number(a.match_count) || 0);
    });
    const poolSize = Math.max(settings.candidate_pool || 12, settings.max_journals * 3, 8);
    const pool = allCandidates.slice(0, poolSize);

    for (let i = 0; i < pool.length; i++) {
      const cand = pool[i];
      reportProgress(ctx, {
        phase: "checks", current: i + 1, total: pool.length, name: cand.name,
        message: `Checking indexing for journal ${i + 1}/${pool.length}: ${truncate(cand.name, 70)}…`,
      });
      await enrichIndexing(cand, {
        live: settings.live,
        verify_indexing: settings.verify_indexing,
        ctx,
      });
      if (settings.metrics_overrides && Object.keys(settings.metrics_overrides).length) {
        applyOverrides([cand], settings.metrics_overrides);
      }
      cand.risk = await runPredatoryCheck(cand, { scanWebsite: false, ctx });
      if (!cand.links.think_check_submit) cand.links.think_check_submit = "https://thinkchecksubmit.org/";
    }

    let { kept, excluded } = scoreAndRank(manuscript, pool, settings);
    if (settings.scan_websites && settings.live) {
      const scanTargets = kept.slice(0, Math.min(kept.length, Math.max(settings.max_journals + 4, 8)));
      for (let i = 0; i < scanTargets.length; i++) {
        const cand = scanTargets[i];
        reportProgress(ctx, {
          phase: "scan", current: i + 1, total: scanTargets.length,
          message: `Scanning journal website ${i + 1}/${scanTargets.length}: ${truncate(cand.name, 70)}…`,
        });
        cand.risk = await runPredatoryCheck(cand, { scanWebsite: true, ctx });
      }
      ({ kept, excluded } = scoreAndRank(manuscript, pool, settings));
    }

    const selected = kept.slice(0, settings.max_journals);
    if (selected.length < settings.max_journals) {
      warnings.push(
        `Only ${selected.length} journal(s) passed the filters; requested ${settings.max_journals}. ` +
        "Relax required indexing/strict mode or check manually."
      );
    }
    const other = excluded
      .concat(kept.filter((c) => !selected.includes(c)))
      .slice(0, 10)
      .map((c) => ({
        name: c.name,
        issn: primaryIssn(c),
        fit_score: c.fit_score,
        scope_score: c.scope_score,
        reason: excluded.includes(c) ? "excluded" : "not selected",
        risk: (c.risk || {}).risk || "",
        warnings: c.warnings || [],
      }));

    const generatedAt = makeGeneratedAt();
    let filename;
    if (ctx.outputName) {
      filename = ctx.outputName.toLowerCase().endsWith(".docx") ? ctx.outputName : ctx.outputName + ".docx";
    } else {
      filename = `Journal_Options_${slugify(manuscript.filename || manuscript.title)}.docx`;
    }

    reportProgress(ctx, { phase: "report", message: "Building Word report (.docx)…" });
    let docxBytes = new Uint8Array(0);
    if (typeof ctx.buildDocx === "function") {
      docxBytes = await ctx.buildDocx({
        manuscript,
        journals: selected,
        settings,
        generatedAt,
        candidatesScreened: allCandidates.length,
        warnings,
        otherCandidates: other,
      });
    }
    reportProgress(ctx, { phase: "done", message: "Report ready." });
    return {
      manuscript,
      settings,
      journals: selected,
      output_path: filename,
      docx_bytes: docxBytes,
      generated_at: generatedAt,
      candidates_screened: allCandidates.length,
      warnings,
      other_candidates: other,
    };
  }

  return {
    // constants
    WEIGHT_PRESETS, LANGUAGE_NAMES, NAME_TO_LANGUAGE_CODE, INDEXING_LABELS,
    PREDATORY_CHECKLIST, RED_FLAG_PHRASES, STATUS_LABELS, RISK_SCORES, FREE_EMAIL_DOMAINS,
    // text/catalog
    roundTo, round1, normalizeText, tokenize, extractTerms, tfidfCosine, overlapTerms,
    slugify, truncate, normalizeIssnDigits, validateIssn, todayIso, makeGeneratedAt,
    parseKeywords, makeManuscript, manuscriptFullText, makeSettings, defaultCandidate,
    candidateIssns, displayIssn, primaryIssn, fitOutOfFive, normaliseIndexing,
    loadSeedJournals, parseCsv, loadOverridesCsv, applyOverrides, loadManuscriptsFromText,
    // matching
    buildJournalDocument, computeScopeScores, indexingScore, costScore, speedScore,
    languageScore, requiredIndexingOk, scoreAndRank, metricSummary, quartileSummary,
    statusLabel, indexingSummary, unverifiedDatabases, fmtApc, resultToRow,
    // checks
    ensureLinks, scanTextForRedFlags, computeRisk, metadataScreen, runPredatoryCheck,
    riskLabel, fetchWebsite,
    // cache/http
    cachedJson, fetchJson, sleep, buildUrl,
    // providers
    shortId, buildSearchQueries, searchOne, searchSimilarWorksForManuscript,
    getSourcesByIssns, sourceToCandidateFields, lookupDoaj, lookupMedline, lookupScopus,
    manualWosCheck, enrichIndexing,
    // pipeline
    mergeOpenAlexIntoSeed, candidateFromOpenAlex, gatherCandidates, runPipeline,
  };
});
