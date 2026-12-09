from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    data_dir: Path = Path("./data")
    chroma_dir: Path = Path("./data/chroma")
    repos_dir: Path = Path("./data/repos")
    embedding_model: str = "Snowflake/snowflake-arctic-embed-m-v1.5"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    ollama_model: str = "ibm/granite4:3b"
    ollama_fallback_cpu_model: str = "llama3.2:3b"
    ollama_host: str = "http://localhost:11434"
    max_file_size_bytes: int = 200_000
    top_k_chunks: int = 3
    rerank_candidate_pool: int = 15

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self.repos_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()