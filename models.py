import math
import threading
from typing import List, Optional

import numpy as np

from config_db import EMBED_MODEL_NAME, PPL_MODEL_NAME

try:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    HAS_TRANSFORMERS = True
except Exception:
    HAS_TRANSFORMERS = False

try:
    from sentence_transformers import SentenceTransformer
    HAS_SENT_TRANSFORMERS = True
except Exception:
    HAS_SENT_TRANSFORMERS = False


class ModelManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.ppl_attempted = False
        self.ppl_error: Optional[str] = None
        self.tokenizer = None
        self.lm_model = None
        self.device = "cpu"

        self.emb_attempted = False
        self.emb_error: Optional[str] = None
        self.emb_model = None

    def ensure_ppl_model(self) -> bool:
        if not HAS_TRANSFORMERS:
            self.ppl_error = "transformers/torch kurulu değil (istatistiksel yedek mod aktif)."
            return False
        if self.lm_model is not None:
            return True
        with self._lock:
            if self.ppl_attempted:
                return self.lm_model is not None
            self.ppl_attempted = True
            try:
                self.device = "cuda" if torch.cuda.is_available() else "cpu"
                self.tokenizer = AutoTokenizer.from_pretrained(PPL_MODEL_NAME)
                self.lm_model = AutoModelForCausalLM.from_pretrained(PPL_MODEL_NAME)
                self.lm_model.to(self.device)
                self.lm_model.eval()
                if self.tokenizer.pad_token is None:
                    self.tokenizer.pad_token = self.tokenizer.eos_token
                return True
            except Exception as exc:
                self.ppl_error = str(exc)
                self.lm_model = None
                return False

    def ensure_emb_model(self) -> bool:
        if not HAS_SENT_TRANSFORMERS:
            self.emb_error = "sentence-transformers kurulu değil (kelime benzerliği yedeği aktif)."
            return False
        if self.emb_model is not None:
            return True
        with self._lock:
            if self.emb_attempted:
                return self.emb_model is not None
            self.emb_attempted = True
            try:
                self.emb_model = SentenceTransformer(EMBED_MODEL_NAME)
                return True
            except Exception as exc:
                self.emb_error = str(exc)
                self.emb_model = None
                return False

    def calc_perplexity(self, text: str, max_tokens: int = 2048) -> Optional[float]:
        text = text.strip()
        if not text or not self.ensure_ppl_model():
            return None
        try:
            encodings = self.tokenizer(text, return_tensors="pt")
            input_ids_all = encodings.input_ids[:, :max_tokens]
            seq_len = input_ids_all.size(1)
            if seq_len < 2:
                return None

            max_ctx = getattr(self.lm_model.config, "n_positions", None) or getattr(
                self.lm_model.config, "max_position_embeddings", 512
            )
            max_length = min(512, int(max_ctx))
            stride = max(128, max_length // 2)

            total_nll = 0.0
            total_tokens = 0
            prev_end_loc = 0

            for begin_loc in range(0, seq_len, stride):
                end_loc = min(begin_loc + max_length, seq_len)
                trg_len = end_loc - prev_end_loc
                if trg_len <= 0:
                    break

                input_ids = input_ids_all[:, begin_loc:end_loc].to(self.device)
                if input_ids.size(1) < 2:
                    break

                target_ids = input_ids.clone()
                mask_len = target_ids.size(1) - trg_len
                if mask_len > 0:
                    target_ids[:, :mask_len] = -100

                valid_tokens = int((target_ids[:, 1:] != -100).sum().item())
                if valid_tokens == 0:
                    prev_end_loc = end_loc
                    if end_loc == seq_len:
                        break
                    continue

                with torch.no_grad():
                    outputs = self.lm_model(input_ids, labels=target_ids)
                    loss_val = float(outputs.loss.item())

                if not (math.isnan(loss_val) or math.isinf(loss_val)):
                    total_nll += loss_val * valid_tokens
                    total_tokens += valid_tokens

                prev_end_loc = end_loc
                if end_loc == seq_len:
                    break

            if total_tokens == 0:
                return None

            avg_nll = total_nll / total_tokens
            ppl = math.exp(min(avg_nll, 10.0))
            return round(min(ppl, 2000.0), 2)
        except Exception:
            return None

    def encode_texts(self, texts: List[str]) -> Optional[np.ndarray]:
        if not texts or not self.ensure_emb_model():
            return None
        try:
            vecs = self.emb_model.encode(
                texts, normalize_embeddings=True, show_progress_bar=False
            )
            return np.asarray(vecs, dtype=np.float32)
        except Exception:
            return None


MODELS = ModelManager()
