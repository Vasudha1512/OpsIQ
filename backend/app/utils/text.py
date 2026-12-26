"""Text normalization and filename sanitization utilities."""

import re
from pathlib import Path

_MULTI_BLANK_LINES = re.compile(r"\n{3,}")
_TRAILING_SPACES = re.compile(r"[ \t]+\n")
_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def normalize_text(text: str) -> str:
    """Normalize line endings and whitespace while preserving document structure."""
    cleaned = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\x00", "")
    cleaned = _TRAILING_SPACES.sub("\n", cleaned)
    cleaned = _MULTI_BLANK_LINES.sub("\n\n", cleaned)
    return cleaned.strip()


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal components and unsafe characters from upload filenames."""
    base = Path(filename.replace("\\", "/")).name
    stem = _UNSAFE_FILENAME_CHARS.sub("_", Path(base).stem).strip("._-") or "document"
    suffix = Path(base).suffix.lower()
    if suffix and not re.fullmatch(r"\.[a-z0-9]+", suffix):
        suffix = ""
    return f"{stem[:80]}{suffix}"
