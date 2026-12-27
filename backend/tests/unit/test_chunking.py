"""Unit tests for SAP-aware chunking and provenance metadata preservation."""

from pathlib import Path

import pytest

from app.rag.chunking import (
    HARD_MAX_EMBEDDING_TOKENS,
    chunk_pages,
    count_embedding_tokens,
)
from app.rag.loaders import LoadedPage, load_document_bytes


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


def test_chunk_pages_propagates_csv_row_module_metadata() -> None:
    pages = [
        LoadedPage(
            text="### Record 1\nmodule: MM\nidentifier: M7 021\nsymptom: Deficit stock in MIGO",
            extra_metadata={"row_number": 1, "module": "MM"},
        ),
        LoadedPage(
            text="### Record 2\nmodule: SD\nidentifier: VF 003\nsymptom: Copy control VTFA VTFL",
            extra_metadata={"row_number": 2, "module": "SD"},
        ),
        LoadedPage(
            text="### Record 3\nidentifier: GENERAL_NOTE\nsymptom: Missing module falls back",
            extra_metadata={"row_number": 3},
        ),
    ]
    result = chunk_pages(pages, chunk_size=900, chunk_overlap=150, document_title="Quick Ref")
    assert len(result.chunks) == 3
    assert result.chunks[0].module == "MM"
    assert result.chunks[1].module == "SD"
    assert result.chunks[2].module is None


def test_scenario_aware_chunking_preserves_boundaries_and_parent_heading() -> None:
    markdown = (
        "# FI Runbook\n\n"
        "Educational sample material.\n\n"
        "---\n\n"
        "## Scenario A: Posting Period Not Open (`F5 201`)\n\n"
        "### Metadata & Error Meaning\n"
        "Posting period is closed in OB52 for the company code. " + ("Detail A. " * 45) + "\n\n"
        "### Ordered Read-Only Investigation Steps\n"
        "1. Review OB52 in display mode.\n2. Compare MMRV.\n\n"
        "### Validation Steps\n"
        "Confirm posting date aligns with open interval.\n\n"
        "### Escalation Information\n"
        "Escalate to FI Controller with OB52 screenshot.\n\n"
        "---\n\n"
        "## Scenario B: Customer Not Defined (`F5 102`)\n\n"
        "### Metadata & Error Meaning\n"
        "Customer is missing in company code segment (XD03 / BP FLCU00).\n\n"
        "### Escalation Information\n"
        "Escalate to FI Master Data Support.\n"
    )
    result = chunk_pages(
        [LoadedPage(text=markdown)],
        chunk_size=700,
        chunk_overlap=100,
        document_title="FI Runbook",
    )
    scenario_a_chunks = [c for c in result.chunks if "Scenario A:" in c.text]
    scenario_b_chunks = [c for c in result.chunks if "Scenario B:" in c.text]
    assert len(scenario_a_chunks) >= 2
    assert len(scenario_b_chunks) == 1

    # No chunk mixes Scenario A and Scenario B content.
    for chunk in result.chunks:
        assert not ("Scenario A:" in chunk.text and "Scenario B:" in chunk.text)
        assert chunk.text.strip() != "---"

    # Every continuation chunk of Scenario A retains F5 201 via repeated parent heading.
    for chunk in scenario_a_chunks:
        assert "F5201" in chunk.error_codes

    # Escalation and validation stay packed together with parent scenario context.
    esc_chunks = [c for c in scenario_a_chunks if "Escalate to FI Controller" in c.text]
    assert len(esc_chunks) == 1
    assert "Validation Steps" in esc_chunks[0].text
    assert "F5201" in esc_chunks[0].error_codes


def test_token_aware_chunking_enforces_embedding_limit_and_rejects_invalid_max_tokens() -> None:
    dense_line = (
        "- Check `ME23N` / `MIGO` / `MB51` / `MB52` / `MD04` / `OMCQ` for `M7 021` & `M7 022` "
        "valuation/stock-type indicators (`Q`/`S`/`E`/`K`).\n"
    )
    markdown = (
        "## Scenario A: Dense Stock Error Analysis (`M7 021`)\n\n"
        "### Ordered Read-Only Investigation Steps\n"
        + (dense_line * 14)
        + "\n### Escalation Information\nEscalate to MM Support with PO and material document."
    )
    result = chunk_pages([LoadedPage(text=markdown)], chunk_size=900, chunk_overlap=150)
    assert len(result.chunks) >= 2
    for chunk in result.chunks:
        tok_count = count_embedding_tokens(chunk.text)
        assert tok_count <= HARD_MAX_EMBEDDING_TOKENS
        assert tok_count <= 240
        assert chunk.text.startswith("## Scenario A:")
        assert "M7021" in chunk.error_codes

    with pytest.raises(ValueError, match="max_tokens"):
        chunk_pages([LoadedPage(text="hello")], max_tokens=300)


def test_all_phase_7_2_sample_runbooks_stay_within_256_embedding_tokens() -> None:
    runbooks_dir = Path(__file__).resolve().parents[2] / "data" / "sample_runbooks"
    files = sorted(p for p in runbooks_dir.iterdir() if p.is_file() and p.name != "README.md")
    assert len(files) == 5

    total_chunks = 0
    for fpath in files:
        loaded = load_document_bytes(fpath.read_bytes(), fpath.name, None)
        res = chunk_pages(
            loaded.pages,
            chunk_size=900,
            chunk_overlap=150,
            document_title=fpath.stem,
        )
        total_chunks += len(res.chunks)
        for chunk in res.chunks:
            assert count_embedding_tokens(chunk.text) <= HARD_MAX_EMBEDDING_TOKENS, (
                f"{fpath.name} chunk {chunk.chunk_index} exceeded "
                f"{HARD_MAX_EMBEDDING_TOKENS} tokens"
            )
            if chunk.section_title and chunk.section_title.startswith("Scenario "):
                assert chunk.text.startswith("## Scenario "), (
                    f"{fpath.name} chunk {chunk.chunk_index} missing parent Scenario heading"
                )
    assert total_chunks > 0
