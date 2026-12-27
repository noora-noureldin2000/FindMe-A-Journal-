/* FindMe static UI controller. */
(function () {
  "use strict";

  const E = window.FindMeEngine;
  const D = window.FindMeDocx;
  const $ = (id) => document.getElementById(id);

  const CACHE_PREFIX = "findme_pages_cache_v1:";
  const SETTINGS_KEY = "findme_pages_settings_v1";

  const BATCH_TEMPLATE =
    "title,abstract,author,field,keywords,language,notes,filename\n" +
    "\"Example manuscript title\",\"Full abstract text goes here.\",\"Author name\",\"Field\",\"keyword1; keyword2\",\"en\",\"\",\"paper1\"\n";

  const OVERRIDE_TEMPLATE =
    "issn,jif,jcr_quartile,citescore,scopus_quartiles,sjr,apc_usd,acceptance_rate,review_time,review_days,pubmed,scopus,wos,doaj\n" +
    "0000-0000,3.4,Q1,7.0,Q1 History,0.99,4450,Competitive,8 weeks,56,verified,verified,verified,not_found\n";

  const SAMPLES = {
    history: {
      title: "The Economy of Baraka and the Culture of Contentment in Syrian Society: A History of Economic Mentalities and the Ethics of Livelihood (1850–2026)",
      abstract: "This historical study examines the culture of baraka and qanaa (contentment) and the moral economy of Syrian households from 1850 to 2026. Using Arabic archival, ethnographic and literary sources, it analyses merchant ethics in Aleppo, rotating savings associations, debt, remittances, subsidised bread and price liberalisation across Ottoman, Mandate, independence, Ba'thist and post-2024 Syria.",
      author: "Dr Taleb Abdul Jabar Al Dughim",
      field: "Modern Syrian social and economic history; history of mentalities; moral economy",
      keywords: "baraka; qanaa; moral economy; Syria; social history",
      language: "en",
      notes: "Prefers Q3/Q4 with no mandatory APC",
    },
    pharmacy: {
      title: "Prevalence, patterns and predictors of low medication adherence among Iraqi adults with type 2 diabetes: the role of obesity phenotype and item-level MMAS-8 behaviour",
      abstract: "Analytical cross-sectional study of Iraqi adults with type 2 diabetes assessing low medication adherence using the 8-item Morisky Medication Adherence Scale (MMAS-8), obesity phenotypes, glycaemic control and item-level non-adherence behaviour. Logistic regression identifies predictors of low adherence and discusses implications for pharmacy practice and health services.",
      author: "Dr Rabia Hussain",
      field: "Pharmacy practice; health services research; diabetes adherence",
      keywords: "medication adherence; type 2 diabetes; MMAS-8; obesity phenotype; Iraq; pharmacy practice",
      language: "en",
      notes: "Cost-aware options preferred; open to Q1-Q3",
    },
  };

  let seedPayload = null;
  let seedReady = null;
  let singleResult = null;
  let batchManuscripts = [];
  let batchResults = [];
  let overrides = {};
  const singleBlobUrls = [];
  let batchBlobUrls = [];

  // -------------------------------------------------------------------------
  // Local cache adapter (minutes API traffic; cleared from sidebar)
  // -------------------------------------------------------------------------
  const cache = {
    async get(key) {
      try {
        const raw = localStorage.getItem(CACHE_PREFIX + key);
        if (!raw) return null;
        const parsed = JSON.parse(raw);
        if (parsed && parsed.expiresAt && parsed.expiresAt < Date.now()) {
          localStorage.removeItem(CACHE_PREFIX + key);
          return null;
        }
        return parsed;
      } catch (_) {
        return null;
      }
    },
    async set(key, value) {
      try {
        localStorage.setItem(CACHE_PREFIX + key, JSON.stringify(value));
      } catch (_) { /* quota exceeded or storage disabled — ignore */ }
    },
    clear() {
      try {
        const keys = [];
        for (let i = 0; i < localStorage.length; i++) {
          const k = localStorage.key(i);
          if (k && k.startsWith(CACHE_PREFIX)) keys.push(k);
        }
        keys.forEach((k) => localStorage.removeItem(k));
        return keys.length;
      } catch (_) {
        return 0;
      }
    },
  };

  // -------------------------------------------------------------------------
  // Small utilities
  // -------------------------------------------------------------------------
  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(value) {
    try {
      const url = new URL(String(value || ""), window.location.href);
      if (url.protocol === "http:" || url.protocol === "https:") return url.href;
    } catch (_) { /* ignore */ }
    return "";
  }

  function linkHtml(label, url) {
    const href = safeUrl(url);
    if (!href) return "";
    return `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(label)}</a>`;
  }

  function blobUrl(bytes, mime) {
    return URL.createObjectURL(new Blob([bytes], { type: mime }));
  }

  function revokeAll(urls) {
    while (urls.length) {
      try { URL.revokeObjectURL(urls.pop()); } catch (_) { /* ignore */ }
    }
  }

  function downloadText(filename, text, mime) {
    const url = blobUrl(new TextEncoder().encode(text), mime || "text/plain;charset=utf-8");
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function showError(el, message) {
    if (!el) return;
    el.textContent = message || "";
    el.hidden = !message;
  }

  function setStatus(el, message, kind) {
    if (!el) return;
    el.textContent = message || "";
    el.className = "status-line" + (kind ? " " + kind : "");
  }

  function fmtApct(apc) { return E.fmtApc(apc); }

  // -------------------------------------------------------------------------
  // Settings / sidebar
  // -------------------------------------------------------------------------
  function readSettings() {
    return {
      mode: $("mode").value,
      budget: Math.max(0, Number($("budget").value) || 0),
      maxJournals: Math.min(8, Math.max(1, parseInt($("max-journals").value, 10) || 4)),
      preset: $("preset").value,
      required: Array.from(document.querySelectorAll('input[name="required-indexing"]:checked')).map((el) => el.value),
      strict: $("strict-indexing").checked,
      verify: $("verify-indexing").checked,
      scan: $("scan-websites").checked,
      exclude: $("exclude-high-risk").checked,
    };
  }

  function applySettingsToForm(saved) {
    if (!saved) return;
    if (saved.mode) $("mode").value = saved.mode;
    if (saved.budget !== undefined) $("budget").value = saved.budget;
    if (saved.maxJournals) $("max-journals").value = saved.maxJournals;
    if (saved.preset && E.WEIGHT_PRESETS[saved.preset]) $("preset").value = saved.preset;
    if (Array.isArray(saved.required)) {
      document.querySelectorAll('input[name="required-indexing"]').forEach((el) => { el.checked = saved.required.includes(el.value); });
    }
    if (saved.strict !== undefined) $("strict-indexing").checked = Boolean(saved.strict);
    if (saved.verify !== undefined) $("verify-indexing").checked = Boolean(saved.verify);
    if (saved.scan !== undefined) $("scan-websites").checked = Boolean(saved.scan);
    if (saved.exclude !== undefined) $("exclude-high-risk").checked = Boolean(saved.exclude);
    if (saved.contactEmail) $("contact-email").value = saved.contactEmail;
  }

  function saveSettings() {
    try {
      const s = readSettings();
      s.contactEmail = $("contact-email").value.trim();
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));
    } catch (_) { /* ignore */ }
  }

  function renderWeights() {
    const preset = $("preset").value;
    const weights = E.WEIGHT_PRESETS[preset] || E.WEIGHT_PRESETS.balanced;
    $("weights-display").innerHTML = Object.entries(weights)
      .map(([k, v]) => `<span>${esc(k[0].toUpperCase() + k.slice(1))}: ${Math.round(v * 100)}%</span>`)
      .join("");
  }

  function makeEngineSettings() {
    const s = readSettings();
    return E.makeSettings({
      max_journals: s.maxJournals,
      apc_budget_usd: s.budget,
      weights: Object.assign({}, E.WEIGHT_PRESETS[s.preset] || E.WEIGHT_PRESETS.balanced),
      required_indexing: s.required,
      strict_indexing: s.strict,
      live: s.mode === "live",
      verify_indexing: s.verify,
      scan_websites: s.scan,
      exclude_high_risk: s.exclude,
      metrics_overrides: overrides,
    });
  }

  function makeEngineContext(onProgress, outputName) {
    return {
      seedPayload,
      contactEmail: $("contact-email").value.trim(),
      openalexKey: $("openalex-key").value.trim(),
      ncbiKey: $("ncbi-key").value.trim(),
      elsevierKey: $("elsevier-key").value.trim(),
      fetchImpl: (...args) => fetch(...args),
      cache,
      onProgress,
      outputName: outputName || "",
      buildDocx: (opts) => D.buildReport(opts),
    };
  }

  // -------------------------------------------------------------------------
  // Progress helpers
  // -------------------------------------------------------------------------
  function phasePercent(payload) {
    switch (payload.phase) {
      case "discover": return 10;
      case "sources": return 20;
      case "rank": return 25;
      case "checks":
        if (payload.total) return 25 + (payload.current / payload.total) * 55;
        return 55;
      case "scan":
        if (payload.total) return 80 + (payload.current / payload.total) * 10;
        return 85;
      case "report": return 96;
      case "done": return 100;
      default: return 30;
    }
  }

  function updateSingleProgress(payload) {
    const pct = Math.max(0, Math.min(100, Math.round(phasePercent(payload))));
    $("single-progress-label").textContent = payload.message || "Working…";
    $("single-progress-pct").textContent = pct + "%";
    $("single-progress-bar").style.width = pct + "%";
    $("single-progress-detail").textContent = payload.phase === "checks" && payload.name
      ? "Live checks query OpenAlex, DOAJ and NLM Catalog from your browser. Cached results are reused."
      : "";
  }

  function updateBatchProgress(label, pct, detail) {
    $("batch-progress-label").textContent = label;
    $("batch-progress-pct").textContent = Math.round(pct) + "%";
    $("batch-progress-bar").style.width = Math.max(0, Math.min(100, pct)) + "%";
    $("batch-progress-detail").textContent = detail || "";
  }

  // -------------------------------------------------------------------------
  // Rendering helpers
  // -------------------------------------------------------------------------
  function riskClass(risk) {
    return ["low", "moderate", "high"].includes(risk) ? risk : "moderate";
  }

  function riskBadge(risk) {
    const level = risk || "moderate";
    const short = E.riskLabel(level).split(" (")[0];
    return `<span class="risk risk-${riskClass(level)}">${esc(short)}</span>`;
  }

  function renderShortlistTable(result) {
    const rows = E.resultToRow(result);
    if (!rows.length) return "";
    const body = rows.map((row) => {
      const cand = result.journals[row.Rank - 1];
      const journalCell = safeUrl(cand.homepage)
        ? `<a href="${esc(safeUrl(cand.homepage))}" target="_blank" rel="noopener">${esc(row.Journal)}</a>`
        : esc(row.Journal);
      const apc = typeof row["APC (USD)"] === "number" ? fmtApct(row["APC (USD)"]) : esc(row["APC (USD)"]);
      return `<tr>
        <td class="num">${esc(row.Rank)}</td>
        <td>${journalCell}<div class="tag-note">${esc(row.ISSN)}</div></td>
        <td class="num">${Number(row["Fit /5"]).toFixed(1)}</td>
        <td class="num">${Math.round(row["Fit /100"])}</td>
        <td class="num">${Math.round(row["Scope /100"])}</td>
        <td class="num">${Math.round(row["Indexing /100"])}</td>
        <td>${apc}</td>
        <td>${esc(row.Indexing)}</td>
        <td>${esc(row.Quartile)}</td>
        <td>${esc(row.Metrics)}</td>
      </tr>`;
    }).join("");
    return `<div class="table-wrap"><table class="data-table">
      <thead><tr>
        <th class="num">#</th><th>Journal</th><th class="num">Fit /5</th><th class="num">Fit /100</th>
        <th class="num">Scope</th><th class="num">Indexing</th><th>APC</th><th>Indexing summary</th>
        <th>Quartile</th><th>Metrics</th>
      </tr></thead>
      <tbody>${body}</tbody>
    </table></div>`;
  }

  function indexingItemHtml(db, label, item) {
    const status = (item && item.status) || "unknown";
    const icon = ["verified", "verified_esci", "verified_pmc"].includes(status) ? "✅"
      : (["manual", "unknown", "listed_not_indexed"].includes(status) ? "⚠️" : "❌");
    const evidence = item && item.evidence ? E.truncate(item.evidence, 160) : "";
    const link = item && item.url ? linkHtml("verify", item.url) : "";
    return `<div class="mini-item ${icon === "✅" ? "ok" : (icon === "⚠️" ? "warn" : "bad")}">
      <strong>${esc(label)}:</strong> ${esc(E.statusLabel(status))}${evidence ? ` — ${esc(evidence)}` : ""}${link ? ` — ${link}` : ""}
    </div>`;
  }

  function journalCardHtml(idx, cand, manuscript, settings) {
    const risk = (cand.risk || {}).risk || "moderate";
    const riskObj = cand.risk || {};
    const scopeText = cand.scope || "Scope description not available — read the journal's Aims & Scope and latest three issues.";
    const pills = (cand.scope_terms || []).slice(0, 8).map((term) => `<span class="pill">${esc(term)}</span>`).join("");
    const evidence = (cand.evidence_titles || []).slice(0, 4)
      .map((title) => `<li>${esc(E.truncate(title, 150))}</li>`).join("");
    const topics = (cand.topics || []).length
      ? `<p class="tag-note">OpenAlex topics: ${esc((cand.topics || []).slice(0, 6).join("; "))}</p>` : "";
    const m = cand.metrics || {};
    const jif = (m.jif !== null && m.jif !== undefined && m.jif !== "") ? `${esc(m.jif)}${m.jif_year ? ` (${esc(m.jif_year)})` : ""}` : "—";
    const indexingHtml = [
      indexingItemHtml("pubmed", "PubMed / MEDLINE", (cand.indexing || {}).pubmed),
      indexingItemHtml("scopus", "Scopus", (cand.indexing || {}).scopus),
      indexingItemHtml("wos", "Web of Science", (cand.indexing || {}).wos),
      indexingItemHtml("doaj", "DOAJ", (cand.indexing || {}).doaj),
    ].join("");

    const positives = (riskObj.positives || []).slice(0, 3)
      .map((p) => `<div class="mini-item ok">${esc(p)}</div>`).join("");
    const flags = (riskObj.flags || []).slice(0, 3)
      .map((f) => `<div class="mini-item bad">${esc(f)}</div>`).join("");
    const riskWarnings = (riskObj.warnings || []).slice(0, 4)
      .map((w) => `<div class="mini-item warn">${esc(w)}</div>`).join("");
    const website = riskObj.website || {};
    let websiteHtml = "";
    if (website.scanned) {
      websiteHtml = `<p class="tag-note">Website scan: ${(website.flags || []).length} red-flag phrase(s), ${(website.warnings || []).length} warning(s).</p>`;
    } else if (website.error) {
      websiteHtml = `<p class="tag-note">Website scan: ${esc(website.error)}</p>`;
    }

    const warnings = (cand.warnings || []).slice(0, 4)
      .map((w) => `<div class="mini-item warn">${esc(w)}</div>`).join("")
      || `<p class="tag-note">No additional automated warnings.</p>`;

    const links = [];
    if (cand.homepage) links.push(linkHtml("Journal site", cand.homepage));
    if ((cand.links || {}).author_instructions) links.push(linkHtml("Author guidelines", cand.links.author_instructions));
    if ((cand.links || {}).scopus) links.push(linkHtml("Scopus check", cand.links.scopus));
    if ((cand.links || {}).wos) links.push(linkHtml("Clarivate MJL", cand.links.wos));
    if ((cand.links || {}).nlm) links.push(linkHtml("NLM Catalog", cand.links.nlm));
    if ((cand.links || {}).think_check_submit) links.push(linkHtml("Think.Check.Submit", cand.links.think_check_submit));

    const langWarning = cand.language_fit <= 0.45
      ? `<div class="alert alert-warn">Manuscript language is not accepted directly — translation/editing required.</div>` : "";

    return `<details class="journal-card" ${idx === 1 ? "open" : ""}>
      <summary>
        <span class="jname">#${idx} ${esc(cand.name)}</span>
        <span class="jmeta">Fit ${Number(cand.fit_out_of_five !== undefined ? cand.fit_out_of_five : E.fitOutOfFive(cand)).toFixed(1)}/5 (${Math.round(cand.fit_score)}/100) · APC ${esc(fmtApct(cand.apc_usd))} · ${riskBadge(risk)}</span>
      </summary>
      <div class="journal-body">
        <div class="journal-grid">
          <div>
            <h4>Why it fits</h4>
            <p>${esc(scopeText)}</p>
            ${pills ? `<div class="pills">${pills}</div>` : ""}
            ${evidence ? `<h4>Recent related articles indexed in OpenAlex</h4><ul>${evidence}</ul>` : ""}
            ${topics}

            <h4>Metrics</h4>
            <p>JIF: <strong>${jif}</strong> · CiteScore: <strong>${esc(m.citescore ?? "—")}</strong> · SJR: <strong>${esc(m.sjr ?? "—")}</strong></p>
            <p>Quartile: ${esc(E.quartileSummary(cand))}</p>
            <p class="tag-note">${esc(E.metricSummary(cand))}. Verify JIF/quartiles in Clarivate JCR and Scopus Sources before quoting.</p>

            <h4>Indexing checks</h4>
            <div class="mini-list">${indexingHtml}</div>
          </div>
          <div>
            <h4>Cost &amp; speed</h4>
            <p>Mandatory APC: <strong>${esc(fmtApct(cand.apc_usd))}</strong></p>
            ${cand.apc_note ? `<p class="tag-note">${esc(cand.apc_note)}</p>` : ""}
            <p>Languages: <strong>${esc((cand.languages || []).length ? cand.languages.join(", ") : "verify")}</strong></p>
            ${langWarning}
            <p>Review time: ${esc(cand.review_time || "Not published")}</p>
            <p>Acceptance / selectivity: ${esc(cand.acceptance_rate || "Not published")}</p>

            <h4>Predatory-journal screen</h4>
            <p>Risk: ${riskBadge(risk)}</p>
            <div class="mini-list">${positives}${flags}${riskWarnings}</div>
            ${websiteHtml}

            <h4>Risks / caveats</h4>
            <div class="mini-list">${warnings}</div>

            <div class="link-row">${links.filter(Boolean).join(" ")}</div>
          </div>
        </div>
      </div>
    </details>`;
  }

  function renderSingleResult(result) {
    revokeAll(singleBlobUrls);
    const container = $("single-results");
    const docUrl = blobUrl(result.docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
    singleBlobUrls.push(docUrl);
    const top = result.journals[0] || null;
    const warnings = (result.warnings || [])
      .map((w) => `<div class="alert alert-info">${esc(w)}</div>`).join("");

    const metrics = `<div class="metrics">
      <div class="metric"><div class="metric-label">Candidates screened</div><div class="metric-value">${esc(result.candidates_screened)}</div></div>
      <div class="metric"><div class="metric-label">Shortlisted</div><div class="metric-value">${result.journals.length}</div></div>
      <div class="metric"><div class="metric-label">Top fit</div><div class="metric-value">${top ? Math.round(top.fit_score) + "/100" : "—"}</div></div>
      <div class="metric"><div class="metric-label">Top journal APC</div><div class="metric-value">${top ? esc(fmtApct(top.apc_usd)) : "—"}</div></div>
    </div>`;

    const cards = result.journals.length
      ? result.journals.map((cand, i) => journalCardHtml(i + 1, cand, result.manuscript, result.settings)).join("")
      : `<div class="alert alert-warn">No journal passed the active filters. Relax required indexing/strict mode, or verify indexing manually and upload an override CSV.</div>`;

    let otherHtml = "";
    if ((result.other_candidates || []).length) {
      const rows = result.other_candidates.map((item) => `<tr>
        <td>${esc(item.name)}</td>
        <td>${esc(item.issn || "")}</td>
        <td class="num">${item.fit_score !== undefined ? Math.round(item.fit_score) : ""}</td>
        <td class="num">${item.scope_score !== undefined ? Math.round(item.scope_score) : ""}</td>
        <td>${esc(item.reason || "")}</td>
        <td>${item.risk ? riskBadge(item.risk) : ""}</td>
      </tr>`).join("");
      otherHtml = `<details class="card"><summary style="cursor:pointer;font-weight:700;color:var(--navy)">Other candidates screened but not selected (${result.other_candidates.length})</summary>
        <div class="table-wrap" style="margin-top:.6rem"><table class="data-table">
          <thead><tr><th>Journal</th><th>ISSN</th><th class="num">Fit /100</th><th class="num">Scope /100</th><th>Status</th><th>Risk</th></tr></thead>
          <tbody>${rows}</tbody>
        </table></div>
      </details>`;
    }

    container.innerHTML = `<div class="card">
      <div class="result-head">
        <div>
          <h2>✅ Report ready</h2>
          <p class="sub">${result.journals.length} journal recommendation(s) for: <strong>${esc(E.truncate(result.manuscript.title, 110))}</strong></p>
        </div>
        <a class="btn btn-primary" href="${docUrl}" download="${esc(result.output_path)}">⬇️ Download Word report (.docx)</a>
      </div>
      ${metrics}
      ${warnings}
    </div>
    <div class="card">
      <h2>Shortlist at a glance</h2>
      ${renderShortlistTable(result) || '<p class="muted">No shortlist rows.</p>'}
    </div>
    <div class="card">
      <h2>Detailed comparison</h2>
      ${cards}
      <p class="tag-note" style="margin-top:.7rem">Automated screening is decision support, not a verdict. Read the latest three issues, verify indexing/fees on official portals, and complete the Think.Check.Submit / Beall's / editorial-board checks before submitting or paying any fee. The Word report contains the full checklist.</p>
    </div>
    ${otherHtml}`;
  }

  // -------------------------------------------------------------------------
  // Single manuscript form
  // -------------------------------------------------------------------------
  function readSingleManuscript() {
    return E.makeManuscript({
      title: $("ms-title").value,
      abstract: $("ms-abstract").value,
      author: $("ms-author").value,
      field: $("ms-field").value,
      keywords: $("ms-keywords").value,
      language: $("ms-language").value,
      notes: $("ms-notes").value,
    });
  }

  function fillSample(key) {
    const sample = SAMPLES[key];
    if (!sample) return;
    $("ms-title").value = sample.title;
    $("ms-abstract").value = sample.abstract;
    $("ms-author").value = sample.author;
    $("ms-field").value = sample.field;
    $("ms-keywords").value = sample.keywords;
    $("ms-language").value = sample.language;
    $("ms-notes").value = sample.notes;
    showError($("single-error"), "");
    $("ms-title").focus();
  }

  async function handleSingleSubmit(event) {
    event.preventDefault();
    showError($("single-error"), "");
    const manuscript = readSingleManuscript();
    if (!manuscript.title || !manuscript.abstract) {
      showError($("single-error"), "Please provide both a manuscript title and an abstract.");
      return;
    }
    if (!seedPayload) {
      try { await seedReady; } catch (_) { /* handled by banner */ }
      if (!seedPayload) {
        showError($("single-error"), "The curated catalog could not be loaded. If you opened this file locally, serve the docs folder with a local web server (see README).");
        return;
      }
    }
    const submitBtn = $("single-submit");
    submitBtn.disabled = true;
    submitBtn.textContent = "Working…";
    const progressBox = $("single-progress");
    progressBox.hidden = false;
    updateSingleProgress({ phase: "discover", message: "Starting search…" });
    $("single-results").innerHTML = "";
    try {
      const settings = makeEngineSettings();
      const ctx = makeEngineContext(updateSingleProgress);
      const result = await E.runPipeline(manuscript, settings, ctx);
      singleResult = result;
      renderSingleResult(result);
      $("single-results").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      showError($("single-error"), "Screening failed: " + (err && err.message ? err.message : String(err)));
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "🔍 Find & compare journals";
      progressBox.hidden = true;
    }
  }

  // -------------------------------------------------------------------------
  // Batch mode
  // -------------------------------------------------------------------------
  async function handleBatchFile(event) {
    showError($("batch-error"), "");
    setStatus($("batch-file-status"), "");
    $("batch-preview").innerHTML = "";
    $("batch-results").innerHTML = "";
    revokeAll(batchBlobUrls);
    batchManuscripts = [];
    batchResults = [];
    $("batch-run").disabled = true;
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      batchManuscripts = E.loadManuscriptsFromText(text, file.name);
      setStatus($("batch-file-status"), `Loaded ${batchManuscripts.length} manuscript(s).`, "ok");
      const rows = batchManuscripts.map((m, i) => `<tr>
        <td class="num">${i + 1}</td>
        <td>${esc(E.truncate(m.title, 110))}</td>
        <td>${esc(m.language)}</td>
        <td class="num">${m.abstract.split(/\s+/).filter(Boolean).length}</td>
      </tr>`).join("");
      $("batch-preview").innerHTML = `<div class="table-wrap"><table class="data-table">
        <thead><tr><th class="num">#</th><th>Title</th><th>Language</th><th class="num">Abstract words</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>`;
      $("batch-run").disabled = false;
    } catch (err) {
      setStatus($("batch-file-status"), "Could not read the file: " + (err && err.message ? err.message : String(err)), "bad");
      showError($("batch-error"), "Could not read the file: " + (err && err.message ? err.message : String(err)));
    }
  }

  async function handleBatchRun() {
    showError($("batch-error"), "");
    if (!batchManuscripts.length) return;
    if (batchManuscripts.length > 25) {
      showError($("batch-error"), "Please limit a batch to 25 manuscripts per run so API budgets and journal websites are respected.");
      return;
    }
    if (!seedPayload) {
      try { await seedReady; } catch (_) { /* ignore */ }
      if (!seedPayload) {
        showError($("batch-error"), "The curated catalog could not be loaded.");
        return;
      }
    }
    const runBtn = $("batch-run");
    runBtn.disabled = true;
    $("batch-results").innerHTML = "";
    revokeAll(batchBlobUrls);
    batchResults = [];
    const progressBox = $("batch-progress");
    progressBox.hidden = false;
    const total = batchManuscripts.length;
    updateBatchProgress("Starting batch…", 0, "");
    const settings = makeEngineSettings();
    const errors = [];

    for (let i = 0; i < total; i++) {
      const manuscript = batchManuscripts[i];
      const base = i / total;
      const onProgress = (payload) => {
        const sub = phasePercent(payload) / 100;
        const pct = (base + sub / total) * 100;
        updateBatchProgress(
          `Processing ${i + 1}/${total}: ${E.truncate(manuscript.title, 70)}`,
          pct,
          payload.message || ""
        );
      };
      const outputName = `${String(i + 1).padStart(2, "0")}_Journal_Options_${E.slugify(manuscript.filename || manuscript.title)}.docx`;
      const ctx = makeEngineContext(onProgress, outputName);
      try {
        const result = await E.runPipeline(manuscript, settings, ctx);
        batchResults.push(result);
      } catch (err) {
        errors.push(`Paper ${i + 1} failed: ${err && err.message ? err.message : String(err)}`);
      }
      updateBatchProgress(`Processing ${i + 1}/${total}…`, ((i + 1) / total) * 100, "");
    }
    progressBox.hidden = true;
    runBtn.disabled = false;
    if (errors.length) showError($("batch-error"), errors.join(" "));
    renderBatchResults();
  }

  function renderBatchResults() {
    const container = $("batch-results");
    if (!batchResults.length) {
      container.innerHTML = "";
      return;
    }
    revokeAll(batchBlobUrls);
    const zipBytes = D.zipFiles(batchResults.map((r) => ({ name: r.output_path, data: r.docx_bytes })));
    const zipUrl = blobUrl(zipBytes, "application/zip");
    batchBlobUrls.push(zipUrl);

    const items = batchResults.map((result) => {
      const docUrl = blobUrl(result.docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
      batchBlobUrls.push(docUrl);
      const topNames = result.journals.map((c) => `${esc(c.name)} (${Math.round(c.fit_score)}/100)`).join(", ");
      const warnings = (result.warnings || []).map((w) => `<div class="alert alert-info">${esc(w)}</div>`).join("");
      return `<details class="report-item">
        <summary>${esc(result.output_path)} — ${esc(E.truncate(result.manuscript.title, 90))}</summary>
        <p style="margin:.45rem 0">Top recommendations: ${topNames || "none"}</p>
        ${warnings}
        <div class="card-actions">
          <a class="btn btn-small" href="${docUrl}" download="${esc(result.output_path)}">Download this report (.docx)</a>
        </div>
      </details>`;
    }).join("");

    container.innerHTML = `<div class="card">
      <div class="result-head">
        <div>
          <h2>✅ Generated ${batchResults.length} report(s)</h2>
          <p class="sub">Download all Word reports as a ZIP archive, or open an individual report below.</p>
        </div>
        <a class="btn btn-primary" href="${zipUrl}" download="findme_journal_reports.zip">⬇️ Download all reports (ZIP)</a>
      </div>
      ${items}
    </div>`;
  }

  // -------------------------------------------------------------------------
  // Tabs / sidebar / init
  // -------------------------------------------------------------------------
  function activateTab(name) {
    const tabs = [
      ["find", "tab-btn-find", "tab-find"],
      ["batch", "tab-btn-batch", "tab-batch"],
      ["guide", "tab-btn-guide", "tab-guide"],
    ];
    tabs.forEach(([key, btnId, panelId]) => {
      const active = key === name;
      $(btnId).classList.toggle("active", active);
      $(btnId).setAttribute("aria-selected", active ? "true" : "false");
      $(panelId).hidden = !active;
    });
    try { history.replaceState(null, "", "#" + name); } catch (_) { /* ignore */ }
  }

  function buildGuideChecklist() {
    const body = $("checklist-body");
    if (!body) return;
    body.innerHTML = E.PREDATORY_CHECKLIST.map((item) => `<tr>
      <td><strong>${esc(item.check)}</strong></td>
      <td>${esc(item.how)}</td>
      <td>${item.url ? linkHtml("Open", item.url) : "Manual step"}</td>
    </tr>`).join("");
  }

  function wireEvents() {
    // tabs
    $("tab-btn-find").addEventListener("click", () => activateTab("find"));
    $("tab-btn-batch").addEventListener("click", () => activateTab("batch"));
    $("tab-btn-guide").addEventListener("click", () => activateTab("guide"));
    const initialHash = (window.location.hash || "").replace("#", "");
    if (["find", "batch", "guide"].includes(initialHash)) activateTab(initialHash);

    // sidebar mobile toggle
    $("toggle-sidebar").addEventListener("click", () => {
      const body = $("sidebar-body");
      const show = body.hidden;
      body.hidden = !show;
      $("toggle-sidebar").textContent = show ? "Hide settings" : "Show settings";
      $("toggle-sidebar").setAttribute("aria-expanded", show ? "true" : "false");
    });

    // settings persistence & weights
    ["mode", "budget", "max-journals", "preset", "strict-indexing", "verify-indexing", "scan-websites", "exclude-high-risk", "contact-email"].forEach((id) => {
      const el = $(id);
      if (el) el.addEventListener("change", () => { saveSettings(); if (id === "preset") renderWeights(); });
    });
    document.querySelectorAll('input[name="required-indexing"]').forEach((el) => el.addEventListener("change", saveSettings));

    // overrides upload
    $("overrides-upload").addEventListener("change", async (event) => {
      const file = event.target.files && event.target.files[0];
      const statusEl = $("overrides-status");
      if (!file) { overrides = {}; setStatus(statusEl, ""); return; }
      try {
        const text = await file.text();
        overrides = E.loadOverridesCsv(text);
        const count = Object.keys(overrides).length;
        setStatus(statusEl, `Loaded ${count} override row(s).`, "ok");
      } catch (err) {
        overrides = {};
        setStatus(statusEl, "Could not read overrides: " + (err && err.message ? err.message : String(err)), "bad");
      }
    });

    // templates
    const downloadOverridesTemplate = () => downloadText("findme_metrics_overrides_template.csv", OVERRIDE_TEMPLATE, "text/csv;charset=utf-8");
    $("download-overrides-template").addEventListener("click", downloadOverridesTemplate);
    $("download-overrides-template-2").addEventListener("click", downloadOverridesTemplate);
    $("download-batch-template").addEventListener("click", () => downloadText("findme_batch_template.csv", BATCH_TEMPLATE, "text/csv;charset=utf-8"));

    // clear cache
    $("clear-cache").addEventListener("click", () => {
      const removed = cache.clear();
      const btn = $("clear-cache");
      const original = btn.textContent;
      btn.textContent = `Cleared ${removed} cached response(s)`;
      setTimeout(() => { btn.textContent = original; }, 2200);
    });

    // single form
    $("single-form").addEventListener("submit", handleSingleSubmit);
    $("single-clear").addEventListener("click", () => {
      $("single-form").reset();
      $("ms-language").value = "en";
      showError($("single-error"), "");
      $("single-results").innerHTML = "";
      revokeAll(singleBlobUrls);
      singleResult = null;
    });
    document.querySelectorAll("[data-sample]").forEach((btn) => {
      btn.addEventListener("click", () => fillSample(btn.getAttribute("data-sample")));
    });

    // batch
    $("batch-upload").addEventListener("change", handleBatchFile);
    $("batch-run").addEventListener("click", handleBatchRun);
  }

  async function loadSeed() {
    try {
      const response = await fetch("seed_journals.json", { cache: "no-cache" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      seedPayload = await response.json();
      if (!seedPayload || !Array.isArray(seedPayload.journals)) throw new Error("Invalid seed catalog format");
    } catch (err) {
      seedPayload = null;
      const banner = $("app-banner");
      banner.hidden = false;
      banner.textContent = "Could not load the curated seed catalog (seed_journals.json). " +
        "If you are opening this page directly from disk, serve the docs folder with a local web server " +
        "(for example: python -m http.server 8000 -d docs). " +
        "Details: " + (err && err.message ? err.message : String(err));
    }
  }

  function init() {
    try {
      const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "null");
      applySettingsToForm(saved);
    } catch (_) { /* ignore */ }
    if (window.matchMedia && window.matchMedia("(max-width: 1050px)").matches) {
      $("sidebar-body").hidden = true;
      $("toggle-sidebar").textContent = "Show settings";
      $("toggle-sidebar").setAttribute("aria-expanded", "false");
    }
    renderWeights();
    buildGuideChecklist();
    wireEvents();
    seedReady = loadSeed();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
