import os
import json
import numpy as np
import requests
from typing import List, Optional

HAS_TRANSFORMERS = True
HAS_SENT_TRANSFORMERS = True

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
EMBED_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "text-embedding-004:batchEmbedContents"
)
GENERATE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.5-flash:generateContent"
)


class HybridAPIModels:
    def __init__(self):
        self.ppl_error: Optional[str] = None
        self.emb_error: Optional[str] = None
        self.lm_model = bool(GEMINI_API_KEY) or None
        self.emb_model = bool(GEMINI_API_KEY) or None

    def calc_perplexity(self, text: str, max_tokens: int = 512) -> Optional[float]:
        """
        Gerçek yerel GPT-2 perplexity yerine Gemini ile metnin
        tahmin edilebilirliğini (10=çok AI benzeri, 120=çok insan benzeri)
        sözde-perplexity (pseudo-PPL) olarak döndürür.
        """
        if not GEMINI_API_KEY:
            self.ppl_error = "GEMINI_API_KEY ortam değişkeni tanımlı değil."
            return None

        short_text = text[: max_tokens * 4]
        prompt = (
            "Sen bir AI metin dedektörüsün. Aşağıdaki metnin yapay zeka (LLM) "
            "tarafından mı yoksa insan tarafından mı yazıldığını değerlendir. "
            "detector.py formülüne uygun olarak SADECE 10 ile 120 arasında tek bir "
            "ondalıklı sayı döndür (10-30 = çok yüksek AI olasılığı, "
            "40-65 = karma, 70-120 = ağırlıklı insan). Açıklama yazma.\n\n"
            f"Metin:\n{short_text}"
        )
        try:
            resp = requests.post(
                f"{GENERATE_URL}?key={GEMINI_API_KEY}",
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.0, "maxOutputTokens": 10},
                },
                timeout=12,
            )
            if resp.status_code != 200:
                self.ppl_error = f"API Hatası: HTTP {resp.status_code}"
                return None
            raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            val = float("".join(c for c in raw if c.isdigit() or c == "."))
            return max(10.0, min(120.0, val))
        except Exception as exc:
            self.ppl_error = str(exc)[:100]
            return None

    def encode_texts(self, texts: List[str]) -> Optional[np.ndarray]:
        """
        citations_rag.py için metinleri Gemini text-embedding-004 ile
        vektöre çevirir ve L2 normalize eder (cosine similarity için).
        """
        if not GEMINI_API_KEY:
            self.emb_error = "GEMINI_API_KEY ortam değişkeni tanımlı değil."
            return None
        if not texts:
            return None

        try:
            requests_payload = [
                {
                    "model": "models/text-embedding-004",
                    "content": {"parts": [{"text": t[:1000]}]},
                }
                for t in texts
            ]
            resp = requests.post(
                f"{EMBED_URL}?key={GEMINI_API_KEY}",
                json={"requests": requests_payload},
                timeout=15,
            )
            if resp.status_code != 200:
                self.emb_error = f"Embedding API Hatası: HTTP {resp.status_code}"
                return None
            vecs = [item["values"] for item in resp.json().get("embeddings", [])]
            arr = np.asarray(vecs, dtype=np.float32)
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            return arr / norms
        except Exception as exc:
            self.emb_error = str(exc)[:100]
            return None


MODELS = HybridAPIModels()
