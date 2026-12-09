# RepoMind v0.4.0 --- Streaming, Reranking, Incremental Sync & Cache

RepoMind is a local codebase assistant for exploring public GitHub
repositories. It parses source files into meaningful code units,
retrieves relevant context, and uses a local language model to answer
questions with references to the original files.

Version `v0.4.0` focuses on improving the query experience and avoiding
unnecessary work when repositories are updated or questions are
repeated. It adds cross-encoder reranking, streamed responses,
incremental repository synchronization, and a persistent SQLite answer
cache.

## What's new in v0.4.0

-   **Two-stage retrieval with reranking:** Hybrid retrieval first
    collects up to 15 candidates using dense embeddings
    (`Snowflake/snowflake-arctic-embed-m-v1.5`) and BM25, combined with
    Reciprocal Rank Fusion (RRF). A CPU-based cross-encoder
    (`cross-encoder/ms-marco-MiniLM-L-6-v2`) then reranks the
    candidates, and the top three are used as context by default.
-   **Streaming query responses:** The `/query/stream` endpoint sends
    the answer as newline-delimited JSON (NDJSON). The Streamlit
    interface consumes the stream with `st.write_stream`, allowing users
    to see the response as it is generated rather than waiting for the
    entire answer.
-   **Incremental repository synchronization:** When an indexed
    repository is synchronized again, RepoMind fetches the latest
    upstream changes and checks `git diff --name-status`. It removes and
    re-indexes changed files instead of rebuilding the index for every
    file. If there are no relevant changes, the existing index can be
    kept.
-   **SQLite answer cache:** Query results are stored locally in
    `data/query_cache.db`. The cache key includes the repository ID,
    commit SHA, model, retrieval settings, reranker, and normalized
    question. Including the commit SHA allows cached answers to be
    distinguished when the repository changes.
-   **CPU/GPU execution control:** The interface continues to offer
    `Auto`, `GPU (CUDA)`, and `CPU Only` execution modes for embeddings
    and Ollama inference.

## Core capabilities

-   Tree-sitter parsing and line-aware code chunking.
-   Hybrid dense and sparse retrieval with RRF.
-   Cross-encoder reranking of retrieved code chunks.
-   Locally generated answers with source references.
-   Streamed responses through the query API.
-   Incremental indexing based on repository changes.
-   Persistent local caching of query answers.

## Project structure

``` text
repomind/
├── app/
│   ├── config.py              # Model, reranker, and retrieval settings
│   ├── main.py                # FastAPI routes for ingestion, queries, streaming, cache, and hardware
│   ├── ingestion/
│   │   ├── cloner.py          # Shallow clone and incremental Git-diff synchronization
│   │   └── chunker.py         # Tree-sitter parsing and line-aware chunking
│   ├── retrieval/
│   │   ├── hybrid.py          # Hybrid RRF retrieval, reranking, and incremental upserts
│   │   └── cache.py           # SQLite answer cache and commit-SHA invalidation
│   └── generation/
│       └── rag_chain.py       # Prompt construction and streamed Ollama generation
├── ui/
│   └── app.py                 # Streamlit interface with streaming, sync, and cache controls
├── data/
│   ├── chroma/                # Persistent ChromaDB collections
│   ├── repos/                 # Cloned Git repositories
│   ├── repos_registry.json    # Repository metadata and indexed commit SHAs
│   └── query_cache.db         # SQLite answer cache
├── .env.example
└── requirements.txt
```

## Requirements

-   Python and pip
-   Git
-   [Ollama](https://ollama.com/)
-   Optional compatible NVIDIA GPU for GPU execution
-   The Python dependencies listed in `requirements.txt`

CPU execution is supported. GPU acceleration depends on compatible
drivers, CUDA-enabled PyTorch, Ollama configuration, and available
memory.

## Setup

### 1. Create an environment and install dependencies

``` bash
python -m venv venv

# Windows PowerShell
venv\Scripts\Activate.ps1

# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

Create a local `.env` file from the example:

``` bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

### 2. (Optional) Install CUDA-enabled PyTorch

For GPU-accelerated embeddings on a compatible NVIDIA system, install
the PyTorch build that matches your environment. This is the CUDA 12.6
example used in this version:

``` bash
pip uninstall torch torchvision torchaudio -y
pip install torch --index-url https://download.pytorch.org/whl/cu126
```

Refer to the official [PyTorch installation
guide](https://pytorch.org/get-started/locally/) to select the right
build for your system.

### 3. Download the Ollama models

``` bash
ollama pull ibm/granite4:3b
ollama pull llama3.2:3b
```

### 4. Configure `.env`

The following settings reflect the configuration described for this
release:

``` dotenv
EMBEDDING_MODEL=Snowflake/snowflake-arctic-embed-m-v1.5
RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
OLLAMA_MODEL=ibm/granite4:3b
OLLAMA_FALLBACK_CPU_MODEL=llama3.2:3b
OLLAMA_HOST=http://localhost:11434
MAX_FILE_SIZE_BYTES=200000
TOP_K_CHUNKS=3
RERANK_CANDIDATE_POOL=15
```

### 5. Start the application

Open two terminals from the project directory.

**Terminal 1 --- FastAPI backend**

``` bash
uvicorn app.main:app --reload --port 8000
```

**Terminal 2 --- Streamlit interface**

``` bash
streamlit run ui/app.py
```

## API endpoints

The backend includes the following routes:

  -----------------------------------------------------------------------
  Method                  Endpoint                Purpose
  ----------------------- ----------------------- -----------------------
  `GET`                   `/health`               Returns service health
                                                  and model information.

  `GET`                   `/hardware`             Reports available
                                                  hardware information.

  `GET`                   `/repos`                Lists indexed
                                                  repositories.

  `POST`                  `/ingest`               Clones or synchronizes
                                                  a repository and
                                                  updates its index.

  `POST`                  `/query`                Runs retrieval and
                                                  generates a cited
                                                  answer.

  `POST`                  `/query/stream`         Streams the generated
                                                  answer and its
                                                  supporting information
                                                  as NDJSON.

  `GET`                   `/cache`                Cache-related endpoint
                                                  listed by the
                                                  application.
  -----------------------------------------------------------------------

Check the FastAPI interactive documentation at
`http://localhost:8000/docs` while the backend is running for the exact
request and response schemas supported by your current checkout.

## Implementation notes

-   Reranking is performed on the CPU in the described configuration,
    helping keep the reranking stage separate from GPU memory used by
    local generation.
-   The cache is local to the application. Its usefulness depends on the
    cache key and invalidation logic, including the repository commit
    SHA.
-   Incremental synchronization relies on Git change information. The
    exact files re-indexed depend on the changes detected by the
    application.
-   Streaming improves how quickly output appears in the interface; it
    does not necessarily reduce the total time required to generate an
    answer.
