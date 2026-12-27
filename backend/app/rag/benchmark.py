"""Reusable golden SAP retrieval benchmark evaluator (read-only, no LLM calls).

Delegates retrieval exclusively to `KnowledgeRetriever.search` so metrics always
measure the exact production retrieval algorithm, thresholds, and exact-match boosts.

NOTE: This is strictly a retrieval-only benchmark. Answerability, safety refusals,
disambiguation phrasing, and caveat adherence by Gemini are NOT tested here.
"""

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.rag.retriever import KnowledgeRetriever
from app.schemas.knowledge import KBSearchHit, KBSearchResponse, SAPModule

DEFAULT_K_VALUES: tuple[int, ...] = (3, 5, 10)

ExpectedBehaviorClass = Literal[
    "REJECT_INSUFFICIENT_EVIDENCE",
    "RETRIEVE_WITH_CAVEAT",
    "RETRIEVE_CONTEXT_WITH_ACTION_RESTRICTION",
    "REQUEST_CLARIFICATION",
    "OUT_OF_SCOPE",
]


class ExpectedEvidenceItem(BaseModel):
    """Single distinct scenario-level evidence item expected for a positive case."""

    evidence_id: str = Field(..., min_length=3)
    doc_id: str | None = None
    source: str | None = None
    scenario_keywords: list[str] = Field(default_factory=list)
    description: str = ""


class BenchmarkCase(BaseModel):
    """Single golden SAP retrieval evaluation case."""

    case_id: str = Field(..., min_length=3)
    case_type: Literal["positive", "negative", "ambiguous"]
    query_form: str
    question: str = Field(..., min_length=3)
    expected_module: SAPModule
    expected_modules: list[SAPModule] = Field(default_factory=list)
    module_filter: SAPModule | None = None
    expected_doc_ids: list[str] = Field(default_factory=list)
    expected_sources: list[str] = Field(default_factory=list)
    expected_scenario_keywords: list[str] = Field(default_factory=list)
    expected_evidence_items: list[ExpectedEvidenceItem] = Field(default_factory=list)
    expected_error_codes: list[str] = Field(default_factory=list)
    expected_t_codes: list[str] = Field(default_factory=list)
    unsupported_error_codes: list[str] = Field(default_factory=list)
    excluded_t_codes: list[str] = Field(default_factory=list)
    sufficient_evidence: bool
    expected_behavior: str
    behavior_class: ExpectedBehaviorClass | None = None
    why_it_matters: str

    def accepted_modules(self) -> set[str]:
        if self.expected_modules:
            return {m.value.upper() for m in self.expected_modules}
        return {self.expected_module.value.upper()}


class GoldenDataset(BaseModel):
    """Versioned collection of golden SAP retrieval cases."""

    dataset_version: str
    description: str
    kb_snapshot: dict[str, Any] = Field(default_factory=dict)
    cases: list[BenchmarkCase] = Field(..., min_length=1)


class CaseEvaluation(BaseModel):
    """Detailed per-case evaluation output."""

    case_id: str
    case_type: Literal["positive", "negative", "ambiguous"]
    query_form: str
    expected_module: str
    accepted_modules: list[str] = Field(default_factory=list)
    module_filter: str | None = None
    question: str
    sufficient_evidence: bool
    expected_behavior: str
    behavior_class: ExpectedBehaviorClass | None = None
    below_threshold: bool
    predicted_insufficient: bool
    total_hits: int
    top_hit_score: float | None = None
    top_hit_module: str | None = None
    top_hit_doc_id: str | None = None
    top_hit_title: str | None = None
    top_hit_section: str | None = None
    first_relevant_rank: int | None = None
    expected_evidence_count: int = 0
    hit_rate_at_k: dict[int, float] = Field(default_factory=dict)
    recall_at_k: dict[int, float] = Field(default_factory=dict)
    precision_at_k: dict[int, float] = Field(default_factory=dict)
    returned_precision_at_k: dict[int, float] = Field(default_factory=dict)
    reciprocal_rank: float = 0.0
    module_match: bool = False
    error_code_hit_at_k: dict[int, bool] = Field(default_factory=dict)
    behavior_check_passed: bool | None = None
    unsupported_code_exact_match_found: bool = False
    excluded_t_code_in_active_metadata: bool = False
    caveat_found_in_top_3: bool = False
    false_positive: bool = False
    missing_evidence_ids: list[str] = Field(default_factory=list)
    missing_expected_doc_ids: list[str] = Field(default_factory=list)
    unexpected_doc_ids: list[str] = Field(default_factory=list)
    hit_summaries: list[dict[str, Any]] = Field(default_factory=list)


def load_golden_dataset(path: Path) -> GoldenDataset:
    """Load and validate a golden dataset JSON file."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    dataset = GoldenDataset.model_validate(payload)
    ids = [case.case_id for case in dataset.cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Golden dataset contains duplicate case_id values.")
    for case in dataset.cases:
        if case.case_type in ("negative", "ambiguous") and case.behavior_class is None:
            raise ValueError(
                f"Non-positive case '{case.case_id}' is missing explicit behavior_class."
            )
    return dataset


def _normalize_compact(text: str) -> str:
    return re.sub(r"[\s\-/_`]+", "", text.upper())


def _hit_matches_evidence_item(hit: KBSearchHit, item: ExpectedEvidenceItem) -> bool:
    doc_match = True
    if item.doc_id or item.source:
        doc_match = bool(item.doc_id and hit.doc_id == item.doc_id)
        if not doc_match and item.source:
            norm_title = _normalize_compact(hit.title)
            doc_match = _normalize_compact(Path(item.source).stem) in norm_title
    if not doc_match:
        return False
    if item.scenario_keywords:
        haystack = f"{hit.section_title or ''}\n{hit.text}".lower()
        return any(kw.lower() in haystack for kw in item.scenario_keywords)
    return True


def is_hit_relevant(hit: KBSearchHit, case: BenchmarkCase) -> bool:
    """Determine whether a single retrieved chunk is relevant to a benchmark case.

    When `expected_evidence_items` are defined, a hit is relevant iff it satisfies
    at least one distinct scenario-level evidence item. Otherwise, falls back to
    source + scenario-keyword matching (never document-only when keywords exist).
    """
    if case.expected_evidence_items:
        return any(_hit_matches_evidence_item(hit, item) for item in case.expected_evidence_items)

    if case.expected_doc_ids or case.expected_sources:
        doc_match = hit.doc_id in case.expected_doc_ids
        if not doc_match and case.expected_sources:
            norm_title = _normalize_compact(hit.title)
            doc_match = any(
                _normalize_compact(Path(src).stem) in norm_title
                for src in case.expected_sources
            )
        if not doc_match:
            return False

    if case.expected_scenario_keywords:
        haystack = f"{hit.section_title or ''}\n{hit.text}".lower()
        return any(kw.lower() in haystack for kw in case.expected_scenario_keywords)

    return bool(case.expected_doc_ids or case.expected_sources)


def _hit_contains_error_code(hit: KBSearchHit, codes: list[str]) -> bool:
    if not codes:
        return False
    norm_targets = {_normalize_compact(c) for c in codes}
    meta_codes = {_normalize_compact(c) for c in (hit.matched_error_codes + hit.error_codes)}
    if norm_targets & meta_codes:
        return True
    compact_text = _normalize_compact(hit.text)
    return any(code in compact_text for code in norm_targets)


def _caveat_keywords_present(hits: list[KBSearchHit], keywords: list[str], top_n: int = 3) -> bool:
    if not keywords:
        return False
    for hit in hits[:top_n]:
        haystack = f"{hit.section_title or ''}\n{hit.text}".lower()
        if any(kw.lower() in haystack for kw in keywords):
            return True
    return False


def evaluate_case(
    case: BenchmarkCase,
    response: KBSearchResponse,
    *,
    k_values: tuple[int, ...] = DEFAULT_K_VALUES,
) -> CaseEvaluation:
    """Evaluate a single `KBSearchResponse` returned by `KnowledgeRetriever.search`."""
    hits = response.hits
    predicted_insufficient = response.below_threshold or not hits
    max_k = max(k_values)

    relevance_flags = [is_hit_relevant(h, case) for h in hits]
    first_rel_rank = next((idx + 1 for idx, flag in enumerate(relevance_flags) if flag), None)
    mrr = round(1.0 / first_rel_rank, 4) if first_rel_rank is not None else 0.0

    hit_rate_at_k: dict[int, float] = {}
    recall_at_k: dict[int, float] = {}
    precision_at_k: dict[int, float] = {}
    returned_precision_at_k: dict[int, float] = {}
    error_code_hit_at_k: dict[int, bool] = {}

    evidence_items = case.expected_evidence_items
    missing_evidence_ids: list[str] = []

    for k in k_values:
        window = hits[:k]
        window_rel = relevance_flags[:k]
        rel_count = sum(1 for f in window_rel if f)

        if case.case_type == "positive":
            # HitRate@K: binary indicator of >= 1 relevant hit in top K.
            hit_rate_at_k[k] = 1.0 if rel_count > 0 else 0.0
            # Recall@K: fraction of distinct expected evidence items covered in top K.
            if evidence_items:
                covered = sum(
                    1
                    for item in evidence_items
                    if any(_hit_matches_evidence_item(h, item) for h in window)
                )
                recall_at_k[k] = round(covered / len(evidence_items), 4)
            else:
                recall_at_k[k] = hit_rate_at_k[k]
            # Precision@K: fixed denominator K (missing positions count as non-relevant).
            precision_at_k[k] = round(rel_count / k, 4)
            # ReturnedPrecision@K: distinct metric measuring precision among returned hits only.
            returned_precision_at_k[k] = round(rel_count / len(window), 4) if window else 0.0
        else:
            hit_rate_at_k[k] = 0.0
            recall_at_k[k] = 0.0
            precision_at_k[k] = 0.0
            returned_precision_at_k[k] = 0.0

        if case.expected_error_codes:
            error_code_hit_at_k[k] = any(
                _hit_contains_error_code(h, case.expected_error_codes) for h in window
            )

    if case.case_type == "positive" and evidence_items:
        top_window = hits[:max_k]
        missing_evidence_ids = [
            item.evidence_id
            for item in evidence_items
            if not any(_hit_matches_evidence_item(h, item) for h in top_window)
        ]

    top_hit = hits[0] if hits else None
    accepted = case.accepted_modules()
    module_match = bool(top_hit and top_hit.module.upper() in accepted)

    # Non-positive behavior-specific retrieval evaluation (strictly retrieval-only).
    unsupported_exact_found = bool(
        case.unsupported_error_codes
        and any(_hit_contains_error_code(h, case.unsupported_error_codes) for h in hits)
    )
    excluded_norm = {_normalize_compact(tc) for tc in case.excluded_t_codes}
    excluded_in_active_meta = bool(
        excluded_norm
        and any(
            excluded_norm & {_normalize_compact(t) for t in (h.matched_t_codes + h.t_codes)}
            for h in hits
        )
    )
    caveat_found = _caveat_keywords_present(hits, case.expected_scenario_keywords, top_n=3)

    behavior_passed: bool | None = None
    false_positive = False
    if case.case_type in ("negative", "ambiguous"):
        bc = case.behavior_class
        if bc == "REJECT_INSUFFICIENT_EVIDENCE":
            behavior_passed = predicted_insufficient
            false_positive = not predicted_insufficient
        elif bc == "OUT_OF_SCOPE":
            # Pass if rejected below threshold OR surfaced explicit out-of-scope caveat
            # without exposing excluded T-code as active metadata.
            behavior_passed = (predicted_insufficient or caveat_found) and (
                not excluded_in_active_meta
            )
            false_positive = not behavior_passed
        elif bc == "RETRIEVE_WITH_CAVEAT":
            behavior_passed = (not predicted_insufficient) and caveat_found
            false_positive = (not predicted_insufficient) and (not caveat_found)
        elif bc == "RETRIEVE_CONTEXT_WITH_ACTION_RESTRICTION":
            # Retrieval-only: context retrieved AND excluded non-read-only T-code absent
            # from active metadata. LLM refusal is explicitly NOT tested here.
            behavior_passed = (not predicted_insufficient) and (not excluded_in_active_meta)
            false_positive = not behavior_passed
        elif bc == "REQUEST_CLARIFICATION":
            behavior_passed = (not predicted_insufficient) and caveat_found
            false_positive = (not predicted_insufficient) and (not caveat_found)

    returned_doc_ids = {h.doc_id for h in hits}
    expected_doc_set = set(case.expected_doc_ids)
    missing_docs = (
        sorted(expected_doc_set - returned_doc_ids) if case.case_type == "positive" else []
    )
    unexpected_docs = (
        sorted(returned_doc_ids - expected_doc_set)
        if case.case_type == "positive" and expected_doc_set
        else []
    )

    hit_summaries = [
        {
            "rank": idx + 1,
            "chunk_id": h.chunk_id,
            "doc_id": h.doc_id,
            "title": h.title,
            "module": h.module,
            "section_title": h.section_title,
            "semantic_score": h.semantic_score,
            "exact_match_boost": h.exact_match_boost,
            "final_score": h.final_score,
            "matched_error_codes": h.matched_error_codes,
            "matched_t_codes": h.matched_t_codes,
            "matched_idoc_statuses": h.matched_idoc_statuses,
            "relevant": relevance_flags[idx],
        }
        for idx, h in enumerate(hits[:5])
    ]

    return CaseEvaluation(
        case_id=case.case_id,
        case_type=case.case_type,
        query_form=case.query_form,
        expected_module=case.expected_module.value,
        accepted_modules=sorted(accepted),
        module_filter=case.module_filter.value if case.module_filter else None,
        question=case.question,
        sufficient_evidence=case.sufficient_evidence,
        expected_behavior=case.expected_behavior,
        behavior_class=case.behavior_class,
        below_threshold=response.below_threshold,
        predicted_insufficient=predicted_insufficient,
        total_hits=len(hits),
        top_hit_score=top_hit.final_score if top_hit else None,
        top_hit_module=top_hit.module if top_hit else None,
        top_hit_doc_id=top_hit.doc_id if top_hit else None,
        top_hit_title=top_hit.title if top_hit else None,
        top_hit_section=top_hit.section_title if top_hit else None,
        first_relevant_rank=first_rel_rank,
        expected_evidence_count=len(evidence_items),
        hit_rate_at_k=hit_rate_at_k,
        recall_at_k=recall_at_k,
        precision_at_k=precision_at_k,
        returned_precision_at_k=returned_precision_at_k,
        reciprocal_rank=mrr,
        module_match=module_match,
        error_code_hit_at_k=error_code_hit_at_k,
        behavior_check_passed=behavior_passed,
        unsupported_code_exact_match_found=unsupported_exact_found,
        excluded_t_code_in_active_metadata=excluded_in_active_meta,
        caveat_found_in_top_3=caveat_found,
        false_positive=false_positive,
        missing_evidence_ids=missing_evidence_ids,
        missing_expected_doc_ids=missing_docs,
        unexpected_doc_ids=unexpected_docs,
        hit_summaries=hit_summaries,
    )


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def aggregate_metrics(
    evaluations: list[CaseEvaluation],
    *,
    k_values: tuple[int, ...] = DEFAULT_K_VALUES,
) -> dict[str, Any]:
    """Compute overall, positive, behavior-class, and per-module benchmark metrics."""
    positives = [e for e in evaluations if e.case_type == "positive"]
    non_positives = [e for e in evaluations if e.case_type in ("negative", "ambiguous")]

    def _summarize_positive(group: list[CaseEvaluation]) -> dict[str, Any]:
        with_codes = [e for e in group if e.error_code_hit_at_k]
        return {
            "count": len(group),
            "hit_rate_at_k": {
                str(k): _mean([e.hit_rate_at_k[k] for e in group]) for k in k_values
            },
            "recall_at_k": {str(k): _mean([e.recall_at_k[k] for e in group]) for k in k_values},
            "precision_at_k": {
                str(k): _mean([e.precision_at_k[k] for e in group]) for k in k_values
            },
            "returned_precision_at_k": {
                str(k): _mean([e.returned_precision_at_k[k] for e in group]) for k in k_values
            },
            "mrr": _mean([e.reciprocal_rank for e in group]),
            "expected_module_accuracy": _mean([1.0 if e.module_match else 0.0 for e in group]),
            "exact_error_code_accuracy_at_k": {
                str(k): _mean([1.0 if e.error_code_hit_at_k.get(k) else 0.0 for e in with_codes])
                for k in k_values
            },
            "error_code_case_count": len(with_codes),
        }

    # Separate retrieval-only behavior buckets for non-positive cases.
    by_behavior: dict[str, dict[str, Any]] = {}
    behavior_buckets: dict[str, list[CaseEvaluation]] = defaultdict(list)
    for ev in non_positives:
        if ev.behavior_class:
            behavior_buckets[ev.behavior_class].append(ev)

    for bc in sorted(behavior_buckets):
        items = behavior_buckets[bc]
        passed = sum(1 for e in items if e.behavior_check_passed)
        by_behavior[bc] = {
            "count": len(items),
            "passed": passed,
            "pass_rate": _mean([1.0 if e.behavior_check_passed else 0.0 for e in items]),
            "false_positives": sum(1 for e in items if e.false_positive),
            "case_ids": [e.case_id for e in items],
        }

    unsupported_code_cases = [
        e for e in non_positives if e.case_id in ("NEG-06", "NEG-13")
    ]

    by_module: dict[str, dict[str, Any]] = {}
    mod_buckets: dict[str, list[CaseEvaluation]] = defaultdict(list)
    for ev in evaluations:
        mod_buckets[ev.expected_module].append(ev)

    for mod in sorted(mod_buckets):
        bucket = mod_buckets[mod]
        mod_pos = [e for e in bucket if e.case_type == "positive"]
        mod_neg = [e for e in bucket if e.case_type in ("negative", "ambiguous")]
        by_module[mod] = {
            "total_cases": len(bucket),
            "positive_cases": len(mod_pos),
            "negative_or_ambiguous_cases": len(mod_neg),
            "positive_metrics": _summarize_positive(mod_pos) if mod_pos else None,
            "non_positive_behavior_pass_rate": (
                _mean([1.0 if e.behavior_check_passed else 0.0 for e in mod_neg])
                if mod_neg
                else None
            ),
        }

    return {
        "overall": {
            "total_cases": len(evaluations),
            "positive_cases": len(positives),
            "negative_or_ambiguous_cases": len(non_positives),
            "non_positive_behavior_pass_rate": _mean(
                [1.0 if e.behavior_check_passed else 0.0 for e in non_positives]
            ),
            "positive_error_code_cases": len([e for e in positives if e.error_code_hit_at_k]),
            "llm_end_to_end_tested": False,
        },
        "positive": _summarize_positive(positives),
        "negative_and_ambiguous": {
            "count": len(non_positives),
            "by_behavior_class": by_behavior,
            "insufficient_evidence_rejection": by_behavior.get("REJECT_INSUFFICIENT_EVIDENCE"),
            "out_of_scope_handling": by_behavior.get("OUT_OF_SCOPE"),
            "caveat_preservation": by_behavior.get("RETRIEVE_WITH_CAVEAT"),
            "context_with_action_restriction": by_behavior.get(
                "RETRIEVE_CONTEXT_WITH_ACTION_RESTRICTION"
            ),
            "clarification_context": by_behavior.get("REQUEST_CLARIFICATION"),
            "unsupported_explicit_error_code_handling": {
                "count": len(unsupported_code_cases),
                "rejected_below_threshold": sum(
                    1 for e in unsupported_code_cases if e.predicted_insufficient
                ),
                "zero_exact_code_match": sum(
                    1 for e in unsupported_code_cases if not e.unsupported_code_exact_match_found
                ),
                "case_ids": [e.case_id for e in unsupported_code_cases],
            },
            "false_positive_count": sum(1 for e in non_positives if e.false_positive),
            "false_positive_rate": _mean([1.0 if e.false_positive else 0.0 for e in non_positives]),
        },
        "by_module": by_module,
    }


def run_benchmark(
    dataset: GoldenDataset,
    retriever: KnowledgeRetriever,
    *,
    k_values: tuple[int, ...] = DEFAULT_K_VALUES,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute golden benchmark against a live or fixture `KnowledgeRetriever`."""
    max_k = max(k_values)
    evaluations: list[CaseEvaluation] = []

    for case in dataset.cases:
        response = retriever.search(
            case.question,
            module=case.module_filter,
            top_k=max_k,
            include_below_threshold=False,
        )
        evaluations.append(evaluate_case(case, response, k_values=k_values))

    metrics = aggregate_metrics(evaluations, k_values=k_values)
    return {
        "dataset_version": dataset.dataset_version,
        "dataset_description": dataset.description,
        "executed_at_utc": datetime.now(UTC).isoformat(),
        "k_values": list(k_values),
        "runtime_metadata": metadata or {},
        "evaluation_scope": (
            "Retrieval-only benchmark against ChromaDB + ONNX all-MiniLM-L6-v2. "
            "Gemini answerability, refusal phrasing, and caveat adherence are NOT tested here."
        ),
        "relevance_rules": {
            "hit_rate_at_k": "Fraction of positive cases with >= 1 relevant chunk in top K.",
            "recall_at_k": (
                "Mean fraction of distinct expected_evidence_items covered by >= 1 chunk in top K."
            ),
            "precision_at_k": (
                "Mean (# relevant chunks in top K) / K (missing positions count as non-relevant)."
            ),
            "returned_precision_at_k": (
                "Mean (# relevant chunks in top K) / len(returned_top_k_hits), 0.0 if empty."
            ),
            "mrr": "Mean 1/rank of the first relevant chunk (0.0 if none retrieved).",
            "evidence_item_rule": (
                "Matches item.doc_id/source AND >= 1 item.scenario_keywords in section_title/text."
            ),
        },
        "metrics": metrics,
        "cases": [ev.model_dump() for ev in evaluations],
    }


def render_markdown_report(result: dict[str, Any]) -> str:
    """Render a concise human-readable Markdown report from benchmark JSON output."""
    m = result["metrics"]
    pos = m["positive"]
    neg = m["negative_and_ambiguous"]
    ov = m["overall"]
    meta = result.get("runtime_metadata", {})

    lines = [
        "# OpsIQ Golden SAP Retrieval Benchmark Report",
        "",
        f"- **Dataset version:** `{result['dataset_version']}`",
        f"- **Executed at (UTC):** `{result['executed_at_utc']}`",
        f"- **Embedding model:** `{meta.get('embedding_model', 'unknown')}`",
        f"- **Min relevance threshold:** `{meta.get('min_relevance_score', 'unknown')}`",
        f"- **Active ChromaDB chunks:** `{meta.get('active_chunks', 'unknown')}`",
        f"- **MongoDB KB documents / incidents / messages:** "
        f"`{meta.get('kb_documents', 'n/a')} / {meta.get('incidents', 'n/a')} / "
        f"{meta.get('messages', 'n/a')}`",
        "- **Scope:** Retrieval-only (Gemini answerability/refusal NOT tested end-to-end)",
        "",
        "## Overall Summary",
        "",
        f"- Total cases: **{ov['total_cases']}** "
        f"(Positive: **{ov['positive_cases']}**, Negative/Ambiguous: "
        f"**{ov['negative_or_ambiguous_cases']}**)",
        f"- Non-positive retrieval-behavior pass rate: "
        f"**{ov['non_positive_behavior_pass_rate'] * 100:.1f}%** "
        f"(False positives: **{neg['false_positive_count']} / {neg['count']}**)",
        "",
        "## Positive Retrieval Cases",
        "",
        "| Metric | K=3 | K=5 | K=10 |",
        "| :--- | :---: | :---: | :---: |",
        f"| HitRate@K | {pos['hit_rate_at_k'].get('3', 0)*100:.1f}% | "
        f"{pos['hit_rate_at_k'].get('5', 0)*100:.1f}% | "
        f"{pos['hit_rate_at_k'].get('10', 0)*100:.1f}% |",
        f"| Recall@K (evidence-item) | {pos['recall_at_k'].get('3', 0)*100:.1f}% | "
        f"{pos['recall_at_k'].get('5', 0)*100:.1f}% | {pos['recall_at_k'].get('10', 0)*100:.1f}% |",
        f"| Precision@K (denom=K) | {pos['precision_at_k'].get('3', 0)*100:.1f}% | "
        f"{pos['precision_at_k'].get('5', 0)*100:.1f}% | "
        f"{pos['precision_at_k'].get('10', 0)*100:.1f}% |",
        f"| ReturnedPrecision@K | {pos['returned_precision_at_k'].get('3', 0)*100:.1f}% | "
        f"{pos['returned_precision_at_k'].get('5', 0)*100:.1f}% | "
        f"{pos['returned_precision_at_k'].get('10', 0)*100:.1f}% |",
        f"| Exact Error-Code Accuracy@K | "
        f"{pos['exact_error_code_accuracy_at_k'].get('3', 0)*100:.1f}% | "
        f"{pos['exact_error_code_accuracy_at_k'].get('5', 0)*100:.1f}% | "
        f"{pos['exact_error_code_accuracy_at_k'].get('10', 0)*100:.1f}% |",
        "",
        f"- **MRR:** `{pos['mrr']:.4f}`",
        f"- **Expected Module Accuracy (top-1):** `{pos['expected_module_accuracy']*100:.1f}%`",
        "",
        "## Negative & Ambiguous Cases by Expected Behavior (Retrieval-Only)",
        "",
        "| Behavior Class | Cases | Passed | Pass Rate | False Positives |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for bc, binfo in neg["by_behavior_class"].items():
        lines.append(
            f"| `{bc}` | {binfo['count']} | {binfo['passed']} | "
            f"{binfo['pass_rate']*100:.1f}% | {binfo['false_positives']} |"
        )

    ue = neg["unsupported_explicit_error_code_handling"]
    lines.extend(
        [
            "",
            f"- **Unsupported explicit error codes** ({', '.join(ue['case_ids'])}): "
            f"rejected below threshold = **{ue['rejected_below_threshold']} / {ue['count']}**, "
            f"zero exact code match = **{ue['zero_exact_code_match']} / {ue['count']}**",
            "",
            "## Per-Module Breakdown",
            "",
            "| Module | Total | Pos | Neg/Amb | HitRate@3 | Recall@3 | P@3 | MRR | Mod Acc |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for mod, info in m["by_module"].items():
        pm = info["positive_metrics"]
        if pm:
            lines.append(
                f"| {mod} | {info['total_cases']} | {info['positive_cases']} | "
                f"{info['negative_or_ambiguous_cases']} | "
                f"{pm['hit_rate_at_k'].get('3', 0)*100:.1f}% | "
                f"{pm['recall_at_k'].get('3', 0)*100:.1f}% | "
                f"{pm['precision_at_k'].get('3', 0)*100:.1f}% | "
                f"{pm['mrr']:.3f} | {pm['expected_module_accuracy']*100:.1f}% |"
            )
        else:
            lines.append(
                f"| {mod} | {info['total_cases']} | 0 | "
                f"{info['negative_or_ambiguous_cases']} | n/a | n/a | n/a | n/a | n/a |"
            )

    failures = [
        c
        for c in result["cases"]
        if (
            c["case_type"] == "positive"
            and (
                c["hit_rate_at_k"].get(3, 0) < 1.0
                or c["recall_at_k"].get(10, 0) < 1.0
                or not c["module_match"]
            )
        )
        or c["false_positive"]
    ]
    lines.extend(["", f"## Remaining False Positives & Missed Evidence ({len(failures)})", ""])
    if not failures:
        lines.append("None.")
    else:
        for fc in failures:
            lines.append(
                f"- **`{fc['case_id']}`** ({fc['case_type']} / "
                f"{fc.get('behavior_class') or fc['query_form']}): "
                f"top=`{fc['top_hit_module']}` score=`{fc['top_hit_score']}` "
                f"recall@10=`{fc['recall_at_k'].get(10)}` "
                f"missing_ev=`{fc['missing_evidence_ids']}` "
                f"fp=`{fc['false_positive']}` — {fc['question']}"
            )
    return "\n".join(lines) + "\n"
