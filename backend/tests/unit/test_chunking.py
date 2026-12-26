"""Unit tests for SAP-aware chunking and provenance metadata preservation."""

import pytest

from app.rag.chunking import chunk_pages
from app.rag.loaders import LoadedPage


def test_chunk_pages_preserves_page_numbers_headings_and_sap_tokens() -> None:
    pages = [
        LoadedPage(
            page_number=1,
            text=(
                "## MM Goods Receipt Checks\n\n"
                "When posting in MIGO fails with M7 021, check stock levels in MMBE and MB52. "
                * 8
            ),
        ),
        LoadedPage(
            page_number=2,
            text=(
                "## SD Billing Release Checks\n\n"
                "When billing document VF 050 is blocked in VFX3, inspect VKOA account keys. "
                * 8
            ),
        ),
    ]

    result = chunk_pages(pages, chunk_size=350, chunk_overlap=60, document_title="SAP Guide")
    assert len(result.chunks) >= 4
    page_1_chunks = [c for c in result.chunks if c.page_number == 1]
    page_2_chunks = [c for c in result.chunks if c.page_number == 2]
    assert page_1_chunks and page_2_chunks

    assert any("M7021" in c.error_codes and "MIGO" in c.t_codes for c in page_1_chunks)
    assert any("VF050" in c.error_codes and "VFX3" in c.t_codes for c in page_2_chunks)
    assert "M7021" in result.aggregated_tokens.error_codes
    assert "VF050" in result.aggregated_tokens.error_codes


def test_chunk_pages_rejects_overlap_gte_size() -> None:
    with pytest.raises(ValueError, match="chunk_overlap"):
        chunk_pages([LoadedPage(text="hello")], chunk_size=200, chunk_overlap=200)
