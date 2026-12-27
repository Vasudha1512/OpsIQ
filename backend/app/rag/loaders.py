"""Validated document loaders for PDF, Markdown, TXT, CSV, and JSON files."""

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import status
from pypdf import PdfReader

from app.core.exceptions import AppError
from app.schemas.knowledge import SAPModule
from app.utils.text import normalize_text

VALID_SAP_MODULES: frozenset[str] = frozenset(module.value for module in SAPModule)

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "pdf",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".csv": "csv",
    ".json": "json",
}

ALLOWED_MIME_TYPES: dict[str, frozenset[str]] = {
    "pdf": frozenset({"application/pdf", "application/x-pdf", "application/octet-stream"}),
    "markdown": frozenset(
        {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream"}
    ),
    "text": frozenset({"text/plain", "application/octet-stream"}),
    "csv": frozenset(
        {
            "text/csv",
            "application/csv",
            "text/plain",
            "application/vnd.ms-excel",
            "application/octet-stream",
        }
    ),
    "json": frozenset({"application/json", "text/json", "text/plain", "application/octet-stream"}),
}

CANONICAL_MIME_TYPE: dict[str, str] = {
    "pdf": "application/pdf",
    "markdown": "text/markdown",
    "text": "text/plain",
    "csv": "text/csv",
    "json": "application/json",
}


@dataclass(slots=True)
class LoadedPage:
    """Single logical page or section extracted from a document."""

    text: str
    page_number: int | None = None
    extra_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class LoadedDocument:
    """Parsed document payload with file type metadata and page list."""

    file_type: str
    mime_type: str
    page_count: int | None
    pages: list[LoadedPage]


def validate_upload_metadata(
    filename: str,
    content_type: str | None,
    size_bytes: int,
    max_size_mb: int,
) -> tuple[str, str]:
    """Validate file extension, MIME type, and size.

    Returns:
        Tuple of (logical_file_type, normalized_mime_type).
    """
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise AppError(
            f"Unsupported file extension '{ext or '(none)'}'. Allowed: {allowed}.",
            code="unsupported_file_type",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            details={"allowed_extensions": sorted(ALLOWED_EXTENSIONS)},
        )

    file_type = ALLOWED_EXTENSIONS[ext]
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime and normalized_mime not in ALLOWED_MIME_TYPES[file_type]:
        raise AppError(
            f"MIME type '{normalized_mime}' is not allowed for '{ext}' files.",
            code="unsupported_mime_type",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            details={
                "extension": ext,
                "received_mime_type": normalized_mime,
                "allowed_mime_types": sorted(ALLOWED_MIME_TYPES[file_type]),
            },
        )

    max_bytes = max_size_mb * 1024 * 1024
    if size_bytes <= 0:
        raise AppError(
            "Uploaded file is empty.",
            code="empty_file",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if size_bytes > max_bytes:
        raise AppError(
            f"File size ({size_bytes} bytes) exceeds maximum limit of {max_size_mb} MB.",
            code="file_too_large",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            details={"max_size_mb": max_size_mb, "size_bytes": size_bytes},
        )

    return file_type, normalized_mime or CANONICAL_MIME_TYPE[file_type]


def _decode_utf8(data: bytes) -> str:
    if b"\x00" in data[:1024]:
        raise AppError(
            "Binary content detected in a text document.",
            code="invalid_text_encoding",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError(
                "Document must be valid UTF-8 encoded text.",
                code="invalid_text_encoding",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc


def _load_pdf(data: bytes) -> list[LoadedPage]:
    if not data.startswith(b"%PDF-"):
        raise AppError(
            "File does not appear to be a valid PDF document (missing %PDF- header).",
            code="invalid_pdf",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise AppError(
            f"Failed to parse PDF document: {type(exc).__name__}.",
            code="pdf_parse_error",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    pages: list[LoadedPage] = []
    for idx, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        cleaned = normalize_text(raw_text)
        if cleaned:
            pages.append(LoadedPage(text=cleaned, page_number=idx))
    return pages


def _extract_csv_row_module(row: dict[str | None, str | None]) -> str | None:
    """Return canonical SAP module from a CSV row when valid, else None."""
    for key, val in row.items():
        if key and key.strip().lower() in ("module", "sap_module") and val and val.strip():
            candidate = val.strip().upper()
            if candidate in VALID_SAP_MODULES:
                return candidate
            return None
    return None


def _load_csv(data: bytes) -> list[LoadedPage]:
    text = _decode_utf8(data)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise AppError(
            "CSV file is missing a header row.",
            code="invalid_csv",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    csv_headers = [h.strip() for h in reader.fieldnames if h and h.strip()]
    header_summary = ", ".join(csv_headers)
    pages: list[LoadedPage] = []

    for row_idx, row in enumerate(reader, start=1):
        lines = [
            f"{key.strip()}: {val.strip()}"
            for key, val in row.items()
            if key and val and val.strip()
        ]
        if not lines:
            continue

        row_text = normalize_text(f"### Record {row_idx}\n" + "\n".join(lines))
        extra: dict[str, Any] = {
            "row_number": row_idx,
            "source_format": "csv",
            "csv_headers": header_summary,
        }
        row_module = _extract_csv_row_module(row)
        if row_module is not None:
            extra["module"] = row_module

        pages.append(LoadedPage(text=row_text, page_number=None, extra_metadata=extra))

    return pages


def _render_json_value(value: Any, indent: int = 0) -> str:
    prefix = "  " * indent
    if isinstance(value, dict):
        lines: list[str] = []
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                nested = _render_json_value(item, indent + 1)
                if nested:
                    lines.append(f"{prefix}{key}:\n{nested}")
            elif item is not None and str(item).strip():
                lines.append(f"{prefix}{key}: {str(item).strip()}")
        return "\n".join(lines)
    if isinstance(value, list):
        items: list[str] = []
        for idx, item in enumerate(value, start=1):
            rendered = _render_json_value(item, indent + 1)
            if rendered:
                header = f"{prefix}Item {idx}:" if isinstance(item, dict) else f"{prefix}-"
                if isinstance(item, dict):
                    items.append(f"{header}\n{rendered}")
                else:
                    items.append(f"{header} {rendered.strip()}")
        return "\n".join(items)
    return f"{prefix}{value}" if value is not None else ""


def _load_json(data: bytes) -> list[LoadedPage]:
    raw_text = _decode_utf8(data)
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise AppError(
            f"Invalid JSON document: {exc.msg} (line {exc.lineno}).",
            code="invalid_json",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    if isinstance(payload, list):
        sections = [
            f"### Entry {idx}\n{_render_json_value(item)}"
            for idx, item in enumerate(payload, start=1)
            if item is not None
        ]
        rendered = "\n\n".join(sections)
    else:
        rendered = _render_json_value(payload)

    cleaned = normalize_text(rendered)
    return [LoadedPage(text=cleaned, page_number=None)] if cleaned else []


def load_document_bytes(
    data: bytes,
    filename: str,
    content_type: str | None = None,
    *,
    max_size_mb: int = 20,
) -> LoadedDocument:
    """Validate and parse uploaded bytes into normalized text pages."""
    file_type, mime_type = validate_upload_metadata(
        filename=filename,
        content_type=content_type,
        size_bytes=len(data),
        max_size_mb=max_size_mb,
    )

    if file_type == "pdf":
        pages = _load_pdf(data)
        page_count: int | None = len(pages)
    elif file_type in ("markdown", "text"):
        cleaned = normalize_text(_decode_utf8(data))
        pages = [LoadedPage(text=cleaned, page_number=None)] if cleaned else []
        page_count = None
    elif file_type == "csv":
        pages = _load_csv(data)
        page_count = None
    elif file_type == "json":
        pages = _load_json(data)
        page_count = None
    else:  # pragma: no cover - guarded by ALLOWED_EXTENSIONS
        raise AppError(
            f"Unsupported file type '{file_type}'.",
            code="unsupported_file_type",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    if not pages:
        raise AppError(
            "No extractable text was found in the document.",
            code="empty_document_content",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return LoadedDocument(
        file_type=file_type,
        mime_type=mime_type,
        page_count=page_count,
        pages=pages,
    )
