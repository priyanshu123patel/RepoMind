# RepoMind

RepoMind is a local-first Retrieval-Augmented Generation (RAG) workspace built with Python and Streamlit that lets you query, trace, and understand GitHub repositories in plain English. Instead of re-indexing an entire codebase every time a commit lands, RepoMind tracks file diffs and only re-embeds modified files.

---

## Screenshots

### 1. Main Chat & Latency Breakdown
![RepoMind Chat Interface](assets/one.png)
*Conversational Q&A over repository files with per-stage timing for vector retrieval and LLM generation.*

### 2. Incremental Diff Sync & Cache Controls
![Sync Diff and Cache Controls](assets/second.png)
*One-click incremental commit syncing and local vector store cleanup.*

### 3. Retrieved Source Chunks
![Retrieved Context View](assets/third.png)
*Inspecting the exact file paths and code blocks pulled during semantic search.*

---

## Why I Built This

Reading through unfamiliar repositories usually means bouncing between dozens of files, running `git log` to figure out why something changed, and losing context along the way. Most existing "chat with your repo" tools either send your private code to third-party servers or force a full re-index whenever a branch updates.

RepoMind solves both problems by keeping the indexing pipeline local and syncing strictly against git diffs.

---

## Core Features

- **Incremental Diff Sync (`Sync Diff`)**: Fetches the latest commits and calculates file-level diffs so only added or modified files are re-chunked and embedded.
- **Per-Stage Latency Tracking**: Measures and displays exact response times split across vector retrieval, LLM generation, and total turnaround.
- **Local Cache Management (`Clear Cache`)**: Wipes stored embeddings and metadata cleanly when switching repositories or testing new chunking strategies.
- **Source-Grounded Answers**: Surfaces the underlying code snippets and file paths used to construct every response so you can verify claims directly against the source.
- **Zero-Cost Local Architecture**: Designed to run locally on standard developer hardware without recurring API or cloud vector database bills.

---

## Architecture Overview

1. **Repository Ingestion**: Clones or pulls a target repository locally and walks the file tree while respecting `.gitignore` rules and binary exclusions.
2. **Code-Aware Chunking**: Splits source files into logical blocks while preserving file paths and line boundaries as metadata.
3. **Embedding & Vector Storage**: Converts code chunks into dense vectors and persists them locally for fast similarity search.
4. **Diff Detection**: Compares the current commit SHA against the last indexed state, updating or deleting only the vectors tied to changed files.
5. **Retrieval & Synthesis**: Retrieves the top-$k$ relevant chunks for a user query, passes them as context to the LLM, and logs retrieval/generation timings in the Streamlit UI.

---

## Project Structure

```text
repomind/
├── app.py                  # Streamlit UI, session state, and latency tracking
├── core/
│   ├── git_sync.py         # Repo cloning, pull logic, and diff detection
│   ├── chunker.py          # Source code parsing and chunk splitting
│   ├── vector_store.py     # Local embedding storage, search, and cache reset
│   └── rag_pipeline.py     # Prompt assembly and LLM response generation
├── assets/                 # UI screenshots for documentation
├── requirements.txt        # Python dependencies
└── README.md

Getting Started :

Prerequisites
- Python 3.10 or higher
-Git installed and available in your system PATH
-A local LLM runtime (such as Ollama) or your preferred model endpoint configured in .env

Installation

1. Clone the repository:
git clone [https://github.com/](https://github.com/)<your-username>/repomind.git
cd repomind

2. Create and activate a virtual environment:
python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

3. Install dependencies:
pip install -r requirements.txt

4. Configure environment variables:
Create a .env file in the project root (update values to match your local setup):
EMBEDDING_MODEL=all-MiniLM-L6-v2
LLM_MODEL=llama3
CHROMA_PERSIST_DIR=./.repomind_cache

Run the application:
streamlit run app.py

Usage Workflow
i. Paste a local repository path or GitHub URL into the sidebar input and run the initial index.
ii. Ask architectural, debugging, or implementation questions in the chat input.
iii. Check the caption beneath each answer to monitor retrieval speed versus generation speed.
iv. After pushing or pulling new commits, click Sync Diff to update only the changed files.
v. Use Clear Cache whenever you want to reset the vector store from scratch.

Roadmap
[ ] AST-based function and class boundary splitting for Python, TypeScript, and Go
[ ] Commit history Q&A ("When and why was this function refactored?")
[ ] Multi-repository workspace switching from the sidebar