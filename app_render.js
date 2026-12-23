const el = (id) => document.getElementById(id);

function make(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

function svgEl(tag, attrs = {}) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, String(v)));
  return n;
}

function countWords(txt) {
  const t = (txt || "").trim();
  return t ? t.split(/\s+/).length : 0;
}

function showToast(msg) {
  const t = el("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => t.classList.remove("show"), 2200);
}

async function copyText(text, msg) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(msg);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); showToast(msg); } catch { showToast("Kopyalama desteklenmiyor."); }
    document.body.removeChild(ta);
  }
}

function showAlert(id, text, kind = "error") {
  const box = el(id);
  if (!text) { box.className = "alert"; box.textContent = ""; return; }
  box.textContent = text;
  box.className = `alert show ${kind}`;
}

function downloadFile(name, content, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function asciiSlug(s) {
  return (s || "ref")
    .replace(/[İIı]/g, "i").replace(/[Şş]/g, "s").replace(/[Ğğ]/g, "g")
    .replace(/[Üü]/g, "u").replace(/[Öö]/g, "o").replace(/[Çç]/g, "c")
    .toLowerCase().replace(/[^a-z0-9]/g, "");
}

function formatApa(c) {
  const authors = (c.authors && c.authors.length) ? c.authors.join(", ") : "Yazar Bilinmiyor";
  const journal = c.journal ? ` ${c.journal}.` : "";
  const doi = c.doi ? ` https://doi.org/${c.doi}` : (c.url ? ` ${c.url}` : "");
  return `${authors} (${c.year || "t.y."}). ${c.title || c.raw || ""}.${journal}${doi}`;
}

function formatBibtex(c, idx) {
  const first = (c.authors && c.authors[0]) ? c.authors[0].split(" ").slice(-1)[0] : "ref";
  const lines = [`@article{${asciiSlug(first)}${c.year || "nd"}_${idx + 1},`];
  if (c.title) lines.push(`  title = {${c.title}},`);
  if (c.authors && c.authors.length) lines.push(`  author = {${c.authors.join(" and ")}},`);
  if (c.journal) lines.push(`  journal = {${c.journal}},`);
  if (c.year) lines.push(`  year = {${c.year}},`);
  if (c.doi) lines.push(`  doi = {${c.doi}},`);
  if (c.url && !c.doi) lines.push(`  url = {${c.url}},`);
  lines.push("}");
  return lines.join("\n");
}

const pctText = (v) => (v === null || v === undefined ? "—" : `%${v}`);

function renderGauge(pct, label, confidence, humanPct) {
  const box = el("gaugeBox");
  box.textContent = "";
  const r = 74, cx = 95, cy = 92, len = Math.PI * r;
  const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
  const none = pct === null;
  const color = clamped >= 80 ? "#dc2626" : (clamped >= 40 ? "#d97706" : "#16a34a");
  const bCls = none ? "b-info" : (clamped >= 80 ? "b-bad" : (clamped >= 40 ? "b-warn" : "b-ok"));
  const svg = svgEl("svg", { viewBox: "0 0 190 108", width: "190", height: "108", style: "display:block; margin:0 auto;" });
  svg.appendChild(svgEl("path", { d: `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`, fill: "none", stroke: "var(--line)", "stroke-width": 14, "stroke-linecap": "round" }));
  svg.appendChild(svgEl("path", { d: `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`, fill: "none", stroke: color, "stroke-width": 14, "stroke-linecap": "round", "stroke-dasharray": len.toFixed(2), "stroke-dashoffset": (len * (1 - clamped / 100)).toFixed(2) }));
  const tVal = svgEl("text", { x: cx, y: 78, "text-anchor": "middle", fill: "var(--ink)", "font-size": 28, "font-weight": 800 });
  tVal.textContent = none ? "—" : `%${clamped}`; svg.appendChild(tVal);
  const tSub = svgEl("text", { x: cx, y: 97, "text-anchor": "middle", fill: "var(--muted)", "font-size": 11 });
  tSub.textContent = `İnsan: ${pctText(humanPct)}`; svg.appendChild(tSub);
  box.appendChild(svg);
  box.appendChild(make("div", `badge ${bCls}`, label));
  box.appendChild(make("div", "tiny", `Güven: ${confidence}`)).style.marginTop = "6px";
}

function renderBreakdown(breakdown) {
  const box = el("breakdownBox");
  box.textContent = "";
  (breakdown || []).forEach((b) => {
    const row = make("div", "bd-row");
    const top = make("div", "bd-top");
    top.appendChild(make("span", "", b.label));
    top.appendChild(make("strong", "", `${b.points > 0 ? "+" : ""}${b.points} / ${b.max} puan`));
    row.appendChild(top);
    const track = make("div", "bar-track");
    const fill = make("div", "bar-fill");
    fill.style.width = `${Math.min(100, Math.round((Math.abs(b.points) / Math.max(1, b.max)) * 100))}%`;
    if (b.points < 0) fill.style.background = "#16a34a";
    else if (b.key === "sens") fill.style.background = "#d97706";
    track.appendChild(fill); row.appendChild(track); box.appendChild(row);
  });
}

function renderSentenceChart(sentences, onSelect) {
  const wrap = el("sentenceChartWrap");
  wrap.textContent = "";
  const slice = (sentences || []).filter((s) => s.score !== null);
  const noScores = !slice.length;
  wrap.closest(".card").style.display = noScores ? "none" : "";
  el("sentFilters").style.display = noScores ? "none" : "";
  if (noScores) return;
  const W = 720, H = 130, pL = 34, pR = 12, pT = 12, pB = 26, plotW = W - pL - pR, plotH = H - pT - pB;
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, style: "width:100%; height:130px; display:block;" });
  [0, 50, 100].forEach((val) => {
    const y = pT + plotH * (1 - val / 100);
    svg.appendChild(svgEl("line", { x1: pL, y1: y, x2: W - pR, y2: y, stroke: "var(--line)", "stroke-dasharray": val === 50 ? "4 4" : "none" }));
    const lbl = svgEl("text", { x: pL - 6, y: y + 4, "text-anchor": "end", fill: "var(--muted)", "font-size": 10 });
    lbl.textContent = `${val}%`; svg.appendChild(lbl);
  });
  const step = plotW / slice.length, bw = Math.max(1, step * 0.8), every = slice.length <= 25 ? 1 : Math.ceil(slice.length / 20);
  slice.forEach((s, i) => {
    const h = Math.max(3, plotH * (Math.min(100, s.score) / 100));
    const x = pL + i * step + (step - bw) / 2, y = pT + plotH - h;
    const fill = s.level === "high" ? "#dc2626" : (s.level === "medium" ? "#d97706" : "#16a34a");
    const rect = svgEl("rect", { x: x.toFixed(1), y: y.toFixed(1), width: bw.toFixed(1), height: h.toFixed(1), rx: 3, fill, opacity: "0.85", style: "cursor:pointer;" });
    const title = svgEl("title"); title.textContent = `Cümle #${s.id} · AI: %${s.score}`;
    rect.appendChild(title); rect.addEventListener("click", () => onSelect(s)); svg.appendChild(rect);
    if (i === 0 || (i + 1) % every === 0) {
      const xl = svgEl("text", { x: (x + bw / 2).toFixed(1), y: H - 8, "text-anchor": "middle", fill: "var(--muted)", "font-size": 10 });
      xl.textContent = `#${s.id}`; svg.appendChild(xl);
    }
  });
  wrap.appendChild(svg);
}

function renderHighlightedSentences(sentences, filter, selectedId, onSelect) {
  const hBox = el("highlightedText");
  hBox.textContent = "";
  const filtered = filter === "all" ? sentences : sentences.filter((s) => s.level === filter);
  if (!filtered.length) { hBox.appendChild(make("span", "muted", "Bu filtreye uyan cümle bulunmuyor.")); return; }
  filtered.forEach((s) => {
    const span = make("span", `sent sent-${s.level}${selectedId === s.id ? " selected" : ""}`, s.text + " ");
    span.dataset.sid = String(s.id);
    span.title = s.score === null ? `Sayfa: ${s.page}` : `Puan: %${s.score} | Sayfa: ${s.page}`;
    span.addEventListener("click", () => onSelect(s));
    hBox.appendChild(span);
  });
}

function renderResultsView(data, onSelectSentence) {
  el("compareWrap").style.display = "none";
  el("resultsWrap").style.display = "block";
  const d = data.detection, lp = d.language_profile || {};
  renderGauge(d.ai_probability, d.label, d.confidence, d.human_probability);
  renderBreakdown(d.breakdown || []);
  showAlert("langNotice", d.language_notice || "", "warn");
  const method = { gemini_judge: "Gemini tahmini", trained_classifier: "Eğitilmiş model" }[d.scoring_mode];
  el("engineNote").textContent = method ? `Yöntem: ${method}` : `Bilgi: ${d.ppl_note || "Tahmin yapılamadı."}`;

  const stats = el("summaryStats"); stats.textContent = "";
  [
    ["Yöntem", method || "Yok", d.scoring_mode === "gemini_judge" ? (d.sentences.some((s) => s.score !== null) ? "Cümle puanları kaba tahmindir" : "Cümle puanları alınamadı") : ""],
    ["Burstiness", String(d.burstiness), `Ort. cümle: ${d.avg_sentence_len} kelime`],
    ["Sözcük Çeşitliliği", String(d.lexical_ttr), `Kalıp bağlaç: ${d.marker_hits} (${d.marker_rate_per_100w}/100k)`],
    ["Dil / Ek Çeşitliliği", lp.language_label || "-", `Sonek: ${lp.suffix_diversity ?? "-"} · Okuma: ${lp.reading_time_min ?? "-"} dk`],
    ["Kelime / Cümle", `${data.total_words} / ${d.sentence_count}`, `${data.documents.length} belge`],
    ["Atıf (Doğrulanan)", `${data.citations.verified} / ${data.citations.checked}`, `Tespit: ${data.citations.total_detected}`],
  ].forEach(([k, v, s]) => {
    const t = make("div", "stat-tile");
    t.appendChild(make("div", "k", k)); t.appendChild(make("div", "v", v)); t.appendChild(make("div", "s", s));
    stats.appendChild(t);
  });

  renderSentenceChart(d.sentences, onSelectSentence);
  el("sentenceInspector").textContent = "Detay görmek için vurgulanan cümlelerden veya grafikten bir seçim yapın.";
  renderHighlightedSentences(d.sentences, "all", null, onSelectSentence);

  const cSum = el("citationsSummary"), cBox = el("citationsBox");
  cSum.textContent = ""; cBox.textContent = "";
  const items = data.citations.items || [];
  const verifiedItems = items.filter((c) => c.status === "Doğrulandı" || c.status === "Kısmi Eşleşme");
  el("citBulkActions").style.display = verifiedItems.length ? "flex" : "none";
  if (!items.length) {
    cBox.appendChild(make("div", "muted", "Metinde DOI, APA (Yazar, Yıl) veya eşleşen numaralı atıf tespit edilmedi."));
  } else {
    cSum.appendChild(make("span", "badge b-ok", `Doğrulandı: ${items.filter((x) => x.status === "Doğrulandı").length}`));
    cSum.appendChild(make("span", "badge b-warn", `Kısmi: ${items.filter((x) => x.status === "Kısmi Eşleşme").length}`));
    cSum.appendChild(make("span", "badge b-bad", `Bulunamadı: ${items.filter((x) => x.status === "Bulunamadı").length}`));
    const cacheN = items.filter((x) => x.from_cache).length;
    if (cacheN) cSum.appendChild(make("span", "badge b-info", `SQLite Önbellek: ${cacheN}`));

    items.forEach((c, idx) => {
      const card = make("div", "item-card"), top = make("div", "item-top"), left = make("div");
      const bCls = c.status === "Doğrulandı" ? "b-ok" : (c.status === "Kısmi Eşleşme" ? "b-warn" : "b-bad");
      left.appendChild(make("span", `badge ${bCls}`, c.status));
      left.appendChild(make("strong", "", `  ${c.raw}`));
      top.appendChild(left);
      if (c.from_cache) top.appendChild(make("span", "badge b-info", "SQLite önbellek"));
      else if (c.status === "Doğrulandı" && !c.abstract) top.appendChild(make("span", "tiny", "Özet yok"));
      card.appendChild(top);
      if (c.title) card.appendChild(make("div", "", c.title)).style.fontWeight = "600";
      const meta = [];
      if (c.authors && c.authors.length) meta.push(c.authors.join(", "));
      if (c.year) meta.push(c.year);
      if (c.journal) meta.push(c.journal);
      if (meta.length) card.appendChild(make("div", "muted", meta.join(" · ")));
      if (c.note) card.appendChild(make("div", "muted", c.note));
      const acts = make("div", "item-actions no-print");
      if (c.url) {
        const a = make("a", "btn-ghost btn-sm", c.doi ? `DOI Aç (${c.doi})` : "Kaynağı Aç");
        a.href = c.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.style.textDecoration = "none";
        acts.appendChild(a);
      }
      if (c.status === "Doğrulandı" || c.status === "Kısmi Eşleşme") {
        const bApa = make("button", "btn-ghost btn-sm", "APA Kopyala"); bApa.type = "button";
        bApa.addEventListener("click", () => copyText(formatApa(c), "APA kaynakça kopyalandı")); acts.appendChild(bApa);
        const bBib = make("button", "btn-ghost btn-sm", "BibTeX Kopyala"); bBib.type = "button";
        bBib.addEventListener("click", () => copyText(formatBibtex(c, idx), "BibTeX kopyalandı")); acts.appendChild(bBib);
      }
      if (acts.childNodes.length) card.appendChild(acts);
      cBox.appendChild(card);
    });
  }
  el("copyAllApaBtn").onclick = () => copyText(verifiedItems.map(formatApa).join("\n\n"), "Tüm APA kaynakçası kopyalandı");
  el("copyAllBibBtn").onclick = () => copyText(verifiedItems.map((c, i) => formatBibtex(c, i)).join("\n\n"), "Tüm BibTeX kayıtları kopyalandı");

  const rBox = el("ragBox"); rBox.textContent = "";
  rBox.appendChild(make("div", "tiny", `Motor: ${data.rag.engine}${data.rag.note ? " — " + data.rag.note : ""}`));
  (data.rag.matches || []).forEach((m) => {
    const card = make("div", "item-card"), top = make("div", "item-top");
    const bCls = m.verdict === "Güçlü Eşleşme" ? "b-ok" : (m.verdict.includes("Zayıf") ? "b-warn" : "b-bad");
    top.appendChild(make("span", `badge ${bCls}`, `${m.verdict} · %${m.similarity}`));
    top.appendChild(make("span", "tiny", m.matched_source));
    card.appendChild(top);
    card.appendChild(make("div", "", `İddia (${m.claim_source}, s.${m.claim_page}): ${m.claim}`));
    card.appendChild(make("div", "muted", `Eşleşen parça: ${m.matched_text}`)).style.marginTop = "4px";
    const track = make("div", "bar-track"); track.style.marginTop = "8px";
    const fill = make("div", "bar-fill"); fill.style.width = `${m.similarity}%`;
    fill.style.background = m.verdict === "Güçlü Eşleşme" ? "#16a34a" : (m.verdict.includes("Zayıf") ? "#d97706" : "#dc2626");
    track.appendChild(fill); card.appendChild(track); rBox.appendChild(card);
  });
}

function renderCompareView(data) {
  el("resultsWrap").style.display = "none";
  el("compareWrap").style.display = "block";
  const s = data.similarity, vb = el("cmpVerdictBadge");
  vb.textContent = s.verdict;
  vb.className = "badge " + (s.semantic_pct >= 72 ? "b-bad" : (s.semantic_pct >= 45 ? "b-warn" : "b-ok"));
  const stats = el("cmpStats"); stats.textContent = "";
  [
    ["Semantik Benzerlik", `%${s.semantic_pct}`, s.engine],
    ["Kelime Örtüşmesi (Jaccard)", `%${s.jaccard_pct}`, `${s.shared_keywords.length} ortak kelime`],
    [`${data.a.label} AI Skoru`, pctText(data.a.ai_probability), `${data.a.word_count} kelime`],
    [`${data.b.label} AI Skoru`, pctText(data.b.ai_probability), `${data.b.word_count} kelime`],
  ].forEach(([k, v, sub]) => {
    const t = make("div", "stat-tile");
    t.appendChild(make("div", "k", k)); t.appendChild(make("div", "v", v)); t.appendChild(make("div", "s", sub));
    stats.appendChild(t);
  });
  const tbl = el("cmpTable"); tbl.textContent = "";
  const th = make("thead"), hr = make("tr");
  ["Metrik", data.a.label, data.b.label].forEach((x) => hr.appendChild(make("th", "", x)));
  th.appendChild(hr); tbl.appendChild(th);
  const tb = make("tbody");
  [
    ["AI Olasılığı", pctText(data.a.ai_probability), pctText(data.b.ai_probability)],
    ["Güven Düzeyi", data.a.confidence, data.b.confidence],
    ["Burstiness", data.a.burstiness, data.b.burstiness],
    ["Sözcük Çeşitliliği (TTR)", data.a.lexical_ttr, data.b.lexical_ttr],
    ["Kelime / Cümle", `${data.a.word_count} / ${data.a.sentence_count}`, `${data.b.word_count} / ${data.b.sentence_count}`],
  ].forEach(([m, va, vbVal]) => {
    const tr = make("tr");
    tr.appendChild(make("td", "", m)); tr.appendChild(make("td", "", String(va))); tr.appendChild(make("td", "", String(vbVal)));
    tb.appendChild(tr);
  });
  tbl.appendChild(tb);
  const kw = el("cmpKeywords"); kw.textContent = "";
  if (!s.shared_keywords.length) kw.appendChild(make("span", "muted", "Belirgin ortak anahtar kelime bulunamadı."));
  else s.shared_keywords.forEach((w) => kw.appendChild(make("span", "kw", w)));
}

function renderHistoryTable(rows, query) {
  const q = (query || "").trim().toLowerCase();
  const filtered = q ? rows.filter((r) => (r.source_summary || "").toLowerCase().includes(q)) : rows;
  const box = el("historyBox"); box.textContent = "";
  if (!filtered.length) { box.textContent = q ? "Aramayla eşleşen kayıt yok." : "Henüz analiz kaydı yok."; return; }
  const tbl = make("table"), thead = make("thead"), hr = make("tr");
  ["Tarih", "Kaynak", "Kelime", "AI%", "Atıf"].forEach((h) => hr.appendChild(make("th", "", h)));
  thead.appendChild(hr); tbl.appendChild(thead);
  const tbody = make("tbody");
  filtered.slice(0, 12).forEach((row) => {
    const tr = make("tr");
    tr.appendChild(make("td", "tiny", row.created_at));
    tr.appendChild(make("td", "", row.source_summary));
    tr.appendChild(make("td", "", String(row.word_count)));
    const aiTd = make("td");
    aiTd.appendChild(make("span", `badge ${row.ai_score >= 80 ? "b-bad" : (row.ai_score >= 40 ? "b-warn" : "b-ok")}`, `%${row.ai_score}`));
    tr.appendChild(aiTd);
    tr.appendChild(make("td", "", `${row.citations_verified}/${row.citations_total}`));
    tbody.appendChild(tr);
  });
  tbl.appendChild(tbody); box.appendChild(tbl);
}
