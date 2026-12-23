import os
import re
import math
from pathlib import Path
from typing import Any, Dict, List

import joblib
import numpy as np
import pymupdf
from fastapi import HTTPException

from config_db import MAX_PPL_SENTENCES, PPL_MODEL_NAME
from models import MODELS

MODEL_PATH = Path(__file__).with_name("model.joblib")
# model.joblib yalnızca USE_LOCAL_CLASSIFIER=1 ise kullanılır; repoda kalmış bir dosya Gemini'yi ezmesin.
USE_LOCAL_CLASSIFIER = os.getenv("USE_LOCAL_CLASSIFIER", "0") == "1"
CLF = joblib.load(MODEL_PATH) if USE_LOCAL_CLASSIFIER and MODEL_PATH.exists() else None

TR_ONLY_STOPWORDS = {
    "ve", "ile", "bir", "bu", "için", "gibi", "daha", "çok", "olan",
    "olarak", "ise", "ama", "fakat", "ancak", "veya", "kadar", "sonra",
    "önce", "üzerine", "tarafından", "göre", "var", "yok", "şu", "bunu",
}

TR_STOPWORDS = TR_ONLY_STOPWORDS | {
    "da", "de", "en", "ya", "hem",
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "not", "but", "which", "into", "their", "also", "been",
}

ABBREV_PATTERN = re.compile(
    r"\b(vb|vd|örn|dr|prof|doç|yrd|bkz|sf|ss|no|fig|tab|et al|e\.g|i\.e)\.",
    flags=re.IGNORECASE,
)


def tr_fold(text: str) -> str:
    trans = str.maketrans({
        "İ": "i", "I": "i", "ı": "i",
        "Ş": "s", "ş": "s", "Ğ": "g", "ğ": "g",
        "Ü": "u", "ü": "u", "Ö": "o", "ö": "o",
        "Ç": "c", "ç": "c",
    })
    return text.translate(trans).lower()


TR_STOPWORDS = {tr_fold(w) for w in TR_STOPWORDS}


def count_words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def split_sentences(text: str) -> List[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []
    protected = ABBREV_PATTERN.sub(lambda m: m.group(0)[:-1] + "<DOT>", clean)
    raw = re.split(r"(?<=[.!?])\s+", protected)
    return [s.replace("<DOT>", ".").strip() for s in raw if len(s.strip()) >= 8]


def tokenize_content(text: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", tr_fold(text))
    return [t for t in tokens if t not in TR_STOPWORDS]


def analyze_language_profile(full_text: str, word_count: int) -> Dict[str, Any]:
    words_alpha = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]+", full_text)
    tr_chars = sum(1 for ch in full_text if ch in "çğıöşüÇĞİÖŞÜ")
    tr_stop_hits = sum(1 for w in words_alpha if tr_fold(w) in TR_ONLY_STOPWORDS)
    is_tr = (tr_chars >= 2) or (tr_stop_hits >= 2)

    suffixes = [tr_fold(w)[-3:] for w in words_alpha if len(w) >= 5]
    suffix_div = round(len(set(suffixes)) / len(suffixes), 3) if suffixes else 0.0
    avg_word_len = round(sum(len(w) for w in words_alpha) / len(words_alpha), 2) if words_alpha else 0.0

    return {
        "detected_language": "tr" if is_tr else "en_other",
        "language_label": "Türkçe (tahmini)" if is_tr else "İngilizce / Diğer",
        "turkish_char_count": tr_chars,
        "suffix_diversity": suffix_div,
        "avg_word_length": avg_word_len,
        "reading_time_min": round(max(0.1, word_count / 200.0), 1),
    }


def extract_pdf_pages(file_bytes: bytes) -> List[Dict[str, Any]]:
    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"PDF dosyası okunamadı: {exc}")
    pages = []
    try:
        for i, page in enumerate(doc):
            txt = (page.get_text("text") or "").replace("\u00ad", "")
            txt = re.sub(r"-\s*\n\s*", "", txt)
            txt = re.sub(r"\s+", " ", txt).strip()
            if txt:
                pages.append({"page": i + 1, "text": txt})
    finally:
        doc.close()
    return pages


def char_entropy(text: str) -> float:
    if not text:
        return 0.0
    freq: Dict[str, int] = {}
    for ch in text.lower():
        freq[ch] = freq.get(ch, 0) + 1
    total = len(text)
    return -sum((c / total) * math.log2(c / total) for c in freq.values())


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def detect_ai_signals(
    sentence_records: List[Dict[str, Any]],
    full_text: str,
    sensitivity: str,
) -> Dict[str, Any]:
    word_count = count_words(full_text)
    lang_profile = analyze_language_profile(full_text, word_count)

    lengths = [count_words(r["text"]) for r in sentence_records] or [word_count]
    mean_len = float(np.mean(lengths))
    std_len = float(np.std(lengths))
    burstiness = round(std_len / mean_len, 3) if mean_len > 0 else 0.0

    words = tokenize_content(full_text)
    ttr = round(len(set(words)) / len(words), 3) if words else 0.0

    starters = []
    for r in sentence_records:
        toks = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]+", r["text"])
        if toks:
            starters.append(tr_fold(toks[0]))
    starter_rep = round(1.0 - (len(set(starters)) / len(starters)), 3) if starters else 0.0

    folded_full = tr_fold(full_text)
    ai_markers = [
        "sonuc olarak", "ozetle", "bununla birlikte", "diger yandan",
        "ayrica", "bu baglamda", "onemli bir rol", "in conclusion",
        "furthermore", "moreover", "it is important to note", "additionally",
        "overall", "significantly", "plays a crucial role",
    ]
    marker_hits = sum(folded_full.count(m) for m in ai_markers)
    marker_rate = marker_hits / max(1.0, word_count / 100.0)

    doc_ppl = None  # Gemini perplexity vermez
    scoring_mode = "neural_perplexity" if doc_ppl is not None else "statistical_fallback"
    offset_pct = 8.0 if sensitivity == "sensitive" else (-8.0 if sensitivity == "conservative" else 0.0)

    scored_sentences = []
    for idx, rec in enumerate(sentence_records):
        s_text = rec["text"]
        s_len = count_words(s_text)
        s_ppl = (
            MODELS.calc_perplexity(s_text, max_tokens=256)
            if (doc_ppl is not None and idx < MAX_PPL_SENTENCES)
            else None
        )
        ppl_score = clamp01((85.0 - s_ppl) / 70.0) if s_ppl is not None else clamp01((4.25 - char_entropy(s_text)) / 0.9)
        len_uniform = clamp01(1.0 - abs(s_len - mean_len) / max(6.0, mean_len))
        s_ai = clamp01(0.65 * ppl_score + 0.25 * len_uniform + 0.10 * starter_rep + offset_pct / 100.0)
        level = "high" if s_ai >= 0.65 else ("medium" if s_ai >= 0.42 else "low")
        scored_sentences.append({
            "id": idx + 1, "source": rec["source"], "page": rec["page"],
            "text": s_text, "word_count": s_len, "perplexity": s_ppl,
            "score": round(s_ai * 100, 1), "level": level,
        })

    doc_ppl_sig = clamp01((75.0 - doc_ppl) / 60.0) if doc_ppl is not None else clamp01((4.25 - char_entropy(full_text)) / 0.85)
    burst_sig = clamp01((0.55 - burstiness) / 0.40)
    lex_sig = clamp01((0.68 - ttr) / 0.35)
    marker_sig = clamp01(marker_rate / 2.2)

    c_ppl = round(50.0 * doc_ppl_sig, 1)
    c_burst = round(22.0 * burst_sig, 1)
    c_lex = round(16.0 * lex_sig, 1)
    c_marker = round(12.0 * marker_sig, 1)
    ai_pct = round(max(0.0, min(100.0, 50.0 * doc_ppl_sig + 22.0 * burst_sig + 16.0 * lex_sig + 12.0 * marker_sig + offset_pct)), 1)

    label = "AI Olasılığı Yüksek" if ai_pct >= 65 else ("Karma (İnsan + AI)" if ai_pct >= 38 else "Ağırlıklı İnsan")
    confidence = "Düşük / Belirsiz" if (word_count < 80 or doc_ppl is None) else ("Orta" if word_count < 220 else "Yüksek")

    language_notice = None
    if (
        doc_ppl is not None
        and lang_profile["detected_language"] == "tr"
        and "gpt2" in PPL_MODEL_NAME.lower()
        and "tr" not in PPL_MODEL_NAME.lower()
        and "turk" not in PPL_MODEL_NAME.lower()
    ):
        language_notice = (
            f"Türkçe metin algılandı. Aktif model ({PPL_MODEL_NAME}) ağırlıklı olarak İngilizce eğitildiği için "
            "perplexity yapay biçimde yüksek çıkabilir ve AI skorunu aşağı çekebilir. "
            "Türkçe odaklı testlerde PPL_MODEL_NAME ortam değişkeniyle Türkçe bir Causal LM deneyebilirsiniz."
        )

    bd = None
    if CLF is not None:
        scoring_mode = "trained_classifier"
        ai_pct = round(float(CLF.predict_proba([full_text])[0, 1]) * 100, 1)
        for row in scored_sentences:
            p = float(CLF.predict_proba([row["text"]])[0, 1])
            row["score"] = round(p * 100, 1)
            row["level"] = "high" if p >= 0.8 else ("medium" if p >= 0.5 else "low")
        label = "AI Olasılığı Yüksek" if ai_pct >= 80 else ("Belirsiz" if ai_pct >= 40 else "İnsan Yazımına Yakın")
        confidence = "Düşük / Belirsiz" if word_count < 80 else "Orta"
        language_notice = None
        bd = [{"key": "clf", "label": "Eğitilmiş Sınıflandırıcı", "points": ai_pct, "max": 100}]
    elif (result := MODELS.judge(full_text, [r["text"] for r in scored_sentences])) is not None:
        guess, per_sentence = result
        scoring_mode = "gemini_judge"
        ai_pct, confidence, language_notice = guess, "Düşük / Belirsiz", None
        label = "AI Olasılığı Yüksek" if guess >= 80 else ("Belirsiz" if guess >= 40 else "İnsan Yazımına Yakın")
        for row in scored_sentences:
            p = per_sentence.get(row["id"])
            row["score"] = p
            row["level"] = "none" if p is None else ("high" if p >= 80 else ("medium" if p >= 40 else "low"))
        bd = [{"key": "gemini", "label": "Gemini Tahmini (kesin değil)", "points": guess, "max": 100}]
    else:
        scoring_mode = "unavailable"
        ai_pct, label, confidence = None, "Puan yok (Gemini yanıt vermedi)", "-"
        for row in scored_sentences:
            row["score"], row["level"] = None, "none"
        bd = [{"key": "none", "label": "Gemini'den yanıt alınamadı", "points": 0, "max": 100}]  # puan üretilmedi

    return {
        "ai_probability": ai_pct,
        "human_probability": None if ai_pct is None else round(100.0 - ai_pct, 1),
        "label": label,
        "confidence": confidence,
        "scoring_mode": scoring_mode,
        "ppl_model": PPL_MODEL_NAME if doc_ppl is not None else None,
        "ppl_note": (
            f"İlk {MAX_PPL_SENTENCES} cümle için cümle bazlı PPL hesaplandı."
            if doc_ppl is not None and len(sentence_records) > MAX_PPL_SENTENCES
            else (MODELS.ppl_error if doc_ppl is None else None)
        ),
        "language_notice": language_notice,
        "language_profile": lang_profile,
        "avg_perplexity": doc_ppl,
        "burstiness": burstiness,
        "avg_sentence_len": round(mean_len, 1),
        "lexical_ttr": ttr,
        "starter_repetition": starter_rep,
        "marker_hits": marker_hits,
        "marker_rate_per_100w": round(marker_rate, 2),
        "sentence_count": len(sentence_records),
        "breakdown": bd or [
            {"key": "ppl", "label": "Perplexity / Tahmin" if doc_ppl is not None else "Karakter Entropisi (Yedek)", "points": c_ppl, "max": 50},
            {"key": "burst", "label": "Burstiness (Cümle Ritmi)", "points": c_burst, "max": 22},
            {"key": "lex", "label": "Sözcük Çeşitliliği (TTR)", "points": c_lex, "max": 16},
            {"key": "marker", "label": "Kalıp Bağlaç Yoğunluğu", "points": c_marker, "max": 12},
            {"key": "sens", "label": "Hassasiyet Modu Etkisi", "points": offset_pct, "max": 8},
        ],
        "sentences": scored_sentences,
    }
