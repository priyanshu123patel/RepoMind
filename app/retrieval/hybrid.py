import re
import shutil
import subprocess
import chromadb
import torch
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

from app.config import settings

_EMBEDDERS: dict[str, SentenceTransformer] = {}
_RERANKER: CrossEncoder | None = None


def has_nvidia_gpu() -> bool:
    if torch.cuda.is_available():
        return True
    if shutil.which("nvidia-smi"):
        try:
            res = subprocess.run(["nvidia-smi"], capture_output=True, timeout=3)
            return res.returncode == 0
        except Exception:
            return False
    return False


def detect_gpu_info() -> dict:
    if torch.cuda.is_available():
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2)
        return {"cuda_available": True, "gpu_name": gpu_name, "vram_gb": vram_gb}

    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                text=True,
                timeout=3,
            ).strip()
            if out:
                name_str, mem_mb = out.splitlines()[0].split(",")
                return {
                    "cuda_available": True,
                    "gpu_name": name_str.strip(),
                    "vram_gb": round(float(mem_mb.strip()) / 1024, 2),
                }
        except Exception:
            pass

    return {"cuda_available": False, "gpu_name": None, "vram_gb": 0.0}


def resolve_device(requested_device: str) -> str:
    mode = requested_device.lower().strip()
    if mode == "gpu":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if mode == "cpu":
        return "cpu"
    return "cuda" if torch.cuda.is_available() else "cpu"


def get_embedder(device: str = "cpu") -> SentenceTransformer:
    resolved = resolve_device(device)
    if resolved not in _EMBEDDERS:
        _EMBEDDERS[resolved] = SentenceTransformer(
            settings.embedding_model, device=resolved
        )
    return _EMBEDDERS[resolved]


def get_reranker() -> CrossEncoder:
    global _RERANKER
    if _RERANKER is None:
        # Keep reranker on CPU (~90 MB) so all 4 GB VRAM remains available for the LLM
        _RERANKER = CrossEncoder(settings.reranker_model, device="cpu")
    return _RERANKER


def _tokenize_code(text: str) -> list[str]:
    """Splits camelCase, snake_case, and symbols for accurate code keyword matching."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    tokens = re.findall(r"[a-zA-Z0-9_]+", text.lower())
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        if "_" in tok:
            expanded.extend(part for part in tok.split("_") if part)
    return expanded

class HybridCodeRetriever:
    def __init__(self, repo_id: str, device: str = "auto"):
        self.repo_id = repo_id
        self.device = resolve_device(device)
        self.client = chromadb.PersistentClient(path=str(settings.chroma_dir))
        self.collection = self.client.get_or_create_collection(
            name=repo_id,
            metadata={"hnsw:space": "cosine"},
        )
        self.embedder = get_embedder(self.device)
        self.bm25: BM25Okapi | None = None
        self.doc_store: list[tuple[str, str, dict]] = []

        if self.collection.count() > 0:
            self._rebuild_bm25()

    def index_chunks(self, chunks: list[dict], repo_meta: dict, batch_size: int = 64) -> int:
        """Clears any existing collection data for this repo and indexes fresh chunks."""
        try:
            self.client.delete_collection(name=self.repo_id)
        except Exception:
            pass

        self.collection = self.client.create_collection(
            name=self.repo_id,
            metadata={
                "hnsw:space": "cosine",
                "repo_url": repo_meta["repo_url"],
                "default_branch": repo_meta["default_branch"],
                "commit_sha": repo_meta["commit_sha"],
                "owner": repo_meta["owner"],
                "repo_name": repo_meta["repo_name"],
            },
        )

        if not chunks:
            return 0

        for start in range(0, len(chunks), batch_size):
            batch = chunks[start:start + batch_size]
            texts = [c["text"] for c in batch]
            embeddings = self.embedder.encode(
                texts, normalize_embeddings=True, show_progress_bar=False
            ).tolist()
            ids = [
                f"{c['metadata']['file_path']}:{c['metadata']['start_line']}-{c['metadata']['end_line']}:{start + i}"
                for i, c in enumerate(batch)
            ]
            metadatas = [c["metadata"] for c in batch]

            self.collection.upsert(
                ids=ids,
                documents=texts,
                embeddings=embeddings,
                metadatas=metadatas,
            )

        self._rebuild_bm25()
        return len(chunks)
    def update_files(
            self,
            files_to_delete: list[str],
            new_chunks: list[dict],
            repo_meta: dict,
            batch_size: int = 64,
        ) -> int:
            """Deletes stale file vectors and embeds only newly added/modified chunks."""
            for rel_path in set(files_to_delete):
                self.collection.delete(where={"file_path": rel_path})

            if new_chunks:
                for start in range(0, len(new_chunks), batch_size):
                    batch = new_chunks[start:start + batch_size]
                    texts = [c["text"] for c in batch]
                    embeddings = self.embedder.encode(
                        texts, normalize_embeddings=True, show_progress_bar=False
                    ).tolist()
                    ids = [
                        f"{c['metadata']['file_path']}:{c['metadata']['start_line']}-{c['metadata']['end_line']}:{start + i}"
                        for i, c in enumerate(batch)
                    ]
                    metadatas = [c["metadata"] for c in batch]

                    self.collection.upsert(
                        ids=ids,
                        documents=texts,
                        embeddings=embeddings,
                        metadatas=metadatas,
                    )

            self.collection.modify(
                metadata={
                    "repo_url": repo_meta["repo_url"],
                    "default_branch": repo_meta["default_branch"],
                    "commit_sha": repo_meta["commit_sha"],
                    "owner": repo_meta["owner"],
                    "repo_name": repo_meta["repo_name"],
                }
            )
            self._rebuild_bm25()
            return self.collection.count()

    def _rebuild_bm25(self) -> None:
        all_data = self.collection.get(include=["documents", "metadatas"])
        ids = all_data["ids"] or []
        docs = all_data["documents"] or []
        metas = all_data["metadatas"] or []

        self.doc_store = [
            (doc_id, doc, dict(meta))
            for doc_id, doc, meta in zip(ids, docs, metas)
        ]
        if not self.doc_store:
            self.bm25 = None
            return
        tokenized = [_tokenize_code(doc) for _, doc, _ in self.doc_store]
        self.bm25 = BM25Okapi(tokenized)

    def get_repo_metadata(self) -> dict:
        return dict(self.collection.metadata or {})

    def search(self, query: str, top_k: int = 3, use_reranker: bool = True) -> list[dict]:
        total_docs = len(self.doc_store)
        if total_docs == 0:
            return []

        pool_size = min(total_docs, max(top_k * 4, settings.rerank_candidate_pool))

        # Stage 1A: Dense semantic search
        q_emb = self.embedder.encode(
            [query], normalize_embeddings=True, show_progress_bar=False
        ).tolist()
        dense_res = self.collection.query(query_embeddings=q_emb, n_results=pool_size)
        dense_ids = dense_res["ids"][0] if dense_res["ids"] else []

        # Stage 1B: Sparse BM25 keyword search
        sparse_indices: list[int] = []
        if self.bm25 is not None:
            scores = self.bm25.get_scores(_tokenize_code(query))
            sparse_indices = sorted(
                range(len(scores)), key=lambda i: scores[i], reverse=True
            )[:pool_size]

        # Stage 1C: Reciprocal Rank Fusion (RRF)
        rrf_scores: dict[str, float] = {}
        k = 60
        for rank, doc_id in enumerate(dense_ids):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)

        for rank, idx in enumerate(sparse_indices):
            doc_id = self.doc_store[idx][0]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)

        candidate_ids = sorted(
            rrf_scores, key=lambda doc_id: rrf_scores[doc_id], reverse=True
        )[:pool_size]
        lookup = {doc_id: (doc, meta) for doc_id, doc, meta in self.doc_store}

        candidates = [
            {
                "id": doc_id,
                "rrf_score": round(rrf_scores[doc_id], 5),
                "score": round(rrf_scores[doc_id], 5),
                "text": lookup[doc_id][0],
                "metadata": lookup[doc_id][1],
            }
            for doc_id in candidate_ids
        ]

        # Stage 2: Cross-Encoder Reranking
        if use_reranker and len(candidates) > 1:
            reranker = get_reranker()
            pairs = [(query, c["text"]) for c in candidates]
            rerank_scores = reranker.predict(pairs, show_progress_bar=False)
            for item, r_score in zip(candidates, rerank_scores):
                item["score"] = round(float(r_score), 4)
            candidates.sort(key=lambda item: item["score"], reverse=True)

        return candidates[:top_k]
    
