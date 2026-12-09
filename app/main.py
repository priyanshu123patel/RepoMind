import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.ingestion.cloner import (
    build_directory_tree,
    clone_repository,
    collect_source_files,
)
from app.ingestion.chunker import chunk_repository
from app.retrieval.hybrid import HybridCodeRetriever, detect_gpu_info, resolve_device
from app.generation.rag_chain import (
    generate_answer,
    prepare_rag_context,
    stream_answer_tokens,
)

app = FastAPI(title="RepoMind API", version="0.3.0")

REGISTRY_PATH = settings.data_dir / "repos_registry.json"
RETRIEVER_CACHE: dict[str, HybridCodeRetriever] = {}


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


class QueryRequest(BaseModel):
    repo_id: str
    question: str
    top_k: int = Field(default=settings.top_k_chunks, ge=1, le=20)
    compute_mode: str = Field(default="auto", pattern="^(auto|cpu|gpu)$")
    model_name: str | None = None
    use_reranker: bool = True


@app.get("/health")
def health_check():
    return {"status": "ok", "model": settings.ollama_model}


@app.get("/hardware")
def get_hardware_status():
    return detect_gpu_info()


@app.get("/repos")
def list_repositories():
    return {"repositories": list(_load_registry().values())}


@app.post("/ingest")
def ingest_repository(payload: IngestRequest):
    try:
        repo_meta = clone_repository(payload.repo_url, settings.repos_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Git clone failed: {exc}")

    repo_root: Path = repo_meta["local_path"]
    files = collect_source_files(repo_root, max_file_size=settings.max_file_size_bytes)
    if not files:
        raise HTTPException(status_code=422, detail="No supported source files found in repository.")

    chunks, lang_counts = chunk_repository(files, repo_root)
    tree_preview = build_directory_tree(repo_root, files)

    retriever = HybridCodeRetriever(repo_id=repo_meta["repo_id"], device=payload.compute_mode)
    total_indexed = retriever.index_chunks(chunks, repo_meta)
    RETRIEVER_CACHE[f"{repo_meta['repo_id']}:{retriever.device}"] = retriever

    record = {
        "repo_id": repo_meta["repo_id"],
        "owner": repo_meta["owner"],
        "repo_name": repo_meta["repo_name"],
        "repo_url": repo_meta["repo_url"],
        "default_branch": repo_meta["default_branch"],
        "commit_sha": repo_meta["commit_sha"],
        "file_count": len(files),
        "chunk_count": total_indexed,
        "languages": lang_counts,
        "tree_preview": tree_preview,
    }

    registry = _load_registry()
    registry[repo_meta["repo_id"]] = record
    _save_registry(registry)

    return record


@app.post("/query")
def query_repository(payload: QueryRequest):
    registry = _load_registry()
    if payload.repo_id not in registry:
        raise HTTPException(status_code=404, detail=f"Repository '{payload.repo_id}' not indexed.")

    retriever = _get_retriever(payload.repo_id, compute_mode=payload.compute_mode)
    retrieved = retriever.search(
        payload.question, top_k=payload.top_k, use_reranker=payload.use_reranker
    )
    repo_meta = registry[payload.repo_id]

    try:
        result = generate_answer(
            payload.question,
            retrieved,
            repo_meta,
            compute_mode=payload.compute_mode,
            model_name=payload.model_name,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM generation failed: {exc}")

    return {
        "repo_id": payload.repo_id,
        "question": payload.question,
        "answer": result["answer"],
        "citations": result["citations"],
        "execution_device": result["execution_device"],
    }


@app.post("/query/stream")
def stream_query_repository(payload: QueryRequest):
    registry = _load_registry()
    if payload.repo_id not in registry:
        raise HTTPException(status_code=404, detail=f"Repository '{payload.repo_id}' not indexed.")

    retriever = _get_retriever(payload.repo_id, compute_mode=payload.compute_mode)
    retrieved = retriever.search(
        payload.question, top_k=payload.top_k, use_reranker=payload.use_reranker
    )
    repo_meta = registry[payload.repo_id]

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

        try:
            for token in stream_answer_tokens(user_prompt, ollama_options, payload.model_name):
                yield json.dumps({"type": "token", "content": token}) + "\n"
        except Exception as exc:
            yield json.dumps({"type": "error", "detail": str(exc)}) + "\n"

    return StreamingResponse(event_generator(), media_type="application/x-ndjson")