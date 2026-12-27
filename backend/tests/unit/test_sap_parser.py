"""Unit tests for deterministic SAP error code, T-code, dump, and module extraction."""

from app.schemas.knowledge import SAPModule
from app.services.sap_parser import classify_t_codes, extract_sap_tokens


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


def test_extracts_bp_in_sap_contexts_and_rejects_unrelated_bp() -> None:
    positives = [
        "Use transaction BP to inspect the business partner.",
        "Open T-code BP to inspect business partner details.",
        "Maintain the customer through BP using role FLCU00.",
        "Check Company Code segment in XD03 (ECC) or BP role FLCU00 (S/4HANA).",
    ]
    for sample in positives:
        tokens = extract_sap_tokens(sample)
        assert "BP" in tokens.t_codes, f"Expected BP in: {sample}"

    negatives = [
        "High BP reading recorded at clinic.",
        "Team follows best practices (BP) for documentation.",
        "Q3 target improved by 50 BP.",
        "Check BP and OR logic in the rule.",
    ]
    for sample in negatives:
        tokens = extract_sap_tokens(sample)
        assert "BP" not in tokens.t_codes, f"Did not expect BP in: {sample}"


def test_excluded_t_codes_positive_negative_and_mixed_contexts() -> None:
    pos = extract_sap_tokens("Use MIGO to inspect the material document.")
    assert "MIGO" in pos.t_codes

    obyc_excl = extract_sap_tokens("OBYC is outside the scope of this runbook.")
    assert "OBYC" not in obyc_excl.t_codes
    active_o, excluded_o = classify_t_codes("OBYC is outside the scope of this runbook.")
    assert "OBYC" not in active_o
    assert "OBYC" in excluded_o

    we19_excl = extract_sap_tokens("WE19 is not a read-only investigation step.")
    assert "WE19" not in we19_excl.t_codes

    # Mixed context: WE19 is excluded-only, while BD87 also appears positively and is retained.
    mixed_text = (
        "Safety Boundary: Potentially modifying tools (WE19 or BD87) are never "
        "read-only triage steps.\n"
        "Inspect the IDoc in WE02 first.\n"
        "Authorized Integration Admin: Reprocess corrected IDocs via BD87 after "
        "root cause confirmation."
    )
    mixed = extract_sap_tokens(mixed_text)
    active_m, excluded_m = classify_t_codes(mixed_text)
    assert "WE02" in mixed.t_codes
    assert "BD87" in mixed.t_codes
    assert "WE19" not in mixed.t_codes
    assert "BD87" in active_m
    assert "WE19" in excluded_m
    assert "BD87" not in excluded_m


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


def test_extracts_idoc_statuses_with_markdown_formatting_and_rejects_noise() -> None:
    formatted_text = (
        "## Scenario A: Inbound IDoc Status 51 & 64 Triage\n"
        "- In-Scope Identifiers: IDoc statuses `51`, `64`, `53` (success reference).\n"
        "- Status **`64`** — ready to be transferred.\n"
        "- Status `53` — application document posted.\n"
        "Unrelated numbers: HTTP status 200, status 404, status 500, order 51, page 64, "
        "IDoc status 510, line 53."
    )
    tokens = extract_sap_tokens(formatted_text)
    assert set(tokens.idoc_statuses) == {"51", "53", "64"}

    noise_only = extract_sap_tokens(
        "HTTP status 200 returned; retry after status 503. Check line 51 and page 64 of doc 53."
    )
    assert noise_only.idoc_statuses == []


def test_extracts_verified_phase_7_3_transaction_codes() -> None:
    text = (
        "S/4HANA Credit: UKM_BP, UKM_MY_DCDS, UKM_CASE. "
        "SD: VOFA, VOV7, VKM1, VKM5, OVLK. "
        "MM: ME38, ML81N, OMCQ. "
        "CO/FI/BASIS: OKC9, AFAB, SM35. "
        "Noise: PLEASE ERROR CHECK SYSTEM STATUS MODULE."
    )
    tokens = extract_sap_tokens(text)
    expected = {
        "UKM_BP",
        "UKM_MY_DCDS",
        "UKM_CASE",
        "VOFA",
        "VOV7",
        "VKM1",
        "VKM5",
        "ME38",
        "ML81N",
        "OMCQ",
        "OKC9",
        "AFAB",
        "SM35",
        "OVLK",
    }
    assert expected.issubset(set(tokens.t_codes))
    for noise in ("PLEASE", "ERROR", "CHECK", "SYSTEM", "STATUS", "MODULE"):
        assert noise not in tokens.t_codes


def test_infers_module_accurately() -> None:
    mm_tokens = extract_sap_tokens("Goods receipt in MIGO failed with M7 021 deficit stock.")
    sd_tokens = extract_sap_tokens("Billing document in VF03 not released to accounting VFX3 VKOA.")
    fi_tokens = extract_sap_tokens(
        "Posting period closed in OB52 for FI journal entry FB50 F5 201."
    )
    assert mm_tokens.inferred_module == SAPModule.MM
    assert sd_tokens.inferred_module == SAPModule.SD
    assert fi_tokens.inferred_module == SAPModule.FI
