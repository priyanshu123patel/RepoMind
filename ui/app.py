import json
import requests
import streamlit as st
import time


API_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="RepoMind — Codebase Intelligence", page_icon=" ", layout="wide")


def fetch_repos() -> list[dict]:
    try:
        res = requests.get(f"{API_BASE}/repos", timeout=5)
        res.raise_for_status()
        return res.json().get("repositories", [])
    except Exception:
        return []

def extract_error_detail(resp: requests.Response, fallback: str) -> str:
    try:
        return resp.json().get("detail", fallback)
    except Exception:
        return resp.text or f"HTTP {resp.status_code}: {fallback}"

def fetch_hardware() -> dict:
    try:
        res = requests.get(f"{API_BASE}/hardware", timeout=5)
        res.raise_for_status()
        return res.json()
    except Exception:
        return {"cuda_available": False, "gpu_name": None, "vram_gb": 0.0}


if "messages" not in st.session_state:
    st.session_state.messages = {}

with st.sidebar:
    st.title("RepoMind")
    st.caption("AST Hybrid RAG + Incremental Git Sync + SQLite Cache")

    st.subheader("⚙️ Compute & Retrieval")
    hw = fetch_hardware()
    if hw.get("cuda_available"):
        st.success(f"GPU Detected: {hw['gpu_name']} ({hw['vram_gb']} GB)")
        mode_options = ["Auto (Recommended)", "GPU (CUDA)", "CPU Only"]
    else:
        st.info("No CUDA GPU detected — running in CPU mode")
        mode_options = ["CPU Only", "Auto (Recommended)"]

    selected_mode_label = st.selectbox("Execution Device", mode_options)
    compute_mode = (
        "gpu" if "GPU" in selected_mode_label
        else "cpu" if "CPU" in selected_mode_label
        else "auto"
    )

    model_choice = st.selectbox(
        "Ollama Model",
        ["ibm/granite4:3b", "llama3.2:3b", "phi4-mini", "codegemma:7b"],
        help="3B models fit completely inside 4 GB VRAM without touching system RAM.",
    )
    use_reranker = st.checkbox("Cross-Encoder Reranker", value=True)
    use_cache = st.checkbox("Use SQLite Answer Cache", value=True)
    top_k = st.slider("Final Context Chunks (top_k)", min_value=1, max_value=8, value=3)

    st.divider()
    st.subheader("1. Index New Repository")
    repo_url = st.text_input("Public GitHub URL", placeholder="https://github.com/owner/repo")
    if st.button("Clone & Index", type="primary", use_container_width=True):
        if not repo_url.strip():
            st.warning("Enter a valid GitHub repository URL.")
        else:
            with st.spinner(f"Syncing and indexing on {compute_mode.upper()}..."):
                try:
                    resp = requests.post(
                        f"{API_BASE}/ingest",
                        json={"repo_url": repo_url.strip(), "compute_mode": compute_mode},
                        timeout=600,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        mode = data.get("sync_mode", "full")
                        if mode == "unchanged":
                            st.info(f"{data['repo_name']} is already up to date ({data['commit_sha']}).")
                        elif mode == "incremental":
                            st.success(
                                f"Incremental sync: updated {data['files_updated']} file(s), "
                                f"deleted {data['files_deleted']} file(s)."
                            )
                        else:
                            st.success(f"Full index complete: {data['repo_name']} ({data['chunk_count']} chunks)")
                        st.rerun()
                    else:
                        st.error(extract_error_detail(resp, "Ingestion failed."))
                except Exception as exc:
                    st.error(f"Backend unreachable: {exc}")

    st.divider()
    st.subheader("2. Active Codebase")
    repos = fetch_repos()
    if not repos:
        st.info("No repositories indexed yet. Paste a URL above to begin.")
        selected_repo = None
    else:
        repo_map = {f"{r['owner']}/{r['repo_name']} ({r['commit_sha']})": r for r in repos}
        selected_label = st.selectbox("Select Repository", list(repo_map.keys()))
        selected_repo = repo_map[selected_label]

        col1, col2 = st.columns(2)
        col1.metric("Files", selected_repo["file_count"])
        col2.metric("AST Chunks", selected_repo["chunk_count"])

        sync_col1, sync_col2 = st.columns(2)
        with sync_col1:
            if st.button("Sync Difference", use_container_width=True, help="Fetch latest commits and embed only modified files"):
                with st.spinner("Checking git diff..."):
                    resp = requests.post(
                        f"{API_BASE}/ingest",
                        json={
                            "repo_url": selected_repo["repo_url"],
                            "compute_mode": compute_mode,
                            "force_full": False,
                        },
                        timeout=600,
                    )
                    if resp.status_code == 200:
                        d = resp.json()
                        if d.get("sync_mode") == "unchanged":
                            st.toast("Repository is already at the latest commit.")
                        else:
                            st.toast(f"Synced ({d.get('sync_mode')}): {d.get('files_updated')} updated, {d.get('files_deleted')} deleted.")
                        st.rerun()
                    else:
                        st.error(extract_error_detail(resp, "Sync failed."))

        with sync_col2:
            if st.button("Clear Cache", use_container_width=True, help="Clear cached SQLite answers for this repo"):
                requests.delete(f"{API_BASE}/cache", params={"repo_id": selected_repo["repo_id"]}, timeout=5)
                st.toast("SQLite answer cache cleared for this repository.")

        if selected_repo.get("languages"):
            st.caption("Languages: " + ", ".join(f"{k} ({v})" for k, v in selected_repo["languages"].items()))

        with st.expander("Repository Structure"):
            st.code(selected_repo.get("tree_preview", ""), language="text")

if not selected_repo:
    st.markdown("### Welcome to RepoMind")
    st.write("Select your compute mode in the sidebar and index a public GitHub repository to begin.")
    st.stop()

repo_id = selected_repo["repo_id"]
st.header(f"Exploring `{selected_repo['owner']}/{selected_repo['repo_name']}`")

if repo_id not in st.session_state.messages:
    st.session_state.messages[repo_id] = []

for msg in st.session_state.messages[repo_id]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("device"):
            st.caption(f"Executed on: {msg['device']}")
        if msg.get("citations"):
            with st.expander(f"View {len(msg['citations'])} Cited Source References"):
                for cite in msg["citations"]:
                    st.markdown(
                        f"**[`{cite['ref']}`]({cite['github_url']})** · `{cite['node_type']}` · Rerank Score: `{cite['score']}`"
                    )
                    st.code(cite["snippet"], language=cite["language"])

prompt = st.chat_input("Ask about architecture, functions, execution flow, or potential bugs...")
if prompt:
    st.session_state.messages[repo_id].append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
        start_time = time.perf_counter()
    
    with st.chat_message("assistant"):
        stream_state = {"citations": [], "device": "", "error": None}

        def token_stream():
            try:
                with requests.post(
                    f"{API_BASE}/query/stream",
                    json={
                        "repo_id": repo_id,
                        "question": prompt,
                        "top_k": top_k,
                        "compute_mode": compute_mode,
                        "model_name": model_choice,
                        "use_reranker": use_reranker,
                        "use_cache": use_cache,
                    },
                    stream=True,
                    timeout=(15, 600),
                ) as res:
                    if res.status_code != 200:
                        stream_state["error"] = f"HTTP {res.status_code}: {res.text}"
                        return

                    for raw_line in res.iter_lines(decode_unicode=True):
                        if not raw_line:
                            continue
                        event = json.loads(raw_line)
                        ev_type = event.get("type")
                        if ev_type == "meta":
                            stream_state["citations"] = event.get("citations", [])
                            stream_state["device"] = event.get("execution_device", "")
                        elif ev_type == "token":
                            yield event.get("content", "")
                        elif ev_type == "error":
                            stream_state["error"] = event.get("detail", "Streaming error")
                            return
            except Exception as exc:
                stream_state["error"] = str(exc)

        with st.spinner("Checking cache & retrieving code chunks..."):
            answer = st.write_stream(token_stream())

        if stream_state["error"]:
            st.error(stream_state["error"])
        else:
            if stream_state["device"]:
                st.caption(f"Executed on: {stream_state['device']}")

            citations = stream_state["citations"]
            if citations:
                with st.expander(f"View {len(citations)} Cited Source References"):
                    for cite in citations:
                        st.markdown(
                            f"**[`{cite['ref']}`]({cite['github_url']})** · `{cite['node_type']}` · Rerank Score: `{cite['score']}`"
                        )
                        st.code(cite["snippet"], language=cite["language"])

            st.session_state.messages[repo_id].append({
                "role": "assistant",
                "content": str(answer),
                "citations": citations,
                "device": stream_state["device"],
            })
        elapsed = time.perf_counter() - start_time
        st.caption(f"⚡ {elapsed:.2f}s")