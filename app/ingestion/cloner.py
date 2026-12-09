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


def _is_valid_source_file(path: Path, repo_root: Path, spec: pathspec.PathSpec | None, max_file_size: int) -> bool:
    if not path.is_file():
        return False

    rel_path = path.relative_to(repo_root)
    rel_str = rel_path.as_posix()

    if any(part in IGNORED_DIRS for part in rel_path.parts):
        return False
    if path.name in IGNORED_FILES:
        return False
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return False
    if spec and spec.match_file(rel_str):
        return False

    try:
        size = path.stat().st_size
        if size == 0 or size > max_file_size:
            return False
    except OSError:
        return False

    return True


def sync_repository(
    repo_url: str,
    repos_dir: Path,
    previous_sha: str | None = None,
    force_full: bool = False,
) -> dict:
    """
    Clones a new repository or incrementally pulls updates for an existing one.
    Returns metadata plus diff lists (`mode`: 'full' | 'incremental' | 'unchanged').
    """
    owner, repo_name, repo_id = parse_github_url(repo_url)
    target_path = repos_dir / repo_id

    if force_full and target_path.exists():
        shutil.rmtree(target_path)

    # Incremental path if local clone already exists and we have a prior full commit SHA
    if target_path.exists() and (target_path / ".git").exists() and previous_sha:
        try:
            repo = git.Repo(target_path)
            origin = repo.remotes.origin
            origin.fetch(depth=2)

            try:
                default_branch = repo.active_branch.name
            except TypeError:
                default_branch = "main"

            remote_ref = f"origin/{default_branch}"
            if remote_ref not in [ref.name for ref in repo.refs]:
                remote_ref = "FETCH_HEAD"

            new_full_sha = repo.commit(remote_ref).hexsha
            if new_full_sha == previous_sha:
                return {
                    "repo_id": repo_id,
                    "owner": owner,
                    "repo_name": repo_name,
                    "repo_url": f"https://github.com/{owner}/{repo_name}",
                    "default_branch": default_branch,
                    "commit_sha": new_full_sha[:12],
                    "full_commit_sha": new_full_sha,
                    "local_path": target_path,
                    "sync_mode": "unchanged",
                    "changed_files": [],
                    "deleted_files": [],
                }

            diff_output = repo.git.diff("--name-status", previous_sha, new_full_sha)
            repo.git.reset("--hard", new_full_sha)

            changed_files: list[str] = []
            deleted_files: list[str] = []

            for line in diff_output.splitlines():
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                status = parts[0]
                if status.startswith("R") and len(parts) == 3:
                    # Renamed file: delete old path, index new path
                    deleted_files.append(parts[1])
                    changed_files.append(parts[2])
                elif status == "D":
                    deleted_files.append(parts[1])
                else:
                    # Added (A), Modified (M), Type-changed (T)
                    changed_files.append(parts[1])

            return {
                "repo_id": repo_id,
                "owner": owner,
                "repo_name": repo_name,
                "repo_url": f"https://github.com/{owner}/{repo_name}",
                "default_branch": default_branch,
                "commit_sha": new_full_sha[:12],
                "full_commit_sha": new_full_sha,
                "local_path": target_path,
                "sync_mode": "incremental",
                "changed_files": sorted(set(changed_files)),
                "deleted_files": sorted(set(deleted_files)),
            }
        except Exception:
            # Shallow history diverged or force-pushed; fall back to clean shallow clone
            shutil.rmtree(target_path, ignore_errors=True)

    # Full shallow clone
    if target_path.exists():
        shutil.rmtree(target_path)

    repo = git.Repo.clone_from(repo_url, target_path, depth=2)
    try:
        default_branch = repo.active_branch.name
    except TypeError:
        default_branch = "main"

    full_sha = repo.head.commit.hexsha
    return {
        "repo_id": repo_id,
        "owner": owner,
        "repo_name": repo_name,
        "repo_url": f"https://github.com/{owner}/{repo_name}",
        "default_branch": default_branch,
        "commit_sha": full_sha[:12],
        "full_commit_sha": full_sha,
        "local_path": target_path,
        "sync_mode": "full",
        "changed_files": [],
        "deleted_files": [],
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
        if _is_valid_source_file(path, repo_root, spec, max_file_size):
            valid_files.append(path)

    return sorted(valid_files)


def filter_changed_files(
    repo_root: Path,
    rel_paths: list[str],
    max_file_size: int = 200_000,
) -> list[Path]:
    """Validates changed relative file paths against ignore rules and size limits."""
    spec = _load_gitignore_spec(repo_root)
    valid: list[Path] = []
    for rel_str in rel_paths:
        full_path = repo_root / rel_str
        if _is_valid_source_file(full_path, repo_root, spec, max_file_size):
            valid.append(full_path)
    return sorted(valid)


def build_directory_tree(repo_root: Path, files: list[Path], max_entries: int = 120) -> str:
    """Generates a compact text tree of indexed files for architectural context."""
    lines = []
    for f in files[:max_entries]:
        lines.append(f.relative_to(repo_root).as_posix())
    if len(files) > max_entries:
        lines.append(f"... ({len(files) - max_entries} more files)")
    return "\n".join(lines)