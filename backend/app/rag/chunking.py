"""SAP-aware recursive chunking with per-chunk metadata extraction."""

import re
from dataclasses import dataclass, field

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.loaders import LoadedPage
from app.schemas.knowledge import ParsedSAPTokens
from app.services.sap_parser import extract_sap_tokens

_HEADING_RE = re.compile(r"^\s{0,3}(#{1,4})\s+(.+?)\s*$", re.MULTILINE)

SAP_SEPARATORS: list[str] = [
    "\n## ",
    "\n### ",
    "\n#### ",
    "\n---\n",
    "\n\n",
    "\n",
    ". ",
    " ",
    "",
]


@dataclass(slots=True)
class DocumentChunk:
    """Chunk produced by the SAP-aware splitter with preserved provenance metadata."""

    chunk_index: int
    text: str
    page_number: int | None
    section_title: str | None
    error_codes: list[str] = field(default_factory=list)
    message_ids: list[str] = field(default_factory=list)
    t_codes: list[str] = field(default_factory=list)
    dump_names: list[str] = field(default_factory=list)
    idoc_statuses: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ChunkingResult:
    chunks: list[DocumentChunk]
    aggregated_tokens: ParsedSAPTokens


def _detect_section_title(text: str, fallback: str | None) -> str | None:
    match = _HEADING_RE.search(text)
    if match:
        return match.group(2).strip()[:160]
    first_line = text.splitlines()[0].strip() if text.splitlines() else ""
    if first_line.startswith(("## ", "### ", "#### ")):
        return first_line.lstrip("#").strip()[:160]
    return fallback


def chunk_pages(
    pages: list[LoadedPage],
    *,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
    document_title: str | None = None,
) -> ChunkingResult:
    """Split loaded pages into overlapping SAP-aware chunks with rich metadata."""
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be strictly less than chunk_size.")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=SAP_SEPARATORS,
        keep_separator=True,
        length_function=len,
    )

    chunks: list[DocumentChunk] = []
    all_errors: set[str] = set()
    all_msgs: set[str] = set()
    all_tcodes: set[str] = set()
    all_dumps: set[str] = set()
    all_idocs: set[str] = set()

    current_section = document_title
    chunk_index = 0

    for page in pages:
        raw_splits = splitter.split_text(page.text)
        for split_text in raw_splits:
            cleaned = split_text.strip()
            if not cleaned:
                continue

            current_section = _detect_section_title(cleaned, current_section)
            tokens = extract_sap_tokens(cleaned)

            all_errors.update(tokens.error_codes)
            all_msgs.update(tokens.message_ids)
            all_tcodes.update(tokens.t_codes)
            all_dumps.update(tokens.dump_names)
            all_idocs.update(tokens.idoc_statuses)

            chunks.append(
                DocumentChunk(
                    chunk_index=chunk_index,
                    text=cleaned,
                    page_number=page.page_number,
                    section_title=current_section,
                    error_codes=tokens.error_codes,
                    message_ids=tokens.message_ids,
                    t_codes=tokens.t_codes,
                    dump_names=tokens.dump_names,
                    idoc_statuses=tokens.idoc_statuses,
                )
            )
            chunk_index += 1

    # Infer document-level module across combined chunks + title
    combined_preview = "\n".join([document_title or ""] + [c.text[:500] for c in chunks[:10]])
    doc_tokens = extract_sap_tokens(combined_preview)

    aggregated = ParsedSAPTokens(
        error_codes=sorted(all_errors),
        message_ids=sorted(all_msgs),
        t_codes=sorted(all_tcodes),
        dump_names=sorted(all_dumps),
        idoc_statuses=sorted(all_idocs),
        inferred_module=doc_tokens.inferred_module,
    )
    return ChunkingResult(chunks=chunks, aggregated_tokens=aggregated)
