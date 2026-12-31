"""Focused regression tests for Phase 10.1.1 demo seeder safety and DEMO-09 metadata."""

import sys
from pathlib import Path

from app.schemas.incident import IncidentStatus
from app.services.sap_parser import extract_sap_tokens

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT / "scripts"))

import seed_demo_incidents  # noqa: E402


def test_demo_09_parses_we02_and_we05_individually_without_we19() -> None:
    spec = next(s for s in seed_demo_incidents.DEMO_SPECS if s.key == "DEMO-09")
    tokens = extract_sap_tokens(f"{spec.title}\n{spec.description}")
    assert "WE02" in tokens.t_codes
    assert "WE05" in tokens.t_codes
    assert "WE19" not in tokens.t_codes
    assert "51" in tokens.idoc_statuses


def test_demo_specs_without_ai_investigation_are_not_marked_resolved_or_closed() -> None:
    for spec in seed_demo_incidents.DEMO_SPECS:
        if not spec.run_live_gemini:
            assert spec.target_status not in (
                IncidentStatus.RESOLVED,
                IncidentStatus.CLOSED,
            ), f"{spec.key} must not be resolved/closed without a persisted investigation"


def test_seeder_skips_existing_records_without_calling_update_incident() -> None:
    source = (BACKEND_ROOT / "scripts" / "seed_demo_incidents.py").read_text(encoding="utf-8")
    # Ensure existing-record branch exits early with `continue` before any write call.
    existing_idx = source.index("if existing is not None:")
    continue_idx = source.index("continue", existing_idx)
    update_idx = source.index("await service.update_incident(")
    assert existing_idx < continue_idx < update_idx
    assert "await service.create_incident(" not in source[existing_idx:continue_idx]
    assert "await service.update_incident(" not in source[existing_idx:continue_idx]


def test_fresh_demo_10_sets_educational_resolution_note_only_when_ai_succeeds() -> None:
    spec = next(s for s in seed_demo_incidents.DEMO_SPECS if s.key == "DEMO-10")

    with_ai = seed_demo_incidents.build_new_demo_update(
        spec,
        created_status=IncidentStatus.OPEN,
        ai_succeeded=True,
    )
    assert with_ai is not None
    assert with_ai.status == IncidentStatus.CLOSED
    assert with_ai.resolution_notes is not None
    assert "Educational demo note" in with_ai.resolution_notes
    assert "not a real SAP production resolution" in with_ai.resolution_notes
    assert "ST22" in with_ai.resolution_notes

    without_ai = seed_demo_incidents.build_new_demo_update(
        spec,
        created_status=IncidentStatus.OPEN,
        ai_succeeded=False,
    )
    assert without_ai is None


def test_phase_10_4_demo_specs_count_prefixes_and_new_scenarios() -> None:
    specs = seed_demo_incidents.DEMO_SPECS
    assert len(specs) == 15
    assert len({s.key for s in specs}) == 15
    assert len({s.title for s in specs}) == 15

    original_ten = [s for s in specs if int(s.key.split("-")[1]) <= 10]
    new_five = [s for s in specs if int(s.key.split("-")[1]) > 10]
    assert len(original_ten) == 10
    assert len(new_five) == 5

    # Exactly 5 of the original 10 titles begin with "[Demo] ".
    assert sum(1 for s in original_ten if s.title.startswith("[Demo] ")) == 5
    # None of the 5 new incidents carry "[Demo] ", live AI calls, or resolution notes.
    for spec in new_five:
        assert not spec.title.startswith("[Demo] ")
        assert spec.run_live_gemini is False
        assert spec.target_status == IncidentStatus.OPEN
        assert spec.resolution_notes is None

    # Deduplication lookup recognizes both prefix variants without duplicating records.
    variants = seed_demo_incidents.candidate_demo_titles(
        "MM M7 022 Purchase order quantity exceeded on GR"
    )
    assert variants == [
        "MM M7 022 Purchase order quantity exceeded on GR",
        "[Demo] MM M7 022 Purchase order quantity exceeded on GR",
    ]
    assert seed_demo_incidents.DEMO_ENV_LABEL == "DEMO-SAMPLE"
