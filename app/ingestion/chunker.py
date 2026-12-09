from pathlib import Path
from tree_sitter import Parser
import tree_sitter_language_pack as tslp

get_language = getattr(tslp, "get_language")
EXT_TO_LANG = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".go": "go",
    ".java": "java",
    ".rs": "rust",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".c": "c",
    ".cs": "c_sharp",
    ".rb": "ruby",
    ".php": "php",
}

TARGET_NODES = {
    "python": {"function_definition", "class_definition"},
    "javascript": {"function_declaration", "class_declaration", "method_definition"},
    "typescript": {"function_declaration", "class_declaration", "method_definition", "interface_declaration"},
    "tsx": {"function_declaration", "class_declaration", "method_definition", "interface_declaration"},
    "go": {"function_declaration", "method_declaration", "type_declaration"},
    "java": {"method_declaration", "class_declaration", "interface_declaration"},
    "rust": {"function_item", "impl_item", "struct_item", "trait_item"},
    "cpp": {"function_definition", "class_specifier", "struct_specifier"},
    "c": {"function_definition", "struct_specifier"},
    "c_sharp": {"method_declaration", "class_declaration", "interface_declaration"},
    "ruby": {"method", "class", "module"},
    "php": {"function_definition", "method_declaration", "class_declaration"},
}

DOC_AND_CONFIG_EXTS = {
    ".md", ".rst", ".txt", ".yaml", ".yml", ".toml", ".json", ".sql", ".sh", ".dockerfile"
}

MAX_CHUNK_CHARS = 4500


def _split_large_block(
    text: str,
    rel_path: str,
    base_start_line: int,
    node_type: str,
    language: str,
) -> list[dict]:
    """Splits oversized classes or files on line boundaries while keeping exact line numbers."""
    lines = text.splitlines()
    chunks = []
    current_lines: list[str] = []
    current_chars = 0
    chunk_start_offset = 0

    for idx, line in enumerate(lines):
        if current_chars + len(line) > MAX_CHUNK_CHARS and current_lines:
            start_line = base_start_line + chunk_start_offset
            end_line = base_start_line + idx - 1
            body = "\n".join(current_lines)
            chunks.append({
                "text": f"File: {rel_path} (Lines {start_line}-{end_line})\n{body}",
                "metadata": {
                    "file_path": rel_path,
                    "start_line": start_line,
                    "end_line": end_line,
                    "node_type": node_type,
                    "language": language,
                },
            })
            current_lines = []
            current_chars = 0
            chunk_start_offset = idx

        current_lines.append(line)
        current_chars += len(line) + 1

    if current_lines:
        start_line = base_start_line + chunk_start_offset
        end_line = base_start_line + len(lines) - 1
        body = "\n".join(current_lines)
        chunks.append({
            "text": f"File: {rel_path} (Lines {start_line}-{end_line})\n{body}",
            "metadata": {
                "file_path": rel_path,
                "start_line": start_line,
                "end_line": end_line,
                "node_type": node_type,
                "language": language,
            },
        })

    return chunks


def chunk_file(file_path: Path, repo_root: Path) -> list[dict]:
    """Parses source files into AST-aligned chunks with line-level metadata."""
    rel_path = file_path.relative_to(repo_root).as_posix()
    suffix = file_path.suffix.lower()

    try:
        code_bytes = file_path.read_bytes()
    except OSError:
        return []

    text_full = code_bytes.decode("utf-8", errors="ignore")
    if not text_full.strip():
        return []

    lang = EXT_TO_LANG.get(suffix)
    if lang and lang in TARGET_NODES:
        try:
            parser = Parser(get_language(lang))
            tree = parser.parse(code_bytes)
            chunks: list[dict] = []
            target_types = TARGET_NODES[lang]

            def walk(node):
                if node.type in target_types:
                    start_line = node.start_point[0] + 1
                    end_line = node.end_point[0] + 1
                    snippet = code_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="ignore")

                    if len(snippet) > MAX_CHUNK_CHARS:
                        chunks.extend(
                            _split_large_block(snippet, rel_path, start_line, node.type, lang)
                        )
                    else:
                        chunks.append({
                            "text": f"File: {rel_path} (Lines {start_line}-{end_line})\n{snippet}",
                            "metadata": {
                                "file_path": rel_path,
                                "start_line": start_line,
                                "end_line": end_line,
                                "node_type": node.type,
                                "language": lang,
                            },
                        })
                    return

                for child in node.children:
                    walk(child)

            walk(tree.root_node)
            if chunks:
                return chunks
        except Exception:
            pass  # Fall back to line-aware block chunking if parser encounters syntax edge cases

    if suffix in DOC_AND_CONFIG_EXTS or lang or file_path.name.lower() in {"dockerfile", "makefile"}:
        fallback_lang = lang or suffix.lstrip(".") or "text"
        return _split_large_block(text_full, rel_path, 1, "module", fallback_lang)

    return []


def chunk_repository(files: list[Path], repo_root: Path) -> tuple[list[dict], dict[str, int]]:
    """Chunks all collected repository files and returns (chunks, language_counts)."""
    all_chunks: list[dict] = []
    lang_counts: dict[str, int] = {}

    for file_path in files:
        file_chunks = chunk_file(file_path, repo_root)
        for chunk in file_chunks:
            lang = chunk["metadata"]["language"]
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
        all_chunks.extend(file_chunks)

    return all_chunks, lang_counts