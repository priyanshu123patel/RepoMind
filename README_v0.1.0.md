# RepoMind v0.1.0 --- Baseline MVP

RepoMind is a locally run codebase assistant that helps developers
explore public GitHub repositories. It indexes source code and
documentation, then uses retrieval-augmented generation (RAG) to answer
questions in natural language. Answers include references to the
relevant files and line ranges so that developers can check the original
code.

This first version establishes the core workflow: clone a repository,
split its code into meaningful units, index those units, retrieve
relevant context, and generate an answer with source references.

## Features

-   **Syntax-aware code chunking:** Uses Tree-sitter and
    `tree-sitter-language-pack` to identify functions, classes, and
    methods. The initial language support includes Python, JavaScript,
    TypeScript, Go, Java, Rust, C/C++, C#, Ruby, and PHP. Chunks retain
    their source line ranges.
-   **Hybrid retrieval:** Combines dense semantic search using
    `BAAI/bge-base-en-v1.5` and ChromaDB with keyword retrieval using
    BM25 (`rank_bm25`). Reciprocal Rank Fusion (RRF) combines the two
    result sets.
-   **Answers with source references:** Retrieves up to eight relevant
    code blocks and asks the local model to cite supporting code using
    `[file_path:start_line-end_line]` references. Where available, these
    references link to the corresponding lines on GitHub.
-   **Local model execution:** Uses FastAPI, Streamlit, and Ollama. The
    application can run without relying on a paid hosted LLM API.

## Project structure

``` text
repomind/
├── app/
│   ├── config.py              # Environment variables and model defaults
│   ├── main.py                # FastAPI routes: /ingest, /query, /repos
│   ├── ingestion/
│   │   ├── cloner.py          # Shallow clone and .gitignore filtering
│   │   └── chunker.py         # Tree-sitter parsing and line-aware chunking
│   ├── retrieval/
│   │   └── hybrid.py          # ChromaDB, BM25, and RRF retrieval
│   └── generation/
│       └── rag_chain.py       # Ollama prompt chain with citation instructions
├── ui/
│   └── app.py                 # Streamlit interface
├── data/                      # Persistent vector data and cloned repositories
├── .env.example
└── requirements.txt
```

## Requirements

-   Python and pip
-   Git
-   [Ollama](https://ollama.com/)
-   A local model supported by Ollama
-   The Python dependencies listed in `requirements.txt`

## Setup

### 1. Create an environment and install dependencies

From the project directory, run:

``` bash
python -m venv venv

# Windows PowerShell
venv\Scripts\Activate.ps1

# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

Copy the example environment file and update its values if needed:

``` bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

### 2. Download a local model

For example:

``` bash
ollama pull qwen2.5-coder:7b
```

Alternatively, download `codegemma:7b` and set `OLLAMA_MODEL` in `.env`
to match the model you selected.

### 3. Start the application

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

  -----------------------------------------------------------------------------
  Method                  Endpoint                Purpose
  ----------------------- ----------------------- -----------------------------
  `GET`                   `/health`               Returns service health and
                                                  the configured Ollama model.

  `GET`                   `/repos`                Lists repositories recorded
                                                  in
                                                  `data/repos_registry.json`.

  `POST`                  `/ingest`               Clones a GitHub repository,
                                                  parses its source files, and
                                                  indexes the resulting chunks.

  `POST`                  `/query`                Runs hybrid retrieval and
                                                  returns an answer with source
                                                  references.
  -----------------------------------------------------------------------------

## Notes

-   RepoMind is designed to work with publicly accessible GitHub
    repositories.
-   The first release is a baseline implementation. Retrieval quality
    and supported workflows can be improved in later versions.
-   Model availability and performance depend on the hardware running
    Ollama.
