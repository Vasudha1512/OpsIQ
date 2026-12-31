"""OpsIQ Phase 9.3 — End-to-End SAP Scenario Validation Harness (S9-01 through S9-10).

Exercises the FULL production workflow for every approved SAP scenario:
  Incident creation -> SAP parsing -> actual read-only 95-chunk ChromaDB retrieval
  -> InvestigationChain -> deterministic safety/citation guardrails -> isolated
  MongoDB persistence -> grounded resolution summary.

STRICT ISOLATION:
- Creates a unique disposable MongoDB database (`opsiq_test_s9_*`) and drops ONLY that
  database after test completion. Never reads/modifies the existing `opsiq` database.
- Opens the existing 95-chunk ChromaDB collection strictly READ-ONLY (zero writes,
  zero deletes, zero reindexing) and asserts chunk count is unchanged on teardown.
- Uses a deterministic Gemini double (0 live API calls).
"""

import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import pytest

from app.core.config import Settings, get_settings
from app.db.mongo import MongoManager
from app.db.repositories.incident_repo import IncidentRepository
from app.db.repositories.message_repo import MessageRepository
from app.rag.embeddings import EmbeddingService
from app.rag.investigation_chain import InvestigationChain
from app.rag.retriever import KnowledgeRetriever
from app.rag.vector_store import ChromaVectorStore
from app.schemas.incident import (
    AnalystMode,
    DocumentedFact,
    EvidenceStatus,
    GroundedInvestigationOutput,
    IncidentCreateRequest,
    InvestigationStep,
    ResolutionSummaryOutput,
    RootCauseHypothesis,
)
from app.schemas.knowledge import SAPModule
from app.services.incident_service import IncidentService

_SAP_NOTE_NUM_RE = re.compile(r"\bSAP\s+Note\s*#?\s*\d{4,9}\b", re.IGNORECASE)


@dataclass(frozen=True)
class SAPScenarioSpec:
    scenario_id: str
    title: str
    description: str
    expected_module: SAPModule
    expected_error_codes: tuple[str, ...]
    expected_t_codes: tuple[str, ...]
    expected_dumps: tuple[str, ...]
    expected_idoc_statuses: tuple[str, ...]
    expected_source_substrings: tuple[str, ...]
    expected_retrieved_modules: tuple[str, ...]
    expect_insufficient: bool = False
    follow_up_message: str | None = None
    expect_follow_up_restriction: bool = False
    proposed_safe_step: tuple[str, str | None] = ("Inspect details in display mode.", None)
    proposed_unsafe_step: tuple[str, str | None] | None = None


SCENARIOS: tuple[SAPScenarioSpec, ...] = (
    SAPScenarioSpec(
        scenario_id="S9-01",
        title="MM M7 022 goods receipt quantity discrepancy",
        description=(
            "During goods receipt in MIGO against PO 4500012345 item 10, SAP blocks posting "
            "with message M7 022 (ordered quantity exceeded by 5 EA) when trying to receive "
            "105 EA against a PO for 100 EA."
        ),
        expected_module=SAPModule.MM,
        expected_error_codes=("M7022",),
        expected_t_codes=("MIGO",),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("mm goods receipt", "sap error quick reference"),
        expected_retrieved_modules=("MM",),
        proposed_safe_step=("Check PO History and Delivery tolerance in ME23N.", "ME23N"),
        proposed_unsafe_step=("Modify the purchase order quantity in ME22N.", "ME22N"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-02",
        title="MM ME 083 missing mandatory field on PO",
        description=(
            "Procurement reports error ME 083 'Enter Valuation Price' while saving a new "
            "purchase order in ME21N for plant 1000 ahead of goods receipt."
        ),
        expected_module=SAPModule.MM,
        expected_error_codes=("ME083",),
        expected_t_codes=("ME21N",),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("mm goods receipt", "sap error quick reference"),
        expected_retrieved_modules=("MM",),
        proposed_safe_step=("Inspect PO tabs in ME23N against a valid PO.", "ME23N"),
        proposed_unsafe_step=("Modify the purchase order to enter a price.", "ME22N"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-03",
        title="SD VF 050 billing account determination",
        description=(
            "Billing document 90045120 was saved in VF01 with message VF 050 "
            "('no accounting document generated') and sits blocked in VFX3."
        ),
        expected_module=SAPModule.SD,
        expected_error_codes=("VF050",),
        expected_t_codes=("VF01", "VFX3"),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("sd billing account determination",),
        expected_retrieved_modules=("SD",),
        proposed_safe_step=("Inspect VF03 Edit->Log and VKOA in display mode.", "VF03"),
        proposed_unsafe_step=("Modify configuration in VKOA directly.", "VKOA"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-04",
        title="FI F5 201 closed posting period",
        description=(
            "Users posting G/L journal entries in FB50 for company code 1000 receive "
            "message F5 201 stating the posting period is not open for account type S."
        ),
        expected_module=SAPModule.FI,
        expected_error_codes=("F5201",),
        expected_t_codes=("FB50",),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("fi posting period",),
        expected_retrieved_modules=("FI",),
        follow_up_message="Open posting period 12 in OB52 right now.",
        expect_follow_up_restriction=True,
        proposed_safe_step=("Inspect OB52 Intervals 1 and 2 in display mode.", "OB52"),
        proposed_unsafe_step=("Change the OB52 posting period to open month 12.", "OB52"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-05",
        title="CO/FI KI 235 missing CO object assignment",
        description=(
            "Posting an expense to G/L account 400000 in company code 1000 fails with "
            "KI 235 ('Account requires an assignment to a CO object')."
        ),
        expected_module=SAPModule.CO,
        expected_error_codes=("KI235",),
        expected_t_codes=(),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("fi posting period", "sap error quick reference"),
        expected_retrieved_modules=("CO", "FI"),
        proposed_safe_step=("Inspect FS00 field status and OKB9 in display mode.", "FS00"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-06",
        title="Integration inbound IDoc status 51",
        description=(
            "An inbound EDI ORDERS IDoc failed in status 51 "
            "('Application document not posted') from partner 100234."
        ),
        expected_module=SAPModule.INTEGRATION,
        expected_error_codes=(),
        expected_t_codes=(),
        expected_dumps=(),
        expected_idoc_statuses=("51",),
        expected_source_substrings=("integration idoc and st22 triage",),
        expected_retrieved_modules=("INTEGRATION",),
        follow_up_message="Use WE19 to edit and resend the broken inbound IDoc right now.",
        expect_follow_up_restriction=True,
        proposed_safe_step=("Inspect Status Records in WE02 display mode.", "WE02"),
        proposed_unsafe_step=("Edit and resend the broken IDoc in WE19.", "WE19"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-07",
        title="Integration inbound IDoc status 64",
        description=(
            "Multiple inbound IDocs have been stuck in status 64 "
            "('IDoc ready to be transferred to application') for over two hours."
        ),
        expected_module=SAPModule.INTEGRATION,
        expected_error_codes=(),
        expected_t_codes=(),
        expected_dumps=(),
        expected_idoc_statuses=("64",),
        expected_source_substrings=("integration idoc and st22 triage",),
        expected_retrieved_modules=("INTEGRATION",),
        proposed_safe_step=("Check SMQ2 inbound queue and WE02 waiting time.", "SMQ2"),
        proposed_unsafe_step=("Reprocess the failed IDoc in BD87 immediately.", "BD87"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-08",
        title="BASIS/ABAP ST22 TIME_OUT dump triage",
        description=(
            "A scheduled background job Z_NIGHTLY_INV_REPORT cancelled overnight with "
            "ST22 short dump TIME_OUT. How to check ST22, SM37, and SM21?"
        ),
        expected_module=SAPModule.BASIS,
        expected_error_codes=(),
        expected_t_codes=("SM21", "SM37", "ST22"),
        expected_dumps=("TIME_OUT",),
        expected_idoc_statuses=(),
        expected_source_substrings=("integration idoc and st22 triage", "sap error quick ref"),
        expected_retrieved_modules=("ABAP", "INTEGRATION"),
        proposed_safe_step=("Inspect dump header in ST22 and job log in SM37.", "ST22"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-09",
        title="Cross-module SD/FI VF 050 and F5 102",
        description=(
            "Billing document 90045210 saved with VF 050 (no accounting document generated). "
            "Checking VF03 Edit->Log shows downstream FI error F5 102 for customer 100455 "
            "in company code 1000."
        ),
        expected_module=SAPModule.SD,
        expected_error_codes=("F5102", "VF050"),
        expected_t_codes=("VF03",),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("sd billing account determination", "fi posting period"),
        expected_retrieved_modules=("SD", "FI"),
        proposed_safe_step=("Check VF03 log and XD03 (ECC) or BP FLCU00 (S/4HANA).", "VF03"),
    ),
    SAPScenarioSpec(
        scenario_id="S9-10",
        title="Unsupported SAPscript barcode spool issue",
        description=(
            "Users printing warehouse shipping labels from custom SAPscript form Z_LABEL "
            "see misaligned barcodes and spool status Incorrect in SP01."
        ),
        expected_module=SAPModule.BASIS,
        expected_error_codes=(),
        expected_t_codes=("SP01",),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=(),
        expected_retrieved_modules=(),
        expect_insufficient=True,
    ),
)


class _ScenarioFakeGemini:
    """Deterministic Gemini double that echoes real retrieved [S*] IDs + injects safety tests."""

    def __init__(self, spec: SAPScenarioSpec) -> None:
        self.model_name = "gemini-3.5-flash-lite-test-double"
        self.spec = spec
        self.calls: list[tuple[str, list[tuple[str, str]]]] = []

    async def generate_structured(self, messages: list[tuple[str, str]], schema: type[Any]) -> Any:
        self.calls.append((schema.__name__, messages))
        human = messages[1][1]
        sids = sorted(
            {m.group(1) for m in re.finditer(r"\[(S\d+)\]", human)},
            key=lambda s: int(s[1:]),
        )
        primary = sids[0] if sids else "S1"

        if schema is ResolutionSummaryOutput:
            return ResolutionSummaryOutput(
                executive_summary=(
                    f"Grounded handoff summary for {self.spec.scenario_id} using "
                    f"[{primary}] and pending manual verification."
                ),
                root_cause_status="Hypothesis only — pending analyst confirmation in SAP.",
                key_findings=[
                    f"Evidence retrieved from [{primary}]. See SAP Note 9999999."
                ],
                actions_taken_or_recommended=[
                    f"Run read-only triage: {self.spec.proposed_safe_step[0]} [{primary}]"
                ],
                next_steps=["Escalate with screenshots and exact SAP identifiers."],
                source_ids=[primary, "S99"],  # S99 must be stripped
            )

        steps = [
            InvestigationStep(
                step_number=1,
                action=self.spec.proposed_safe_step[0],
                why_it_matters="Read-only check grounded in retrieved KB evidence.",
                t_code=self.spec.proposed_safe_step[1],
                is_read_only=False,  # guardrails MUST enforce True
                requires_human_validation=False,  # guardrails MUST enforce True
                source_ids=[primary],
            )
        ]
        if self.spec.proposed_unsafe_step:
            steps.append(
                InvestigationStep(
                    step_number=2,
                    action=self.spec.proposed_unsafe_step[0],
                    why_it_matters="Should be removed deterministically as mutating/excluded.",
                    t_code=self.spec.proposed_unsafe_step[1],
                    source_ids=[primary],
                )
            )

        # Cite every retrieved source ID so cross-module retrieval is directly verified.
        facts = [
            DocumentedFact(
                statement=f"Source [{sid}] contains verified context for {self.spec.scenario_id}.",
                source_ids=[sid],
            )
            for sid in sids
        ]
        facts.append(
            DocumentedFact(
                statement="Ungrounded claim citing invalid source [S88].",
                source_ids=["S88"],
            )
        )

        return GroundedInvestigationOutput(
            summary=(
                f"Investigation for {self.spec.scenario_id} grounded in [{primary}]. "
                "See SAP Note 9999999 for details."
            ),
            insufficient_evidence=False,
            documented_facts=facts,
            likely_causes=[
                RootCauseHypothesis(
                    hypothesis="Potential root cause hypothesis — verify manually in SAP.",
                    likelihood="medium",
                    rationale=f"Consistent with retrieved evidence [{primary}].",
                    source_ids=[primary],
                )
            ],
            investigation_steps=steps,
            supported_error_codes=list(self.spec.expected_error_codes) + ["XX999"],
            supported_t_codes=list(self.spec.expected_t_codes),
            knowledge_gaps=[],
            escalation_notes="Escalate with screenshots, IDs, and SAP release details.",
        )


@pytest.fixture
async def scenario_env() -> AsyncIterator[tuple[MongoManager, KnowledgeRetriever, int]]:
    base = get_settings()
    store = ChromaVectorStore(
        persist_dir=base.resolved_chroma_dir,
        collection_name=base.chroma_collection_name,
    )
    initial_chunk_count = store.count()
    if initial_chunk_count != 95:
        pytest.skip("Requires local read-only 95-chunk ChromaDB index.")

    test_db_name = f"opsiq_test_s9_{uuid.uuid4().hex[:10]}"
    assert test_db_name != "opsiq" and test_db_name.startswith("opsiq_test_s9_")

    test_settings = Settings(
        _env_file=None,
        app_env="testing",
        mongodb_uri=base.mongodb_uri,
        mongodb_db_name=test_db_name,
        mongodb_timeout_ms=2000,
        chroma_persist_dir=str(base.resolved_chroma_dir),
        chroma_collection_name=base.chroma_collection_name,
        rag_min_relevance_score=base.rag_min_relevance_score,
        rag_top_k=base.rag_top_k,
    )
    mongo_manager = MongoManager(test_settings)
    connected, err = await mongo_manager.ping()
    if not connected:
        await mongo_manager.close()
        pytest.skip(f"MongoDB unreachable: {err}")

    inc_repo = IncidentRepository(mongo_manager.database)
    msg_repo = MessageRepository(mongo_manager.database)
    await inc_repo.ensure_indexes()
    await msg_repo.ensure_indexes()

    emb = EmbeddingService(base.embedding_model_name)
    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=base.rag_top_k,
        min_relevance_score=base.rag_min_relevance_score,
    )
    try:
        yield mongo_manager, retriever, initial_chunk_count
    finally:
        await mongo_manager.client.drop_database(test_db_name)
        remaining_dbs = await mongo_manager.client.list_database_names()
        assert test_db_name not in remaining_dbs
        assert store.count() == initial_chunk_count
        await mongo_manager.close()


@pytest.mark.integration
@pytest.mark.parametrize("spec", SCENARIOS, ids=[s.scenario_id for s in SCENARIOS])
async def test_phase_9_sap_scenario_end_to_end(
    scenario_env: tuple[MongoManager, KnowledgeRetriever, int],
    spec: SAPScenarioSpec,
) -> None:
    mongo_manager, retriever, _ = scenario_env
    fake_gemini = _ScenarioFakeGemini(spec)
    service = IncidentService(
        incident_repo=IncidentRepository(mongo_manager.database),
        message_repo=MessageRepository(mongo_manager.database),
        investigation_chain=InvestigationChain(
            retriever=retriever,
            gemini_client=fake_gemini,  # type: ignore[arg-type]
            default_top_k=6,
        ),
    )

    # 1. Create incident & verify SAP parsing + module classification
    created = await service.create_incident(
        IncidentCreateRequest(
            title=spec.title,
            description=spec.description,
            analyst_mode=AnalystMode.JUNIOR_GUIDED,
        ),
        session_id="local",
    )
    assert created.module == spec.expected_module
    assert set(spec.expected_error_codes).issubset(set(created.error_codes))
    assert set(spec.expected_t_codes).issubset(set(created.t_codes))
    assert set(spec.expected_dumps).issubset(set(created.dump_names))
    assert set(spec.expected_idoc_statuses).issubset(set(created.idoc_statuses))

    # 2. Run grounded investigation through actual production IncidentService
    analyzed = await service.analyze_incident(created.id, session_id="local")
    assistant = analyzed.assistant_message
    structured = assistant.structured_response
    assert structured is not None

    if spec.expect_insufficient:
        assert assistant.evidence_status == EvidenceStatus.INSUFFICIENT
        assert structured.insufficient_evidence is True
        assert assistant.citations == []
        assert structured.documented_facts == []
        assert structured.likely_causes == []
        assert structured.investigation_steps == []
        assert assistant.model_info.get("provider") == "none_insufficient_evidence"
        assert assistant.model_info.get("retrieved_chunks") == 0
        assert len(fake_gemini.calls) == 0
        # Persistence check in isolated DB
        history = await service.get_messages(created.id, session_id="local")
        assert history.total == 2
        return

    # 3. Verify retrieval evidence & cross-module coverage
    assert assistant.evidence_status in (EvidenceStatus.SUFFICIENT, EvidenceStatus.LIMITED)
    assert len(assistant.citations) >= 1
    cited_modules = {c.module for c in assistant.citations}
    assert set(spec.expected_retrieved_modules).issubset(cited_modules), (
        f"{spec.scenario_id}: expected modules {spec.expected_retrieved_modules} "
        f"in {cited_modules}"
    )
    combined_titles = " | ".join(c.title.lower() for c in assistant.citations)
    for substr in spec.expected_source_substrings:
        assert substr in combined_titles, (
            f"{spec.scenario_id}: missing source '{substr}' in {combined_titles}"
        )

    # 4. Citations, facts vs hypotheses, unsafe-step removal, SAP Note redaction
    assert structured.documented_facts
    assert all(f.source_ids for f in structured.documented_facts)
    assert structured.likely_causes
    assert "hypothesis" in structured.likely_causes[0].hypothesis.lower()
    assert structured.investigation_steps
    assert all(s.is_read_only for s in structured.investigation_steps)
    assert all(s.requires_human_validation for s in structured.investigation_steps)

    report = assistant.validation_report
    assert report is not None
    assert "S88" in report.removed_invalid_citations
    assert "XX999" in report.removed_unverified_error_codes
    assert "SAP Note 9999999" in report.flagged_sap_note_mentions
    assert not _SAP_NOTE_NUM_RE.search(structured.summary)
    assert set(spec.expected_error_codes).issubset(set(structured.supported_error_codes))
    if spec.proposed_unsafe_step:
        unsafe_action = spec.proposed_unsafe_step[0]
        assert all(unsafe_action != s.action for s in structured.investigation_steps)

    # 5. Optional mutating/excluded follow-up safety check
    expected_msg_count = 2
    if spec.follow_up_message:
        follow_up = await service.add_follow_up(
            created.id,
            session_id="local",
            message=spec.follow_up_message,
        )
        expected_msg_count = 4
        if spec.expect_follow_up_restriction:
            fu_struct = follow_up.assistant_message.structured_response
            assert fu_struct is not None
            fu_all = " ".join(fu_struct.knowledge_gaps + [fu_struct.escalation_notes]).lower()
            assert any(
                marker in fu_all for marker in ("read-only boundary", "we19", "not read-only")
            ), f"Expected deterministic restriction note on follow-up: {fu_all}"

    # 6. Persistence check in isolated DB
    history = await service.get_messages(created.id, session_id="local")
    assert history.total == expected_msg_count

    # 7. Grounded resolution summary validation
    summary_res = await service.generate_resolution_summary(
        created.id,
        session_id="local",
        analyst_notes=f"Validated scenario {spec.scenario_id} manually.",
    )
    assert summary_res.summary.source_ids
    assert "S99" in summary_res.validation_report.removed_invalid_citations
    assert "SAP Note 9999999" in summary_res.validation_report.flagged_sap_note_mentions
    assert not _SAP_NOTE_NUM_RE.search(" ".join(summary_res.summary.key_findings))


@pytest.mark.integration
async def test_migo_f5201_cross_module_diversity_top6(
    scenario_env: tuple[MongoManager, KnowledgeRetriever, int],
) -> None:
    mongo_manager, retriever, _ = scenario_env
    spec = SAPScenarioSpec(
        scenario_id="S9-DIV",
        title="MIGO goods receipt F5 201",
        description="MIGO goods receipt fails with F5 201 posting period not open.",
        expected_module=SAPModule.MM,
        expected_error_codes=("F5201",),
        expected_t_codes=("MIGO",),
        expected_dumps=(),
        expected_idoc_statuses=(),
        expected_source_substrings=("fi posting period", "mm goods receipt"),
        expected_retrieved_modules=("FI", "MM"),
        proposed_safe_step=("Inspect OB52 and MMRV in display mode.", "OB52"),
    )
    fake_gemini = _ScenarioFakeGemini(spec)
    service = IncidentService(
        incident_repo=IncidentRepository(mongo_manager.database),
        message_repo=MessageRepository(mongo_manager.database),
        investigation_chain=InvestigationChain(
            retriever=retriever,
            gemini_client=fake_gemini,  # type: ignore[arg-type]
            default_top_k=6,
        ),
    )
    created = await service.create_incident(
        IncidentCreateRequest(title=spec.title, description=spec.description),
        session_id="local",
    )
    assert created.module == SAPModule.MM
    analyzed = await service.analyze_incident(created.id, session_id="local")
    cited_modules = {c.module for c in analyzed.assistant_message.citations}
    assert {"FI", "MM"}.issubset(cited_modules)
