import os
import re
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
GENERATE_MODELS = [
    "gemini-4-hydrogen",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
]


class HybridAPIModels:
    def __init__(self):
        self.ppl_error: Optional[str] = None
        self.emb_error: Optional[str] = None
        self.lm_model = bool(GEMINI_API_KEY) or None
        self.emb_model = bool(GEMINI_API_KEY) or None

    def calc_perplexity(self, text: str, max_tokens: int = 512) -> Optional[float]:
        if not GEMINI_API_KEY:
            self.ppl_error = "GEMINI_API_KEY ortam değişkeni tanımlı değil."
            return None

        short_text = text[: max_tokens * 4]
        prompt = (
            "Sen uzman bir yapay zeka metin dedektörüsün. Aşağıdaki metni incele ve "
            "yapay zeka (ChatGPT, Gemini, Claude vb.) tarafından üretilme olasılığını değerlendir. "
            "Kurallar:\n"
            "- Metin yapay zeka tarafından yazılmış gibi düzgün, yapılandırılmış, genel geçer ve "
            "akıcı ise 12 ile 30 arasında bir sayı ver.\n"
            "- Karma veya düzenlenmiş ise 35 ile 60 arasında bir sayı ver.\n"
            "- Kesinlikle insan yazımı (kişisel üslup, doğal düzensizlikler) ise 70 ile 110 arasında bir sayı ver.\n"
            "SADECE tek bir sayı döndür, başka hiçbir kelime veya noktalama yazma.\n\n"
            f"Metin:\n{short_text}"
        )
        try:
            last_error = ""
            for model_name in GENERATE_MODELS:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{model_name}:generateContent?key={GEMINI_API_KEY}"
                )
                resp = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.0,
                            "maxOutputTokens": 64,
                            "thinkingConfig": {"thinkingBudget": 0},
                        },
                    },
                    timeout=45,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    m = re.search(r"\d+(?:\.\d+)?", raw)
                    if not m:
                        self.ppl_error = f"Sayı bulunamadı ({model_name}): {raw[:60]}"
                        print("GEMINI PARSE ERROR:", self.ppl_error)
                        return None
                    val = float(m.group(0))
                    print(f"GEMINI OK ({model_name}): {val}")
                    return max(10.0, min(120.0, val))
                else:
                    last_error = f"{model_name} HTTP {resp.status_code}: {resp.text[:100]}"
                    print("GEMINI MODEL SKIP:", last_error)

            self.ppl_error = f"Hiçbir model çalışmadı: {last_error}"
            return None
        except Exception as exc:
            self.ppl_error = str(exc)[:120]
            print("GEMINI EXCEPTION:", self.ppl_error)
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
