"""Semantic retrieval with deterministic exact-match boosting for SAP identifiers."""

import re
from decimal import Decimal

from app.rag.embeddings import EmbeddingService
from app.rag.vector_store import ChromaVectorStore, RawVectorHit, unpack_tokens
from app.schemas.knowledge import (
    KBSearchHit,
    KBSearchResponse,
    SAPModule,
)
from app.services.intent_guard import evaluate_query_intent
from app.services.sap_parser import classify_t_codes, extract_sap_tokens

ERROR_CODE_BOOST = 0.25
MAX_ERROR_CODE_BOOST = 0.35
TCODE_BOOST = 0.10
MAX_TCODE_BOOST = 0.15
# Applied strictly to terse, read-only single-T-code definition/display questions
# when a chunk contains a verified positive exact match for that T-code.
TCODE_DEFINITION_BOOST = 0.30
DUMP_OR_IDOC_BOOST = 0.15
CROSS_MODULE_DIVERSITY_MAX_GAP = 0.15

_TERSE_TCODE_DEF_RE = re.compile(
    r"^\s*(?:what\s+(?:does|is)|explain|describe|"
    r"how\s+do\s+i\s+(?:display|view|check|inspect|review|use))\b",
    re.IGNORECASE,
)


def is_terse_tcode_definition_query(
    query: str,
    *,
    parsed_t_codes: list[str],
    parsed_error_codes: list[str],
) -> bool:
    """True only for short, unrestricted, single-T-code definition/display questions."""
    if len(parsed_t_codes) != 1 or parsed_error_codes:
        return False
    if len(query.split()) > 12:
        return False
    if not _TERSE_TCODE_DEF_RE.search(query):
        return False
    return not evaluate_query_intent(query).has_restrictions


def _score_exact_matches(
    hit: RawVectorHit,
    *,
    query_error_codes: set[str],
    query_t_codes: set[str],
    query_dump_names: set[str],
    query_idoc_statuses: set[str],
    is_terse_definition: bool = False,
) -> tuple[float, list[str], list[str], list[str], list[str]]:
    """Compute transparent exact-match boost using metadata and normalized text."""
    chunk_errors = set(unpack_tokens(hit.metadata.get("error_codes")))
    chunk_tcodes = set(unpack_tokens(hit.metadata.get("t_codes")))
    chunk_dumps = set(unpack_tokens(hit.metadata.get("dump_names")))
    chunk_idocs = set(unpack_tokens(hit.metadata.get("idoc_statuses")))

    upper_text = hit.text.upper()
    compact_text = re.sub(r"[\s\-/]+", "", upper_text)

    chunk_active_text, chunk_excluded_only = classify_t_codes(hit.text)

    matched_errors = sorted(
        code
        for code in query_error_codes
        if code in chunk_errors or code in compact_text
    )
    # Match T-codes only from positive metadata or positive/neutral text context.
    # Never boost or report a T-code whose only appearance in the chunk is inside
    # an explicit Out of Scope / Safety Boundary (non-read-only) exclusion clause.
    matched_tcodes = sorted(
        code
        for code in query_t_codes
        if (code in chunk_tcodes or code in chunk_active_text)
        and code not in chunk_excluded_only
    )
    matched_dumps = sorted(
        name for name in query_dump_names if name in chunk_dumps or name in upper_text
    )
    matched_idocs = sorted(
        code
        for code in query_idoc_statuses
        if code in chunk_idocs or re.search(rf"\bstatus\s*{re.escape(code)}\b", upper_text)
    )

    boost = 0.0
    if matched_errors:
        boost += min(MAX_ERROR_CODE_BOOST, len(matched_errors) * ERROR_CODE_BOOST)
    if matched_tcodes:
        if is_terse_definition:
            boost += TCODE_DEFINITION_BOOST
        else:
            boost += min(MAX_TCODE_BOOST, len(matched_tcodes) * TCODE_BOOST)
    if matched_dumps or matched_idocs:
        boost += DUMP_OR_IDOC_BOOST

    return round(boost, 4), matched_errors, matched_tcodes, matched_dumps, matched_idocs


class KnowledgeRetriever:
    """Retrieves ranked SAP knowledge chunks from ChromaDB."""

    def __init__(
        self,
        *,
        vector_store: ChromaVectorStore,
        embedding_service: EmbeddingService,
        default_top_k: int = 6,
        min_relevance_score: float = 0.35,
    ) -> None:
        self._vector_store = vector_store
        self._embedding_service = embedding_service
        self._default_top_k = default_top_k
        self._min_relevance_score = min_relevance_score

    def search(
        self,
        query: str,
        *,
        module: SAPModule | None = None,
        top_k: int | None = None,
        include_below_threshold: bool = False,
    ) -> KBSearchResponse:
        """Run semantic search + exact-match SAP identifier boosting."""
        limit = top_k or self._default_top_k
        parsed = extract_sap_tokens(query)
        module_filter = module.value if module else None
        is_terse_def = is_terse_tcode_definition_query(
            query,
            parsed_t_codes=parsed.t_codes,
            parsed_error_codes=parsed.error_codes,
        )

        query_vector = self._embedding_service.embed_query(query)
        overfetch = max(limit * 3, 12)

        semantic_hits = self._vector_store.query(
            query_embedding=query_vector,
            top_k=overfetch,
            module_filter=module_filter,
        )

        # Merge exact-code candidates so exact SAP error codes (and terse T-code
        # definitions) never drop out of top-K before boosting.
        exact_tokens = list(
            dict.fromkeys(
                parsed.error_codes
                + parsed.message_ids
                + parsed.dump_names
                + (parsed.t_codes if is_terse_def else [])
            )
        )
        exact_candidates = self._vector_store.find_exact_code_candidates(
            tokens=exact_tokens,
            module_filter=module_filter,
        )

        merged: dict[str, RawVectorHit] = {hit.chunk_id: hit for hit in semantic_hits}
        for candidate in exact_candidates:
            if candidate.chunk_id not in merged:
                merged[candidate.chunk_id] = candidate

        query_errors = set(parsed.error_codes)
        query_tcodes = set(parsed.t_codes)
        query_dumps = set(parsed.dump_names)
        query_idocs = set(parsed.idoc_statuses)

        scored_hits: list[KBSearchHit] = []
        for raw_hit in merged.values():
            boost, m_err, m_tc, m_dump, m_idoc = _score_exact_matches(
                raw_hit,
                query_error_codes=query_errors,
                query_t_codes=query_tcodes,
                query_dump_names=query_dumps,
                query_idoc_statuses=query_idocs,
                is_terse_definition=is_terse_def,
            )
            final_score = round(min(1.0, raw_hit.semantic_score + boost), 4)
            page_raw = raw_hit.metadata.get("page_number", -1)
            page_number = int(page_raw) if isinstance(page_raw, int) and page_raw >= 1 else None
            section_raw = raw_hit.metadata.get("section_title") or None

            scored_hits.append(
                KBSearchHit(
                    chunk_id=raw_hit.chunk_id,
                    doc_id=str(raw_hit.metadata.get("doc_id", "")),
                    title=str(raw_hit.metadata.get("title", "")),
                    module=str(raw_hit.metadata.get("module", SAPModule.GENERAL.value)),
                    doc_type=str(raw_hit.metadata.get("doc_type", "reference")),
                    source_type=str(raw_hit.metadata.get("source_type", "uploaded")),
                    is_sample_material=bool(raw_hit.metadata.get("is_sample_material", False)),
                    chunk_index=int(raw_hit.metadata.get("chunk_index", 0)),
                    page_number=page_number,
                    section_title=str(section_raw) if section_raw else None,
                    text=raw_hit.text,
                    semantic_score=raw_hit.semantic_score,
                    exact_match_boost=boost,
                    final_score=final_score,
                    matched_error_codes=m_err,
                    matched_t_codes=m_tc,
                    matched_dump_names=m_dump,
                    matched_idoc_statuses=m_idoc,
                    error_codes=unpack_tokens(raw_hit.metadata.get("error_codes")),
                    t_codes=unpack_tokens(raw_hit.metadata.get("t_codes")),
                )
            )

        scored_hits.sort(
            key=lambda h: (-h.final_score, -h.exact_match_boost, -h.semantic_score, h.chunk_id)
        )
        top_hits = scored_hits[:limit]

        # Bounded cross-module diversity: when an unfiltered query names >=2 SAP
        # identifiers and all top-K slots belong to one module, swap only the tail
        # slot if a close, above-threshold, exact-matched chunk from another module
        # was pushed just outside top-K (never displaces ranks 1..K-1).
        if (
            module_filter is None
            and limit >= 4
            and len(top_hits) == limit
            and len(scored_hits) > limit
            and (len(query_errors) + len(query_tcodes)) >= 2
            and len({h.module for h in top_hits}) == 1
        ):
            primary_module = top_hits[0].module
            tail_score = top_hits[-1].final_score
            max_gap = Decimal(str(CROSS_MODULE_DIVERSITY_MAX_GAP))
            for candidate in scored_hits[limit:]:
                if candidate.final_score < self._min_relevance_score:
                    break
                score_gap = Decimal(str(tail_score)) - Decimal(str(candidate.final_score))
                if score_gap > max_gap:
                    break
                has_exact = bool(
                    candidate.matched_error_codes
                    or candidate.matched_t_codes
                    or candidate.matched_dump_names
                    or candidate.matched_idoc_statuses
                )
                if candidate.module != primary_module and has_exact:
                    top_hits = [*top_hits[:-1], candidate]
                    break

        below_threshold = not top_hits or top_hits[0].final_score < self._min_relevance_score
        if not include_below_threshold:
            top_hits = [hit for hit in top_hits if hit.final_score >= self._min_relevance_score]
            if not top_hits:
                below_threshold = True

        # Unsupported explicit error-code gate:
        # When the query explicitly names SAP message code(s) and NONE of them have
        # an exact match in any retained chunk, mark below_threshold=True so generic
        # semantic similarity cannot masquerade as confirmation of an undocumented code.
        if query_errors and not below_threshold:
            has_any_exact_error = any(
                bool(hit.matched_error_codes)
                or bool(query_errors & set(hit.error_codes))
                or any(
                    code in re.sub(r"[\s\-/]+", "", hit.text.upper())
                    for code in query_errors
                )
                for hit in top_hits
            )
            if not has_any_exact_error:
                below_threshold = True

        return KBSearchResponse(
            query=query,
            parsed_query=parsed,
            module_filter=module,
            total_hits=len(top_hits),
            min_relevance_score=self._min_relevance_score,
            below_threshold=below_threshold,
            hits=top_hits,
        )
