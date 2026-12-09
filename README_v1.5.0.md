# RepoMind v1.5.0 --- CPU/GPU Selectable Edition

RepoMind helps developers explore public GitHub repositories by asking
questions about their code. It uses syntax-aware chunking and hybrid
retrieval to find relevant source code, then generates answers locally
with references to the files and lines used.

Version `v1.5.0` builds on the baseline MVP by adding a choice of
execution device. Users can select automatic device selection, NVIDIA
GPU execution, or CPU-only execution from the Streamlit interface. The
defaults and model choices have also been adjusted with lower-memory
systems in mind.

## What's new in v1.5.0

-   **CPU/GPU selection in the interface:** The application checks for
    NVIDIA GPU availability using PyTorch CUDA support and `nvidia-smi`.
    The Streamlit sidebar provides `Auto`, `GPU (CUDA)`, and `CPU Only`
    options.
-   **Models and settings for smaller systems:** The documented
    configuration uses compact Ollama models such as `ibm/granite4:3b`
    and `llama3.2:3b`, a context window of 4096 tokens, and
    `Snowflake/snowflake-arctic-embed-m-v1.5` embeddings. Actual memory
    use and performance will vary with the hardware and model
    configuration.
-   **Device-aware inference and embeddings:** The selected execution
    mode is passed to Ollama (`num_gpu=-1` for GPU use and `num_gpu=0`
    for CPU-only use). SentenceTransformer embeddings are also
    configured for the selected device.
-   **Longer request timeouts and a smaller retrieval context:** Backend
    and UI timeouts are set to 600 seconds, and the default number of
    context chunks is reduced to five. These changes are intended to
    make requests more manageable on slower machines.

## Core capabilities

-   Tree-sitter-based parsing of supported source files into functions,
    classes, and methods.
-   Hybrid retrieval that combines dense embeddings and BM25 keyword
    search using Reciprocal Rank Fusion (RRF).
-   RAG answers generated with a local Ollama model and source
    references.
-   Repository ingestion and an interactive Streamlit interface.

## Project structure

``` text
repomind/
├── app/
│   ├── config.py              # Hardware-aware defaults and model settings
│   ├── main.py                # FastAPI routes, including /hardware
│   ├── ingestion/
│   │   ├── cloner.py          # Shallow clone and .gitignore filtering
│   │   └── chunker.py         # Multi-language Tree-sitter chunking
│   ├── retrieval/
│   │   └── hybrid.py          # Device selection and hybrid RRF retrieval
│   └── generation/
│       └── rag_chain.py       # Ollama generation using the selected device
├── ui/
│   └── app.py                 # Streamlit interface with hardware/model controls
├── data/                      # Persistent index and repository data
├── .env.example
└── requirements.txt
```

## Requirements

-   Python and pip
-   Git
-   [Ollama](https://ollama.com/)
-   An NVIDIA GPU and compatible CUDA-enabled PyTorch installation for
    GPU-accelerated embeddings
-   The Python dependencies listed in `requirements.txt`

CPU-only execution is also available. GPU support depends on the
installed NVIDIA driver, CUDA-compatible PyTorch build, Ollama
configuration, and available memory.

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

Create your local environment file:

``` bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

### 2. (Optional) Install CUDA-enabled PyTorch

If you want GPU-accelerated embeddings on a compatible NVIDIA system,
install the PyTorch build appropriate for your system. The following
command is the CUDA 12.6 example from this version's setup:

``` bash
pip uninstall torch torchvision torchaudio -y
pip install torch --index-url https://download.pytorch.org/whl/cu126
```

Check the official [PyTorch installation
guide](https://pytorch.org/get-started/locally/) for a build compatible
with your driver and environment.

### 3. Download the Ollama models

``` bash
ollama pull ibm/granite4:3b
ollama pull llama3.2:3b
```

### 4. Configure `.env`

Use the following values as a starting point. Adjust them to match the
models and hardware available on your machine.

``` dotenv
EMBEDDING_MODEL=Snowflake/snowflake-arctic-embed-m-v1.5
OLLAMA_MODEL=ibm/granite4:3b
OLLAMA_FALLBACK_CPU_MODEL=llama3.2:3b
OLLAMA_HOST=http://localhost:11434
TOP_K_CHUNKS=5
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

  -----------------------------------------------------------------------
  Method                  Endpoint                Purpose
  ----------------------- ----------------------- -----------------------
  `GET`                   `/health`               Returns API status and
                                                  the configured default
                                                  model.

  `GET`                   `/hardware`             Reports detected NVIDIA
                                                  GPU availability,
                                                  device name, and total
                                                  VRAM when available.

  `GET`                   `/repos`                Lists indexed
                                                  repositories.

  `POST`                  `/ingest`               Clones and indexes a
                                                  repository using the
                                                  selected compute mode
                                                  (`auto`, `cpu`, or
                                                  `gpu`).

  `POST`                  `/query`                Runs hybrid retrieval
                                                  and generates an answer
                                                  using the selected
                                                  execution mode.
  -----------------------------------------------------------------------

## Hardware notes

The CPU/GPU selector controls the execution path, but it cannot
guarantee that every model will fit or run at the same speed on every
machine. Results depend on GPU memory, system RAM, drivers, model size,
and the Ollama/PyTorch installations.
