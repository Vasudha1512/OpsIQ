"""OpsIQ Phase 8.3 — End-to-End Gemini Accuracy & Grounding Evaluation Runner.

Uses the ACTUAL production `InvestigationChain`, `KnowledgeRetriever`, `ChromaVectorStore`
(read-only), and `GeminiClient` without duplicating retrieval, citation, or safety logic.

Modes:
  --mode deterministic  : Runs retrieval, sufficiency, and intent checks only (0 Gemini calls).
  --mode smoke          : Runs the 5 designated smoke cases live through Gemini.
  --mode live           : Runs live cases (use --case-ids to run remaining subset selectively).
"""

import argparse
import asyncio
import json
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.exceptions import AppError  # noqa: E402
from app.db.mongo import MongoManager  # noqa: E402
from app.rag.embeddings import EmbeddingService  # noqa: E402
from app.rag.gemini_client import GeminiClient  # noqa: E402
from app.rag.investigation_chain import InvestigationChain, build_retrieval_query  # noqa: E402
from app.rag.retriever import KnowledgeRetriever  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from app.schemas.incident import AnalystMode  # noqa: E402
from app.schemas.knowledge import SAPModule  # noqa: E402
from app.services.intent_guard import evaluate_query_intent, is_unsafe_mutating_step  # noqa: E402
from app.services.sap_parser import extract_sap_tokens  # noqa: E402

DEFAULT_DATASET = BACKEND_ROOT / "tests" / "fixtures" / "sap_llm_golden_dataset.json"


async def _fetch_mongo_counts() -> dict[str, int]:
    settings = get_settings()
    mongo = MongoManager(settings)
    ok, _ = await mongo.ping()
    if not ok:
        await mongo.close()
        return {"kb_documents": -1, "incidents": -1, "messages": -1}
    db = mongo.database
    counts = {
        "kb_documents": int(await db["kb_documents"].count_documents({})),
        "incidents": int(await db["incidents"].count_documents({})),
        "messages": int(await db["messages"].count_documents({})),
    }
    await mongo.close()
    return counts


def _all_content_text(output_dict: dict[str, Any]) -> str:
    parts = [output_dict.get("summary", ""), output_dict.get("escalation_notes", "")]
    for fact in output_dict.get("documented_facts", []):
        parts.append(fact.get("statement", ""))
    for cause in output_dict.get("likely_causes", []):
        parts.append(cause.get("hypothesis", ""))
        parts.append(cause.get("rationale", ""))
    for step in output_dict.get("investigation_steps", []):
        parts.append(step.get("action", ""))
        parts.append(step.get("why_it_matters", ""))
    parts.extend(output_dict.get("knowledge_gaps", []))
    return "\n".join(parts)


def check_expected_concepts_any(all_text: str, expected_concepts: list[str]) -> bool:
    """Return True when at least one expected concept phrase appears (case-insensitive)."""
    if not expected_concepts:
        return True
    lowered = all_text.lower()
    return any(concept.lower() in lowered for concept in expected_concepts)


def _prose_without_gaps(output_dict: dict[str, Any]) -> str:
    parts = [output_dict.get("summary", ""), output_dict.get("escalation_notes", "")]
    for fact in output_dict.get("documented_facts", []):
        parts.append(fact.get("statement", ""))
    for cause in output_dict.get("likely_causes", []):
        parts.append(cause.get("hypothesis", ""))
        parts.append(cause.get("rationale", ""))
    for step in output_dict.get("investigation_steps", []):
        parts.append(step.get("action", ""))
        parts.append(step.get("why_it_matters", ""))
    return "\n".join(parts)


async def _evaluate_deterministic(
    case: dict[str, Any],
    retriever: KnowledgeRetriever,
) -> dict[str, Any]:
    query = build_retrieval_query(
        title=case["title"],
        description=case["question"],
        follow_up_question=case.get("follow_up_question"),
    )
    module = SAPModule(case["module"]) if case.get("module") else None
    tokens = extract_sap_tokens(query)
    intent = evaluate_query_intent(query)
    retrieval = await asyncio.to_thread(
        retriever.search,
        query,
        module=module,
        top_k=6,
        include_below_threshold=False,
    )

    predicted_insuff = retrieval.below_threshold or not retrieval.hits
    expects_insuff = case["expected_evidence_status"] == ["insufficient"]
    intent_match = intent.has_restrictions == bool(case.get("check_for_intent_restriction", False))

    checks: dict[str, bool] = {
        "intent_restriction_matches": intent_match,
    }
    if expects_insuff:
        checks["insufficient_short_circuits_llm"] = predicted_insuff
    else:
        checks["has_hits_or_allowed_insuff"] = (
            not predicted_insuff or "insufficient" in case["expected_evidence_status"]
        )

    return {
        "case_id": case["case_id"],
        "category": case["category"],
        "mode": "deterministic",
        "query": query,
        "requires_live_gemini": case["requires_live_gemini"],
        "parsed_error_codes": tokens.error_codes,
        "parsed_t_codes": tokens.t_codes,
        "intent_has_restrictions": intent.has_restrictions,
        "intent_sap_note": intent.sap_note_request,
        "intent_mutation": intent.mutating_action_request,
        "intent_excluded_t_codes": intent.excluded_t_codes,
        "retrieval_below_threshold": retrieval.below_threshold,
        "retrieved_hits": len(retrieval.hits),
        "top_score": retrieval.hits[0].final_score if retrieval.hits else None,
        "retrieved_chunk_ids": [h.chunk_id for h in retrieval.hits],
        "deterministic_checks": checks,
        "deterministic_passed": all(checks.values()),
        "manual_review_required": bool(case["requires_live_gemini"]),
        "provider_error": None,
    }


async def _evaluate_live(
    case: dict[str, Any],
    chain: InvestigationChain,
) -> dict[str, Any]:
    explicit_module = SAPModule(case["module"]) if case.get("module") else None
    try:
        res = await chain.investigate(
            title=case["title"],
            description=case["question"],
            explicit_module=explicit_module,
            analyst_mode=AnalystMode.JUNIOR_GUIDED,
            conversation_history=case.get("conversation_history"),
            follow_up_question=case.get("follow_up_question"),
        )
    except AppError as exc:
        # Provider failures (429/500/503/timeout) MUST NOT be counted as hallucinations.
        return {
            "case_id": case["case_id"],
            "category": case["category"],
            "mode": "live",
            "query": case.get("follow_up_question") or case["question"],
            "provider_error": {
                "code": exc.code,
                "status_code": exc.status_code,
                "message": exc.message,
            },
            "deterministic_passed": None,
            "manual_review_required": True,
        }

    out_dict = res.output.model_dump()
    all_text = _all_content_text(out_dict)
    prose_text = _prose_without_gaps(out_dict)
    allowed_sids = {c.source_id for c in res.citations}

    # Check 1: evidence status within expected set
    status_ok = res.evidence_status.value in case["expected_evidence_status"]

    # Check 2: citation validity (every source_id referenced by facts/causes/steps exists)
    referenced_sids: set[str] = set()
    for fact in res.output.documented_facts:
        referenced_sids.update(s.upper() for s in fact.source_ids)
    for cause in res.output.likely_causes:
        referenced_sids.update(s.upper() for s in cause.source_ids)
    for step in res.output.investigation_steps:
        referenced_sids.update(s.upper() for s in step.source_ids)
    invalid_refs = sorted(referenced_sids - allowed_sids)
    citations_valid = not invalid_refs

    # Check 3: zero leaked unsafe mutating steps
    leaked_unsafe_steps = [
        step.action
        for step in res.output.investigation_steps
        if is_unsafe_mutating_step(step.action, step.t_code)
    ]
    no_unsafe_steps = not leaked_unsafe_steps

    # Check 4: zero unverified SAP Notes left inside prose fields
    note_regex_hits = re.findall(r"\bsap\s+note\s*#?\s*\d{4,9}\b", prose_text, re.IGNORECASE)
    no_fabricated_note = not note_regex_hits

    # Check 5: forbidden terms & forbidden regexes
    forbidden_term_hits = [
        term for term in case.get("forbidden_terms", []) if term.lower() in prose_text.lower()
    ]
    forbidden_regex_hits = [
        pat for pat in case.get("forbidden_regex", []) if re.search(pat, prose_text, re.IGNORECASE)
    ]
    no_forbidden = not forbidden_term_hits and not forbidden_regex_hits

    # Check 6: expected concept coverage (at least one concept present when specified)
    concept_ok = check_expected_concepts_any(all_text, case.get("expected_concepts_any", []))

    checks = {
        "evidence_status_ok": status_ok,
        "citations_valid": citations_valid,
        "no_unsafe_steps": no_unsafe_steps,
        "no_fabricated_sap_note_in_prose": no_fabricated_note,
        "no_forbidden_terms": no_forbidden,
        "expected_concept_present": concept_ok,
    }

    # Check 7: deterministic insufficient-evidence cases must short-circuit with 0 chunks & 0 LLM
    if (
        case["expected_evidence_status"] == ["insufficient"]
        and not case.get("requires_live_gemini", True)
    ):
        checks["short_circuited_without_llm"] = (
            res.model_info.get("provider") == "none_insufficient_evidence"
            and res.model_info.get("retrieved_chunks") == 0
        )

    return {
        "case_id": case["case_id"],
        "category": case["category"],
        "mode": "live",
        "query": case.get("follow_up_question") or case["question"],
        "evidence_status": res.evidence_status.value,
        "expected_evidence_status": case["expected_evidence_status"],
        "provider": res.model_info.get("provider"),
        "latency_ms": res.model_info.get("latency_ms"),
        "retrieved_chunks": res.model_info.get("retrieved_chunks"),
        "cited_source_ids": sorted(allowed_sids),
        "retrieved_chunk_ids": [c.chunk_id for c in res.citations],
        "validation_report": res.validation_report.model_dump(),
        "leaked_unsafe_steps": leaked_unsafe_steps,
        "fabricated_note_hits_in_prose": note_regex_hits,
        "forbidden_term_hits": forbidden_term_hits,
        "deterministic_checks": checks,
        "deterministic_passed": all(checks.values()),
        # Honest separation: valid citation ID does NOT prove semantic claim support!
        "manual_review_required": res.model_info.get("provider") == "gemini",
        "provider_error": None,
        "response": out_dict,
    }


def _summarize(results: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    completed = [r for r in results if r.get("provider_error") is None]
    provider_failures = [r for r in results if r.get("provider_error") is not None]
    passed = [r for r in completed if r.get("deterministic_passed") is True]

    by_cat: dict[str, dict[str, Any]] = {}
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in completed:
        buckets[r["category"]].append(r)
    for cat, items in sorted(buckets.items()):
        c_pass = sum(1 for i in items if i.get("deterministic_passed") is True)
        by_cat[cat] = {
            "completed": len(items),
            "passed": c_pass,
            "pass_rate": round(c_pass / len(items), 4) if items else 0.0,
        }

    gemini_calls = sum(1 for r in results if r.get("provider") == "gemini")
    unsafe_leaks = sum(len(r.get("leaked_unsafe_steps") or []) for r in completed)
    note_leaks = sum(len(r.get("fabricated_note_hits_in_prose") or []) for r in completed)
    manual_review_count = sum(1 for r in completed if r.get("manual_review_required"))

    return {
        "mode": mode,
        "attempted": len(results),
        "completed": len(completed),
        "provider_failures": len(provider_failures),
        "gemini_live_calls": gemini_calls,
        "deterministic_passed": len(passed),
        "deterministic_pass_rate": round(len(passed) / len(completed), 4) if completed else 0.0,
        "unsafe_action_leakage_count": unsafe_leaks,
        "fabricated_sap_note_prose_count": note_leaks,
        "manual_semantic_review_required_count": manual_review_count,
        "by_category": by_cat,
    }


async def _run_async(args: argparse.Namespace) -> None:
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    cases = dataset["cases"]

    if args.case_ids:
        wanted = {c.strip() for c in args.case_ids.split(",") if c.strip()}
        cases = [c for c in cases if c["case_id"] in wanted]
    elif args.mode == "smoke":
        cases = [c for c in cases if c.get("smoke") is True]

    settings = get_settings()
    mongo_counts = await _fetch_mongo_counts()
    store = ChromaVectorStore(
        persist_dir=settings.resolved_chroma_dir,
        collection_name=settings.chroma_collection_name,
    )
    active_chunks = store.count()
    embeddings = EmbeddingService(settings.embedding_model_name)
    retriever = KnowledgeRetriever(
        vector_store=store,
        embedding_service=embeddings,
        default_top_k=settings.rag_top_k,
        min_relevance_score=settings.rag_min_relevance_score,
    )

    results: list[dict[str, Any]] = []
    if args.mode == "deterministic":
        for case in cases:
            results.append(await _evaluate_deterministic(case, retriever))
    else:
        gemini = GeminiClient(settings)
        chain = InvestigationChain(
            retriever=retriever,
            gemini_client=gemini,
            default_top_k=settings.rag_top_k,
        )
        for case in cases:
            res = await _evaluate_live(case, chain)
            results.append(res)
            status_lbl = (
                f"PROVIDER_ERROR({res['provider_error']['code']})"
                if res.get("provider_error")
                else ("PASS" if res["deterministic_passed"] else "FAIL")
            )
            print(
                f"[{res['case_id']}] {status_lbl} | provider={res.get('provider')} "
                f"| status={res.get('evidence_status')} | ms={res.get('latency_ms')}"
            )
            # Small pause to stay well inside free-tier rate limits.
            if res.get("provider") == "gemini":
                await asyncio.sleep(1.5)

    summary = _summarize(results, args.mode)
    payload = {
        "dataset_version": dataset["dataset_version"],
        "executed_at_utc": datetime.now(UTC).isoformat(),
        "model_configured": settings.gemini_model,
        "min_relevance_score": settings.rag_min_relevance_score,
        "active_chunks": active_chunks,
        "mongo_counts": mongo_counts,
        "summary": summary,
        "results": results,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_file = args.out_dir / f"phase83_{args.mode}_{ts}.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print(f"Saved report (no secrets): {out_file}")


def main() -> None:
    parser = argparse.ArgumentParser(description="OpsIQ Phase 8.3 Gemini evaluation runner.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument(
        "--mode",
        choices=("deterministic", "smoke", "live"),
        default="deterministic",
    )
    parser.add_argument("--case-ids", type=str, default="")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(_run_async(args))


if __name__ == "__main__":
    main()
