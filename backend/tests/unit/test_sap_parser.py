"""Unit tests for deterministic SAP error code, T-code, dump, and module extraction."""

from app.schemas.knowledge import SAPModule
from app.services.sap_parser import extract_sap_tokens


def test_extracts_spaced_and_compact_sap_error_codes() -> None:
    text = "Posting failed with Message no. ME083 and also saw M7 021 and VF-003 during test."
    tokens = extract_sap_tokens(text)
    assert "ME083" in tokens.error_codes
    assert "M7021" in tokens.error_codes
    assert "VF003" in tokens.error_codes
    assert "ME 083" in tokens.message_ids
    assert "M7 021" in tokens.message_ids
    assert "VF 003" in tokens.message_ids


def test_extracts_t_codes_without_ordinary_word_noise() -> None:
    text = "Check stock in MMBE or MB52 before retrying MIGO. Also review OB52 and ST22."
    tokens = extract_sap_tokens(text)
    assert set(["MMBE", "MB52", "MIGO", "OB52", "ST22"]).issubset(set(tokens.t_codes))
    assert "IN" not in tokens.t_codes
    assert "OR" not in tokens.t_codes
    assert "BP" not in tokens.t_codes


def test_extracts_bp_when_context_explicitly_mentions_tcode() -> None:
    tokens = extract_sap_tokens("Open T-code BP to inspect business partner details.")
    assert "BP" in tokens.t_codes


def test_extracts_st22_dump_names_and_idoc_statuses() -> None:
    text = (
        "Job failed with TSV_TNEW_PAGE_ALLOC_FAILED and TIME_OUT. "
        "Inbound IDoc status 51 seen in WE02."
    )
    tokens = extract_sap_tokens(text)
    assert "TSV_TNEW_PAGE_ALLOC_FAILED" in tokens.dump_names
    assert "TIME_OUT" in tokens.dump_names
    assert "51" in tokens.idoc_statuses
    assert "WE02" in tokens.t_codes


def test_infers_module_accurately() -> None:
    mm_tokens = extract_sap_tokens("Goods receipt in MIGO failed with M7 021 deficit stock.")
    sd_tokens = extract_sap_tokens("Billing document in VF03 not released to accounting VFX3 VKOA.")
    fi_tokens = extract_sap_tokens(
        "Posting period closed in OB52 for FI journal entry FB50 F5 201."
    )
    assert mm_tokens.inferred_module == SAPModule.MM
    assert sd_tokens.inferred_module == SAPModule.SD
    assert fi_tokens.inferred_module == SAPModule.FI
