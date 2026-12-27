"""Unit tests for document loading and upload validation across supported formats."""

import json

import pytest
from pypdf import PdfWriter

from app.core.exceptions import AppError
from app.rag.loaders import load_document_bytes


def _make_minimal_pdf_bytes() -> bytes:
    """Create a valid PDF byte stream with blank page to verify header error handling."""
    import io

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_loads_markdown_and_txt() -> None:
    md = load_document_bytes(
        b"# Runbook\n\nCheck MIGO and ME083.",
        "runbook.md",
        "text/markdown",
    )
    assert md.file_type == "markdown"
    assert md.page_count is None
    assert "ME083" in md.pages[0].text

    txt = load_document_bytes(
        b"Simple TXT check for OB52 posting period.",
        "notes.txt",
        "text/plain",
    )
    assert txt.file_type == "text"
    assert "OB52" in txt.pages[0].text


def test_loads_csv_into_labeled_records() -> None:
    csv_bytes = (
        b"module,error_code,symptom\n"
        b"MM,M7021,Deficit stock in MIGO\n"
        b"SD,VF003,Incomplete billing copy data\n"
    )
    loaded = load_document_bytes(csv_bytes, "errors.csv", "text/csv")
    assert loaded.file_type == "csv"
    assert loaded.page_count is None
    assert len(loaded.pages) == 2
    assert "Record 1" in loaded.pages[0].text
    assert "M7021" in loaded.pages[0].text
    assert loaded.pages[0].extra_metadata["module"] == "MM"
    assert "Record 2" in loaded.pages[1].text
    assert "VF003" in loaded.pages[1].text
    assert loaded.pages[1].extra_metadata["module"] == "SD"


def test_loads_csv_row_level_module_handles_missing_and_invalid_values() -> None:
    csv_bytes = (
        b"SAP_Module,identifier,symptom\n"
        b"fi,F5 201,Posting period closed\n"
        b"integration,IDoc Status 51,Application document not posted\n"
        b" ,M7 022,Missing module cell\n"
        b"INVALID_MOD,TIME_OUT,Invalid module label\n"
    )
    loaded = load_document_bytes(csv_bytes, "mixed.csv", "text/csv")
    assert len(loaded.pages) == 4
    assert loaded.pages[0].extra_metadata["module"] == "FI"
    assert loaded.pages[0].extra_metadata["csv_headers"] == "SAP_Module, identifier, symptom"
    assert loaded.pages[1].extra_metadata["module"] == "INTEGRATION"
    assert "module" not in loaded.pages[2].extra_metadata
    assert "M7 022" in loaded.pages[2].text
    assert "module" not in loaded.pages[3].extra_metadata
    assert "TIME_OUT" in loaded.pages[3].text


def test_loads_json_into_structured_text() -> None:
    payload = [
        {"module": "FI", "error_code": "F5201", "check": "Review OB52 in display mode."},
        {"module": "ABAP", "dump": "TIME_OUT", "check": "Inspect ST22."},
    ]
    loaded = load_document_bytes(
        json.dumps(payload).encode("utf-8"),
        "kb.json",
        "application/json",
    )
    assert loaded.file_type == "json"
    assert "F5201" in loaded.pages[0].text
    assert "TIME_OUT" in loaded.pages[0].text


def test_rejects_unsupported_extension() -> None:
    with pytest.raises(AppError) as exc_info:
        load_document_bytes(b"hello", "script.exe", "application/octet-stream")
    assert exc_info.value.status_code == 415
    assert exc_info.value.code == "unsupported_file_type"


def test_rejects_mismatched_mime_type() -> None:
    with pytest.raises(AppError) as exc_info:
        load_document_bytes(b"hello", "notes.txt", "image/png")
    assert exc_info.value.status_code == 415
    assert exc_info.value.code == "unsupported_mime_type"


def test_rejects_empty_and_oversized_files() -> None:
    with pytest.raises(AppError) as empty_exc:
        load_document_bytes(b"", "empty.txt", "text/plain")
    assert empty_exc.value.code == "empty_file"

    with pytest.raises(AppError) as big_exc:
        load_document_bytes(b"a" * (2 * 1024 * 1024), "big.txt", "text/plain", max_size_mb=1)
    assert big_exc.value.status_code == 413
    assert big_exc.value.code == "file_too_large"


def test_rejects_invalid_pdf_magic_bytes_and_blank_pdf() -> None:
    with pytest.raises(AppError) as fake_exc:
        load_document_bytes(b"not really a pdf", "fake.pdf", "application/pdf")
    assert fake_exc.value.code == "invalid_pdf"

    blank_pdf = _make_minimal_pdf_bytes()
    with pytest.raises(AppError) as blank_exc:
        load_document_bytes(blank_pdf, "blank.pdf", "application/pdf")
    assert blank_exc.value.code == "empty_document_content"


def _make_text_pdf_bytes(text: str) -> bytes:
    """Create a minimal valid single-page PDF containing extractable text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        (
            f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
            + stream
            + b"\nendstream endobj\n"
        ),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer << /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)


def test_loads_real_pdf_with_page_numbers() -> None:
    pdf_bytes = _make_text_pdf_bytes("SAP MIGO check error M7021 in MMBE")
    loaded = load_document_bytes(pdf_bytes, "mm_guide.pdf", "application/pdf")
    assert loaded.file_type == "pdf"
    assert loaded.page_count == 1
    assert loaded.pages[0].page_number == 1
    assert "M7021" in loaded.pages[0].text


def test_rejects_invalid_json() -> None:
    with pytest.raises(AppError) as exc_info:
        load_document_bytes(b"{broken json", "bad.json", "application/json")
    assert exc_info.value.code == "invalid_json"
