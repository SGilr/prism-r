"""Tests for disclosure suppression wired into the build orchestrator.

The suppression rules themselves are tested in test_suppression.py. These
tests cover the wiring in pipeline/build.py: that suppression maps correctly
onto a records list, that an output with no firing rule is left untouched,
and that the audit trail is produced.
"""

import copy
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from pipeline import build  # noqa: E402

CONTEXT_PLAN = next(
    p for p in build.SUPPRESSION_PLANS if p.filename == "context_indicators.json"
)


def _lac_records(values: list[int | None]) -> list[dict]:
    """Five by-ethnicity lac_count records for one authority, given counts."""
    groups = ["White", "Black", "Asian", "Mixed", "Other"]
    records = []
    for ethnicity, value in zip(groups, values):
        records.append({
            "geo_id": "E06000001", "year": 2025, "indicator": "lac_count",
            "breakdown": "by_ethnicity", "ethnicity": ethnicity, "value": value,
            "disclosure_status": "source_suppressed" if value is None else "released",
        })
    return records


# --------------------------------------------------------------------------
# Identical where no rule fires
# --------------------------------------------------------------------------
def test_no_rule_fires_leaves_records_untouched():
    records = _lac_records([120, 95, 60, 44, 31])
    original = copy.deepcopy(records)
    audit = build.suppress_records(records, CONTEXT_PLAN)
    assert records == original
    assert all(entry["resulting_state"] != "suppressed" for entry in audit)


def test_out_of_scope_indicator_is_never_touched():
    """imd_score is not in the context plan's indicators, so it is ignored."""
    records = [{
        "geo_id": "E06000001", "year": 2025, "indicator": "imd_score",
        "breakdown": "overall", "ethnicity": None, "value": 0.49,
        "disclosure_status": "released",
    }]
    original = copy.deepcopy(records)
    build.suppress_records(records, CONTEXT_PLAN)
    assert records == original


# --------------------------------------------------------------------------
# Primary suppression
# --------------------------------------------------------------------------
def test_primary_suppression_fires_on_small_counts():
    # Two small cells: both primary-suppressed, so secondary does not fire.
    records = _lac_records([120, 95, 60, 3, 4])
    build.suppress_records(records, CONTEXT_PLAN)
    by_ethnicity = {r["ethnicity"]: r for r in records}
    for small in ("Mixed", "Other"):
        assert by_ethnicity[small]["value"] is None
        assert by_ethnicity[small]["suppressed"] is True
        assert by_ethnicity[small]["suppression_rule"] == "primary"
    for large in ("White", "Black", "Asian"):
        assert by_ethnicity[large]["value"] is not None
        assert "suppressed" not in by_ethnicity[large]


# --------------------------------------------------------------------------
# Secondary suppression
# --------------------------------------------------------------------------
def test_secondary_suppression_protects_a_lone_small_cell():
    # One small cell: primary suppresses it, secondary suppresses the
    # next-smallest non-zero cell so it cannot be back-calculated.
    records = _lac_records([120, 95, 60, 44, 3])
    build.suppress_records(records, CONTEXT_PLAN)
    by_ethnicity = {r["ethnicity"]: r for r in records}
    assert by_ethnicity["Other"]["suppression_rule"] == "primary"
    assert by_ethnicity["Mixed"]["suppression_rule"] == "secondary"
    assert by_ethnicity["Mixed"]["value"] is None
    assert "suppressed" not in by_ethnicity["White"]


# --------------------------------------------------------------------------
# Inherited suppression
# --------------------------------------------------------------------------
def test_inherited_suppression_is_carried_and_audited():
    records = _lac_records([120, 95, 60, 44, None])  # Other source-suppressed
    audit = build.suppress_records(records, CONTEXT_PLAN)
    by_ethnicity = {r["ethnicity"]: r for r in records}
    assert by_ethnicity["Other"]["suppressed"] is True
    assert by_ethnicity["Other"]["suppression_rule"] == "inherited"
    # A lone inherited suppression still triggers secondary protection.
    assert by_ethnicity["Mixed"]["suppression_rule"] == "secondary"
    rules = {entry["rule"] for entry in audit}
    assert "inherited" in rules and "secondary" in rules


# --------------------------------------------------------------------------
# Audit trail
# --------------------------------------------------------------------------
def test_audit_entries_carry_dataset_and_rule():
    records = _lac_records([120, 95, 60, 44, 3])
    audit = build.suppress_records(records, CONTEXT_PLAN)
    assert audit, "a firing rule must produce audit entries"
    for entry in audit:
        assert entry["dataset"] == "context_indicators.json"
        assert entry["rule"] in ("inherited", "primary", "secondary", "rate-threshold")
        assert "group" in entry


def test_suppression_plans_cover_the_count_bearing_outputs():
    covered = {plan.filename for plan in build.SUPPRESSION_PLANS}
    assert covered == {
        "remand_outcomes.json",
        "context_indicators.json",
        "custody_monthly.json",
        "custody_episodes_ending.json",
        "custody_episode_length.json",
        "rri.json",
    }


# --------------------------------------------------------------------------
# A derived index whose total would expose a suppressed cell
# --------------------------------------------------------------------------
def _remand_cells(ethnicity: str, suppressed_types: tuple[str, ...]) -> list[dict]:
    return [
        {"geo_id": "ew", "year": 2025, "breakdown": "ethnicity",
         "ethnicity": ethnicity, "remand_type": remand_type,
         "count": None if remand_type in suppressed_types else 40,
         "suppressed": remand_type in suppressed_types}
        for remand_type in ("bail", "community_remand", "rlaa", "ydp")
    ]


def _rri_row(ethnicity: str, decision_point: str = "remand") -> dict:
    return {"geo_id": "ew", "year": 2025, "decision_point": decision_point,
            "provenance": "prism_r_derived", "ethnicity": ethnicity,
            "period_basis": "year_ending_march_2025", "rri": 1.5,
            "ci_lower": 1.2, "ci_upper": 1.9, "significance_flag": "ci_excludes_1",
            "events": 40, "total": 160}


def test_an_rri_row_over_one_suppressed_cell_is_withheld():
    rows = [_rri_row("Other"), _rri_row("Black"), _rri_row("Asian"),
            _rri_row("Other", decision_point="arrest")]
    remand = (_remand_cells("Other", ("rlaa",))            # one hidden: exposed
              + _remand_cells("Black", ())                 # none hidden
              + _remand_cells("Asian", ("rlaa", "bail")))  # two hidden: a sum only
    audit = build.withhold_exposing_rri_rows(rows, remand)
    other, black, asian, other_arrest = rows
    for field in build.RRI_WITHHELD_FIELDS:
        assert other[field] is None
    assert other["suppressed"] is True
    assert other["disclosure_status"] == "suppressed"
    assert "Table 6.1" in other["disclosure_note"]
    for untouched in (black, asian, other_arrest):
        assert untouched["rri"] == 1.5 and "suppressed" not in untouched
    assert len(audit) == 1
    assert audit[0]["rule"] == "secondary"
    assert audit[0]["original_count"] is None
    assert audit[0]["dataset"] == "rri.json"


def test_force_cells_of_nationally_totalled_indicators_get_a_national_group():
    """Arrests and stop and search are protected by ethnic group across
    forces as well as by force; looked-after children are not, because no
    national total by ethnic group is published for them."""
    def records(indicator):
        return [
            {"geo_id": geo, "year": 2025, "indicator": indicator,
             "breakdown": "by_ethnicity", "ethnicity": ethnicity, "value": value}
            for geo, ethnicity, value in [
                ("pf-a", "Asian", 3), ("pf-a", "Mixed", 4), ("pf-a", "White", 900),
                ("pf-b", "Asian", 2), ("pf-b", "Other", 5), ("pf-b", "Mixed", 40),
                ("pf-b", "White", 800),
                ("pf-c", "Mixed", 60), ("pf-c", "White", 700)]
        ]
    arrests = records("arrest_count")
    build.suppress_records(arrests, CONTEXT_PLAN)
    hidden_mixed = [r["geo_id"] for r in arrests
                    if r["ethnicity"] == "Mixed" and r.get("suppressed")]
    assert hidden_mixed == ["pf-a", "pf-b"]

    looked_after = records("lac_count")
    build.suppress_records(looked_after, CONTEXT_PLAN)
    hidden_mixed = [r["geo_id"] for r in looked_after
                    if r["ethnicity"] == "Mixed" and r.get("suppressed")]
    assert hidden_mixed == ["pf-a"]
