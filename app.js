const SENS_LABELS = { conservative: "Muhafazakâr", balanced: "Dengeli", sensitive: "Hassas" };

let activeLimits = { max_files: 5, max_words_per_doc: 5000, sensitivity: "balanced", enable_rag: true };
let activeTab = "textTab";
let selectedFiles = [];
let lastResult = null;
let historyRows = [];
let currentSentFilter = "all";
let selectedSentId = null;

const SAMPLES = {
  tr: `Derin öğrenme mimarileri çok katmanlı temsiller öğrenerek görüntü tanıma, konuşma işleme ve doğal dil anlama alanlarında önemli ilerlemeler sağlamıştır (LeCun, 2015). Bu alandaki temel derleme çalışmalarından biri Nature dergisinde yayımlanmış olup DOI numarası 10.1038/nature14539 olarak kayıtlıdır. Belge tanımaya uygulanan gradyan tabanlı öğrenme yaklaşımı da alanın erken dönüm noktalarından biridir [1]. Öte yandan doğrulanmamış ikincil alıntılar (KurgusalYazar, 2098) ve geçersiz kayıt numaraları (10.9999/sahte.ai.2099.0001) akademik metinlerde kaynak hatalarına yol açabilmektedir. Özetle her atfın künye bilgisi dış veri tabanlarından bağımsız olarak kontrol edilmelidir.

Kaynakça
[1] LeCun, Y., Bottou, L., Bengio, Y., & Haffner, P. (1998). Gradient-based learning applied to document recognition. Proceedings of the IEEE. https://doi.org/10.1109/5.726791`,
  en: `Artificial intelligence plays a crucial role in modern digital transformation across multiple industries. Furthermore, machine learning models significantly improve efficiency by automating complex analytical tasks at scale. Additionally, organizations increasingly adopt data-driven strategies to enhance decision making and optimize operational performance. Moreover, it is important to note that responsible governance ensures transparency, fairness, and long-term reliability. In conclusion, the integration of intelligent systems continues to reshape how businesses operate and deliver value to society.`,
};

async function readJson(r) {
  try { return await r.json(); }
  catch { throw new Error(`Sunucu veri yerine hata sayfası döndürdü (HTTP ${r.status}). Bir dakika bekleyip tekrar deneyin.`); }
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  el("themeBtn").textContent = theme === "dark" ? "Açık Tema" : "Koyu Tema";
  try { localStorage.setItem("vm_theme", theme); } catch {}
}
el("themeBtn").addEventListener("click", () => {
  applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
});
try {
  const saved = localStorage.getItem("vm_theme");
  if (saved === "dark" || saved === "light") applyTheme(saved);
} catch {}

function openDrawer() {
  el("settingsDrawer").classList.add("open");
  el("drawerBackdrop").classList.add("open");
  el("settingsDrawer").setAttribute("aria-hidden", "false");
}
function closeDrawer() {
  el("settingsDrawer").classList.remove("open");
  el("drawerBackdrop").classList.remove("open");
  el("settingsDrawer").setAttribute("aria-hidden", "true");
}
el("openSettingsBtn").addEventListener("click", openDrawer);
el("closeSettingsBtn").addEventListener("click", closeDrawer);
el("drawerBackdrop").addEventListener("click", closeDrawer);
window.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

function switchTab(tabId) {
  activeTab = tabId;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  ["textTab", "pdfTab", "compareTab"].forEach((id) => { el(id).style.display = id === tabId ? "block" : "none"; });
  el("analyzeBtn").textContent = tabId === "compareTab" ? "Metinleri Karşılaştır" : "Analizi Başlat";
  showAlert("errorBox", "");
}
document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

el("sampleTrBtn").addEventListener("click", () => { switchTab("textTab"); el("inputText").value = SAMPLES.tr; updateCounters(); showToast("Örnek akademik metin yüklendi"); });
el("sampleEnBtn").addEventListener("click", () => { switchTab("textTab"); el("inputText").value = SAMPLES.en; updateCounters(); showToast("Örnek İngilizce metin yüklendi"); });

function updateCounters() {
  const txt = el("inputText").value, wc = countWords(txt), maxW = activeLimits.max_words_per_doc;
  el("wcVal").textContent = String(wc); el("wcVal").classList.toggle("over", wc > maxW);
  el("wcLimit").textContent = String(maxW); el("pdfWordLimitTxt").textContent = String(maxW);
  el("fileLimitTxt").textContent = String(activeLimits.max_files);
  el("ccVal").textContent = String(txt.length);
  el("readTimeVal").textContent = wc ? (wc / 200).toFixed(1) : "0";
  el("sensBadgeTxt").textContent = SENS_LABELS[activeLimits.sensitivity] || "Dengeli";
  const wca = countWords(el("cmpTextA").value), wcb = countWords(el("cmpTextB").value);
  el("cmpCountA").textContent = `Kelime: ${wca} / ${maxW}`; el("cmpCountA").classList.toggle("over", wca > maxW);
  el("cmpCountB").textContent = `Kelime: ${wcb} / ${maxW}`; el("cmpCountB").classList.toggle("over", wcb > maxW);
}
["inputText", "cmpTextA", "cmpTextB"].forEach((id) => el(id).addEventListener("input", updateCounters));

function addFiles(fileList) {
  Array.from(fileList || []).forEach((f) => {
    if (!selectedFiles.some((x) => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified)) selectedFiles.push(f);
  });
  renderFileChips();
}
function renderFileChips() {
  const box = el("fileChips"); box.textContent = "";
  if (!selectedFiles.length) return;
  const over = selectedFiles.length > activeLimits.max_files;
  box.appendChild(make("span", `badge ${over ? "b-bad" : "b-info"}`, over ? `Sınır aşıldı: ${selectedFiles.length} / ${activeLimits.max_files} dosya` : `${selectedFiles.length} / ${activeLimits.max_files} PDF hazır`));
  selectedFiles.forEach((f, idx) => {
    const chip = make("div", "file-chip");
    chip.appendChild(make("span", "", `${f.name} (${(f.size / (1024 * 1024)).toFixed(2)} MB)`));
    const x = make("button", "chip-x", "×"); x.type = "button";
    x.addEventListener("click", () => { selectedFiles.splice(idx, 1); renderFileChips(); });
    chip.appendChild(x); box.appendChild(chip);
  });
}
el("pickFilesBtn").addEventListener("click", (e) => { e.stopPropagation(); el("pdfFiles").click(); });
el("dropzone").addEventListener("click", () => el("pdfFiles").click());
el("pdfFiles").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
el("dropzone").addEventListener("dragover", (e) => { e.preventDefault(); el("dropzone").classList.add("drag"); });
el("dropzone").addEventListener("dragleave", () => el("dropzone").classList.remove("drag"));
el("dropzone").addEventListener("drop", (e) => { e.preventDefault(); el("dropzone").classList.remove("drag"); addFiles(e.dataTransfer.files); });

function handleSelectSentence(s) {
  selectedSentId = s.id;
  document.querySelectorAll("#highlightedText .sent").forEach((sp) => sp.classList.toggle("selected", sp.dataset.sid === String(s.id)));
  el("sentenceInspector").textContent = `[${s.source} · s.${s.page}] Cümle #${s.id}  |  ${s.score === null ? "Cümle puanı yok" : "AI Şüphesi: %" + s.score}  |  Kelime: ${s.word_count}`;
}

document.querySelectorAll("#sentFilters .fpill").forEach((btn) => {
  btn.addEventListener("click", () => {
    currentSentFilter = btn.dataset.level;
    document.querySelectorAll("#sentFilters .fpill").forEach((b) => b.classList.toggle("active", b === btn));
    if (lastResult) renderHighlightedSentences(lastResult.detection.sentences, currentSentFilter, selectedSentId, handleSelectSentence);
  });
});

async function loadHealth() {
  try {
    const h = await (await fetch("api/health")).json();
    el("engineDot").className = "dot " + (h.ppl_model_loaded ? "ok" : "warn");
    el("engineText").textContent = `Canlı · ${h.ppl_model_loaded ? "Gemini" : "API anahtarı yok"} · ${h.sentence_transformers_installed ? "Embedding" : "Kelime Benzerliği"}`;
  } catch {
    el("engineDot").className = "dot warn";
    el("engineText").textContent = "Sunucuya ulaşılamadı";
  }
}

async function loadSettings() {
  try {
    const s = await (await fetch("api/settings")).json();
    activeLimits = s;
    el("maxFiles").value = s.max_files; el("maxWords").value = s.max_words_per_doc;
    el("sensitivity").value = s.sensitivity; el("enableRag").checked = Boolean(s.enable_rag);
    updateCounters(); renderFileChips();
  } catch (e) { console.error(e); }
}

el("saveSettingsBtn").addEventListener("click", async () => {
  try {
    const r = await fetch("api/settings", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_files: Number(el("maxFiles").value), max_words_per_doc: Number(el("maxWords").value),
        sensitivity: el("sensitivity").value, enable_rag: el("enableRag").checked,
      }),
    });
    const data = await readJson(r);
    if (!r.ok) throw new Error(data.detail || "Ayarlar kaydedilemedi.");
    activeLimits = data; updateCounters(); renderFileChips();
    showAlert("settingsMsg", "Ayarlar SQLite veritabanına kaydedildi.", "ok");
    showToast("Limitler güncellendi");
  } catch (err) { showAlert("settingsMsg", err.message, "error"); }
});

async function loadHistory() {
  try {
    historyRows = await (await fetch("api/history")).json();
    renderHistoryTable(historyRows, el("historySearch").value);
  } catch { el("historyBox").textContent = "Geçmiş okunamadı."; }
}
el("historySearch").addEventListener("input", () => renderHistoryTable(historyRows, el("historySearch").value));
el("clearHistoryBtn").addEventListener("click", async () => {
  try { await fetch("api/history", { method: "DELETE" }); historyRows = []; renderHistoryTable([], ""); showToast("Geçmiş temizlendi"); }
  catch { showToast("Geçmiş silinemedi"); }
});

el("clearBtn").addEventListener("click", () => {
  el("inputText").value = ""; el("cmpTextA").value = ""; el("cmpTextB").value = "";
  selectedFiles = []; lastResult = null; renderFileChips(); updateCounters();
  showAlert("errorBox", ""); el("resultsWrap").style.display = "none"; el("compareWrap").style.display = "none"; el("statusTxt").textContent = "";
});

el("exportJsonBtn").addEventListener("click", () => {
  if (!lastResult) return;
  downloadFile("verimetin_rapor.json", JSON.stringify(lastResult, null, 2), "application/json;charset=utf-8");
  showToast("JSON raporu indirildi");
});
el("exportCsvBtn").addEventListener("click", () => {
  if (!lastResult) return;
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const rows = [["Tip", "Kaynak", "Sayfa", "Puan/Durum", "Perplexity/Yil", "Metin/Baslik"]];
  lastResult.detection.sentences.forEach((s) => rows.push(["CUMLE", s.source, s.page, s.score === null ? "" : `%${s.score}`, s.perplexity ?? "", s.text]));
  lastResult.citations.items.forEach((c) => rows.push(["ATIF", c.raw, "", c.status, c.year || "", `${c.title || ""} ${c.doi || ""}`.trim()]));
  downloadFile("verimetin_rapor.csv", "\uFEFF" + rows.map((r) => r.map(esc).join(";")).join("\n"), "text/csv;charset=utf-8");
  showToast("CSV raporu indirildi");
});
el("printBtn").addEventListener("click", () => window.print());

el("analyzeBtn").addEventListener("click", async () => {
  showAlert("errorBox", "");
  if (activeTab === "compareTab") {
    const ta = el("cmpTextA").value.trim(), tb = el("cmpTextB").value.trim();
    if (!ta || !tb) return showAlert("errorBox", "Karşılaştırma için her iki metin alanını da doldurun.");
    if (countWords(ta) > activeLimits.max_words_per_doc || countWords(tb) > activeLimits.max_words_per_doc) {
      return showAlert("errorBox", `Metinlerden biri kelime sınırını aşıyor (maks. ${activeLimits.max_words_per_doc}).`);
    }
    el("analyzeBtn").disabled = true; el("statusTxt").textContent = "Metinler karşılaştırılıyor...";
    try {
      const r = await fetch("api/compare", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text_a: ta, text_b: tb, label_a: el("cmpLabelA").value.trim() || "Metin A", label_b: el("cmpLabelB").value.trim() || "Metin B" }),
      });
      const data = await readJson(r);
      if (!r.ok) throw new Error(data.detail || `Hata (${r.status})`);
      renderCompareView(data); loadHealth(); el("statusTxt").textContent = "Karşılaştırma tamamlandı.";
    } catch (err) { showAlert("errorBox", err.message, "error"); el("statusTxt").textContent = ""; }
    finally { el("analyzeBtn").disabled = false; }
    return;
  }

  const fd = new FormData();
  if (activeTab === "textTab") {
    const text = el("inputText").value.trim(), wc = countWords(text);
    if (!text) return showAlert("errorBox", "Analiz için bir metin yapıştırın.");
    if (wc > activeLimits.max_words_per_doc) return showAlert("errorBox", `Metin kelime sınırını aşıyor (${wc} / ${activeLimits.max_words_per_doc} kelime).`);
    fd.append("text", text);
  } else {
    if (!selectedFiles.length) return showAlert("errorBox", "Lütfen en az bir PDF dosyası seçin.");
    if (selectedFiles.length > activeLimits.max_files) return showAlert("errorBox", `Dosya sınırı aşıldı: en fazla ${activeLimits.max_files} PDF yükleyebilirsiniz.`);
    selectedFiles.forEach((f) => fd.append("files", f));
  }

  el("analyzeBtn").disabled = true;
  el("statusTxt").textContent = "Analiz ediliyor, lütfen bekleyin...";
  try {
    const r = await fetch("api/analyze", { method: "POST", body: fd });
    const data = await readJson(r);
    if (!r.ok) throw new Error(data.detail || `Sunucu hatası (${r.status})`);
    lastResult = data; selectedSentId = null; currentSentFilter = "all";
    document.querySelectorAll("#sentFilters .fpill").forEach((b) => b.classList.toggle("active", b.dataset.level === "all"));
    renderResultsView(data, handleSelectSentence); loadHealth(); loadHistory();
    el("statusTxt").textContent = "Tamamlandı.";
  } catch (err) { showAlert("errorBox", err.message, "error"); el("statusTxt").textContent = ""; }
  finally { el("analyzeBtn").disabled = false; }
});

loadHealth(); loadSettings(); loadHistory();
