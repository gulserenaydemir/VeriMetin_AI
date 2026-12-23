from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from citations_rag import (
    extract_citations,
    lexical_cosine,
    query_crossref,
    run_lightweight_rag,
    split_body_and_bib,
)
from config_db import (
    EMBED_MODEL_NAME,
    MAX_CROSSREF_QUERIES,
    MAX_FILE_SIZE_MB,
    PPL_MODEL_NAME,
    clear_history,
    fetch_history,
    init_db,
    load_settings,
    record_history,
    save_settings,
)
from detector import (
    count_words,
    detect_ai_signals,
    extract_pdf_pages,
    split_sentences,
    tokenize_content,
)
from models import HAS_SENT_TRANSFORMERS, HAS_TRANSFORMERS, MODELS

BASE_DIR = Path(__file__).resolve().parent


class SettingsUpdate(BaseModel):
    max_files: int = Field(ge=1, le=20)
    max_words_per_doc: int = Field(ge=50, le=50000)
    sensitivity: str = Field(pattern="^(conservative|balanced|sensitive)$")
    enable_rag: bool = True


class CompareRequest(BaseModel):
    text_a: str = Field(min_length=1)
    text_b: str = Field(min_length=1)
    label_a: str = Field(default="Metin A", max_length=60)
    label_b: str = Field(default="Metin B", max_length=60)


app = FastAPI(title="VeriMetin AI — Dedektör, Atıf & RAG", version="2.0.0")
init_db()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html", media_type="text/html; charset=utf-8")


@app.get("/styles.css")
def styles_css() -> FileResponse:
    return FileResponse(BASE_DIR / "styles.css", media_type="text/css; charset=utf-8")


@app.get("/app_render.js")
def app_render_js() -> FileResponse:
    return FileResponse(BASE_DIR / "app_render.js", media_type="application/javascript; charset=utf-8")


@app.get("/app.js")
def app_js() -> FileResponse:
    return FileResponse(BASE_DIR / "app.js", media_type="application/javascript; charset=utf-8")


@app.get("/api/health")
def api_health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "transformers_installed": HAS_TRANSFORMERS,
        "sentence_transformers_installed": HAS_SENT_TRANSFORMERS,
        "ppl_model_loaded": MODELS.lm_model is not None,
        "emb_model_loaded": MODELS.emb_model is not None,
        "ppl_model_name": PPL_MODEL_NAME,
        "embed_model_name": EMBED_MODEL_NAME,
    }


@app.get("/api/settings")
def api_get_settings() -> Dict[str, Any]:
    return load_settings()


@app.put("/api/settings")
def api_update_settings(payload: SettingsUpdate) -> Dict[str, Any]:
    return save_settings(payload.model_dump())


@app.get("/api/history")
def api_get_history() -> List[Dict[str, Any]]:
    return fetch_history()


@app.delete("/api/history")
def api_clear_history() -> Dict[str, Any]:
    clear_history()
    return {"status": "ok"}


@app.post("/api/analyze")
def api_analyze(
    text: str = Form(default=""),
    files: List[UploadFile] = File(default=[]),
) -> Dict[str, Any]:
    cfg = load_settings()
    max_files = int(cfg["max_files"])
    max_words = int(cfg["max_words_per_doc"])
    sensitivity = str(cfg["sensitivity"])
    enable_rag = bool(cfg["enable_rag"])

    real_files = [f for f in files if f and f.filename]
    if len(real_files) > max_files:
        raise HTTPException(
            status_code=400,
            detail=f"Dosya sınırı aşıldı: En fazla {max_files} PDF yükleyebilirsiniz ({len(real_files)} seçildi).",
        )

    documents: List[Dict[str, Any]] = []
    if text.strip():
        wc = count_words(text)
        if wc > max_words:
            raise HTTPException(status_code=400, detail=f"Yapıştırılan metin kelime sınırını aştı ({wc} / {max_words} kelime).")
        documents.append({"name": "Yapıştırılan Metin", "pages": [{"page": 1, "text": text.strip()}], "word_count": wc})

    for f in real_files:
        if not f.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Sadece PDF desteklenir: {f.filename}")
        raw_bytes = f.file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail=f"Boş dosya: {f.filename}")
        if len(raw_bytes) > MAX_FILE_SIZE_MB * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"{f.filename} dosyası {MAX_FILE_SIZE_MB} MB sınırını aşıyor.")
        pages = extract_pdf_pages(raw_bytes)
        wc = count_words(" ".join(p["text"] for p in pages))
        if wc == 0:
            raise HTTPException(status_code=400, detail=f"{f.filename} içinde seçilebilir metin bulunamadı.")
        if wc > max_words:
            raise HTTPException(status_code=400, detail=f"{f.filename} belge kelime sınırını aştı ({wc} / {max_words} kelime).")
        documents.append({"name": f.filename, "pages": pages, "word_count": wc})

    if not documents:
        raise HTTPException(status_code=400, detail="Analiz için metin yapıştırın veya en az bir PDF yükleyin.")

    sentence_records, extra_ref_chunks, combined_parts = [], [], []
    for doc in documents:
        for p in doc["pages"]:
            combined_parts.append(p["text"])
            for s in split_sentences(p["text"]):
                sentence_records.append({"source": doc["name"], "page": p["page"], "text": s})
                if len(documents) > 1:
                    extra_ref_chunks.append({"source_label": f"PDF: {doc['name']} (s.{p['page']})", "source_id": doc["name"], "text": s})

    full_text = "\n".join(combined_parts)
    total_words = sum(d["word_count"] for d in documents)

    detection = detect_ai_signals(sentence_records, full_text, sensitivity)
    body_text, bib_text = split_body_and_bib(full_text)
    raw_citations = extract_citations(body_text, bib_text)
    citation_results = [query_crossref(cit) for cit in raw_citations[:MAX_CROSSREF_QUERIES]]
    verified_count = sum(1 for c in citation_results if c.get("status") == "Doğrulandı")

    rag_result = (
        run_lightweight_rag(sentence_records, citation_results, extra_ref_chunks)
        if enable_rag
        else {"engine": "disabled", "note": "RAG ayarlardan kapatıldı.", "matches": []}
    )

    if detection["ai_probability"] is not None:
        record_history(
            summary=", ".join(d["name"] for d in documents),
            word_count=total_words, ai_score=detection["ai_probability"], label=detection["label"],
            confidence=detection["confidence"], avg_ppl=detection["avg_perplexity"],
            cit_total=len(citation_results), cit_ver=verified_count,
        )

    return {
        "analyzed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "documents": [{"name": d["name"], "word_count": d["word_count"]} for d in documents],
        "total_words": total_words,
        "applied_limits": {"max_files": max_files, "max_words_per_doc": max_words, "sensitivity": sensitivity},
        "detection": detection,
        "citations": {"total_detected": len(raw_citations), "checked": len(citation_results), "verified": verified_count, "items": citation_results},
        "rag": rag_result,
    }


@app.post("/api/compare")
def api_compare(payload: CompareRequest) -> Dict[str, Any]:
    cfg = load_settings()
    max_words = int(cfg["max_words_per_doc"])
    sensitivity = str(cfg["sensitivity"])

    ta, tb = payload.text_a.strip(), payload.text_b.strip()
    wca, wcb = count_words(ta), count_words(tb)
    if wca == 0 or wcb == 0:
        raise HTTPException(status_code=400, detail="Karşılaştırma için her iki metin kutusunu da doldurun.")
    if wca > max_words:
        raise HTTPException(status_code=400, detail=f"{payload.label_a} kelime sınırını aştı ({wca} / {max_words}).")
    if wcb > max_words:
        raise HTTPException(status_code=400, detail=f"{payload.label_b} kelime sınırını aştı ({wcb} / {max_words}).")

    recs_a = [{"source": payload.label_a, "page": 1, "text": s} for s in split_sentences(ta)] or [{"source": payload.label_a, "page": 1, "text": ta}]
    recs_b = [{"source": payload.label_b, "page": 1, "text": s} for s in split_sentences(tb)] or [{"source": payload.label_b, "page": 1, "text": tb}]
    det_a = detect_ai_signals(recs_a, ta, sensitivity)
    det_b = detect_ai_signals(recs_b, tb, sensitivity)

    toks_a, toks_b = tokenize_content(ta), tokenize_content(tb)
    inter = set(toks_a) & set(toks_b)
    union = set(toks_a) | set(toks_b)
    jaccard = round((len(inter) / len(union)) * 100.0, 1) if union else 0.0

    vecs = MODELS.encode_texts([ta[:3500], tb[:3500]])
    if vecs is not None:
        sim_engine, cos_sim = f"embedding ({EMBED_MODEL_NAME})", float(np.dot(vecs[0], vecs[1]))
    else:
        sim_engine, cos_sim = "lexical_cosine_fallback", float(lexical_cosine(ta, [tb])[0])

    semantic_pct = round(max(0.0, min(1.0, cos_sim)) * 100.0, 1)
    verdict = (
        "Çok Yüksek Benzerlik / Yeniden Yazım İhtimali" if semantic_pct >= 72
        else ("Orta Düzey Konu / İçerik Benzerliği" if semantic_pct >= 45 else "Düşük Benzerlik (Farklı Metinler)")
    )

    freq: Dict[str, int] = {}
    for t in toks_a + toks_b:
        if t in inter:
            freq[t] = freq.get(t, 0) + 1
    shared_keywords = [w for w, _ in sorted(freq.items(), key=lambda x: (-x[1], x[0]))[:18]]

    def pack(lbl: str, wc: int, det: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "label": lbl, "word_count": wc, "ai_probability": det["ai_probability"],
            "confidence": det["confidence"], "avg_perplexity": det["avg_perplexity"],
            "burstiness": det["burstiness"], "lexical_ttr": det["lexical_ttr"],
            "sentence_count": det["sentence_count"],
        }

    return {
        "similarity": {"semantic_pct": semantic_pct, "jaccard_pct": jaccard, "engine": sim_engine, "verdict": verdict, "shared_keywords": shared_keywords},
        "a": pack(payload.label_a, wca, det_a),
        "b": pack(payload.label_b, wcb, det_b),
    }
