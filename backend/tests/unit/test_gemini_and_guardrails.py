"""Unit tests for Gemini config, error handling, prompts, citations, and guardrails."""

from unittest.mock import MagicMock, patch

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import AppError
from app.rag.gemini_client import GeminiClient, _classify_provider_error
from app.rag.guardrails import (
    assign_source_ids,
    build_insufficient_evidence_output,
    validate_grounded_output,
)
from app.rag.prompts import build_investigation_messages, build_summary_messages
from app.schemas.incident import (
    AnalystMode,
    DocumentedFact,
    GroundedInvestigationOutput,
    InvestigationStep,
    RootCauseHypothesis,
)
from app.schemas.knowledge import KBSearchHit, ParsedSAPTokens, SAPModule


def _sample_hit() -> KBSearchHit:
    return KBSearchHit(
        chunk_id="doc1::chunk_0",
        doc_id="doc1",
        title="MM Goods Receipt Guide",
        module="MM",
        doc_type="runbook",
        source_type="sample_runbook",
        is_sample_material=True,
        chunk_index=0,
        page_number=1,
        section_title="Scenario A",
        text="Error M7 021 occurs during MIGO goods issue. Check stock in MMBE and MB52.",
        semantic_score=0.72,
        exact_match_boost=0.25,
        final_score=0.97,
        matched_error_codes=["M7021"],
        matched_t_codes=["MIGO"],
        error_codes=["M7021"],
        t_codes=["MIGO", "MMBE", "MB52"],
    )


def test_gemini_config_defaults_use_current_model() -> None:
    settings = Settings(_env_file=None)
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.gemini_temperature is None
    assert settings.gemini_max_output_tokens == 2048
    assert settings.gemini_timeout_seconds == 30.0
    assert settings.gemini_max_retries == 2


def test_blank_gemini_temperature_parses_as_none() -> None:
    settings = Settings(_env_file=None, gemini_temperature="  ")  # type: ignore[arg-type]
    assert settings.gemini_temperature is None


def test_gemini_client_omits_temperature_when_none_and_passes_when_set() -> None:
    with patch("langchain_google_genai.ChatGoogleGenerativeAI") as mock_cls:
        mock_cls.return_value = MagicMock()
        client_default = GeminiClient(
            Settings(_env_file=None, gemini_api_key=SecretStr("placeholder-test-key"))
        )
        client_default._require_llm()
        kwargs_default = mock_cls.call_args.kwargs
        assert kwargs_default["model"] == "gemini-3.5-flash-lite"
        assert "temperature" not in kwargs_default

    with patch("langchain_google_genai.ChatGoogleGenerativeAI") as mock_cls:
        mock_cls.return_value = MagicMock()
        client_custom = GeminiClient(
            Settings(
                _env_file=None,
                gemini_api_key=SecretStr("placeholder-test-key"),
                gemini_temperature=0.3,
            )
        )
        client_custom._require_llm()
        kwargs_custom = mock_cls.call_args.kwargs
        assert kwargs_custom["temperature"] == 0.3


async def test_missing_api_key_raises_503_without_calling_provider() -> None:
    client = GeminiClient(Settings(_env_file=None, gemini_api_key=None))
    with pytest.raises(AppError) as exc_info:
        await client.generate_structured([("human", "hi")], GroundedInvestigationOutput)
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "gemini_not_configured"


def test_provider_error_classification_and_secret_redaction() -> None:
    auth_err = _classify_provider_error(
        Exception("401 API_KEY_INVALID for key super-secret-xyz"),
        "gemini-3.5-flash-lite",
    )
    assert auth_err.code == "gemini_auth_error"
    assert auth_err.status_code == 502
    assert "super-secret-xyz" not in auth_err.message

    rate_err = _classify_provider_error(
        Exception("429 ResourceExhausted quota"),
        "gemini-3.5-flash-lite",
    )
    assert rate_err.code == "gemini_rate_limited"
    assert rate_err.status_code == 429

    unavailable_err = _classify_provider_error(
        Exception("503 UNAVAILABLE. This model is currently experiencing high demand."),
        "gemini-3.5-flash-lite",
    )
    assert unavailable_err.code == "gemini_unavailable"
    assert unavailable_err.status_code == 503

    timeout_err = _classify_provider_error(
        TimeoutError("request timed out"),
        "gemini-3.5-flash-lite",
    )
    assert timeout_err.code == "gemini_timeout"
    assert timeout_err.status_code == 504

    generic_err = _classify_provider_error(
        RuntimeError("upstream failure"),
        "gemini-3.5-flash-lite",
    )
    assert generic_err.code == "gemini_provider_error"
    assert generic_err.status_code == 502


def test_prompt_construction_supports_junior_and_senior_modes() -> None:
    sources = assign_source_ids([_sample_hit()])
    tokens = ParsedSAPTokens(error_codes=["M7021"], t_codes=["MIGO"], inferred_module=SAPModule.MM)

    junior = build_investigation_messages(
        title="Stock deficit",
        description="MIGO failed with M7 021",
        module=SAPModule.MM,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        parsed_tokens=tokens,
        sources=sources,
    )
    senior = build_investigation_messages(
        title="Stock deficit",
        description="MIGO failed with M7 021",
        module=SAPModule.MM,
        analyst_mode=AnalystMode.SENIOR_CONCISE,
        parsed_tokens=tokens,
        sources=sources,
        conversation_history=[{"role": "user", "content": "Checked MMBE already"}],
        follow_up_question="What should I verify next?",
    )

    assert junior[0][0] == "system"
    assert "NO live SAP integration" in junior[0][1]
    assert "Junior Guided" in junior[1][1]
    assert "[S1]" in junior[1][1]
    assert "M7 021" in junior[1][1]
    assert "Educational Sample Material" in junior[1][1]

    assert "Senior Concise" in senior[1][1]
    assert "Checked MMBE already" in senior[1][1]
    assert "What should I verify next?" in senior[1][1]

    summary_msgs = build_summary_messages(
        title="Stock deficit",
        description="MIGO failed with M7 021",
        module=SAPModule.MM,
        status_value="investigating",
        conversation_history=[{"role": "assistant", "content": "Checked stock [S1]."}],
        sources=sources,
        analyst_notes="Confirmed zero stock in batch.",
    )
    assert "ticket-ready" in summary_msgs[0][1]
    assert "Confirmed zero stock in batch." in summary_msgs[1][1]


def test_citation_validation_strips_invalid_refs_unverified_codes_and_flags_notes() -> None:
    sources = assign_source_ids([_sample_hit()])
    raw = GroundedInvestigationOutput(
        summary="Issue matches M7021 [S1] and unrelated claim [S99].",
        insufficient_evidence=False,
        documented_facts=[
            DocumentedFact(
                statement="M7 021 occurs during MIGO goods issue [S1].",
                source_ids=["S1", "S99"],
            ),
            DocumentedFact(
                statement="Ungrounded claim with no valid source [S88].",
                source_ids=["S88"],
            ),
        ],
        likely_causes=[
            RootCauseHypothesis(
                hypothesis="Insufficient unrestricted stock at storage location.",
                likelihood="high",
                rationale="Matches M7 021 pattern [S1]. See SAP Note 9999999.",
                source_ids=["S1"],
            )
        ],
        investigation_steps=[
            InvestigationStep(
                step_number=1,
                action="Check stock in MMBE.",
                why_it_matters="Confirms available unrestricted stock.",
                t_code="MMBE",
                is_read_only=False,  # guardrails must force True
                requires_human_validation=False,  # guardrails must force True
                source_ids=["S1"],
            ),
            InvestigationStep(
                step_number=2,
                action="Check fabricated transaction.",
                why_it_matters="Should drop unverified T-code.",
                t_code="ZFAKE99",
                source_ids=["S1"],
            ),
        ],
        supported_error_codes=["M7021", "XX999"],
        supported_t_codes=["MIGO", "ZFAKE99"],
        knowledge_gaps=[],
        escalation_notes="Escalate with MMBE screenshot.",
    )

    validated, used_sources, report = validate_grounded_output(raw, sources)
    assert [s.source_id for s in used_sources] == ["S1"]
    assert "S99" in report.removed_invalid_citations or "[S99]" in report.removed_invalid_citations
    assert len(validated.documented_facts) == 1  # ungrounded fact dropped
    assert validated.supported_error_codes == ["M7021"]
    assert "XX999" in report.removed_unverified_error_codes
    assert validated.supported_t_codes == ["MIGO"]
    assert "ZFAKE99" in report.removed_unverified_t_codes
    assert validated.investigation_steps[1].t_code is None
    assert all(step.is_read_only for step in validated.investigation_steps)
    assert all(step.requires_human_validation for step in validated.investigation_steps)
    assert "SAP Note 9999999" in report.flagged_sap_note_mentions
    assert any("SAP Note 9999999" in gap for gap in validated.knowledge_gaps)


def test_insufficient_evidence_builder_reports_honestly() -> None:
    tokens = ParsedSAPTokens(error_codes=["ZZ999"], t_codes=["SE38"])
    out = build_insufficient_evidence_output(
        parsed_tokens=tokens,
        module=SAPModule.ABAP,
        reason="No chunks exceeded threshold 0.35.",
    )
    assert out.insufficient_evidence is True
    assert out.documented_facts == []
    assert out.likely_causes == []
    assert out.investigation_steps == []
    assert "ZZ999" in " ".join(out.knowledge_gaps)


def test_gemini_client_never_calls_api_on_construction() -> None:
    settings = Settings(_env_file=None, gemini_api_key=SecretStr("placeholder-test-key"))
    client = GeminiClient(settings)
    assert client.is_configured is True
    assert client._llm is None  # lazy until generate_structured is called
