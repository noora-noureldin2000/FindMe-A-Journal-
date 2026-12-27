/* FindMe client-side DOCX + ZIP builder (no dependencies).
 * Mirrors findme/report.py output structure and styling closely enough for Word/LibreOffice.
 */
(function (root, factory) {
  const Engine = (typeof module !== "undefined" && module.exports)
    ? require("./engine.js")
    : (root ? root.FindMeEngine : null);
  const api = factory(Engine);
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.FindMeDocx = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (Engine) {
  "use strict";

  if (!Engine) throw new Error("FindMeDocx requires FindMeEngine to be loaded first.");

  const NAVY = "1F3B57";
  const GREEN = "0B6E4F";
  const GRAY = "555555";
  const BORDER = "C9D3DD";
  const BOX = "EAF1F7";
  const ROWALT = "F7F9FC";
  const WHITE = "FFFFFF";
  const USABLE_WIDTH_IN = 7.2;
  const USABLE_TWIPS = 10368;
  const W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
  const R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";

  const ARABIC_RE = /[\u0600-\u06FF]/g;
  const LATIN_RE = /[A-Za-z]/g;

  const encoder = new TextEncoder();

  function bytesOf(value) {
    if (value instanceof Uint8Array) return value;
    if (value instanceof ArrayBuffer) return new Uint8Array(value);
    return encoder.encode(String(value ?? ""));
  }

  function xmlEscape(value) {
    return String(value ?? "")
      .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  }

  function truncate(text, limit) { return Engine.truncate(text, limit); }
  function fmtApc(apc) { return Engine.fmtApc(apc); }
  function round2(value) { return Engine.roundTo(Number(value), 2); }

  function isRtl(text) {
    const s = String(text || "");
    const arabic = (s.match(ARABIC_RE) || []).length;
    const latin = (s.match(LATIN_RE) || []).length;
    return arabic >= 3 && arabic > latin * 0.6;
  }

  function runXml(text, opts) {
    opts = opts || {};
    const size = opts.size || 9.5;
    const rtl = Boolean(opts.rtl);
    const props = [];
    props.push(`<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>`);
    if (opts.bold) props.push("<w:b/>");
    if (opts.italic) props.push("<w:i/>");
    if (opts.color) props.push(`<w:color w:val="${opts.color}"/>`);
    const halfPoints = Math.max(1, Math.round(size * 2));
    props.push(`<w:sz w:val="${halfPoints}"/><w:szCs w:val="${halfPoints}"/>`);
    if (rtl) props.push("<w:rtl/>");
    return `<w:r><w:rPr>${props.join("")}</w:rPr><w:t xml:space="preserve">${xmlEscape(text)}</w:t></w:r>`;
  }

  function pPrXml(opts) {
    opts = opts || {};
    const parts = [];
    if (opts.style) parts.push(`<w:pStyle w:val="${opts.style}"/>`);
    if (opts.keepNext) parts.push("<w:keepNext/>");
    if (opts.bidi) parts.push("<w:bidi/>");
    const spacing = [];
    if (opts.before !== undefined) spacing.push(`w:before="${Math.round(opts.before * 20)}"`);
    if (opts.after !== undefined) spacing.push(`w:after="${Math.round(opts.after * 20)}"`);
    if (opts.line !== undefined) spacing.push(`w:line="${Math.round(opts.line * 240)}" w:lineRule="auto"`);
    if (spacing.length) parts.push(`<w:spacing ${spacing.join(" ")}/>`);
    if (opts.indentLeft !== undefined || opts.hanging !== undefined) {
      const ind = [];
      if (opts.indentLeft !== undefined) ind.push(`w:left="${Math.round(opts.indentLeft * 1440)}"`);
      if (opts.hanging !== undefined) ind.push(`w:hanging="${Math.round(opts.hanging * 1440)}"`);
      parts.push(`<w:ind ${ind.join(" ")}/>`);
    }
    if (opts.align) parts.push(`<w:jc w:val="${opts.align}"/>`);
    return parts.length ? `<w:pPr>${parts.join("")}</w:pPr>` : "";
  }

  function paraText(text, opts) {
    opts = opts || {};
    const rtl = opts.rtl !== undefined ? opts.rtl : isRtl(text);
    const merged = Object.assign({}, opts, { rtl });
    if (rtl && !opts.align) merged.align = "right";
    if (rtl) merged.bidi = true;
    const run = runXml(text, {
      size: opts.size || 9.5,
      bold: Boolean(opts.bold),
      italic: Boolean(opts.italic),
      color: opts.color || null,
      rtl,
    });
    return `<w:p>${pPrXml(merged)}${run}</w:p>`;
  }

  function paraRuns(runs, opts) {
    opts = opts || {};
    return `<w:p>${pPrXml(opts)}${runs.join("")}</w:p>`;
  }

  function bulletPara(label, text, size) {
    size = size || 9.1;
    const parts = [runXml("• ", { size, bold: false })];
    if (label) {
      parts.push(runXml(label + ": ", { size, bold: true }));
    }
    const body = String(text || "");
    const rtl = isRtl(body);
    parts.push(runXml(body, { size, rtl }));
    const opts = { after: 2.5, line: 1.05, indentLeft: 0.25, hanging: 0.18 };
    if (rtl) { opts.bidi = true; opts.align = "right"; }
    return `<w:p>${pPrXml(opts)}${parts.join("")}</w:p>`;
  }

  function plainBulletPara(text, size) {
    size = size || 8.6;
    const rtl = isRtl(text);
    const opts = { after: 2, line: 1.05, indentLeft: 0.25, hanging: 0.18 };
    if (rtl) { opts.bidi = true; opts.align = "right"; }
    return `<w:p>${pPrXml(opts)}${runXml("• ", { size })}${runXml(text, { size, rtl })}</w:p>`;
  }

  function sectionHeading(text) {
    const rtl = isRtl(text);
    return `<w:p>${pPrXml({ style: "Heading1", keepNext: true, before: 11, after: 4, line: 1.0, bidi: rtl, align: rtl ? "right" : null })}${runXml(text, { size: 14.5, bold: true, color: NAVY, rtl })}</w:p>`;
  }

  function profileHeading(text) {
    const rtl = isRtl(text);
    return `<w:p>${pPrXml({ style: "Heading2", keepNext: true, before: 8, after: 2, line: 1.0, bidi: rtl, align: rtl ? "right" : null })}${runXml(text, { size: 11.2, bold: true, color: NAVY, rtl })}</w:p>`;
  }

  function cellParagraphs(value, opts) {
    opts = opts || {};
    const items = Array.isArray(value) ? value : String(value === null || value === undefined ? "" : value).split("\n");
    const size = opts.size || 8.5;
    const paragraphs = [];
    for (const item of items) {
      const textValue = String(item);
      const rtl = isRtl(textValue);
      paragraphs.push(`<w:p>${pPrXml({ before: 0, after: 1.5, line: 1.02, bidi: rtl, align: rtl ? "right" : null })}${runXml(textValue, {
        size,
        bold: Boolean(opts.bold),
        color: opts.color || null,
        rtl,
      })}</w:p>`);
    }
    return paragraphs.length ? paragraphs.join("") : "<w:p/>";
  }

  function cellBordersXml(color, size) {
    const s = size || 4;
    const side = (name) => `<w:${name} w:val="single" w:sz="${s}" w:space="0" w:color="${color || BORDER}"/>`;
    return `<w:tcBorders>${side("top")}${side("left")}${side("bottom")}${side("right")}</w:tcBorders>`;
  }

  function cellMarginsXml(top, bottom, left, right) {
    return `<w:tcMar><w:top w:w="${top}" w:type="dxa"/><w:left w:w="${left}" w:type="dxa"/><w:bottom w:w="${bottom}" w:type="dxa"/><w:right w:w="${right}" w:type="dxa"/></w:tcMar>`;
  }

  function tableCellXml(widthTwips, textValue, opts) {
    opts = opts || {};
    const fill = opts.fill || WHITE;
    const borderColor = opts.borderColor || BORDER;
    const margins = opts.margins || [55, 55, 85, 85];
    const tcPr = `<w:tcPr><w:tcW w:w="${Math.round(widthTwips)}" w:type="dxa"/>` +
      `<w:shd w:val="clear" w:color="auto" w:fill="${fill}"/>` +
      cellBordersXml(borderColor, opts.borderSize) +
      cellMarginsXml(margins[0], margins[1], margins[2], margins[3]) +
      `</w:tcPr>`;
    const body = cellParagraphs(textValue, opts);
    return `<w:tc>${tcPr}${body}</w:tc>`;
  }

  function tableXml(headers, rows, widths, opts) {
    opts = opts || {};
    const totalWidth = opts.totalWidth || USABLE_WIDTH_IN;
    const rawWidths = widths && widths.length ? widths.slice() : headers.map(() => 1);
    const sum = rawWidths.reduce((a, b) => a + b, 0) || 1;
    const normWidths = rawWidths.map((w) => w * (totalWidth / sum));
    const twipsWidths = normWidths.map((w) => Math.round(w * 1440));
    const size = opts.size || 8.3;
    const headerSize = opts.headerSize || size;
    const grid = `<w:tblGrid>${twipsWidths.map((w) => `<w:gridCol w:w="${w}"/>`).join("")}</w:tblGrid>`;
    const tblPr = `<w:tblPr><w:tblW w:w="${USABLE_TWIPS}" w:type="dxa"/><w:jc w:val="center"/><w:tblLayout w:type="fixed"/>` +
      `<w:tblBorders>${["top", "left", "bottom", "right", "insideH", "insideV"].map((side) => `<w:${side} w:val="single" w:sz="4" w:space="0" w:color="${BORDER}"/>`).join("")}</w:tblBorders>` +
      `</w:tblPr>`;

    const headerCells = headers.map((h, idx) => tableCellXml(twipsWidths[idx], h, {
      fill: NAVY, borderColor: NAVY, size: headerSize, bold: true, color: WHITE,
    })).join("");
    const headerRow = `<w:tr><w:trPr><w:tblHeader w:val="true"/></w:trPr>${headerCells}</w:tr>`;

    const bodyRows = rows.map((row, rIdx) => {
      const fill = rIdx % 2 === 1 ? ROWALT : WHITE;
      const cells = row.map((value, cIdx) => tableCellXml(twipsWidths[cIdx], value, {
        fill,
        borderColor: BORDER,
        size,
        bold: Boolean(opts.firstColBold && cIdx === 0),
      })).join("");
      return `<w:tr>${cells}</w:tr>`;
    }).join("");

    return `<w:tbl>${tblPr}${grid}${headerRow}${bodyRows}</w:tbl>`;
  }

  function infoBoxXml(text, opts) {
    opts = opts || {};
    const size = opts.size || 8.6;
    const fill = opts.fill || BOX;
    const borderColor = opts.borderColor || "BFD1E3";
    const tcPr = `<w:tcPr><w:tcW w:w="${USABLE_TWIPS}" w:type="dxa"/>` +
      `<w:shd w:val="clear" w:color="auto" w:fill="${fill}"/>` +
      cellBordersXml(borderColor, 4) +
      cellMarginsXml(90, 90, 120, 120) +
      `</w:tcPr>`;
    const body = cellParagraphs(text, { size, color: "1B2B3A" });
    const tblPr = `<w:tblPr><w:tblW w:w="${USABLE_TWIPS}" w:type="dxa"/><w:jc w:val="center"/><w:tblLayout w:type="fixed"/></w:tblPr>`;
    return `<w:tbl>${tblPr}<w:tblGrid><w:gridCol w:w="${USABLE_TWIPS}"/></w:tblGrid><w:tr><w:trPr><w:cantSplit/></w:trPr><w:tc>${tcPr}${body}</w:tc></w:tr></w:tbl>`;
  }

  // ---------------------------------------------------------------------------
  // Report helpers (mirrors findme/report.py)
  // ---------------------------------------------------------------------------
  function shortName(cand, limit) { return truncate(cand.name, limit || 58); }

  function whyItFits(cand) {
    let text = cand.scope && cand.scope.trim()
      ? cand.scope.trim()
      : "Scope description was not available from the free metadata APIs. Read the journal's Aims & Scope and the titles of its latest three issues before submitting.";
    if (cand.scope_terms && cand.scope_terms.length) {
      text += " Overlapping terms with your manuscript: " + cand.scope_terms.slice(0, 8).join(", ") + ".";
    }
    return text;
  }

  function scopeEvidence(cand, settings) {
    const bits = [];
    if (cand.evidence_titles && cand.evidence_titles.length) {
      const shown = cand.evidence_titles.slice(0, 4).map((t) => truncate(t, 120)).join("”; “");
      bits.push(`Recent OpenAlex-indexed articles in this journal with related titles: “${shown}”.`);
    } else if (!settings.live) {
      bits.push("Curated catalog entry: live OpenAlex similar-article evidence was not requested (offline mode). Confirm scope by reading the latest three issues.");
    } else {
      bits.push("OpenAlex returned no matched recent articles for this venue in the searched window; confirm scope by reading the latest three issues.");
    }
    if (cand.topics && cand.topics.length) bits.push("OpenAlex topics: " + cand.topics.slice(0, 6).join("; ") + ".");
    if (cand.subjects && cand.subjects.length) bits.push("Subject areas: " + cand.subjects.slice(0, 5).join("; ") + ".");
    return bits.join(" ");
  }

  function metricsDetail(cand) {
    const m = cand.metrics || {};
    const bits = [];
    if (m.jif !== null && m.jif !== undefined && m.jif !== "") {
      const year = m.jif_year ? ` (${m.jif_year})` : "";
      const q = m.jcr_quartile ? `; ${m.jcr_quartile}` : "";
      bits.push(`JIF ${m.jif}${year}${q}.`);
    } else {
      bits.push("JIF/JCR quartile: not available from free APIs (not in JCR or not verified) — confirm in Clarivate JCR.");
    }
    if (m.citescore !== null && m.citescore !== undefined && m.citescore !== "") {
      const year = m.citescore_year ? ` (${m.citescore_year})` : "";
      bits.push(`CiteScore ${m.citescore}${year}.`);
    } else {
      bits.push("CiteScore: not fetched automatically — verify in Scopus Sources.");
    }
    if (m.scopus_quartiles) bits.push("Scopus/Scimago quartile information: " + String(m.scopus_quartiles) + ".");
    if (m.sjr !== null && m.sjr !== undefined && m.sjr !== "") bits.push(`SJR ${m.sjr}.`);
    const oaBits = [];
    if (m.two_year_citedness !== null && m.two_year_citedness !== undefined && m.two_year_citedness !== "") {
      oaBits.push(`2-year mean citedness ${round2(m.two_year_citedness)}`);
    }
    if (m.h_index !== null && m.h_index !== undefined && m.h_index !== "") oaBits.push(`H-index ${m.h_index}`);
    if (m.works_count !== null && m.works_count !== undefined && m.works_count !== "") oaBits.push(`works indexed ${m.works_count}`);
    if (oaBits.length) bits.push("OpenAlex metrics: " + oaBits.join("; ") + ".");
    bits.push("Verify JIF/quartiles in the official Clarivate JCR and Scopus Sources before relying on them for promotion or funding.");
    return bits.join(" ");
  }

  function indexingDetail(cand) {
    const bits = [];
    for (const db of ["pubmed", "scopus", "wos", "doaj"]) {
      const item = (cand.indexing || {})[db] || {};
      const status = item.status || "unknown";
      let text = `${Engine.INDEXING_LABELS[db]}: ${Engine.statusLabel(status)}`;
      const evidence = String(item.evidence || "").trim().replace(/\.+$/g, "");
      if (evidence) text += ` — ${truncate(evidence, 210).replace(/\.+$/g, "")}`;
      if (item.checked_at && ["verified", "verified_esci", "verified_pmc", "listed_not_indexed", "not_found"].includes(status)) {
        text += ` (checked ${item.checked_at})`;
      }
      bits.push(text + ".");
    }
    return bits.join(" ");
  }

  function apcDetail(cand, settings) {
    let base;
    if (cand.apc_usd === null || cand.apc_usd === undefined) {
      base = "Mandatory APC not confirmed automatically. Check the journal's official fee page before submitting.";
    } else if (Number(cand.apc_usd) <= 0) {
      base = "USD 0 mandatory APC — no mandatory article processing charge.";
    } else {
      base = `Mandatory APC: USD ${Math.round(Number(cand.apc_usd)).toLocaleString("en-US")}.`;
      if (Number(cand.apc_usd) > settings.apc_budget_usd) {
        base += ` This is above the stated budget of USD ${Math.round(settings.apc_budget_usd).toLocaleString("en-US")}.`;
      } else {
        base += ` Within the stated budget of USD ${Math.round(settings.apc_budget_usd).toLocaleString("en-US")}.`;
      }
    }
    if (cand.apc_note) base += " " + cand.apc_note;
    base += " Confirm currency, VAT, waivers and any subscription/no-APC route at acceptance.";
    return base;
  }

  function languageDetail(manuscript, cand) {
    const msCode = String(manuscript.language || "en").toLowerCase();
    const msName = Engine.LANGUAGE_NAMES[msCode] || msCode.toUpperCase();
    const langs = cand.languages && cand.languages.length ? cand.languages.join(", ") : "Not verified automatically — check the journal's author guidelines";
    let text = `Manuscript language: ${msName}. Journal languages: ${langs}.`;
    if (cand.language_fit >= 0.95) text += " Direct language match.";
    else if (cand.language_fit <= 0.45) text += " The manuscript language is not accepted directly; translation and academic editing are required before submission (a separate cost and time commitment).";
    else if (cand.language_fit < 0.9) text += " Language fit is not confirmed automatically; verify the journal's language policy.";
    return text;
  }

  function predatoryDetail(cand) {
    const risk = cand.risk || {};
    const level = risk.risk || "moderate";
    const bits = [`Automated risk screen: ${Engine.riskLabel(level)}.`];
    const positives = (risk.positives || []).map((p) => String(p).replace(/\.+$/g, ""));
    if (positives.length) bits.push("Positive signals: " + positives.slice(0, 4).join("; ") + ".");
    const flags = (risk.flags || []).map((f) => String(f).replace(/\.+$/g, ""));
    if (flags.length) bits.push("RED FLAGS: " + flags.slice(0, 4).join("; ") + ".");
    const warnings = (risk.warnings || []).map((w) => String(w).replace(/\.+$/g, ""));
    if (warnings.length) bits.push("Warnings / gaps: " + warnings.slice(0, 4).join("; ") + ".");
    const website = risk.website || {};
    if (website.scanned) {
      bits.push(`Website scan of ${website.url || cand.homepage || ""} returned ${(website.flags || []).length} red-flag phrase(s) and ${(website.warnings || []).length} warning(s).`);
    } else if (website.error) {
      bits.push("Website scan was not completed (" + truncate(website.error, 100) + ").");
    }
    bits.push("Automated screening is advisory; complete the manual checks in Section 9 before submitting or paying any fee.");
    return bits.join(" ");
  }

  function risksDetail(cand, settings) {
    const risks = [];
    for (const warning of cand.warnings || []) {
      if (!risks.includes(warning)) risks.push(warning);
    }
    if (cand.language_fit <= 0.45) risks.push("Language barrier: translation/editing required; budget time and cost.");
    if (cand.apc_usd === null || cand.apc_usd === undefined) {
      risks.push("APC not confirmed; do not assume it is free.");
    } else if (Number(cand.apc_usd) > settings.apc_budget_usd) {
      risks.push(`APC (USD ${Math.round(Number(cand.apc_usd)).toLocaleString("en-US")}) exceeds your stated budget of USD ${Math.round(settings.apc_budget_usd).toLocaleString("en-US")}.`);
    }
    if (typeof cand.review_days === "number" && cand.review_days >= 240) {
      risks.push("Long review/publication cycle (estimate); plan for several months.");
    }
    if (!(cand.metrics || {}).scopus_quartiles && !(cand.metrics || {}).jcr_quartile) {
      risks.push("Quartile not verified automatically; confirm in JCR/Scopus before relying on it.");
    }
    const missingIndex = Engine.unverifiedDatabases(cand);
    if (missingIndex.length) risks.push("Indexing not automatically verified for: " + missingIndex.join(", ") + ".");
    if ((cand.risk || {}).risk === "moderate") {
      risks.push("Predatory screen is moderate/unclear; complete manual checks before submitting.");
    }
    if (settings.live && !(cand.evidence_titles || []).length) {
      risks.push("No similar recent articles matched in OpenAlex; confirm scope by reading the latest three issues.");
    }
    if (cand.source === "seed") {
      risks.push("Some metadata comes from the curated seed catalog; re-verify fees, quartiles and indexing on official pages.");
    }
    if (!risks.length) risks.push("No major risk found by automated screening; manual verification is still required before submission.");
    const cleaned = risks.slice(0, 7).map((r) => String(r).trim().replace(/\.+$/g, "")).filter(Boolean);
    return cleaned.map((r) => r + ".").join(" ");
  }

  function verdict(cand, rank, settings) {
    const labels = {
      scope: "scope fit", indexing: "indexing strength", cost: "low cost",
      speed: "faster review", transparency: "transparency/predatory-screen signals", language: "language fit",
    };
    const ordered = Object.entries(cand.score_parts || {}).sort((a, b) => b[1] - a[1]);
    const strengths = ordered.slice(0, 2).map(([k]) => labels[k] || k).join(", ");
    let text;
    if (rank === 1) {
      text = `Best overall fit in this shortlist (fit ${cand.fit_score}/100; ${Engine.fitOutOfFive(cand)}/5). Submit first if the manuscript meets the journal's language and formatting requirements.`;
    } else {
      text = `Alternative ranked #${rank} (fit ${cand.fit_score}/100; ${Engine.fitOutOfFive(cand)}/5). Relative strengths: ${strengths}.`;
    }
    if (cand.language_fit <= 0.45) text += " Requires translation into an accepted language before submission.";
    if (cand.apc_usd !== null && cand.apc_usd !== undefined && Number(cand.apc_usd) > settings.apc_budget_usd) {
      text += " APC is above the stated budget.";
    }
    if ((cand.risk || {}).risk === "high") text += " High predatory-screen risk: do not submit until resolved.";
    return text;
  }

  function budgetOutOfPocket(cand, budget) {
    if (cand.apc_usd === null || cand.apc_usd === undefined) return "Verify";
    const apc = Number(cand.apc_usd);
    if (apc <= 0) return "USD 0";
    if (apc <= budget) return `USD ${Math.round(apc).toLocaleString("en-US")} (within budget)`;
    return `USD ${Math.round(apc).toLocaleString("en-US")} (above budget by USD ${Math.round(apc - budget).toLocaleString("en-US")})`;
  }

  function shortlistRows(journals) {
    return journals.map((cand, idx) => [
      String(idx + 1),
      cand.name,
      Engine.indexingSummary(cand),
      Engine.quartileSummary(cand) + "\n" + Engine.metricSummary(cand),
      fmtApc(cand.apc_usd),
      `${Engine.fitOutOfFive(cand)}/5 (${Math.round(cand.fit_score)})`,
      Engine.riskLabel((cand.risk || {}).risk || "moderate").split(" (")[0],
    ]);
  }

  function ladderRows(manuscript, journals, settings) {
    if (!journals.length) return [];
    const rows = [];
    const maxBy = (arr, key) => arr.reduce((best, c) => (key(c) > key(best) ? c : best), arr[0]);

    const bestScope = maxBy(journals, (c) => c.scope_score);
    rows.push([
      "Best scope fit",
      bestScope.name,
      `Scope fit ${Math.round((bestScope.score_parts || {}).scope || 0)}/100` +
        ((bestScope.scope_terms || []).length ? `; overlapping terms: ${bestScope.scope_terms.slice(0, 4).join(", ")}` : "") + ".",
    ]);

    const costCandidates = journals.filter((c) => c.apc_usd !== null && c.apc_usd !== undefined);
    if (costCandidates.length) {
      const cheapest = costCandidates.reduce((best, c) => {
        const diff = Number(c.apc_usd) - Number(best.apc_usd);
        if (diff < 0) return c;
        if (diff === 0 && c.fit_score > best.fit_score) return c;
        return best;
      }, costCandidates[0]);
      rows.push([
        "Lowest out-of-pocket APC",
        cheapest.name,
        (cheapest.apc_usd !== null && Number(cheapest.apc_usd) !== 0)
          ? `APC ${fmtApc(cheapest.apc_usd)}; ${cheapest.apc_note || "verify fee route"}.`
          : "Zero mandatory APC.",
      ]);
    }

    const bestIndex = maxBy(journals, (c) => (c.score_parts || {}).indexing || 0);
    rows.push([
      "Strongest verified indexing",
      bestIndex.name,
      Engine.indexingSummary(bestIndex) + ".",
    ]);

    const speedCandidates = journals.filter((c) => typeof c.review_days === "number" && c.review_days > 0);
    if (speedCandidates.length) {
      const fastest = speedCandidates.reduce((best, c) => {
        if (c.review_days < best.review_days) return c;
        if (c.review_days === best.review_days && c.fit_score > best.fit_score) return c;
        return best;
      }, speedCandidates[0]);
      rows.push(["Fastest review / publication timeline", fastest.name, fastest.review_time]);
    }

    const msCode = String(manuscript.language || "en").toLowerCase();
    const direct = journals.filter((c) => c.language_fit >= 0.95);
    if (direct.length) {
      const bestLang = maxBy(direct, (c) => c.fit_score);
      rows.push([
        "No translation required (direct language match)",
        bestLang.name,
        "Direct language match for " + (Engine.LANGUAGE_NAMES[msCode] || msCode.toUpperCase()) + ".",
      ]);
    } else {
      rows.push([
        "No translation required (direct language match)",
        "None in this shortlist",
        "No shortlisted journal accepts the manuscript language directly; translation is required for the listed options.",
      ]);
    }

    const wosOk = journals.filter((c) => ["verified", "verified_esci"].includes(((c.indexing || {}).wos || {}).status));
    if (wosOk.length) {
      const bestWos = maxBy(wosOk, (c) => c.fit_score);
      rows.push([
        "Web of Science–indexed route",
        bestWos.name,
        "WoS status: " + Engine.statusLabel(((bestWos.indexing || {}).wos || {}).status || "") + ".",
      ]);
    } else {
      rows.push([
        "Web of Science–indexed route",
        "None verified — check manually",
        "No shortlisted journal has verified WoS indexing; use Clarivate MJL by ISSN or enable an override.",
      ]);
    }

    const pubmedOk = journals.filter((c) => ["verified", "verified_pmc"].includes(((c.indexing || {}).pubmed || {}).status));
    if (pubmedOk.length) {
      const bestPubmed = maxBy(pubmedOk, (c) => c.fit_score);
      rows.push([
        "PubMed/MEDLINE route",
        bestPubmed.name,
        "PubMed status: " + Engine.statusLabel(((bestPubmed.indexing || {}).pubmed || {}).status || "") + ".",
      ]);
    }
    return rows;
  }

  // ---------------------------------------------------------------------------
  // Document package parts
  // ---------------------------------------------------------------------------
  const CONTENT_TYPES_XML = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>`;

  const ROOT_RELS_XML = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>`;

  const DOC_RELS_XML = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>`;

  const STYLES_XML = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="${W_NS}">
<w:docDefaults>
<w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/><w:sz w:val="19"/><w:szCs w:val="19"/><w:color w:val="1B1B1B"/></w:rPr></w:rPrDefault>
<w:pPrDefault><w:pPr><w:spacing w:after="60" w:line="252" w:lineRule="auto"/></w:pPr></w:pPrDefault>
</w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="220" w:after="80" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:b/><w:color w:val="${NAVY}"/><w:sz w:val="29"/><w:szCs w:val="29"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="160" w:after="40" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:b/><w:color w:val="${NAVY}"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>`;

  function coreXml(title, generatedAt) {
    const nowIso = new Date().toISOString().replace(/\.\d+Z$/, "Z");
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>${xmlEscape(title)}</dc:title>
<dc:creator>FindMe Journal Fit Finder</dc:creator>
<cp:lastModifiedBy>FindMe Journal Fit Finder</cp:lastModifiedBy>
<dc:subject>Scope-first journal recommendations with indexing and predatory-journal screening</dc:subject>
<dcterms:created xsi:type="dcterms:W3CDTF">${nowIso}</dcterms:created>
<dcterms:modified xsi:type="dcterms:W3CDTF">${nowIso}</dcterms:modified>
</cp:coreProperties>`;
  }

  const APP_XML = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
<Application>FindMe Journal Fit Finder</Application>
<DocSecurity>0</DocSecurity>
<ScaleCrop>false</ScaleCrop>
<Company>FindMe</Company>
<LinksUpToDate>false</LinksUpToDate>
<SharedDoc>false</SharedDoc>
<HyperlinksChanged>false</HyperlinksChanged>
<AppVersion>1.0</AppVersion>
</Properties>`;

  function footerXml(generatedAt) {
    const text = `Journal Options Report  |  ${generatedAt}  |  Verify all metrics on Scopus/JCR before submission  |  Page `;
    const run = runXml(text, { size: 7.5, color: "777777" });
    const field = `<w:r><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="15"/><w:color w:val="777777"/></w:rPr>` +
      `<w:fldChar w:fldCharType="begin"/><w:instrText xml:space="preserve"> PAGE </w:instrText><w:fldChar w:fldCharType="separate"/><w:t>1</w:t><w:fldChar w:fldCharType="end"/></w:r>`;
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="${W_NS}" xmlns:r="${R_NS}"><w:p><w:pPr><w:jc w:val="center"/></w:pPr>${run}${field}</w:p></w:ftr>`;
  }

  function documentWrapper(bodyXml) {
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="${W_NS}" xmlns:r="${R_NS}"><w:body>${bodyXml}<w:sectPr><w:footerReference w:type="default" r:id="rId2"/><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="864" w:right="936" w:bottom="864" w:left="936" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>`;
  }

  // ---------------------------------------------------------------------------
  // ZIP (store method; sufficient for DOCX and simple report archives)
  // ---------------------------------------------------------------------------
  let crcTable = null;
  function getCrcTable() {
    if (crcTable) return crcTable;
    crcTable = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
      crcTable[n] = c >>> 0;
    }
    return crcTable;
  }
  function crc32(bytes) {
    const table = getCrcTable();
    let crc = 0xFFFFFFFF;
    for (let i = 0; i < bytes.length; i++) crc = (table[(crc ^ bytes[i]) & 0xFF] ^ (crc >>> 8)) >>> 0;
    return (crc ^ 0xFFFFFFFF) >>> 0;
  }
  function concatBytes(chunks) {
    const total = chunks.reduce((sum, c) => sum + c.length, 0);
    const out = new Uint8Array(total);
    let offset = 0;
    for (const c of chunks) { out.set(c, offset); offset += c.length; }
    return out;
  }
  function makeZip(files) {
    const now = new Date();
    const dosTime = ((now.getHours() & 0x1F) << 11) | ((now.getMinutes() & 0x3F) << 5) | Math.floor(now.getSeconds() / 2);
    const dosDate = (((now.getFullYear() - 1980) & 0x7F) << 9) | (((now.getMonth() + 1) & 0x0F) << 5) | (now.getDate() & 0x1F);
    const localChunks = [];
    const centralChunks = [];
    let offset = 0;
    for (const file of files) {
      const nameBytes = encoder.encode(file.name);
      const data = bytesOf(file.data);
      const crc = crc32(data);
      const localHeader = new Uint8Array(30 + nameBytes.length);
      const lv = new DataView(localHeader.buffer);
      lv.setUint32(0, 0x04034b50, true);
      lv.setUint16(4, 20, true);
      lv.setUint16(6, 0x0800, true); // UTF-8 names
      lv.setUint16(8, 0, true);      // store
      lv.setUint16(10, dosTime, true);
      lv.setUint16(12, dosDate, true);
      lv.setUint32(14, crc, true);
      lv.setUint32(18, data.length, true);
      lv.setUint32(22, data.length, true);
      lv.setUint16(26, nameBytes.length, true);
      lv.setUint16(28, 0, true);
      localHeader.set(nameBytes, 30);
      localChunks.push(localHeader, data);

      const central = new Uint8Array(46 + nameBytes.length);
      const cv = new DataView(central.buffer);
      cv.setUint32(0, 0x02014b50, true);
      cv.setUint16(4, 20, true);
      cv.setUint16(6, 20, true);
      cv.setUint16(8, 0x0800, true);
      cv.setUint16(10, 0, true);
      cv.setUint16(12, dosTime, true);
      cv.setUint16(14, dosDate, true);
      cv.setUint32(16, crc, true);
      cv.setUint32(20, data.length, true);
      cv.setUint32(24, data.length, true);
      cv.setUint16(28, nameBytes.length, true);
      cv.setUint16(30, 0, true);
      cv.setUint16(32, 0, true);
      cv.setUint16(34, 0, true);
      cv.setUint16(36, 0, true);
      cv.setUint32(38, 0, true);
      cv.setUint32(42, offset, true);
      central.set(nameBytes, 46);
      centralChunks.push(central);
      offset += localHeader.length + data.length;
    }
    const centralSize = centralChunks.reduce((sum, c) => sum + c.length, 0);
    const eocd = new Uint8Array(22);
    const ev = new DataView(eocd.buffer);
    ev.setUint32(0, 0x06054b50, true);
    ev.setUint16(4, 0, true);
    ev.setUint16(6, 0, true);
    ev.setUint16(8, files.length, true);
    ev.setUint16(10, files.length, true);
    ev.setUint32(12, centralSize, true);
    ev.setUint32(16, offset, true);
    ev.setUint16(20, 0, true);
    return concatBytes([...localChunks, ...centralChunks, eocd]);
  }

  // ---------------------------------------------------------------------------
  // Report builder
  // ---------------------------------------------------------------------------
  function buildReport(opts) {
    const manuscript = opts.manuscript;
    const journals = opts.journals || [];
    const settings = opts.settings;
    const generatedAt = opts.generatedAt;
    const candidatesScreened = opts.candidatesScreened || 0;
    const warnings = opts.warnings || [];
    const otherCandidates = opts.otherCandidates || [];

    const blocks = [];

    // Title block
    blocks.push(paraText("Journal Options Report", { size: 21, bold: true, color: NAVY, before: 0, after: 2 }));
    blocks.push(paraText("Manuscript: " + truncate(manuscript.title, 220), { size: 12.5, bold: true, color: GREEN, after: 1 }));
    const preparedFor = (manuscript.author || "").trim() || "the author(s)";
    blocks.push(paraText(
      `Prepared for ${preparedFor}  |  Prepared ${generatedAt}  |  ${journals.length} journal recommendation(s)  |  Scope-first · indexing-checked · predatory-screen included`,
      { size: 8.3, color: GRAY, after: 6 }
    ));

    // 1. Manuscript snapshot
    blocks.push(sectionHeading("1. Manuscript snapshot"));
    const abstractText = (manuscript.abstract || "").trim() || "No abstract supplied.";
    const keywords = (manuscript.keywords && manuscript.keywords.length)
      ? manuscript.keywords
      : Engine.extractTerms(Engine.manuscriptFullText(manuscript), 10);
    const snapshotRows = [
      ["Full title", manuscript.title],
      ["Author / prepared for", (manuscript.author || "").trim() || "Not provided"],
      ["Field / focus", (manuscript.field || "").trim() || "Not provided"],
      ["Keywords", keywords.length ? keywords.join(", ") : "Not provided"],
      ["Language", Engine.LANGUAGE_NAMES[String(manuscript.language || "en").toLowerCase()] || manuscript.language || "English"],
      ["Abstract", abstractText],
    ];
    if ((manuscript.notes || "").trim()) snapshotRows.push(["Author notes", manuscript.notes.trim()]);
    blocks.push(tableXml(["Item", "Detail"], snapshotRows, [1.25, 5.95], { size: 8.3, firstColBold: true }));

    // 2. How the shortlist was built
    blocks.push(sectionHeading("2. How the shortlist was built"));
    const weights = settings.weights || {};
    const methodText =
      "This is a scope-first, cost-aware comparison — not a citation-count ranking. " +
      (settings.live
        ? "Candidates came from recent OpenAlex articles semantically similar to this manuscript and from a curated seed catalog. "
        : "Candidates came from the curated seed catalog only (live OpenAlex discovery was off). ") +
      "Each candidate was assessed on six criteria: (1) scope fit from title/abstract similarity, overlapping terms and similar recent articles; " +
      "(2) indexing verified where possible against PubMed/MEDLINE, Scopus, Web of Science and DOAJ; " +
      "(3) selectivity/acceptance evidence; (4) review time; (5) APC against your budget; and (6) language and audience fit. " +
      "A predatory-journal screen checked metadata signals" +
      (settings.scan_websites && settings.live ? " and journal website text" : "") +
      `. Journals with no meaningful overlap (scope score below ${Math.round(settings.min_scope_score || 10)}/100) are excluded rather than padded in on cost alone. ` +
      "Read the latest three issues' titles before submitting — a scope label alone can be marketing.";
    blocks.push(infoBoxXml(methodText));
    blocks.push("<w:p/>");
    const weightsRows = [
      ["Scope fit", `${Math.round((weights.scope || 0) * 100)}%`, "TF-IDF similarity of title/abstract to scope, keywords/topics and recent matched articles; OpenAlex venue frequency."],
      ["Indexing", `${Math.round((weights.indexing || 0) * 100)}%`, "PubMed/MEDLINE (NLM Catalog), Scopus (Elsevier API if key set, otherwise manual), Web of Science (curated/manual), DOAJ (API), OpenAlex identity."],
      ["Cost / APC", `${Math.round((weights.cost || 0) * 100)}%`, `Mandatory APC against your stated budget of USD ${Math.round(settings.apc_budget_usd).toLocaleString("en-US")}; unknown APC is scored neutrally and flagged.`],
      ["Review speed", `${Math.round((weights.speed || 0) * 100)}%`, "Published or curated acceptance/review timelines; unknown is neutral and flagged."],
      ["Transparency / predatory screen", `${Math.round((weights.transparency || 0) * 100)}%`, "Metadata verification plus optional website red-flag scan; high risk is excluded by default."],
      ["Language / audience", `${Math.round((weights.language || 0) * 100)}%`, "Direct language match is preferred; translation-required options are penalised and flagged."],
    ];
    blocks.push(tableXml(["Criterion", "Weight", "What was checked"], weightsRows, [1.55, 0.6, 5.05], { size: 8.1, firstColBold: true }));
    const filterBits = [
      `Candidates screened: ${candidatesScreened}`,
      "Required indexing: " + (settings.required_indexing && settings.required_indexing.length ? settings.required_indexing.map((x) => x.toUpperCase()).join(", ") : "none"),
      "Strict indexing filter: " + (settings.strict_indexing ? "on" : "off"),
      "Live discovery: " + (settings.live ? "on" : "off"),
      "Website red-flag scan: " + (settings.scan_websites && settings.live ? "on" : "off"),
      "High predatory risk excluded: " + (settings.exclude_high_risk ? "yes" : "no"),
    ];
    blocks.push(infoBoxXml("Configuration — " + filterBits.join("; ") + ".", { size: 8.1, fill: "F7F9FC", borderColor: BORDER }));
    if (warnings.length) {
      blocks.push(paraText("Screening notes: " + warnings.join(" "), { size: 8.1, color: GRAY, before: 3, after: 2 }));
    }

    // 3. Shortlist at a glance
    blocks.push(sectionHeading("3. Shortlist at a glance"));
    if (journals.length) {
      blocks.push(tableXml(
        ["#", "Journal", "Indexing", "Metrics & quartile", "Mandatory APC", "Fit", "Screen"],
        shortlistRows(journals),
        [0.3, 1.52, 1.32, 1.76, 0.68, 0.66, 0.96],
        { size: 7.5, headerSize: 7.8 }
      ));
    } else {
      blocks.push(infoBoxXml("No journal passed the active filters. Relax the required-indexing rule or strict mode, or verify indexing manually and upload an override CSV.", { size: 8.6 }));
    }

    // 4. Detailed profiles
    blocks.push(sectionHeading("4. Detailed profiles"));
    journals.forEach((cand, i) => {
      const idx = i + 1;
      blocks.push(profileHeading(`${idx}. ${cand.name}`));
      const metaBits = [
        cand.publisher || "Publisher not listed",
        Engine.displayIssn(cand),
        (cand.subjects && cand.subjects.length ? cand.subjects.slice(0, 3) : (cand.topics || []).slice(0, 3)).join("; ") || "Field not listed",
      ];
      blocks.push(paraText(metaBits.join("  |  "), { size: 8.0, color: GRAY, after: 2 }));
      blocks.push(bulletPara("Why it fits", whyItFits(cand), 9.1));
      blocks.push(bulletPara("Scope evidence", scopeEvidence(cand, settings), 9.1));
      blocks.push(bulletPara("Metrics", metricsDetail(cand), 9.1));
      blocks.push(bulletPara("Indexing", indexingDetail(cand), 9.1));
      blocks.push(bulletPara("APC / cost", apcDetail(cand, settings), 9.1));
      blocks.push(bulletPara("Language & audience", languageDetail(manuscript, cand), 9.1));
      blocks.push(bulletPara("Selectivity / acceptance", (cand.acceptance_rate || "Not published") + ". Rejection rates are often unpublished; a selective journal is not automatically a better fit, and a high acceptance rate is not a benefit if peer review is weak.", 9.1));
      blocks.push(bulletPara("Review time", (cand.review_time || "Not published") + ". Figures are estimates or publisher-reported; confirm with the editor.", 9.1));
      blocks.push(bulletPara("Predatory-journal check", predatoryDetail(cand), 9.1));
      blocks.push(bulletPara("Risks / caveats", risksDetail(cand, settings), 9.1));
      blocks.push(bulletPara("Verdict", verdict(cand, idx, settings), 9.1));
    });

    // 5. Side-by-side comparison and cost
    blocks.push(sectionHeading("5. Side-by-side comparison and cost"));
    if (journals.length) {
      const scoreRows = journals.map((cand, i) => {
        const p = cand.score_parts || {};
        return [
          `${i + 1}. ${shortName(cand, 46)}`,
          String(Math.round(p.scope || 0)),
          String(Math.round(p.indexing || 0)),
          String(Math.round(p.cost || 0)),
          String(Math.round(p.speed || 0)),
          String(Math.round(p.transparency || 0)),
          String(Math.round(p.language || 0)),
          `${Math.round(cand.fit_score)} / ${Engine.fitOutOfFive(cand)}/5`,
        ];
      });
      blocks.push(tableXml(
        ["Journal", "Scope", "Index", "Cost", "Speed", "Screen", "Lang.", "Overall"],
        scoreRows,
        [2.35, 0.55, 0.55, 0.55, 0.55, 0.62, 0.55, 1.03],
        { size: 7.9 }
      ));
      blocks.push("<w:p/>");
      const costRows = journals.map((cand) => [
        shortName(cand, 42),
        fmtApc(cand.apc_usd),
        cand.apc_note || (cand.is_oa ? "Open access" : "Check subscription/no-APC route"),
        budgetOutOfPocket(cand, settings.apc_budget_usd),
      ]);
      blocks.push(tableXml(
        ["Journal", "Mandatory APC", "Fee route / notes", `Out-of-pocket vs USD ${Math.round(settings.apc_budget_usd).toLocaleString("en-US")} budget`],
        costRows,
        [1.55, 0.82, 3.05, 1.78],
        { size: 7.8 }
      ));
      blocks.push(paraText(
        "Criterion scores are 0–100 and are relative to this run's candidate pool. APC figures are nominal USD from DOAJ/OpenAlex/curated data; " +
        "currency, VAT, waivers and subscription routes must be confirmed with the publisher. Translation/editing is a separate author cost and is not a journal APC.",
        { size: 7.9, color: GRAY, before: 3, after: 2 }
      ));
    } else {
      blocks.push(infoBoxXml("No comparison available because no journal passed the filters.", { size: 8.4 }));
    }

    // 6. Recommended order
    blocks.push(sectionHeading("6. Recommended order"));
    if (journals.length) {
      journals.forEach((cand, i) => {
        const idx = i + 1;
        const runs = [
          runXml(`${idx}.  `, { size: 9.0, bold: true, color: NAVY }),
          runXml(cand.name, { size: 9.0, bold: true }),
          runXml(
            " — " + [
              `fit ${Math.round(cand.fit_score)}/100 (${Engine.fitOutOfFive(cand)}/5)`,
              `APC ${fmtApc(cand.apc_usd)}`,
              Engine.indexingSummary(cand),
              truncate(cand.review_time, 120).replace(/\.+$/g, ""),
            ].join("; ") + ".",
            { size: 9.0 }
          ),
        ];
        blocks.push(paraRuns(runs, { after: 2.5, line: 1.05, indentLeft: 0.22, hanging: 0.22 }));
      });
    } else {
      blocks.push(plainBulletPara("No recommendation to order.", 8.6));
    }

    // 7. When to change the order
    blocks.push(sectionHeading("7. When to change the order"));
    const ladder = ladderRows(manuscript, journals, settings);
    if (ladder.length) {
      blocks.push(tableXml(["If the priority is…", "Submit next to…", "Why"], ladder, [1.55, 1.85, 3.8], { size: 7.9, firstColBold: true }));
    } else {
      blocks.push(plainBulletPara("No priority ladder available.", 8.6));
    }

    // 8. Notes and caveats
    blocks.push(sectionHeading("8. Notes and caveats"));
    const notes = [
      "Scope rule. Read the titles of the latest three issues, not only the Aims & Scope page. Automated similarity is a screening aid; the final scope judgement is editorial. If the titles look distant from your paper, do not submit there.",
      "Indexing rule. Verify by ISSN on the official portal: NLM Catalog/PubMed for MEDLINE status (status Y = currently MEDLINE-indexed), Scopus Sources for active coverage, and Clarivate Master Journal List/JCR for WoS and JIF. ESCI is part of WoS Core Collection, but some committees accept only SCIE/SSCI/AHCI. Free APIs do not provide official JCR/Scopus quartiles; upload an override CSV or verify manually.",
      "Selectivity rule. A journal rejecting 80–95% is selective, not necessarily a better fit; a journal accepting everything is a red flag, not a benefit. Published acceptance rates are rare; treat the field as context, not a guarantee.",
      "Review-time rule. Figures come from journal sites, DOAJ, curated seed data or published estimates. They are not guarantees; free journals often have smaller editorial teams and longer queues. Confirm with the editor before planning.",
      "APC rule. Confirm currency, VAT, waivers and whether a subscription/no-APC route exists before submission. An acceptance without funding is a problem; ask early. Translation/editing for language-mismatched journals is a separate cost.",
      "Predatory-journal rule. Automated screening is advisory, not a verdict. Complete Section 9: check Beall's List/Cabells, search PubMed/NLM directly, run Think.Check.Submit, verify editorial board members and institutional contacts, and email a randomly selected board member if in doubt.",
      "No simultaneous submission. Submit to one journal at a time; prepare the next journal's formatting while waiting, but do not submit elsewhere until a formal decision is received.",
      "Indexing and fees are dynamic. Journals are re-evaluated; a title can change quartile, APC or coverage. Re-check the official pages immediately before submission and keep a dated screenshot.",
      "Metrics are not a quality verdict. A Q3/Q4 label describes one citation category; it does not validate the article. The best submission is the one whose recent issues publish work close to this paper's method, sources and argument.",
    ];
    for (const note of notes) blocks.push(plainBulletPara(note, 8.6));

    // 9. Predatory-journal pre-submission checklist
    blocks.push(sectionHeading("9. Predatory-journal pre-submission checklist"));
    const checklistIntro =
      "Use this checklist for the rank-1 journal (and any journal before paying a fee). " +
      "A legitimate journal has a clear peer-review process with timelines, real named editors with verifiable affiliations, " +
      "verifiable indexing, physical contact details and fees disclosed up front. Predatory venues promise 24–72-hour acceptance, " +
      "hide fees until acceptance, list editors without consent, use Gmail/contact forms only, and display metrics absent from JCR.";
    blocks.push(infoBoxXml(checklistIntro, { size: 8.2 }));
    blocks.push("<w:p/>");
    blocks.push(tableXml(
      ["Check", "How to do it", "Link / why"],
      Engine.PREDATORY_CHECKLIST.map((item) => [item.check, item.how, item.url || "Manual step — protects you from fake editorial boards"]),
      [1.45, 3.55, 2.2],
      { size: 7.8, firstColBold: true }
    ));
    blocks.push("<w:p/>");
    const redFlags = [
      "“Guaranteed publication within 72 hours” — science does not work that way.",
      "“No revisions needed / we accept all papers” — that is a printing press, not a journal.",
      "Unsolicited emails inviting you to publish or join the editorial board — legitimate journals do not cold-call you.",
      "Impact factor shown on the website but absent from Clarivate JCR — if you cannot find it in Clarivate, treat it as unreal.",
      "Journal name nearly identical to a reputable title (one-letter swap) — a hijacked reputation.",
      "Free-provider email, no physical address, hidden fees, typos and fake metrics on the website.",
    ];
    blocks.push(infoBoxXml(
      "Red flags — run if you see them:\n• " + redFlags.join("\n• ") + "\nRule: if an offer sounds too good to be true, something is wrong.",
      { size: 8.1, fill: "FFF7E8", borderColor: "E7CF9E" }
    ));
    if (journals.length) {
      blocks.push("<w:p/>");
      const screeningRows = journals.map((cand, i) => {
        const risk = cand.risk || {};
        const website = risk.website || {};
        const scanStatus = website.scanned ? "Scanned" : ((!settings.live || !settings.scan_websites) ? "Not run" : "Failed/not available");
        return [
          `${i + 1}. ${shortName(cand, 42)}`,
          Engine.riskLabel(risk.risk || "moderate"),
          `${(risk.flags || []).length} red flag(s); ${(risk.warnings || []).length} warning(s)`,
          scanStatus,
        ];
      });
      blocks.push(tableXml(["Journal", "Metadata screen result", "Signals", "Website scan"], screeningRows, [2.15, 2.25, 1.65, 1.15], { size: 7.8 }));
    }

    // 10. Decision checklist
    blocks.push(sectionHeading("10. Decision checklist for the author / supervisor"));
    const decisionRows = [
      ["Quartile rule", "Scopus CiteScore / SJR / JCR JIF / any Q1–Q4", "Confirm in writing which system your university uses and whether it uses the journal's “best” quartile or the quartile in your paper's category. Do not rely on unverified live-API quartiles."],
      ["Index requirement", "Scopus / WoS SCIE-SSCI-AHCI / ESCI accepted / PubMed-MEDLINE", "ESCI is WoS Core for some committees but not all; confirm. Verify indexing by ISSN on official portals and keep a dated screenshot."],
      ["Language & translation", "Arabic only / Arabic+English / translation possible", "Check which shortlisted journals accept your language directly. Translation/editing is a separate cost and timeline."],
      ["Speed vs safety", "Under 3 months / 3–6 months / 6–12 months", "Use the priority ladder in Section 7; do not assume a free journal is fast."],
      ["Budget", "USD 0 / within budget / above budget", "Confirm currency, VAT, waivers and subscription/no-APC routes. Never rely on a fee quoted only on a third-party site."],
      ["Predatory screen", "Low / moderate / high risk", "Complete Section 9 for the rank-1 journal before submitting or paying any fee; email an editorial board member if in doubt."],
      ["Formatting", "Journal template / reference style / word limit", "Poor formatting and scope mismatch are common desk-rejection triggers. Read the latest three issues and author instructions."],
      ["No simultaneous submission", "One journal at a time", "Keep a dated log; prepare the next format while waiting, but do not submit elsewhere until a decision arrives."],
    ];
    blocks.push(tableXml(["Decision", "Options", "What to confirm / why"], decisionRows, [1.3, 2.15, 3.75], { size: 7.8, firstColBold: true }));
    blocks.push("<w:p/>");
    blocks.push(infoBoxXml(
      "Recommended next action: read the latest three issues of the rank-1 journal, complete the Section 9 checks, then submit one journal at a time. " +
      "If the first choice is too slow or too competitive, use the Section 7 ladder rather than submitting simultaneously.",
      { size: 8.2 }
    ));

    // 11. Sources consulted
    blocks.push(sectionHeading("11. Sources consulted"));
    const sources = [
      `OpenAlex API — similar-work discovery and journal metadata (retrieved ${generatedAt}; https://api.openalex.org). OpenAlex is a free index, not an official JCR/Scopus ranking.`,
      "DOAJ API — open-access status, APC, languages and editorial links (https://doaj.org/api; retrieved/search date " + generatedAt + ").",
      "NCBI E-utilities / NLM Catalog — PubMed/MEDLINE current indexing status by ISSN (https://www.ncbi.nlm.nih.gov/nlmcatalog/; checked " + generatedAt + ").",
      "Elsevier Scopus Sources / Serial Title API — active coverage verification (https://www.scopus.com/sources; automatic check only when ELSEVIER_API_KEY is set).",
      "Clarivate Master Journal List / Journal Citation Reports — Web of Science index and JIF verification (https://mjl.clarivate.com/; https://jcr.clarivate.com/).",
      "Think.Check.Submit (https://thinkchecksubmit.org/), Beall's List (https://beallslist.net/) and Cabells (https://www.cabells.com/) — predatory-journal checks.",
      "Curated seed catalog (data/seed_journals.json) and publisher/author-instruction pages for shortlisted journals; where listed for a journal, its homepage, author guidelines, Scopus/DOAJ/NLM links are shown in the profile.",
    ];
    for (const cand of journals) {
      const refs = [];
      if (cand.homepage) refs.push(cand.homepage);
      for (const key of ["author_instructions", "scopus", "wos", "nlm", "doaj"]) {
        if ((cand.links || {})[key]) refs.push(cand.links[key]);
      }
      if (refs.length) {
        const uniqueRefs = Array.from(new Set(refs.filter(Boolean)));
        sources.push(`${cand.name}: ` + uniqueRefs.slice(0, 5).join(" | "));
      }
    }
    if (otherCandidates.length) {
      const otherNames = otherCandidates.slice(0, 6)
        .filter((item) => item && item.name)
        .map((item) => `${item.name || ""} (${item.reason || ""})`)
        .join("; ");
      if (otherNames) sources.push("Other candidates screened but not selected: " + otherNames + ".");
    }
    for (const source of sources) blocks.push(plainBulletPara(source, 7.9));

    blocks.push(paraText(
      "Disclaimer: This report is a decision-support screening tool. Journal metrics, indexing, fees and editorial policies change; " +
      "verify every detail on official publisher, Scopus, Clarivate and NLM pages before submission. Automated predatory-journal screening is advisory only and is not a legal or institutional verdict.",
      { size: 7.5, italic: true, color: GRAY, before: 5, after: 0 }
    ));

    const documentXml = documentWrapper(blocks.join(""));
    const files = [
      { name: "[Content_Types].xml", data: CONTENT_TYPES_XML },
      { name: "_rels/.rels", data: ROOT_RELS_XML },
      { name: "docProps/core.xml", data: coreXml(`Journal Options Report — ${truncate(manuscript.title, 205)}`, generatedAt) },
      { name: "docProps/app.xml", data: APP_XML },
      { name: "word/document.xml", data: documentXml },
      { name: "word/styles.xml", data: STYLES_XML },
      { name: "word/_rels/document.xml.rels", data: DOC_RELS_XML },
      { name: "word/footer1.xml", data: footerXml(generatedAt) },
    ];
    return makeZip(files);
  }

  function zipFiles(files) {
    return makeZip(files.map((file) => ({ name: file.name, data: bytesOf(file.data) })));
  }

  return { buildReport, makeZip, zipFiles, crc32 };
});
