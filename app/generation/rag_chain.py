import ollama
import torch
from app.config import settings

SYSTEM_PROMPT = """You are RepoMind, an expert software architecture and codebase intelligence assistant.
Answer the user's question strictly using ONLY the retrieved code snippets below.

Rules:
1. Cite every technical claim inline using exact file and line ranges in the format `[file_path:start_line-end_line]`.
2. Explain how functions, classes, and modules interact based on the actual code shown.
3. If the provided context does not contain enough code to fully answer the question, explicitly state what is missing rather than guessing.
4. Keep explanations clear, structured, and grounded in the source code."""


def build_github_permalink(repo_meta: dict, chunk_meta: dict) -> str:
    repo_url = repo_meta.get("repo_url", "")
    branch = repo_meta.get("default_branch", "main")
    file_path = chunk_meta.get("file_path", "")
    start_line = chunk_meta.get("start_line", 1)
    end_line = chunk_meta.get("end_line", start_line)
    if not repo_url:
        return f"{file_path}#L{start_line}-L{end_line}"
    return f"{repo_url}/blob/{branch}/{file_path}#L{start_line}-L{end_line}"


def generate_answer(
    question: str,
    retrieved_chunks: list[dict],
    repo_meta: dict,
    compute_mode: str = "auto",
    model_name: str | None = None,
) -> dict:
    if not retrieved_chunks:
        return {
            "answer": "No relevant code snippets were found in the indexed repository.",
            "citations": [],
            "execution_device": "none",
        }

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
    use_gpu = (mode == "gpu" and torch.cuda.is_available()) or (
        mode == "auto" and torch.cuda.is_available()
    )

    ollama_options = {
        "temperature": 0.1,
        "num_ctx": 4096,  # Prevents RAM/VRAM spikes on 4 GB GPUs
        "num_gpu": -1 if use_gpu else 0,  # -1 = full GPU offload, 0 = strict CPU only
    }

    selected_model = model_name or settings.ollama_model
    client = ollama.Client(host=settings.ollama_host, timeout=600.0)
    response = client.chat(
        model=selected_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        options=ollama_options,
    )

    return {
        "answer": response["message"]["content"],
        "citations": citations,
        "execution_device": "GPU (CUDA)" if use_gpu else "CPU",
    }