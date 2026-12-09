import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

import git
import pathspec

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "dist",
    "build",
    "target",
    ".next",
    ".idea",
    ".vscode",
    "coverage",
    "vendor",
}

IGNORED_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "Pipfile.lock",
    "composer.lock",
    ".DS_Store",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp",
    ".pdf", ".zip", ".tar", ".gz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".pyc", ".pyo",
    ".woff", ".woff2", ".ttf", ".eot", ".mp3", ".mp4", ".wav",
    ".sqlite", ".db", ".pkl", ".pt", ".onnx",
}


def parse_github_url(repo_url: str) -> tuple[str, str, str]:
    """Extracts (owner, repo_name, repo_id) from a GitHub URL."""
    cleaned = repo_url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]

    parsed = urlparse(cleaned)
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"Invalid GitHub repository URL: {repo_url}")

    owner, repo_name = parts[0], parts[1]
    safe_owner = re.sub(r"[^a-zA-Z0-9_-]", "_", owner)
    safe_repo = re.sub(r"[^a-zA-Z0-9_-]", "_", repo_name)
    repo_id = f"{safe_owner}__{safe_repo}"
    return owner, repo_name, repo_id


def clone_repository(repo_url: str, repos_dir: Path) -> dict:
    """Performs a shallow clone (depth=1) and returns repository metadata."""
    owner, repo_name, repo_id = parse_github_url(repo_url)
    target_path = repos_dir / repo_id

    if target_path.exists():
        shutil.rmtree(target_path)

    repo = git.Repo.clone_from(repo_url, target_path, depth=1)
    try:
        default_branch = repo.active_branch.name
    except TypeError:
        default_branch = "main"

    commit_sha = repo.head.commit.hexsha[:12]
    return {
        "repo_id": repo_id,
        "owner": owner,
        "repo_name": repo_name,
        "repo_url": f"https://github.com/{owner}/{repo_name}",
        "default_branch": default_branch,
        "commit_sha": commit_sha,
        "local_path": target_path,
    }


def _load_gitignore_spec(repo_root: Path) -> pathspec.PathSpec | None:
    gitignore_file = repo_root / ".gitignore"
    if not gitignore_file.exists():
        return None
    lines = gitignore_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    return pathspec.PathSpec.from_lines("gitwildmatch", lines)


def collect_source_files(repo_root: Path, max_file_size: int = 200_000) -> list[Path]:
    """Walks the cloned repository while filtering out noise, binaries, and gitignored files."""
    spec = _load_gitignore_spec(repo_root)
    valid_files: list[Path] = []

    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue

        rel_path = path.relative_to(repo_root)
        rel_str = rel_path.as_posix()

        if any(part in IGNORED_DIRS for part in rel_path.parts):
            continue
        if path.name in IGNORED_FILES:
            continue
        if path.suffix.lower() in BINARY_EXTENSIONS:
            continue
        if spec and spec.match_file(rel_str):
            continue

        try:
            if path.stat().st_size == 0 or path.stat().st_size > max_file_size:
                continue
        except OSError:
            continue

        valid_files.append(path)

    return sorted(valid_files)


def build_directory_tree(repo_root: Path, files: list[Path], max_entries: int = 120) -> str:
    """Generates a compact text tree of indexed files for architectural context."""
    lines = []
    for f in files[:max_entries]:
        lines.append(f.relative_to(repo_root).as_posix())
    if len(files) > max_entries:
        lines.append(f"... ({len(files) - max_entries} more files)")
    return "\n".join(lines)