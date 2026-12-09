from collections.abc import Iterator
import ollama
from app.config import settings
from app.retrieval.hybrid import has_nvidia_gpu

SYSTEM_PROMPT = """You are RepoMind, an expert software architecture and codebase intelligence assistant.
Answer the user's question strictly using ONLY the retrieved code snippets below.

Rules:
1. Cite every technical claim inline using exact file and line ranges in the format `[file_path:start_line-end_line]`.
2. Explain how functions, classes, and modules interact based on the actual code shown.
3. If the provided context does not contain enough code to fully answer the question, explicitly state what is missing rather than guessing.
4. Keep explanations concise, structured, and grounded in the source code."""


def build_github_permalink(repo_meta: dict, chunk_meta: dict) -> str:
    repo_url = repo_meta.get("repo_url", "")
    branch = repo_meta.get("default_branch", "main")
    file_path = chunk_meta.get("file_path", "")
    start_line = chunk_meta.get("start_line", 1)
    end_line = chunk_meta.get("end_line", start_line)
    if not repo_url:
        return f"{file_path}#L{start_line}-L{end_line}"
    return f"{repo_url}/blob/{branch}/{file_path}#L{start_line}-L{end_line}"


def prepare_rag_context(
    question: str,
    retrieved_chunks: list[dict],
    repo_meta: dict,
    compute_mode: str = "auto",
) -> tuple[str, list[dict], dict, str]:
    """Builds the grounded prompt, citation list, Ollama options, and execution device label."""
    context_blocks = []
    citations = []

    for idx, chunk in enumerate(retrieved_chunks, start=1):
        meta = chunk["metadata"]
        permalink = build_github_permalink(repo_meta, meta)
        ref_tag = f"{meta['file_path']}:{meta['start_line']}-{meta['end_line']}"

        context_blocks.append(
            f"--- SOURCE {idx} [{ref_tag}] (Type: {meta['node_type']}, Lang: {meta['language']}) ---\n"
            f"{chunk['text']}"
        )

        citations.append({
            "ref": ref_tag,
            "file_path": meta["file_path"],
            "start_line": meta["start_line"],
            "end_line": meta["end_line"],
            "node_type": meta["node_type"],
            "language": meta["language"],
            "score": chunk["score"],
            "github_url": permalink,
            "snippet": chunk["text"],
        })

    user_prompt = (
        f"Retrieved Repository Context:\n\n"
        f"{chr(10).join(context_blocks)}\n\n"
        f"User Question: {question}"
    )

    mode = compute_mode.lower().strip()
    gpu_present = has_nvidia_gpu()
    use_gpu = (mode == "gpu" and gpu_present) or (mode == "auto" and gpu_present)

    ollama_options = {
        "temperature": 0.1,
        "num_ctx": 4096,
        "num_gpu": -1 if use_gpu else 0,
    }
    exec_device = "GPU (CUDA)" if use_gpu else "CPU"
    return user_prompt, citations, ollama_options, exec_device


def stream_answer_tokens(
    user_prompt: str,
    ollama_options: dict,
    model_name: str | None = None,
) -> Iterator[str]:
    """Yields text tokens live from Ollama as they are generated."""
    selected_model = model_name or settings.ollama_model
    client = ollama.Client(host=settings.ollama_host, timeout=600.0)
    stream = client.chat(
        model=selected_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        options=ollama_options,
        stream=True,
    )
    for part in stream:
        token = part.get("message", {}).get("content", "")
        if token:
            yield token


def generate_answer(
    question: str,
    retrieved_chunks: list[dict],
    repo_meta: dict,
    compute_mode: str = "auto",
    model_name: str | None = None,
) -> dict:
    """Non-streaming fallback kept for REST API compatibility."""
    if not retrieved_chunks:
        return {
            "answer": "No relevant code snippets were found in the indexed repository.",
            "citations": [],
            "execution_device": "none",
        }

    user_prompt, citations, ollama_options, exec_device = prepare_rag_context(
        question, retrieved_chunks, repo_meta, compute_mode
    )
    full_text = "".join(stream_answer_tokens(user_prompt, ollama_options, model_name))
    return {
        "answer": full_text,
        "citations": citations,
        "execution_device": exec_device,
    }