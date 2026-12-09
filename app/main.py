import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.ingestion.cloner import (
    build_directory_tree,
    collect_source_files,
    filter_changed_files,
    parse_github_url,
    sync_repository,
)
from app.ingestion.chunker import chunk_repository
from app.retrieval.cache import QueryCache
from app.retrieval.hybrid import HybridCodeRetriever, detect_gpu_info, resolve_device
from app.generation.rag_chain import (
    generate_answer,
    prepare_rag_context,
    stream_answer_tokens,
)

app = FastAPI(title="RepoMind API", version="0.4.0")

REGISTRY_PATH = settings.data_dir / "repos_registry.json"
RETRIEVER_CACHE: dict[str, HybridCodeRetriever] = {}
QUERY_CACHE = QueryCache()


def _load_registry() -> dict:
    if not REGISTRY_PATH.exists():
        return {}
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def _save_registry(registry: dict) -> None:
    REGISTRY_PATH.write_text(json.dumps(registry, indent=2), encoding="utf-8")


def _get_retriever(repo_id: str, compute_mode: str = "auto") -> HybridCodeRetriever:
    resolved = resolve_device(compute_mode)
    cache_key = f"{repo_id}:{resolved}"
    if cache_key not in RETRIEVER_CACHE:
        RETRIEVER_CACHE[cache_key] = HybridCodeRetriever(repo_id=repo_id, device=resolved)
    return RETRIEVER_CACHE[cache_key]


class IngestRequest(BaseModel):
    repo_url: str = Field(..., examples=["https://github.com/tiangolo/fastapi"])
    compute_mode: str = Field(default="auto", pattern="^(auto|cpu|gpu)$")
    force_full: bool = False


class QueryRequest(BaseModel):
    repo_id: str
    question: str
    top_k: int = Field(default=settings.top_k_chunks, ge=1, le=20)
    compute_mode: str = Field(default="auto", pattern="^(auto|cpu|gpu)$")
    model_name: str | None = None
    use_reranker: bool = True
    use_cache: bool = True


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "model": settings.ollama_model,
        "cache": QUERY_CACHE.stats(),
    }


@app.get("/hardware")
def get_hardware_status():
    return detect_gpu_info()


@app.get("/repos")
def list_repositories():
    return {"repositories": list(_load_registry().values())}


@app.delete("/cache")
def clear_cache(repo_id: str | None = None):
    if repo_id:
        removed = QUERY_CACHE.invalidate_repo(repo_id)
        return {"cleared": removed, "repo_id": repo_id}
    with QUERY_CACHE._connect() as conn:
        cur = conn.execute("DELETE FROM answer_cache")
        return {"cleared": cur.rowcount, "repo_id": "all"}


@app.post("/ingest")
def ingest_repository(payload: IngestRequest):
    try:
        _, _, repo_id = parse_github_url(payload.repo_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    registry = _load_registry()
    existing_record = registry.get(repo_id)
    previous_sha = existing_record.get("full_commit_sha") if existing_record else None

    try:
        repo_meta = sync_repository(
            payload.repo_url,
            settings.repos_dir,
            previous_sha=previous_sha,
            force_full=payload.force_full,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Git sync failed: {exc}")

    sync_mode = repo_meta["sync_mode"]
    repo_root: Path = repo_meta["local_path"]

    # Fast exit if upstream repository has zero new commits
    if sync_mode == "unchanged" and existing_record:
        existing_record["sync_mode"] = "unchanged"
        existing_record["files_updated"] = 0
        existing_record["files_deleted"] = 0
        return existing_record

    all_files = collect_source_files(repo_root, max_file_size=settings.max_file_size_bytes)
    if not all_files:
        raise HTTPException(status_code=422, detail="No supported source files found in repository.")

    retriever = HybridCodeRetriever(repo_id=repo_id, device=payload.compute_mode)

    if sync_mode == "incremental":
        changed_rel = repo_meta["changed_files"]
        deleted_rel = repo_meta["deleted_files"]
        files_to_delete = list(set(changed_rel + deleted_rel))
        valid_changed_paths = filter_changed_files(
            repo_root, changed_rel, max_file_size=settings.max_file_size_bytes
        )
        new_chunks, _ = chunk_repository(valid_changed_paths, repo_root)
        total_indexed = retriever.update_files(files_to_delete, new_chunks, repo_meta)

        # Recompute language breakdown across current chunks in ChromaDB
        lang_counts: dict[str, int] = {}
        for _, _, meta in retriever.doc_store:
            lang = meta.get("language", "unknown")
            lang_counts[lang] = lang_counts.get(lang, 0) + 1

        files_updated_count = len(valid_changed_paths)
        files_deleted_count = len(deleted_rel)
    else:
        chunks, lang_counts = chunk_repository(all_files, repo_root)
        total_indexed = retriever.index_chunks(chunks, repo_meta)
        files_updated_count = len(all_files)
        files_deleted_count = 0

    # Evict stale retriever cache entries for this repo and invalidate outdated SQLite answers
    for key in [k for k in RETRIEVER_CACHE if k.startswith(f"{repo_id}:")]:
        del RETRIEVER_CACHE[key]
    RETRIEVER_CACHE[f"{repo_id}:{retriever.device}"] = retriever
    QUERY_CACHE.invalidate_repo(repo_id)

    tree_preview = build_directory_tree(repo_root, all_files)
    record = {
        "repo_id": repo_id,
        "owner": repo_meta["owner"],
        "repo_name": repo_meta["repo_name"],
        "repo_url": repo_meta["repo_url"],
        "default_branch": repo_meta["default_branch"],
        "commit_sha": repo_meta["commit_sha"],
        "full_commit_sha": repo_meta["full_commit_sha"],
        "file_count": len(all_files),
        "chunk_count": total_indexed,
        "languages": lang_counts,
        "tree_preview": tree_preview,
        "sync_mode": sync_mode,
        "files_updated": files_updated_count,
        "files_deleted": files_deleted_count,
    }

    registry[repo_id] = record
    _save_registry(registry)
    return record


@app.post("/query")
def query_repository(payload: QueryRequest):
    registry = _load_registry()
    if payload.repo_id not in registry:
        raise HTTPException(status_code=404, detail=f"Repository '{payload.repo_id}' not indexed.")

    repo_meta = registry[payload.repo_id]
    selected_model = payload.model_name or settings.ollama_model
    cache_key = QueryCache.build_key(
        payload.repo_id,
        repo_meta["commit_sha"],
        payload.question,
        selected_model,
        payload.top_k,
        payload.use_reranker,
    )

    if payload.use_cache:
        cached_hit = QUERY_CACHE.get(cache_key)
        if cached_hit:
            return {
                "repo_id": payload.repo_id,
                "question": payload.question,
                **cached_hit,
            }

    retriever = _get_retriever(payload.repo_id, compute_mode=payload.compute_mode)
    retrieved = retriever.search(
        payload.question, top_k=payload.top_k, use_reranker=payload.use_reranker
    )

    try:
        result = generate_answer(
            payload.question,
            retrieved,
            repo_meta,
            compute_mode=payload.compute_mode,
            model_name=selected_model,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM generation failed: {exc}")

    if payload.use_cache and retrieved:
        QUERY_CACHE.set(
            cache_key,
            payload.repo_id,
            repo_meta["commit_sha"],
            payload.question,
            result["answer"],
            result["citations"],
            result["execution_device"],
        )

    return {
        "repo_id": payload.repo_id,
        "question": payload.question,
        "answer": result["answer"],
        "citations": result["citations"],
        "execution_device": result["execution_device"],
        "cached": False,
    }


@app.post("/query/stream")
def stream_query_repository(payload: QueryRequest):
    registry = _load_registry()
    if payload.repo_id not in registry:
        raise HTTPException(status_code=404, detail=f"Repository '{payload.repo_id}' not indexed.")

    repo_meta = registry[payload.repo_id]
    selected_model = payload.model_name or settings.ollama_model
    cache_key = QueryCache.build_key(
        payload.repo_id,
        repo_meta["commit_sha"],
        payload.question,
        selected_model,
        payload.top_k,
        payload.use_reranker,
    )

    # Return cached answer immediately if present
    if payload.use_cache:
        cached_hit = QUERY_CACHE.get(cache_key)
        if cached_hit:
            def cached_generator():
                yield json.dumps({
                    "type": "meta",
                    "citations": cached_hit["citations"],
                    "execution_device": cached_hit["execution_device"],
                }) + "\n"
                yield json.dumps({
                    "type": "token",
                    "content": cached_hit["answer"],
                }) + "\n"

            return StreamingResponse(cached_generator(), media_type="application/x-ndjson")

    retriever = _get_retriever(payload.repo_id, compute_mode=payload.compute_mode)
    retrieved = retriever.search(
        payload.question, top_k=payload.top_k, use_reranker=payload.use_reranker
    )

    def event_generator():
        if not retrieved:
            yield json.dumps({
                "type": "meta",
                "citations": [],
                "execution_device": "none",
            }) + "\n"
            yield json.dumps({
                "type": "token",
                "content": "No relevant code snippets were found in the indexed repository.",
            }) + "\n"
            return

        user_prompt, citations, ollama_options, exec_device = prepare_rag_context(
            payload.question, retrieved, repo_meta, payload.compute_mode
        )
        yield json.dumps({
            "type": "meta",
            "citations": citations,
            "execution_device": exec_device,
        }) + "\n"

        collected_tokens: list[str] = []
        try:
            for token in stream_answer_tokens(user_prompt, ollama_options, selected_model):
                collected_tokens.append(token)
                yield json.dumps({"type": "token", "content": token}) + "\n"

            if payload.use_cache and collected_tokens:
                QUERY_CACHE.set(
                    cache_key,
                    payload.repo_id,
                    repo_meta["commit_sha"],
                    payload.question,
                    "".join(collected_tokens),
                    citations,
                    exec_device,
                )
        except Exception as exc:
            yield json.dumps({"type": "error", "detail": str(exc)}) + "\n"

    return StreamingResponse(event_generator(), media_type="application/x-ndjson")