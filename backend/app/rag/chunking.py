"""SAP-aware scenario- and token-aware chunking with per-chunk metadata extraction."""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.loaders import LoadedPage
from app.schemas.knowledge import ParsedSAPTokens
from app.services.sap_parser import extract_sap_tokens

logger = logging.getLogger(__name__)

# Matches ONNXMiniLM_L6_V2.max_tokens() == 256, keeping a safety cushion for special tokens.
DEFAULT_TARGET_MAX_TOKENS = 240
HARD_MAX_EMBEDDING_TOKENS = 256


@lru_cache(maxsize=1)
def _load_onnx_tokenizer() -> object | None:
    """Load an independent unpadded, untruncated copy of the cached ONNX MiniLM tokenizer."""
    try:
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
        from tokenizers import Tokenizer

        tok_path = (
            Path(ONNXMiniLM_L6_V2.DOWNLOAD_PATH)
            / ONNXMiniLM_L6_V2.EXTRACTED_FOLDER_NAME
            / "tokenizer.json"
        )
        if not tok_path.exists():
            ONNXMiniLM_L6_V2()._download_model_if_not_exists()
        if not tok_path.exists():
            return None
        tokenizer = Tokenizer.from_file(str(tok_path))
        tokenizer.no_padding()
        tokenizer.no_truncation()
        return tokenizer
    except Exception as exc:  # pragma: no cover - defensive fallback for offline minimal envs
        logger.warning(
            "ONNX tokenizer unavailable for chunk sizing (%s); using char estimate.",
            exc,
        )
        return None


def count_embedding_tokens(text: str) -> int:
    """Return unpadded token count (including [CLS]/[SEP]) matching ONNX all-MiniLM-L6-v2."""
    if not text:
        return 0
    tokenizer = _load_onnx_tokenizer()
    if tokenizer is not None:
        return len(tokenizer.encode(text).ids)  # type: ignore[attr-defined]
    # Conservative fallback (~2.8 chars/token) if cached tokenizer file is unavailable.
    return max(1, (len(text) + 2) // 3 + 2)

_HEADING_RE = re.compile(r"^\s{0,3}(#{1,4})\s+(.+?)\s*$", re.MULTILINE)
_H2_SPLIT_RE = re.compile(r"(?m)(?=^##\s+)")
_H3_SPLIT_RE = re.compile(r"(?m)(?=^###\s+)")
_TRAILING_HR_RE = re.compile(r"(?:\n\s*---\s*)+$")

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
    module: str | None = None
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


def _extract_heading_line(block: str) -> str | None:
    lines = block.lstrip().splitlines()
    if lines and lines[0].startswith(("## ", "### ")):
        return lines[0].strip()
    return None


def _strip_heading_hashes(heading: str) -> str:
    return heading.lstrip("#").strip()


def _fits_budget(
    text: str,
    *,
    chunk_size: int,
    max_tokens: int | None,
    token_counter: Callable[[str], int],
) -> bool:
    if len(text) > chunk_size:
        return False
    if max_tokens is not None and token_counter(text) > max_tokens:
        return False
    return True


def _split_by_tokens(
    body: str,
    *,
    parent_heading: str | None,
    max_tokens: int,
    token_counter: Callable[[str], int],
    max_chars: int | None = None,
) -> list[str]:
    """Split a block along paragraph/line/sentence/word boundaries within max_tokens."""
    prefix = (
        f"{parent_heading}\n\n"
        if parent_heading and not body.startswith(parent_heading)
        else ""
    )
    full = f"{prefix}{body}".strip()
    if token_counter(full) <= max_tokens and (max_chars is None or len(full) <= max_chars):
        return [full]

    def _fits(candidate: str) -> bool:
        return token_counter(candidate) <= max_tokens and (
            max_chars is None or len(candidate) <= max_chars
        )

    # Split progressively: paragraphs -> lines -> sentences -> words.
    units = [p.strip() for p in re.split(r"\n{2,}", body) if p.strip()]
    if len(units) == 1:
        units = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if len(units) == 1:
        units = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]

    # Further break any single unit that alone exceeds budget.
    expanded: list[str] = []
    prefix_tokens = token_counter(prefix) if prefix else 0
    unit_budget = max(32, max_tokens - prefix_tokens)
    for unit in units:
        trial_full = f"{prefix}{unit}".strip()
        if _fits(trial_full):
            expanded.append(unit)
            continue
        sub_units = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", unit) if s.strip()]
        if len(sub_units) > 1:
            for sub in sub_units:
                sub_full = f"{prefix}{sub}".strip()
                if _fits(sub_full):
                    expanded.append(sub)
                else:
                    words = sub.split()
                    cur: list[str] = []
                    for w in words:
                        trial = " ".join([*cur, w])
                        if cur and token_counter(trial) > unit_budget:
                            expanded.append(" ".join(cur))
                            cur = [w]
                        else:
                            cur.append(w)
                    if cur:
                        expanded.append(" ".join(cur))
        else:
            words = unit.split()
            cur = []
            for w in words:
                trial = " ".join([*cur, w])
                if cur and token_counter(trial) > unit_budget:
                    expanded.append(" ".join(cur))
                    cur = [w]
                else:
                    cur.append(w)
            if cur:
                expanded.append(" ".join(cur))

    # Merge short heading/lead-in lines ending with ":" onto the next unit so they never orphan.
    grouped: list[str] = []
    idx = 0
    while idx < len(expanded):
        item = expanded[idx]
        if (
            idx + 1 < len(expanded)
            and len(item) <= 100
            and (item.endswith(":") or item.endswith(":**") or item.startswith("### "))
        ):
            merged = f"{item}\n{expanded[idx + 1]}"
            merged_full = f"{prefix}{merged}".strip()
            if _fits(merged_full):
                grouped.append(merged)
                idx += 2
                continue
        grouped.append(item)
        idx += 1

    pieces: list[str] = []
    current_parts: list[str] = []
    for unit in grouped:
        candidate_body = "\n".join([*current_parts, unit])
        candidate_full = f"{prefix}{candidate_body}".strip()
        exceeds_tokens = token_counter(candidate_full) > max_tokens
        exceeds_chars = max_chars is not None and len(candidate_full) > max_chars
        if current_parts and (exceeds_tokens or exceeds_chars):
            pieces.append(f"{prefix}" + "\n".join(current_parts).strip())
            current_parts = [unit]
        else:
            current_parts.append(unit)

    if current_parts:
        pieces.append(f"{prefix}" + "\n".join(current_parts).strip())

    return [p.strip() for p in pieces if p.strip()]


def _split_long_block(
    body: str,
    *,
    parent_heading: str | None,
    chunk_size: int,
    chunk_overlap: int,
    max_tokens: int | None,
    token_counter: Callable[[str], int],
) -> list[str]:
    """Split an oversized block while keeping parent heading and obeying char + token budgets."""
    cleaned_body = _TRAILING_HR_RE.sub("", body).strip()
    if not cleaned_body:
        return []

    prefix = f"{parent_heading}\n\n" if parent_heading else ""
    if parent_heading and cleaned_body.startswith(parent_heading):
        prefix = ""

    combined = f"{prefix}{cleaned_body}".strip()
    if _fits_budget(
        combined,
        chunk_size=chunk_size,
        max_tokens=max_tokens,
        token_counter=token_counter,
    ):
        return [combined]

    # When token budgeting is enabled, split directly along semantic/token boundaries
    # to avoid double-splitting artifacts (e.g., tiny trailing orphan lines).
    if max_tokens is not None:
        return _split_by_tokens(
            cleaned_body,
            parent_heading=parent_heading if prefix else None,
            max_tokens=max_tokens,
            token_counter=token_counter,
            max_chars=chunk_size,
        )

    available = chunk_size - len(prefix)
    if prefix and available < 160:
        available = max(120, chunk_size // 2)
    effective_overlap = min(chunk_overlap, max(0, available // 3))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=available,
        chunk_overlap=effective_overlap,
        separators=SAP_SEPARATORS,
        keep_separator=True,
        length_function=len,
    )
    raw_pieces: list[str] = []
    for part in splitter.split_text(cleaned_body):
        part_clean = _TRAILING_HR_RE.sub("", part).strip()
        if not part_clean:
            continue
        if prefix and not part_clean.startswith(parent_heading or ""):
            raw_pieces.append(f"{prefix}{part_clean}".strip())
        else:
            raw_pieces.append(part_clean)
    return raw_pieces


def _flush_packed_subsections(
    output: list[tuple[str, str | None]],
    packed_buffer: list[str],
    packed_headings: list[str],
    *,
    section_heading: str | None,
    section_label: str | None,
    fallback_title: str | None,
) -> None:
    """Emit accumulated subsections under their parent heading and clear buffers."""
    if not packed_buffer:
        return
    joined = "\n\n".join(packed_buffer)
    chunk_text = f"{section_heading}\n\n{joined}".strip() if section_heading else joined.strip()
    title_parts = [p for p in [section_label] if p]
    if packed_headings:
        first_sub = packed_headings[0]
        if len(packed_headings) > 1:
            title_parts.append(f"{first_sub} (+{len(packed_headings) - 1})")
        else:
            title_parts.append(first_sub)
    title = " — ".join(title_parts)[:160] if title_parts else fallback_title
    output.append((chunk_text, title))
    packed_buffer.clear()
    packed_headings.clear()


def _scenario_aware_split(
    text: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
    fallback_title: str | None,
    max_tokens: int | None,
    token_counter: Callable[[str], int],
) -> list[tuple[str, str | None]]:
    """Split Markdown on `## ` scenario boundaries, packing `### ` blocks cohesively.

    Returns list of `(chunk_text, section_title)` tuples. Never merges content from
    two distinct `## ` sections into the same chunk, repeats the parent `## ` heading
    on continuation chunks, and enforces `max_tokens` so chunks stay within the
    embedding model's input window.
    """
    sections = [s for s in _H2_SPLIT_RE.split(text) if s.strip()]
    has_h2 = any(s.lstrip().startswith("## ") for s in sections)

    if not has_h2:
        # Plain text, CSV row, JSON, PDF page, or H1-only Markdown.
        out: list[tuple[str, str | None]] = []
        current_title = fallback_title
        for piece in _split_long_block(
            text,
            parent_heading=None,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            max_tokens=max_tokens,
            token_counter=token_counter,
        ):
            cleaned = _TRAILING_HR_RE.sub("", piece).strip()
            if not cleaned:
                continue
            current_title = _detect_section_title(cleaned, current_title)
            out.append((cleaned, current_title))
        return out

    output: list[tuple[str, str | None]] = []
    for raw_section in sections:
        section = _TRAILING_HR_RE.sub("", raw_section).strip()
        if not section:
            continue

        section_heading = _extract_heading_line(section)
        section_label = (
            _strip_heading_hashes(section_heading)
            if section_heading
            else _detect_section_title(section, fallback_title)
        )

        # Keep a complete section intact whenever it fits both char and token budgets.
        if _fits_budget(
            section,
            chunk_size=chunk_size,
            max_tokens=max_tokens,
            token_counter=token_counter,
        ):
            output.append((section, (section_label or "")[:160] or None))
            continue

        # Otherwise split strictly inside this ## section along ### boundaries.
        sub_blocks = [b.strip() for b in _H3_SPLIT_RE.split(section) if b.strip()]
        if section_heading and sub_blocks and sub_blocks[0].strip() == section_heading:
            sub_blocks = sub_blocks[1:]
        elif section_heading and sub_blocks and sub_blocks[0].startswith(section_heading):
            remainder = sub_blocks[0][len(section_heading) :].strip()
            sub_blocks = ([remainder] if remainder else []) + sub_blocks[1:]

        packed_buffer: list[str] = []
        packed_headings: list[str] = []

        for sub in sub_blocks:
            sub_clean = _TRAILING_HR_RE.sub("", sub).strip()
            if not sub_clean:
                continue
            sub_heading = _extract_heading_line(sub_clean)
            sub_label = _strip_heading_hashes(sub_heading) if sub_heading else None

            single_candidate = (
                f"{section_heading}\n\n{sub_clean}".strip() if section_heading else sub_clean
            )
            if not _fits_budget(
                single_candidate,
                chunk_size=chunk_size,
                max_tokens=max_tokens,
                token_counter=token_counter,
            ):
                _flush_packed_subsections(
                    output,
                    packed_buffer,
                    packed_headings,
                    section_heading=section_heading,
                    section_label=section_label,
                    fallback_title=fallback_title,
                )
                sub_pieces = _split_long_block(
                    sub_clean,
                    parent_heading=section_heading,
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap,
                    max_tokens=max_tokens,
                    token_counter=token_counter,
                )
                for piece in sub_pieces:
                    title_parts = [p for p in [section_label, sub_label] if p]
                    title = " — ".join(title_parts)[:160] if title_parts else fallback_title
                    output.append((piece, title))
                continue

            if packed_buffer:
                projected_body = "\n\n".join([*packed_buffer, sub_clean])
                projected_text = (
                    f"{section_heading}\n\n{projected_body}".strip()
                    if section_heading
                    else projected_body
                )
                if not _fits_budget(
                    projected_text,
                    chunk_size=chunk_size,
                    max_tokens=max_tokens,
                    token_counter=token_counter,
                ):
                    _flush_packed_subsections(
                        output,
                        packed_buffer,
                        packed_headings,
                        section_heading=section_heading,
                        section_label=section_label,
                        fallback_title=fallback_title,
                    )

            packed_buffer.append(sub_clean)
            if sub_label:
                packed_headings.append(sub_label)

        _flush_packed_subsections(
            output,
            packed_buffer,
            packed_headings,
            section_heading=section_heading,
            section_label=section_label,
            fallback_title=fallback_title,
        )

    return output


def chunk_pages(
    pages: list[LoadedPage],
    *,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
    document_title: str | None = None,
    max_tokens: int | None = DEFAULT_TARGET_MAX_TOKENS,
    token_counter: Callable[[str], int] | None = None,
) -> ChunkingResult:
    """Split loaded pages into scenario- and token-aware SAP chunks with rich metadata."""
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be strictly less than chunk_size.")
    if max_tokens is not None and max_tokens > HARD_MAX_EMBEDDING_TOKENS:
        raise ValueError(
            f"max_tokens ({max_tokens}) cannot exceed embedding model limit "
            f"({HARD_MAX_EMBEDDING_TOKENS})."
        )
    if max_tokens is not None and max_tokens < 64:
        raise ValueError("max_tokens must be at least 64.")

    counter = token_counter or count_embedding_tokens
    chunks: list[DocumentChunk] = []
    all_errors: set[str] = set()
    all_msgs: set[str] = set()
    all_tcodes: set[str] = set()
    all_dumps: set[str] = set()
    all_idocs: set[str] = set()

    current_section = document_title
    chunk_index = 0

    for page in pages:
        raw_page_module = page.extra_metadata.get("module")
        page_module = (
            str(raw_page_module).strip().upper()
            if isinstance(raw_page_module, str) and raw_page_module.strip()
            else None
        )

        split_items = _scenario_aware_split(
            page.text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            fallback_title=current_section,
            max_tokens=max_tokens,
            token_counter=counter,
        )
        for cleaned, section_title in split_items:
            if not cleaned:
                continue

            current_section = section_title or _detect_section_title(cleaned, current_section)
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
                    module=page_module,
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
