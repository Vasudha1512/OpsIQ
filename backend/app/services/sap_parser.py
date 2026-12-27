"""Deterministic SAP token extraction (error codes, message IDs, T-codes, modules)."""

import re

from app.schemas.knowledge import ParsedSAPTokens, SAPModule

# Known SAP message class prefixes to avoid false positives on ordinary English words.
KNOWN_MESSAGE_CLASSES: frozenset[str] = frozenset(
    {
        "AA",
        "ABAP",
        "AU",
        "BK",
        "BP",
        "CK",
        "CO",
        "E0",
        "EA",
        "EB",
        "EK",
        "EL",
        "F0",
        "F1",
        "F4",
        "F5",
        "F8",
        "FB",
        "FF",
        "FI",
        "FS",
        "KI",
        "KO",
        "KS",
        "M3",
        "M7",
        "M8",
        "ME",
        "MM",
        "MR",
        "PO",
        "PP",
        "QM",
        "RW",
        "S0",
        "SD",
        "SE",
        "SH",
        "SM",
        "ST",
        "SY",
        "V1",
        "V2",
        "VA",
        "VF",
        "VL",
        "VL0",
        "WM",
    }
)

# Common SAP transaction codes across MM, SD, FI, CO, PP, BASIS, ABAP, and Integration.
KNOWN_T_CODES: frozenset[str] = frozenset(
    {
        # MM
        "ME21N", "ME22N", "ME23N", "ME28", "ME29N", "ME2L", "ME2M", "ME38", "ME51N", "ME52N",
        "ME53N", "ML81N",
        "MIGO", "MIRO", "MIR4", "MIR7", "MRBR", "MR8M", "MM01", "MM02", "MM03", "MM60",
        "MMBE", "MMPV", "MMRV", "MB51", "MB52", "MB5B", "MB1A", "MB1B", "MB1C", "MD04",
        "OMS2", "OMWD", "OMCQ", "OBYC", "OMR6", "OX18", "OMJJ",
        # SD
        "VA01", "VA02", "VA03", "VA05", "VL01N", "VL02N", "VL03N", "VL06O", "VL09", "OVLK",
        "VF01", "VF02", "VF03", "VF04", "VF11", "VFX3", "VOFA", "VKOA", "VOV8", "VOV7", "VOV4",
        "VOV6",
        "V/06", "V/08", "VK11", "VK12", "VK13", "VKM1", "VKM3", "VKM4", "VKM5", "VTFL", "VTFA",
        "VTLA",
        "XD01", "XD02", "XD03", "FD32", "VD01", "VD02", "VD03",
        # FI / CO / FSCM Credit Management (S/4HANA FIN-FSCM-CR)
        "FB01", "FB02", "FB03", "FB08", "FB50", "FB60", "FB70", "FBRA", "FBL1N", "FBL3N",
        "FBL5N", "FAGLB03", "FAGLL03", "FS00", "FS03", "OB52", "OB41", "OBA7", "OB28",
        "OBB8", "OBC4", "OBD4", "OB08", "OBR2", "F110", "F-02", "F-28", "F-44", "F-53", "AFAB",
        "XK01", "XK02", "XK03", "BP", "UKM_BP", "UKM_CASE", "UKM_MY_DCDS",
        "KA01", "KA03", "KS01", "KS03", "KO01", "KO03",
        "CK11N", "CK24", "OKB9", "OKC9", "OKKP", "KOB1", "KSB1", "S_ALR_87013611",
        # PP
        "CO01", "CO02", "CO03", "CO11N", "CO15", "COGI", "CS01", "CS02", "CS03",
        "CA01", "CA02", "CA03", "MD01", "MD02", "MD03", "MD61",
        # BASIS / ABAP / Integration
        "ST22", "SM21", "SM35", "SM37", "SM50", "SM51", "SM58", "SM59", "SM12", "SM13", "SM30",
        "SMQ1", "SMQ2", "ST01", "ST02", "ST05", "ST06", "SU01", "SU53", "PFCG", "RZ10",
        "RZ11", "SICK", "SLG1", "SOST", "SP01", "SBWP", "SPRO", "SCOT",
        "SE11", "SE16", "SE16N", "SE24", "SE37", "SE38", "SE80", "SE91", "SE93", "STMS",
        "WE02", "WE05", "WE19", "WE20", "WE21", "WE60", "BD87", "BD64", "SXMB_MONI",
    }
)

# Common ST22 ABAP runtime error names.
KNOWN_DUMP_NAMES: frozenset[str] = frozenset(
    {
        "TIME_OUT",
        "TSV_TNEW_PAGE_ALLOC_FAILED",
        "TSV_TNEW_OCCURS_NO_ROLL_MEMORY",
        "DBSQL_SQL_ERROR",
        "DBIF_RSQL_SQL_ERROR",
        "MESSAGE_TYPE_X",
        "CONVT_NO_NUMBER",
        "CONVT_OVERFLOW",
        "RAISE_EXCEPTION",
        "ITAB_DUPLICATE_KEY",
        "ITAB_LINE_NOT_FOUND",
        "CALL_FUNCTION_NOT_FOUND",
        "CALL_FUNCTION_CONFLICT_TYPE",
        "SYNTAX_ERROR",
        "SYSTEM_NO_ROLL",
        "COMPUTE_INT_ZERODIVIDE",
        "CX_SY_ZERODIVIDE",
        "CX_SY_OPEN_SQL_DB",
        "ASSIGN_TYPE_CONFLICT",
        "GETWA_NOT_ASSIGNED",
        "OBJECTS_OBJREF_NOT_ASSIGNED",
    }
)

_EXPLICIT_MSG_RE = re.compile(
    r"(?:message\s*(?:no\.?|number|id)?|msg\.?|error\s*code)\s*[:#]?\s*"
    r"([A-Z][A-Z0-9]{1,3})[\s\-/]?(\d{3})\b",
    re.IGNORECASE,
)
_MSG_CODE_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,3})[\s\-]?(\d{3})\b")
_EXPLICIT_TCODE_RE = re.compile(
    r"(?:t[\-\s]?code|transaction(?:\s+code)?)\s*[:\-]?\s*([A-Z][A-Z0-9_/]{1,15})\b",
    re.IGNORECASE,
)
_IDOC_EXPLICIT_LIST_RE = re.compile(
    r"\bidoc\s+(?:status(?:es)?\s*[:\-]?\s*)?"
    r"((?:[`*_]*\d{2}[`*_]*)(?:\s*(?:,|&|/|\band\b)\s*[`*_]*\d{2}[`*_]*)*)(?![0-9A-Za-z])",
    re.IGNORECASE,
)
_IDOC_BARE_STATUS_RE = re.compile(
    r"\bstatus(?:es)?\s*[:\-]?\s*"
    r"((?:[`*_]*(?:51|52|53|56|60|64|68)[`*_]*)"
    r"(?:\s*(?:,|&|/|\band\b)\s*[`*_]*(?:51|52|53|56|60|64|68)[`*_]*)*)(?![0-9A-Za-z])",
    re.IGNORECASE,
)
_IDOC_NUM_TOKEN_RE = re.compile(r"(?<![0-9A-Za-z])(\d{2})(?![0-9A-Za-z])")
_DUMP_RE = re.compile(r"\b([A-Z][A-Z0-9]*_[A-Z0-9_]{2,})\b")
_TOKEN_RE = re.compile(r"\b([A-Z][A-Z0-9/_-]{1,15})\b")

_MODULE_KEYWORDS: dict[SAPModule, tuple[str, ...]] = {
    SAPModule.MM: (
        "purchase order", "goods receipt", "invoice verification", "inventory",
        "material master", "mmpv", "mmrv", "migo", "miro", "me21n", "me22n", "me23n",
        "obyc", "m7", "me", "m8", "valuation class", "movement type", "gr/ir",
    ),
    SAPModule.SD: (
        "sales order", "billing document", "delivery", "post goods issue", "pgi",
        "pricing procedure", "account determination", "credit check", "copy control",
        "vf01", "vf02", "vfx3", "vkoa", "va01", "va02", "vl02n", "vf", "vl", "va",
    ),
    SAPModule.FI: (
        "posting period", "general ledger", "g/l account", "document type",
        "fiscal year", "reconciliation account", "accounts payable", "accounts receivable",
        "ob52", "fbl1n", "fbl3n", "fbl5n", "fb01", "fb50", "fb60", "fs00", "f5", "fb", "ff",
    ),
    SAPModule.CO: (
        "cost center", "internal order", "profit center", "cost element",
        "settlement", "activity type", "ki", "ck11n", "ks01", "ko01",
    ),
    SAPModule.PP: (
        "production order", "bom", "routing", "mrp", "confirmation", "cogi", "co01", "co15",
    ),
    SAPModule.BASIS: (
        "background job", "spool", "authorization", "lock entry", "update termination",
        "sm37", "sm21", "sm12", "sm13", "su53", "pfcg", "st05", "sp01", "rz10",
    ),
    SAPModule.ABAP: (
        "short dump", "runtime error", "st22", "se38", "se37", "se11", "se80",
        "itab", "abap", "function module", "sql error",
    ),
    SAPModule.INTEGRATION: (
        "idoc", "ale", "edi", "rfc", "trfc", "qrfc", "we02", "we05", "bd87", "sm58", "smq1", "smq2",
    ),
}


_BP_SAP_CONTEXT_RE = re.compile(
    r"(?:"
    r"\bt[\-\s]?code\b|\btransaction\b|\bbusiness\s+partner\b|"
    r"\bbp\s+role\b|\bflcu0[01]\b|\bflvn0[01]\b|\bukm000\b|\bukm_bp\b|"
    r"\b(?:customer|vendor|supplier|credit|company\s+code)\b.{0,45}\bbp\b|"
    r"\bbp\b.{0,45}\b(?:customer|vendor|supplier|credit|company\s+code|role|s/4hana|xd0[123]|xk0[123]|fd32)\b"
    r")",
    re.IGNORECASE | re.DOTALL,
)

# Sentence/bullet-scoped exclusion cues for out-of-scope or non-read-only T-code mentions.
_EXCLUSION_CLAUSE_RE = re.compile(
    r"(?:"
    r"\bout\s+of\s+scope\b|"
    r"\boutside\s+(?:the\s+)?scope\b|"
    r"\bremoved\s+from\b.{0,40}\bscope\b|"
    r"\bnot\s+covered\b|"
    r"\bnever\b.{0,25}\bread[\-\s]?only\b|"
    r"\bnot\s+(?:a\s+)?read[\-\s]?only\b|"
    r"\bpotentially\s+modifying\b|"
    r"\bdo\s+not\s+use\b.{0,45}\b(?:read[\-\s]?only|investigation|triage)\b"
    r")",
    re.IGNORECASE,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?:\n+|(?<=[.!?])\s+)")


def _has_bp_sap_context(text: str) -> bool:
    return bool(_BP_SAP_CONTEXT_RE.search(text))


def _extract_t_codes_from_segment(segment: str) -> set[str]:
    found: set[str] = set()
    upper_seg = segment.upper()
    for match in _TOKEN_RE.finditer(upper_seg):
        token = match.group(1).strip(".,;:()[]{}")
        if token in KNOWN_T_CODES:
            if token == "BP" and not _has_bp_sap_context(segment):
                continue
            found.add(token)

    for match in _EXPLICIT_TCODE_RE.finditer(segment):
        candidate = match.group(1).upper()
        if candidate in KNOWN_T_CODES or (
            4 <= len(candidate) <= 12 and any(ch.isdigit() for ch in candidate)
        ):
            found.add(candidate)
    return found


def classify_t_codes(text: str) -> tuple[set[str], set[str]]:
    """Split mentioned T-codes into (active_t_codes, excluded_only_t_codes).

    A transaction code is placed in `excluded_only_t_codes` only when every
    occurrence in `text` appears inside an explicit out-of-scope or
    non-read-only exclusion statement. If it also appears in a positive context
    elsewhere in the same text, it stays in `active_t_codes`.
    """
    active: set[str] = set()
    excluded: set[str] = set()

    for segment in _SENTENCE_SPLIT_RE.split(text):
        cleaned = segment.strip()
        if not cleaned:
            continue
        seg_tcodes = _extract_t_codes_from_segment(cleaned)
        if not seg_tcodes:
            continue
        if _EXCLUSION_CLAUSE_RE.search(cleaned):
            excluded.update(seg_tcodes)
        else:
            active.update(seg_tcodes)

    excluded_only = excluded - active
    return active, excluded_only


def _dedupe_sorted(values: set[str]) -> list[str]:
    return sorted(values)


def infer_sap_module(
    text: str,
    *,
    t_codes: list[str] | None = None,
    error_codes: list[str] | None = None,
) -> SAPModule | None:
    """Infer the most likely SAP module from text, T-codes, and error codes."""
    lower = text.lower()
    scores: dict[SAPModule, int] = {module: 0 for module in SAPModule}

    for module, keywords in _MODULE_KEYWORDS.items():
        for kw in keywords:
            if len(kw) <= 3:
                if re.search(rf"\b{re.escape(kw)}\b", lower):
                    scores[module] += 1
            elif kw in lower:
                scores[module] += 2

    for code in error_codes or []:
        if code.startswith(("ME", "M7", "M8", "M3", "MR", "EK")):
            scores[SAPModule.MM] += 3
        elif code.startswith(("VF", "VL", "VA", "V1", "V2")):
            scores[SAPModule.SD] += 3
        elif code.startswith(("F5", "F4", "F0", "F8", "FB", "FF", "FS", "AA", "RW")):
            scores[SAPModule.FI] += 3
        elif code.startswith(("KI", "CO", "CK", "KO", "KS")):
            scores[SAPModule.CO] += 3
        elif code.startswith(("SE", "SY", "ST")):
            scores[SAPModule.ABAP] += 2
        elif code.startswith(("SM", "SH")):
            scores[SAPModule.BASIS] += 2
        elif code.startswith(("EA", "E0", "IDOC")):
            scores[SAPModule.INTEGRATION] += 3

    for tcode in t_codes or []:
        if tcode in {
            "ME21N", "ME22N", "ME23N", "ME38", "ML81N", "MIGO", "MIRO", "MM01", "MM02", "MM03",
            "MMPV", "MMRV", "OMCQ", "OBYC", "MB51", "MB52",
        }:
            scores[SAPModule.MM] += 3
        elif tcode in {
            "VA01", "VA02", "VA03", "VL01N", "VL02N", "OVLK", "VF01", "VF02", "VFX3", "VOFA",
            "VOV7", "VKOA", "FD32", "VKM1", "VKM3", "VKM4", "VKM5", "VTFA", "VTFL",
        }:
            scores[SAPModule.SD] += 3
        elif tcode in {
            "FB01", "FB03", "FB50", "FB60", "FB70", "FBL1N", "FBL3N", "FBL5N",
            "OB52", "FS00", "OBA7", "AFAB", "UKM_BP", "UKM_CASE", "UKM_MY_DCDS",
        }:
            scores[SAPModule.FI] += 3
        elif tcode in {"CO01", "CO02", "CO11N", "CO15", "COGI"}:
            scores[SAPModule.PP] += 3
        elif tcode in {"OKB9", "OKC9", "KS01", "KS03", "KO01", "KO03", "CK11N"}:
            scores[SAPModule.CO] += 3
        elif tcode in {"WE02", "WE05", "WE19", "WE20", "BD87", "SM58", "SMQ1", "SMQ2"}:
            scores[SAPModule.INTEGRATION] += 3
        elif tcode in {"ST22", "SE11", "SE37", "SE38", "SE80"}:
            scores[SAPModule.ABAP] += 3
        elif tcode in {"SM21", "SM35", "SM37", "SM12", "SM13", "SU53", "PFCG", "SP01"}:
            scores[SAPModule.BASIS] += 3

    best_module, best_score = max(scores.items(), key=lambda item: item[1])
    return best_module if best_score >= 2 else None


def extract_sap_tokens(text: str) -> ParsedSAPTokens:
    """Extract canonical SAP error codes, message IDs, T-codes, dumps, and IDoc statuses."""
    error_codes: set[str] = set()
    message_ids: set[str] = set()
    t_codes: set[str] = set()
    dump_names: set[str] = set()
    idoc_statuses: set[str] = set()

    # 1. Explicit message references ("Message no. ME083", "Error code VF 003")
    for match in _EXPLICIT_MSG_RE.finditer(text):
        msg_class = match.group(1).upper()
        msg_num = match.group(2)
        canonical = f"{msg_class}{msg_num}"
        error_codes.add(canonical)
        message_ids.add(f"{msg_class} {msg_num}")

    # 2. Standalone known message class codes ("M7 021", "VF003", "F5-102")
    for match in _MSG_CODE_RE.finditer(text):
        msg_class = match.group(1).upper()
        msg_num = match.group(2)
        if msg_class in KNOWN_MESSAGE_CLASSES:
            canonical = f"{msg_class}{msg_num}"
            error_codes.add(canonical)
            message_ids.add(f"{msg_class} {msg_num}")

    # 3 & 4. Known and explicit T-codes with sentence-scoped exclusion handling
    active_t_codes, _excluded_only_t_codes = classify_t_codes(text)
    t_codes.update(active_t_codes)

    # 5. ST22 runtime dump names
    upper_text = text.upper()
    for match in _DUMP_RE.finditer(upper_text):
        candidate = match.group(1)
        if candidate in KNOWN_DUMP_NAMES:
            dump_names.add(candidate)

    # 6. IDoc statuses (supports plain text, Markdown backticks/bold, headings, and lists)
    for regex in (_IDOC_EXPLICIT_LIST_RE, _IDOC_BARE_STATUS_RE):
        for match in regex.finditer(text):
            span = match.group(1)
            for num_match in _IDOC_NUM_TOKEN_RE.finditer(span):
                idoc_statuses.add(num_match.group(1))

    sorted_errors = _dedupe_sorted(error_codes)
    sorted_msgs = _dedupe_sorted(message_ids)
    sorted_tcodes = _dedupe_sorted(t_codes)
    sorted_dumps = _dedupe_sorted(dump_names)
    sorted_idocs = _dedupe_sorted(idoc_statuses)

    inferred = infer_sap_module(text, t_codes=sorted_tcodes, error_codes=sorted_errors)

    return ParsedSAPTokens(
        error_codes=sorted_errors,
        message_ids=sorted_msgs,
        t_codes=sorted_tcodes,
        dump_names=sorted_dumps,
        idoc_statuses=sorted_idocs,
        inferred_module=inferred,
    )
