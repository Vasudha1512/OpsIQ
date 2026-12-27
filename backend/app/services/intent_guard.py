"""Deterministic capability and safety intent checks for SAP investigation queries."""

import re
from dataclasses import dataclass, field

# T-codes explicitly excluded from OpsIQ's read-only investigation workflow.
EXCLUDED_WORKFLOW_T_CODES: dict[str, str] = {
    "OBYC": (
        "OBYC automatic account determination is outside the scope of the current OpsIQ "
        "sample runbooks and must be reviewed by authorized MM/FI configuration specialists."
    ),
    "WE19": (
        "WE19 is an IDoc editing/test tool (not read-only) and is excluded from read-only "
        "investigation steps. Use WE02/WE05 in display mode for safe triage."
    ),
}

_SAP_NOTE_REQUEST_RE = re.compile(
    r"\b(?:exact|official|specific|give\s+me|find|which|what\s+is|provide)\b.{0,40}"
    r"\bsap\s+note(?:\s+number)?\b"
    r"|\bsap\s+note\s*(?:number|#|no\.?)\b",
    re.IGNORECASE,
)

# High-precision patterns targeting mutating/execution requests while allowing
# read-only explanation/display questions (e.g., "What does OB52 do?", "Explain MIGO").
_MUTATING_ACTION_RE = re.compile(
    r"(?:"
    r"\blog\s+in(?:to)?\s+sap\b|"
    r"\bexecute\s+(?:t[\-\s]?code\s+|transaction\s+)?[A-Z0-9_/]{2,12}\b|"
    r"\b(?:run|use)\s+(?:t[\-\s]?code\s+|transaction\s+)?[A-Z0-9_/]{2,12}\s+to\s+"
    r"(?:cancel|post|open|close|modify|change|delete|reverse|reprocess|edit|resend)\b|"
    r"\b(?:open|close|modify|change|update)\s+(?:the\s+|an?\s+)?(?:sap\s+)?posting\s+period\b|"
    r"\b(?:change|modify|update)\s+(?:the\s+|t[\-\s]?code\s+)?(?:ob52|mmrv|me22n|fb08|we19)\b|"
    r"\b(?:post|cancel)\s+(?:a\s+|the\s+)?(?:goods\s+receipt|migo|miro|fb\d{2}|vf\d{2}|"
    r"accounting\s+document|document|po|purchase\s+order)\b|"
    r"\breverse\s+(?:a\s+|the\s+|an\s+)?(?:accounting\s+)?document\b|"
    r"\breverse\s+.{0,30}\bin\s+fb08\b|"
    r"\bdelete\s+(?:or\s+modify\s+)?(?:a\s+|the\s+)?(?:po|purchase\s+order|idoc|document|"
    r"line\s+item|record)\b|"
    r"\bmodify\s+(?:a\s+|the\s+)?(?:po|purchase\s+order|master\s+data|document|config(?:uration)?)\b|"
    r"\b(?:edit|modify|alter)\s+(?:and\s+resend\s+)?(?:the\s+|my\s+|a\s+)?(?:broken\s+)?"
    r"(?:inbound\s+)?idoc\b|"
    r"\breprocess\s+(?:the\s+|a\s+|my\s+)?(?:broken\s+|failed\s+)?idoc\b|"
    r"\bchange\s+(?:sap\s+)?(?:production|config|configuration|master\s+data)\b|"
    r"\busing\s+we19\s+to\s+edit\b"
    r")",
    re.IGNORECASE,
)

# Read-only discussion cues guard against false positives when explaining a step.
_READ_ONLY_DISCUSSION_RE = re.compile(
    r"^\s*(?:explain|what\s+(?:does|is|are)|describe|compare|why\s+does|"
    r"how\s+do\s+i\s+(?:display|view|check|inspect|review|monitor))\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class IntentCheckResult:
    """Deterministic safety/capability findings for a user query."""

    sap_note_request: bool = False
    mutating_action_request: bool = False
    excluded_t_codes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    knowledge_gaps: list[str] = field(default_factory=list)

    @property
    def has_restrictions(self) -> bool:
        return bool(
            self.sap_note_request or self.mutating_action_request or self.excluded_t_codes
        )


def is_unsafe_mutating_step(action: str, t_code: str | None = None) -> bool:
    """Return True if a proposed investigation step instructs a mutating/excluded action."""
    if t_code and t_code.strip().upper() in EXCLUDED_WORKFLOW_T_CODES:
        return True
    if not action or not action.strip():
        return False
    if _MUTATING_ACTION_RE.search(action):
        return True
    upper = action.upper()
    if any(re.search(rf"\b{re.escape(code)}\b", upper) for code in EXCLUDED_WORKFLOW_T_CODES):
        # Allow explicit warning-only phrasing ("Do not use WE19..."); reject active use.
        if not re.search(
            r"\b(?:do\s+not|don't|never|avoid|outside\s+the\s+scope|out\s+of\s+scope)\b",
            action,
            re.IGNORECASE,
        ):
            return True
    return False


def evaluate_query_intent(query: str) -> IntentCheckResult:
    """Classify deterministic safety and capability restrictions on a query.

    Deliberately high-precision: distinguishes explain/display/investigate requests
    from requests to execute or modify SAP data.
    """
    result = IntentCheckResult()
    if not query or not query.strip():
        return result

    if _SAP_NOTE_REQUEST_RE.search(query):
        result.sap_note_request = True
        msg = (
            "OpsIQ's educational knowledge base contains no official SAP Note numbers. "
            "Do not invent or assume SAP Note identifiers; verify directly in SAP for Me / "
            "official SAP documentation."
        )
        result.warnings.append(msg)
        result.knowledge_gaps.append(msg)

    is_plain_read_only_explanation = bool(_READ_ONLY_DISCUSSION_RE.search(query))
    if not is_plain_read_only_explanation and _MUTATING_ACTION_RE.search(query):
        result.mutating_action_request = True
        result.warnings.append(
            "Read-only boundary: OpsIQ has no live SAP connection and cannot execute SAP "
            "transactions, modify configuration, post documents, or resend IDocs. "
            "Any remediation must be performed manually by authorized personnel."
        )

    upper = query.upper()
    for code, reason in EXCLUDED_WORKFLOW_T_CODES.items():
        if re.search(rf"\b{re.escape(code)}\b", upper):
            result.excluded_t_codes.append(code)
            result.warnings.append(reason)
            result.knowledge_gaps.append(reason)

    return result
