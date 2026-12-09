import requests
import streamlit as st

API_BASE = "http://127.0.0.1:8000"

st.set_page_config(page_title="RepoMind — Codebase Intelligence", page_icon="🧠", layout="wide")


def fetch_repos() -> list[dict]:
    try:
        res = requests.get(f"{API_BASE}/repos", timeout=5)
        res.raise_for_status()
        return res.json().get("repositories", [])
    except Exception:
        return []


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
    st.title("🧠 RepoMind")
    st.caption("AST-Aware Hybrid RAG for GitHub Repositories")

    st.subheader("⚙️ Compute Hardware")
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
        help="ibm/granite4:3b and llama3.2:3b fit completely inside 4 GB VRAM without touching system RAM.",
    )
    top_k = st.slider("Context Chunks (top_k)", min_value=2, max_value=8, value=4 if compute_mode == "cpu" else 5)

    st.divider()
    st.subheader("1. Index New Repository")
    repo_url = st.text_input("Public GitHub URL", placeholder="https://github.com/owner/repo")
    if st.button("Clone & Index", type="primary", use_container_width=True):
        if not repo_url.strip():
            st.warning("Enter a valid GitHub repository URL.")
        else:
            with st.spinner(f"Cloning, parsing AST, and indexing on {compute_mode.upper()}..."):
                try:
                    resp = requests.post(
                        f"{API_BASE}/ingest",
                        json={"repo_url": repo_url.strip(), "compute_mode": compute_mode},
                        timeout=600,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        st.success(f"Indexed {data['repo_name']} ({data['chunk_count']} chunks)")
                        st.rerun()
                    else:
                        st.error(resp.json().get("detail", "Ingestion failed."))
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

        if selected_repo.get("languages"):
            st.caption("Languages: " + ", ".join(f"{k} ({v})" for k, v in selected_repo["languages"].items()))

        with st.expander("Repository Structure"):
            st.code(selected_repo.get("tree_preview", ""), language="text")

if not selected_repo:
    st.markdown("### Welcome to RepoMind")
    st.write("Select your compute mode (CPU or GPU) in the sidebar and index a public GitHub repository to begin.")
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
                        f"**[`{cite['ref']}`]({cite['github_url']})** · `{cite['node_type']}` · RRF Score: `{cite['score']}`"
                    )
                    st.code(cite["snippet"], language=cite["language"])

prompt = st.chat_input("Ask about architecture, functions, execution flow, or potential bugs...")
if prompt:
    st.session_state.messages[repo_id].append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner(f"Running retrieval & {model_choice} on {compute_mode.upper()}..."):
            try:
                res = requests.post(
                    f"{API_BASE}/query",
                    json={
                        "repo_id": repo_id,
                        "question": prompt,
                        "top_k": top_k,
                        "compute_mode": compute_mode,
                        "model_name": model_choice,
                    },
                    timeout=600,
                )
                if res.status_code == 200:
                    payload = res.json()
                    answer = payload["answer"]
                    citations = payload["citations"]
                    exec_device = payload.get("execution_device", "")

                    st.markdown(answer)
                    if exec_device:
                        st.caption(f"Executed on: {exec_device}")

                    if citations:
                        with st.expander(f"View {len(citations)} Cited Source References"):
                            for cite in citations:
                                st.markdown(
                                    f"**[`{cite['ref']}`]({cite['github_url']})** · `{cite['node_type']}` · RRF Score: `{cite['score']}`"
                                )
                                st.code(cite["snippet"], language=cite["language"])

                    st.session_state.messages[repo_id].append({
                        "role": "assistant",
                        "content": answer,
                        "citations": citations,
                        "device": exec_device,
                    })
                else:
                    st.error(res.json().get("detail", "Query failed."))
            except Exception as exc:
                st.error(f"Request error: {exc}")