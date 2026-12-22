import re
import math
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import numpy as np
import requests

from config_db import CROSSREF_MAILTO, EMBED_MODEL_NAME, cache_get, cache_set
from detector import split_sentences, tokenize_content, tr_fold
from models import MODELS

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s,;\]\)]+)", re.IGNORECASE)
APA_GROUP_RE = re.compile(r"\(([A-ZÇĞİÖŞÜ][^()]{2,140}?(?:19|20)\d{2}[a-z]?)\)")
NUM_CITE_RE = re.compile(r"\[(\d+(?:\s*[,;\-–]\s*\d+)*)\]")
BIB_HEADER_RE = re.compile(
    r"(?im)^\s*(?:\d+\.?\s*)?(?:kaynakça|kaynaklar|references|bibliography)\s*:?\s*$"
)
INLINE_BIB_RE = re.compile(r"\b(Kaynakça|Kaynaklar|References|Bibliography)\s*[:\s]")


def split_body_and_bib(full_text: str) -> Tuple[str, str]:
    matches = list(BIB_HEADER_RE.finditer(full_text))
    if matches and matches[-1].start() > len(full_text) * 0.35:
        m = matches[-1]
        return full_text[:m.start()], full_text[m.end():]
    inline = list(INLINE_BIB_RE.finditer(full_text))
    for m in reversed(inline):
        if m.start() > len(full_text) * 0.45:
            return full_text[:m.start()], full_text[m.end():]
    return full_text, ""


def parse_numbered_bibliography(bib_text: str) -> Dict[str, str]:
    entries: Dict[str, str] = {}
    if not bib_text:
        return entries
    for part in re.split(r"(?=\[\d+\]\s*)", bib_text):
        m = re.match(r"\[(\d+)\]\s*(.+)", part.strip(), re.DOTALL)
        if m:
            entries[m.group(1)] = re.sub(r"\s+", " ", m.group(2))[:350]
    return entries


def extract_citations(body_text: str, bib_text: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    seen = set()
    numbered_refs = parse_numbered_bibliography(bib_text)

    for m in DOI_RE.finditer(body_text + "\n" + bib_text):
        doi = m.group(1).rstrip(".")
        key = f"doi:{doi.lower()}"
        if key not in seen:
            seen.add(key)
            found.append({"raw": doi, "type": "doi", "doi": doi, "query": doi, "author_hint": "", "year_hint": ""})

    for m in APA_GROUP_RE.finditer(body_text):
        for chunk in m.group(1).split(";"):
            chunk = chunk.strip()
            yr_m = re.search(r"((?:19|20)\d{2})", chunk)
            if not yr_m:
                continue
            year = yr_m.group(1)
            first_word = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü\-]{2,}", chunk[:yr_m.start()].strip(" ,.;&"))
            author_hint = first_word[0] if first_word else ""
            if not author_hint:
                continue
            key = f"apa:{tr_fold(author_hint)}:{year}"
            if key not in seen:
                seen.add(key)
                found.append({
                    "raw": f"({chunk})", "type": "apa", "doi": None,
                    "query": f"{author_hint} {year}", "author_hint": author_hint, "year_hint": year,
                })

    for m in NUM_CITE_RE.finditer(body_text):
        for token in re.split(r"[,;]", m.group(1)):
            token = token.strip()
            if re.match(r"^\d+$", token) and token in numbered_refs:
                key = f"num:{token}"
                if key not in seen:
                    seen.add(key)
                    ref_line = numbered_refs[token]
                    yr_m = re.search(r"((?:19|20)\d{2})", ref_line)
                    doi_m = DOI_RE.search(ref_line)
                    found.append({
                        "raw": f"[{token}]", "type": "numbered",
                        "doi": doi_m.group(1).rstrip(".") if doi_m else None,
                        "query": ref_line[:180], "author_hint": "",
                        "year_hint": yr_m.group(1) if yr_m else "",
                    })
    return found


def strip_jats(raw: Optional[str]) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip() if raw else ""


def format_crossref_item(item: Dict[str, Any]) -> Dict[str, Any]:
    titles = item.get("title") or []
    authors_raw = item.get("author") or []
    authors = [f"{a.get('given', '').strip()} {a.get('family', '').strip()}".strip() for a in authors_raw[:6]]
    authors = [a for a in authors if a]
    surnames = [tr_fold(a.get("family", "")) for a in authors_raw if a.get("family")]

    year = ""
    for date_key in ("published-print", "published-online", "published", "issued"):
        dp = (item.get(date_key) or {}).get("date-parts")
        if dp and dp[0]:
            year = str(dp[0][0])
            break

    doi = item.get("DOI", "")
    containers = item.get("container-title") or []
    return {
        "title": titles[0] if titles else "",
        "authors": authors,
        "author_surnames": surnames,
        "year": year,
        "journal": containers[0] if containers else "",
        "doi": doi,
        "url": item.get("URL") or (f"https://doi.org/{doi}" if doi else ""),
        "abstract": strip_jats(item.get("abstract")),
    }


def query_crossref(cit: Dict[str, Any]) -> Dict[str, Any]:
    cache_key = f"doi:{cit['doi'].lower()}" if cit.get("doi") else f"q:{tr_fold(cit['query'])[:160]}"
    cached = cache_get(cache_key)
    if cached is not None:
        return {**cached, "raw": cit["raw"], "from_cache": True}

    ua = f"VeriMetinAI/2.0 (mailto:{CROSSREF_MAILTO})" if CROSSREF_MAILTO else "VeriMetinAI/2.0"
    headers = {"User-Agent": ua}
    base_params = {"mailto": CROSSREF_MAILTO} if CROSSREF_MAILTO else {}

    try:
        if cit.get("doi"):
            url = f"https://api.crossref.org/works/{quote(cit['doi'], safe='')}"
            resp = requests.get(url, params=base_params, headers=headers, timeout=8)
            if resp.status_code == 200:
                payload = {"status": "Doğrulandı", **format_crossref_item(resp.json().get("message", {}))}
            elif resp.status_code == 404:
                payload = {"status": "Bulunamadı", "title": "", "authors": [], "year": "", "journal": "", "doi": cit["doi"], "url": "", "abstract": ""}
            else:
                return {"raw": cit["raw"], "status": "Bağlantı Hatası", "note": f"HTTP {resp.status_code}", "from_cache": False}
        else:
            resp = requests.get(
                "https://api.crossref.org/works",
                params={"query.bibliographic": cit["query"], "rows": 1, **base_params},
                headers=headers, timeout=8,
            )
            if resp.status_code != 200:
                return {"raw": cit["raw"], "status": "Bağlantı Hatası", "note": f"HTTP {resp.status_code}", "from_cache": False}
            items = (resp.json().get("message") or {}).get("items") or []
            if not items:
                payload = {"status": "Bulunamadı", "title": "", "authors": [], "year": "", "journal": "", "doi": "", "url": "", "abstract": ""}
            else:
                meta = format_crossref_item(items[0])
                a_hint = tr_fold(cit.get("author_hint", ""))
                y_hint = cit.get("year_hint", "")
                author_ok = bool(a_hint) and any(a_hint in s or s in a_hint for s in meta["author_surnames"])
                year_ok = bool(y_hint) and meta["year"] == y_hint

                if cit["type"] == "apa":
                    status = "Doğrulandı" if (author_ok and year_ok) else ("Kısmi Eşleşme" if (author_ok or year_ok) else "Bulunamadı")
                else:
                    q_toks = set(tokenize_content(cit["query"]))
                    t_toks = set(tokenize_content(meta["title"] + " " + " ".join(meta["authors"])))
                    overlap = len(q_toks & t_toks) / max(1, len(q_toks))
                    status = "Doğrulandı" if (overlap >= 0.45 and (not y_hint or year_ok)) else ("Kısmi Eşleşme" if overlap >= 0.25 else "Bulunamadı")
                payload = {"status": status, **meta}

        cache_set(cache_key, payload)
        return {"raw": cit["raw"], "from_cache": False, **payload}
    except Exception as exc:
        return {"raw": cit["raw"], "status": "Bağlantı Hatası", "note": str(exc)[:120], "from_cache": False}


def lexical_cosine(query: str, docs: List[str]) -> np.ndarray:
    q_toks = tokenize_content(query)
    if not q_toks or not docs:
        return np.zeros(len(docs), dtype=np.float32)
    q_counts: Dict[str, float] = {}
    for t in q_toks:
        q_counts[t] = q_counts.get(t, 0.0) + 1.0
    q_norm = math.sqrt(sum(v * v for v in q_counts.values()))
    scores = []
    for d in docs:
        d_toks = tokenize_content(d)
        if not d_toks:
            scores.append(0.0)
            continue
        d_counts: Dict[str, float] = {}
        for t in d_toks:
            d_counts[t] = d_counts.get(t, 0.0) + 1.0
        dot = sum(q_counts[k] * d_counts[k] for k in q_counts if k in d_counts)
        d_norm = math.sqrt(sum(v * v for v in d_counts.values()))
        scores.append(dot / (q_norm * d_norm) if (q_norm and d_norm) else 0.0)
    return np.asarray(scores, dtype=np.float32)


def run_lightweight_rag(
    sentence_records: List[Dict[str, Any]],
    verified_citations: List[Dict[str, Any]],
    extra_ref_chunks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    cited_sents = [
        rec for rec in sentence_records
        if APA_GROUP_RE.search(rec["text"]) or NUM_CITE_RE.search(rec["text"]) or DOI_RE.search(rec["text"])
    ][:15]
    if not cited_sents:
        return {"engine": "none", "note": "Metinde atıflı cümle bulunamadı.", "matches": []}

    corpus: List[Dict[str, Any]] = []
    for cit in verified_citations:
        if cit.get("status") in ("Doğrulandı", "Kısmi Eşleşme") and cit.get("abstract"):
            for chunk in split_sentences(cit["abstract"])[:10]:
                corpus.append({
                    "source_label": f"CrossRef: {cit.get('authors', ['?'])[0] if cit.get('authors') else 'Bilinmiyor'} ({cit.get('year') or '-'})",
                    "source_id": f"cr:{cit.get('doi', cit.get('raw'))}",
                    "text": chunk,
                })
    corpus.extend(extra_ref_chunks[:120])

    if not corpus:
        return {
            "engine": "none",
            "note": "CrossRef kayıtlarında özet (abstract) bulunamadı. Çoklu PDF sekmesinden ikinci bir kaynak PDF yükleyerek çapraz içerik kontrolü yapabilirsiniz.",
            "matches": [],
        }

    query_texts = [c["text"] for c in cited_sents]
    corpus_texts = [c["text"] for c in corpus]
    q_vecs = MODELS.encode_texts(query_texts)
    c_vecs = MODELS.encode_texts(corpus_texts)
    if q_vecs is not None and c_vecs is not None:
        engine = f"embedding ({EMBED_MODEL_NAME})"
        sim_matrix = np.matmul(q_vecs, c_vecs.T)
    else:
        engine = "lexical_cosine_fallback"
        sim_matrix = np.vstack([lexical_cosine(q, corpus_texts) for q in query_texts])

    matches = []
    for qi, q_rec in enumerate(cited_sents):
        row = sim_matrix[qi]
        best_idx, best_sim = -1, -1.0
        for ci, c_rec in enumerate(corpus):
            if c_rec.get("source_id") == q_rec["source"]:
                continue
            if float(row[ci]) > best_sim:
                best_sim = float(row[ci])
                best_idx = ci
        if best_idx == -1:
            continue
        pct = round(max(0.0, min(1.0, best_sim)) * 100, 1)
        verdict = "Güçlü Eşleşme" if pct >= 55 else ("Zayıf / Kısmi Eşleşme" if pct >= 35 else "Yetersiz Kanıt")
        matches.append({
            "claim": q_rec["text"], "claim_source": q_rec["source"], "claim_page": q_rec["page"],
            "matched_source": corpus[best_idx]["source_label"],
            "matched_text": corpus[best_idx]["text"],
            "similarity": pct, "verdict": verdict,
        })

    return {
        "engine": engine,
        "note": MODELS.emb_error if engine == "lexical_cosine_fallback" else None,
        "matches": matches,
    }
