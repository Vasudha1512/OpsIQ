"""Idempotent educational demo incident seeder for OpsIQ portfolio demonstrations.

Uses existing IncidentService / InvestigationChain / KnowledgeRetriever / MongoDB
repositories (zero raw inserts, zero fabricated AI responses, zero ChromaDB writes).

- Marks every seeded record with environment_label="DEMO-SAMPLE" and "[Demo]" title prefix.
- Never modifies or deletes pre-existing incidents, messages, kb_documents, or Chroma chunks.
- Rerunning skips already-present demo incidents matched by exact title + DEMO-SAMPLE label.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.deps import LOCAL_WORKSPACE_SESSION_ID  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.exceptions import AppError  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402
from app.db.repositories.incident_repo import IncidentRepository  # noqa: E402
from app.db.repositories.message_repo import MessageRepository  # noqa: E402
from app.rag.embeddings import EmbeddingService  # noqa: E402
from app.rag.gemini_client import GeminiClient  # noqa: E402
from app.rag.investigation_chain import InvestigationChain, build_retrieval_query  # noqa: E402
from app.rag.retriever import KnowledgeRetriever  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from app.schemas.incident import (  # noqa: E402
    AnalystMode,
    IncidentCreateRequest,
    IncidentPriority,
    IncidentStatus,
    IncidentUpdateRequest,
)
from app.schemas.knowledge import SAPModule  # noqa: E402
from app.services.incident_service import IncidentService  # noqa: E402

DEMO_ENV_LABEL = "DEMO-SAMPLE"


@dataclass(frozen=True)
class DemoIncidentSpec:
    key: str
    title: str
    description: str
    module: SAPModule
    priority: IncidentPriority
    target_status: IncidentStatus
    analyst_mode: AnalystMode
    run_live_gemini: bool = False
    resolution_notes: str | None = None


DEMO_SPECS: tuple[DemoIncidentSpec, ...] = (
    DemoIncidentSpec(
        key="DEMO-01",
        title="[Demo] MM M7 021 Goods receipt stock deficit in MIGO",
        description=(
            "Educational demo incident: Warehouse staff attempting a goods issue / transfer "
            "posting in MIGO for material MAT-1001, plant 1000, storage location 0001 encounter "
            "message M7 021 (deficit of unrestricted-use stock). Shipment staging is delayed "
            "while staff confirm whether stock sits in quality inspection or blocked status."
        ),
        module=SAPModule.MM,
        priority=IncidentPriority.HIGH,
        target_status=IncidentStatus.INVESTIGATING,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        run_live_gemini=True,
    ),
    DemoIncidentSpec(
        key="DEMO-02",
        title="MM M7 022 Purchase order quantity exceeded on GR",
        description=(
            "Educational demo incident: Receiving team attempting to post 105 EA in MIGO "
            "against PO 4500012345 item 10 (ordered quantity 100 EA) hits error M7 022 "
            "(ordered quantity exceeded). Inbound dock processing is paused pending PO History "
            "and overdelivery tolerance review in ME23N."
        ),
        module=SAPModule.MM,
        priority=IncidentPriority.MEDIUM,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
    DemoIncidentSpec(
        key="DEMO-03",
        title="MM ME 083 Mandatory purchasing field missing on PO",
        description=(
            "Educational demo incident: Procurement reports error ME 083 ('Enter Valuation "
            "Price') while saving a new purchase order in ME21N for plant 1000 ahead of goods "
            "receipt. Needs read-only field comparison against a valid PO in ME23N."
        ),
        module=SAPModule.MM,
        priority=IncidentPriority.LOW,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.SENIOR_CONCISE,
    ),
    DemoIncidentSpec(
        key="DEMO-04",
        title="[Demo] SD VF 050 Billing saved without FI accounting document",
        description=(
            "Educational demo incident: Customer invoice 90045120 was saved in VF01 with "
            "message VF 050 (no accounting document generated) and sits blocked in VFX3. "
            "Revenue recognition and AR posting are delayed pending VF03 Edit->Log and VKOA "
            "account determination review."
        ),
        module=SAPModule.SD,
        priority=IncidentPriority.CRITICAL,
        target_status=IncidentStatus.ESCALATED,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        run_live_gemini=True,
    ),
    DemoIncidentSpec(
        key="DEMO-05",
        title="SD VF 003 Billing type and item category incompatibility",
        description=(
            "Educational demo incident: Order-related billing run in VF01 fails with message "
            "VF 003 stating the item category cannot be invoiced with target billing type F2. "
            "Support needs to confirm whether item-level copy control in VTFA (order-related) "
            "or VTFL (delivery-related) and billing relevance in VOV7 require review."
        ),
        module=SAPModule.SD,
        priority=IncidentPriority.MEDIUM,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.SENIOR_CONCISE,
    ),
    DemoIncidentSpec(
        key="DEMO-06",
        title="[Demo] FI F5 201 Posting period closed for company code 1000",
        description=(
            "Educational demo incident: Month-end journal entry posting in FB50 for company "
            "code 1000 fails with message F5 201 (posting period not open for account type S). "
            "Requires read-only verification of OB52 Period Intervals 1 and 2 and MMRV alignment "
            "if integrated MM postings are affected."
        ),
        module=SAPModule.FI,
        priority=IncidentPriority.CRITICAL,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
    DemoIncidentSpec(
        key="DEMO-07",
        title="FI F5 102 Customer not extended in company code",
        description=(
            "Educational demo incident: Releasing billing document 90045210 to accounting fails "
            "with FI message F5 102 for customer 100455 in company code 1000. Requires "
            "read-only master-data inspection via XD03 (SAP ECC) or Business Partner BP role "
            "FLCU00 (SAP S/4HANA)."
        ),
        module=SAPModule.FI,
        priority=IncidentPriority.HIGH,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
    DemoIncidentSpec(
        key="DEMO-08",
        title="[Demo] CO/FI KI 235 Missing controlling object assignment",
        description=(
            "Educational demo incident: Posting an expense to G/L account 400000 in company "
            "code 1000 stops with error KI 235 ('Account requires an assignment to a CO object'). "
            "Analyst must inspect FS00 field status and OKB9 default assignments in display mode "
            "without guessing a cost center."
        ),
        module=SAPModule.CO,
        priority=IncidentPriority.HIGH,
        target_status=IncidentStatus.INVESTIGATING,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        run_live_gemini=True,
    ),
    DemoIncidentSpec(
        key="DEMO-09",
        title="[Demo] Integration Inbound IDoc status 51 not posted",
        description=(
            "Educational demo incident: Inbound EDI ORDERS IDoc from partner 100234 failed in "
            "status 51 ('Application document not posted'). External order sync is delayed. "
            "Triage WE02 and WE05 Status Records in display mode first. "
            "WE19 is not a read-only investigation step; avoid blind BD87 reprocessing."
        ),
        module=SAPModule.INTEGRATION,
        priority=IncidentPriority.HIGH,
        target_status=IncidentStatus.ESCALATED,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
        run_live_gemini=True,
    ),
    DemoIncidentSpec(
        key="DEMO-10",
        title="BASIS/ABAP ST22 TIME_OUT on nightly background job",
        description=(
            "Educational demo incident: Scheduled background job Z_NIGHTLY_INV_REPORT cancelled "
            "overnight leaving ST22 short dump TIME_OUT. Collect read-only runtime error header, "
            "SM37 job parameters, and SM21 system log excerpts without modifying code or "
            "re-running heavy reports in production."
        ),
        module=SAPModule.BASIS,
        priority=IncidentPriority.MEDIUM,
        target_status=IncidentStatus.CLOSED,
        analyst_mode=AnalystMode.SENIOR_CONCISE,
        run_live_gemini=True,
        resolution_notes=(
            "Educational demo note (not a real SAP production resolution): Initial read-only "
            "triage steps were generated from the curated ST22 runbook (record dump header in "
            "ST22, inspect SM37 job parameters, and check SM21 system logs). No live SAP change "
            "or code fix was executed."
        ),
    ),
    DemoIncidentSpec(
        key="DEMO-11",
        title="MM Closed posting period during goods receipt in MIGO",
        description=(
            "Educational demo incident: Warehouse staff attempting a backdated goods receipt in "
            "MIGO for company code 1000 hit an MM posting-period block. Requires read-only check "
            "of the open current/previous MM period in MMRV and alignment comparison with FI "
            "posting periods in OB52 (no period rollover executed)."
        ),
        module=SAPModule.MM,
        priority=IncidentPriority.MEDIUM,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
    DemoIncidentSpec(
        key="DEMO-12",
        title="SD Credit-blocked sales document review across ECC and S/4HANA",
        description=(
            "Educational demo incident: Sales order document flow inspected in VA03 shows a "
            "credit hold before delivery. Analysts need read-only guidance distinguishing SAP "
            "ECC classic credit checks (FD32 and VKM3) from SAP S/4HANA Credit Management "
            "(UKM_BP / BP role UKM000)."
        ),
        module=SAPModule.SD,
        priority=IncidentPriority.HIGH,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
    DemoIncidentSpec(
        key="DEMO-13",
        title="FI Batch-input status message FB 008 vs reversal T-code FB08",
        description=(
            "Educational demo incident: Finance user received message FB 008 after running a "
            "legacy batch-input transfer program (RFBIBL00) and asks whether it indicates a "
            "posting failure or document reversal. Inspect session status in SM35 in display "
            "mode and clarify FB 008 versus transaction FB08."
        ),
        module=SAPModule.FI,
        priority=IncidentPriority.LOW,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
    DemoIncidentSpec(
        key="DEMO-14",
        title="CO/AA KI 235 Default cost assignment missing during depreciation run",
        description=(
            "Educational demo incident: Scheduled Asset Accounting depreciation run (AFAB) "
            "stops with KI 235 ('Account requires an assignment to a CO object'). Inspect the "
            "affected G/L account in FS00, default account assignments in OKB9, and CO "
            "substitutions in OKC9 in display mode only."
        ),
        module=SAPModule.CO,
        priority=IncidentPriority.MEDIUM,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.SENIOR_CONCISE,
    ),
    DemoIncidentSpec(
        key="DEMO-15",
        title="Integration Inbound IDoc backlog stuck in status 64",
        description=(
            "Educational demo incident: Multiple inbound EDI IDocs remain waiting in status 64 "
            "('IDoc ready to be transferred to application') past the normal batch window. "
            "Review wait times in WE02 and WE05, inspect inbound queues in SMQ2, and check "
            "application logs in SLG1 in display mode."
        ),
        module=SAPModule.INTEGRATION,
        priority=IncidentPriority.MEDIUM,
        target_status=IncidentStatus.OPEN,
        analyst_mode=AnalystMode.JUNIOR_GUIDED,
    ),
)


def candidate_demo_titles(title: str) -> list[str]:
    """Return exact title plus toggled '[Demo] ' prefix variant for safe dedup lookups."""
    base = title.removeprefix("[Demo] ").strip()
    prefixed = f"[Demo] {base}"
    if title == prefixed:
        return [prefixed, base]
    return [base, prefixed]


def build_new_demo_update(
    spec: DemoIncidentSpec,
    *,
    created_status: IncidentStatus,
    ai_succeeded: bool,
) -> IncidentUpdateRequest | None:
    """Build status/note update for a newly created demo incident.

    Never marks a fresh record RESOLVED or CLOSED unless a live AI investigation
    actually succeeded and persisted; attaches educational resolution notes only
    when applying that terminal demo status.
    """
    effective_status = spec.target_status
    notes: str | None = None
    if spec.target_status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED):
        if ai_succeeded:
            notes = spec.resolution_notes
        else:
            effective_status = created_status
    elif spec.resolution_notes is not None:
        notes = spec.resolution_notes

    if effective_status == created_status and notes is None:
        return None
    return IncidentUpdateRequest(
        status=effective_status,
        priority=spec.priority,
        module=spec.module,
        resolution_notes=notes,
    )


async def _run(args: argparse.Namespace) -> None:
    settings = get_settings()
    mongo = MongoManager(settings)
    ok, err = await mongo.ping()
    if not ok:
        await mongo.close()
        raise SystemExit(f"MongoDB unreachable: {err}")

    inc_repo = IncidentRepository(mongo.database)
    msg_repo = MessageRepository(mongo.database)
    await inc_repo.ensure_indexes()
    await msg_repo.ensure_indexes()

    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    chroma_before = store.count()
    emb = EmbeddingService(settings.embedding_model_name)
    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=emb,
        default_top_k=settings.rag_top_k,
        min_relevance_score=settings.rag_min_relevance_score,
    )
    gemini = GeminiClient(settings)
    chain = InvestigationChain(
        retriever=retriever,
        gemini_client=gemini,
        default_top_k=settings.rag_top_k,
    )
    service = IncidentService(
        incident_repo=inc_repo,
        message_repo=msg_repo,
        investigation_chain=chain,
    )

    results: list[dict[str, Any]] = []
    try:
        for spec in DEMO_SPECS:
            existing = await mongo.database["incidents"].find_one(
                {
                    "session_id": LOCAL_WORKSPACE_SESSION_ID,
                    "title": {"$in": candidate_demo_titles(spec.title)},
                    "environment_label": DEMO_ENV_LABEL,
                },
                {"_id": 0},
            )
            if existing is not None:
                inc_id = existing["id"]
                action = "skipped_existing"
                # Never mutate an already-existing demo record (status, priority,
                # module, description, resolution_notes, or updated_at).
                ret_query = build_retrieval_query(title=spec.title, description=spec.description)
                retrieval = await asyncio.to_thread(
                    retriever.search,
                    ret_query,
                    module=None,
                    top_k=settings.rag_top_k,
                    include_below_threshold=False,
                )
                entry = {
                    "key": spec.key,
                    "incident_id": inc_id,
                    "action": action,
                    "title": existing["title"],
                    "module": existing["module"],
                    "priority": existing["priority"],
                    "status": existing["status"],
                    "environment_label": existing.get("environment_label", DEMO_ENV_LABEL),
                    "retrieval_below_threshold": retrieval.below_threshold,
                    "retrieval_hits": len(retrieval.hits),
                    "top_score": retrieval.hits[0].final_score if retrieval.hits else None,
                    "retrieved_modules": sorted({h.module for h in retrieval.hits}),
                    "ai": {"ran": False, "reason": "skipped_existing"},
                }
                results.append(entry)
                print(
                    f"[{spec.key}] skipped_existing | id={inc_id} | "
                    f"{existing['module']}/{existing['priority']}/{existing['status']} | "
                    f"ret_hits={len(retrieval.hits)} mods={entry['retrieved_modules']}"
                )
                continue

            created = await service.create_incident(
                IncidentCreateRequest(
                    title=spec.title,
                    description=spec.description,
                    module=spec.module,
                    environment_label=DEMO_ENV_LABEL,
                    priority=spec.priority,
                    analyst_mode=spec.analyst_mode,
                ),
                session_id=LOCAL_WORKSPACE_SESSION_ID,
            )
            inc_id = created.id
            action = "created"

            # Verify retrieval evidence deterministically for EVERY demo incident (0 LLM calls).
            ret_query = build_retrieval_query(title=spec.title, description=spec.description)
            retrieval = await asyncio.to_thread(
                retriever.search,
                ret_query,
                module=None,
                top_k=settings.rag_top_k,
                include_below_threshold=False,
            )

            ai_summary: dict[str, Any] = {"ran": False}
            if args.run_live_ai and spec.run_live_gemini:
                try:
                    inv = await service.analyze_incident(
                        inc_id,
                        session_id=LOCAL_WORKSPACE_SESSION_ID,
                        analyst_mode=spec.analyst_mode,
                    )
                    am = inv.assistant_message
                    out = am.structured_response
                    ai_summary = {
                        "ran": True,
                        "provider": am.model_info.get("provider"),
                        "evidence_status": (
                            am.evidence_status.value if am.evidence_status else None
                        ),
                        "cited_sources": [
                            {"id": c.source_id, "module": c.module, "title": c.title}
                            for c in am.citations
                        ],
                        "supported_error_codes": out.supported_error_codes if out else [],
                        "supported_t_codes": out.supported_t_codes if out else [],
                        "all_read_only": (
                            all(s.is_read_only for s in out.investigation_steps)
                            if out
                            else True
                        ),
                        "all_human_validation": (
                            all(s.requires_human_validation for s in out.investigation_steps)
                            if out
                            else True
                        ),
                        "validation_report": (
                            am.validation_report.model_dump() if am.validation_report else None
                        ),
                    }
                    await asyncio.sleep(2.0)
                except AppError as exc:
                    ai_summary = {
                        "ran": True,
                        "provider_error": {
                            "code": exc.code,
                            "status_code": exc.status_code,
                            "message": exc.message,
                        },
                    }

            # Apply target status (and educational note if applicable) on new records only.
            ai_succeeded = bool(ai_summary.get("ran") and "provider_error" not in ai_summary)
            update_req = build_new_demo_update(
                spec,
                created_status=created.status,
                ai_succeeded=ai_succeeded,
            )
            effective_status = update_req.status if update_req and update_req.status else (
                created.status
            )
            if update_req is not None:
                await service.update_incident(inc_id, update_req)

            entry = {
                "key": spec.key,
                "incident_id": inc_id,
                "action": action,
                "title": spec.title,
                "module": spec.module.value,
                "priority": spec.priority.value,
                "status": effective_status.value,
                "environment_label": DEMO_ENV_LABEL,
                "retrieval_below_threshold": retrieval.below_threshold,
                "retrieval_hits": len(retrieval.hits),
                "top_score": retrieval.hits[0].final_score if retrieval.hits else None,
                "retrieved_modules": sorted({h.module for h in retrieval.hits}),
                "ai": ai_summary,
            }
            results.append(entry)
            ai_label = (
                ai_summary.get("evidence_status")
                or ai_summary.get("provider_error")
                or "skip"
            )
            print(
                f"[{spec.key}] {action} | id={inc_id} | {spec.module.value}/{spec.priority.value}/"
                f"{effective_status.value} | ret_hits={len(retrieval.hits)} "
                f"mods={entry['retrieved_modules']} | ai={ai_label}"
            )
    finally:
        chroma_after = store.count()
        await mongo.close()

    report = {
        "database": settings.mongodb_db_name,
        "chroma_before": chroma_before,
        "chroma_after": chroma_after,
        "results": results,
    }
    if args.report_path:
        args.report_path.parent.mkdir(parents=True, exist_ok=True)
        args.report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Saved seed report: {args.report_path}")
    print(f"CHROMA INTEGRITY: before={chroma_before} after={chroma_after}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Seed idempotent OpsIQ educational demo incidents."
    )
    parser.add_argument("--run-live-ai", action="store_true")
    parser.add_argument("--report-path", type=Path, default=None)
    asyncio.run(_run(parser.parse_args()))


if __name__ == "__main__":
    main()
