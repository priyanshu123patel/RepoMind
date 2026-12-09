import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings


class QueryCache:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or (settings.data_dir / "query_cache.db")
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS answer_cache (
                    cache_key TEXT PRIMARY KEY,
                    repo_id TEXT NOT NULL,
                    commit_sha TEXT NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    citations_json TEXT NOT NULL,
                    execution_device TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_cache_repo ON answer_cache(repo_id)"
            )

    @staticmethod
    def build_key(
        repo_id: str,
        commit_sha: str,
        question: str,
        model_name: str,
        top_k: int,
        use_reranker: bool,
    ) -> str:
        normalized_q = " ".join(question.strip().lower().split())
        raw = f"{repo_id}|{commit_sha}|{model_name}|{top_k}|{use_reranker}|{normalized_q}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, cache_key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT answer, citations_json, execution_device FROM answer_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()

        if not row:
            return None

        return {
            "answer": row["answer"],
            "citations": json.loads(row["citations_json"]),
            "execution_device": f"{row['execution_device']} (Cached)",
            "cached": True,
        }

    def set(
        self,
        cache_key: str,
        repo_id: str,
        commit_sha: str,
        question: str,
        answer: str,
        citations: list[dict],
        execution_device: str,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO answer_cache
                (cache_key, repo_id, commit_sha, question, answer, citations_json, execution_device, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cache_key,
                    repo_id,
                    commit_sha,
                    question.strip(),
                    answer,
                    json.dumps(citations),
                    execution_device,
                    now_iso,
                ),
            )

    def invalidate_repo(self, repo_id: str) -> int:
        """Removes stale cached answers for a repository when its commit SHA changes."""
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM answer_cache WHERE repo_id = ?", (repo_id,)
            )
            return cursor.rowcount

    def stats(self) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS total FROM answer_cache").fetchone()
            return {"cached_entries": int(row["total"]) if row else 0}