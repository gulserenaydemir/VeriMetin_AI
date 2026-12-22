import os
import json
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

DB_PATH = os.getenv("APP_DB_PATH", "ai_detector.db")
PPL_MODEL_NAME = os.getenv("PPL_MODEL_NAME", "distilgpt2")
EMBED_MODEL_NAME = os.getenv("EMBED_MODEL_NAME", "paraphrase-multilingual-MiniLM-L12-v2")
CROSSREF_MAILTO = os.getenv("CROSSREF_MAILTO", "").strip()
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "20"))
MAX_PPL_SENTENCES = 60
MAX_CROSSREF_QUERIES = 12

DB_LOCK = threading.Lock()

DEFAULT_SETTINGS: Dict[str, Any] = {
    "max_files": 5,
    "max_words_per_doc": 5000,
    "sensitivity": "balanced",  # conservative | balanced | sensitive
    "enable_rag": True,
}


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with DB_LOCK, get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS crossref_cache (
                query_key TEXT PRIMARY KEY,
                response_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                source_summary TEXT NOT NULL,
                word_count INTEGER NOT NULL,
                ai_score REAL NOT NULL,
                label TEXT NOT NULL,
                confidence TEXT NOT NULL,
                avg_perplexity REAL,
                citations_total INTEGER NOT NULL,
                citations_verified INTEGER NOT NULL
            )
            """
        )
        conn.execute("DELETE FROM settings WHERE key = 'crossref_mailto'")
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, json.dumps(v)),
            )
        conn.commit()


def load_settings() -> Dict[str, Any]:
    with DB_LOCK, get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    data = dict(DEFAULT_SETTINGS)
    for r in rows:
        if r["key"] not in DEFAULT_SETTINGS:
            continue
        try:
            data[r["key"]] = json.loads(r["value"])
        except Exception:
            pass
    return data


def save_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    with DB_LOCK, get_conn() as conn:
        for k, v in updates.items():
            if k in DEFAULT_SETTINGS:
                conn.execute(
                    """
                    INSERT INTO settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (k, json.dumps(v)),
                )
        conn.commit()
    return load_settings()


def cache_get(query_key: str) -> Optional[Dict[str, Any]]:
    with DB_LOCK, get_conn() as conn:
        row = conn.execute(
            "SELECT response_json FROM crossref_cache WHERE query_key = ?",
            (query_key,),
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["response_json"])
    except Exception:
        return None


def cache_set(query_key: str, payload: Dict[str, Any]) -> None:
    with DB_LOCK, get_conn() as conn:
        conn.execute(
            """
            INSERT INTO crossref_cache (query_key, response_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(query_key) DO UPDATE SET
                response_json = excluded.response_json,
                updated_at = excluded.updated_at
            """,
            (
                query_key,
                json.dumps(payload, ensure_ascii=False),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()


def record_history(
    summary: str,
    word_count: int,
    ai_score: float,
    label: str,
    confidence: str,
    avg_ppl: Optional[float],
    cit_total: int,
    cit_ver: int,
) -> None:
    with DB_LOCK, get_conn() as conn:
        conn.execute(
            """
            INSERT INTO history (
                created_at, source_summary, word_count, ai_score, label,
                confidence, avg_perplexity, citations_total, citations_verified
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                summary[:120],
                word_count,
                round(ai_score, 1),
                label,
                confidence,
                avg_ppl,
                cit_total,
                cit_ver,
            ),
        )
        conn.commit()


def fetch_history(limit: int = 30) -> List[Dict[str, Any]]:
    with DB_LOCK, get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def clear_history() -> None:
    with DB_LOCK, get_conn() as conn:
        conn.execute("DELETE FROM history")
        conn.commit()
