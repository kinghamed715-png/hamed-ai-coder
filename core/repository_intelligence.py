"""Read-only, bounded and secret-aware repository context collection."""
from __future__ import annotations

import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MAX_FILES = 10
MAX_FILE_CHARS = 850
MAX_TOTAL_CHARS = 5000
MAX_TREE_ENTRIES = 100

ALLOWED_SUFFIXES = {
    ".py", ".md", ".toml", ".txt", ".yml", ".yaml", ".gradle",
    ".properties", ".xml", ".java", ".kt", ".sh",
}
SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", "memory", "backups",
    "projects", "build", ".gradle", ".idea", "node_modules", "dist", "logs", "cache",
    "preview", ".pytest_cache",
}
SKIP_NAMES = {
    ".env", "credentials", "secrets", "id_rsa", "id_ed25519",
    "keystore", "debug.keystore",
}
PRIORITY_PATHS = {
    "main.py": 0, "core/multi_agent.py": 1, "core/workspace.py": 2,
    "core/code_executor.py": 3, "mobile_api.py": 4, "telegram_bot.py": 5,
    "core/web_search.py": 6, "multi_agent.py": 7, "tests/test_multi_agent.py": 8,
    "README.md": 9, "PROJECT_STATUS.md": 10,
    ".github/workflows/multi-agent-checks.yml": 11,
    "android-project/app/build.gradle": 12, "AndroidManifest.xml": 13,
}

_SECRET_PATTERNS = [
    (re.compile(r"(?i)(api[_-]?key|[a-z0-9_-]*token|secret|password|passwd|card[_-]?number)\s*([=:])\s*([^\s,;]+)"),
     lambda m: m.group(1) + m.group(2) + "[REDACTED]"),
    (re.compile(r"(?i)(authorization\s*:\s*bearer)\s+\S+"),
     lambda m: m.group(1) + " [REDACTED]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
     lambda m: "[REDACTED PRIVATE KEY]"),
]


def _is_sensitive_path(path: Path) -> bool:
    parts = [part.lower() for part in path.parts]
    name = path.name.lower()
    if any(part in SKIP_DIRS for part in parts):
        return True
    if name in SKIP_NAMES or name.startswith(".env"):
        return True
    if any(word in name for word in ("secret", "credential", "token", "private_key")):
        return True
    return path.suffix.lower() not in ALLOWED_SUFFIXES


def _redact(text: str) -> str:
    cleaned = text
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def collect_repository_context(root: Path | str | None = None) -> dict[str, object]:
    """Return bounded file inventory and selected source excerpts; never writes files."""
    repo_root = Path(root or BASE_DIR).resolve()
    if not repo_root.is_dir():
        return {"available": False, "file_count": 0, "tree": "", "evidence": "",
                "warning": "مخزن محلی قابل دسترسی نیست."}

    candidates: list[Path] = []
    tree: list[str] = []
    total_seen = 0
    for current, directories, filenames in os.walk(repo_root, topdown=True, followlinks=False):
        current_path = Path(current)
        directories[:] = [
            name for name in directories
            if name.lower() not in SKIP_DIRS
            and not (current_path / name).is_symlink()
        ]
        for filename in filenames:
            path = current_path / filename
            try:
                if path.is_symlink():
                    continue
                rel = path.relative_to(repo_root)
                if not path.is_file() or _is_sensitive_path(rel):
                    continue
                total_seen += 1
                if len(tree) < MAX_TREE_ENTRIES and sum(len(item) + 1 for item in tree) < 1000:
                    tree.append(rel.as_posix())
                candidates.append(rel)
            except (OSError, ValueError):
                continue

    candidates.sort(key=lambda p: (
        PRIORITY_PATHS.get(p.as_posix(), 20 if p.parts and p.parts[0] == "core" else
                           30 if p.parts and p.parts[0] == "tests" else 40),
        len(p.parts), p.as_posix()
    ))

    excerpts: list[str] = []
    used = 0
    included: list[str] = []
    for rel in candidates:
        if len(included) >= MAX_FILES or used >= MAX_TOTAL_CHARS:
            break
        try:
            target = (repo_root / rel).resolve()
            if repo_root not in target.parents or target.stat().st_size > 100_000:
                continue
            raw = target.read_text(encoding="utf-8")
        except (OSError, UnicodeError, ValueError):
            continue
        snippet = _redact(raw[:MAX_FILE_CHARS]).strip()
        if not snippet:
            continue
        remaining = MAX_TOTAL_CHARS - used
        snippet = snippet[:remaining]
        if not snippet:
            break
        excerpts.append(f"===== FILE: {rel.as_posix()} =====\n{snippet}")
        included.append(rel.as_posix())
        used += len(snippet)

    return {
        "available": True,
        "file_count": total_seen,
        "included_files": included,
        "tree": "\n".join(tree),
        "evidence": "\n\n".join(excerpts),
        "warning": "فقط فایل‌های متنی مجاز و محدودشده خوانده شدند؛ فایل‌های محرمانه، محیطی، پایگاه‌داده و خروجی‌های ساخت عمداً حذف شدند.",
    }
