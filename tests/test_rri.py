"""Tests for the RRI calculator in pipeline/compute_rri.py.

The Wald log-ratio method is validated with four synthetic fixtures whose
expected outputs were computed independently. The function must reproduce
each to at least four decimal places.

A separate sanity check compares the child custodial sentencing RRIs with
the adult MoJ values. It is a sanity check, not a validation: a breach
emits a warning for review and does not fail the suite.
"""

import json
import sys
import warnings
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from pipeline import compute_rri  # noqa: E402
from pipeline.compute_rri import relative_rate_index  # noqa: E402

# Synthetic fixtures: (name, events, total, baseline_events, baseline_total,
# expected rri, ci_lower, ci_upper).
#
# The point estimates are arithmetic and can be checked by hand: rri_2x is
# (50/500)/(40/800) = 2 exactly, and the others likewise. The interval bounds
# come from the exact method in pipeline/exact_ci.py, whose own machinery is
# validated against published Clopper-Pearson limits in tests/test_exact_ci.py
# rather than against itself. These fixtures pin the wiring: that compute_rri
# calls the exact interval and passes its arguments in the right order.
#
# Until September 2026 these carried Wald values and a standard error. See the
# corrections section of docs/methods.md.
FIXTURES = [
    ("rri_2x", 50, 500, 40, 800, 2.0000000000, 1.2932883702, 3.1108126851),
    ("parity", 30, 300, 30, 300, 1.0000000000, 0.5824337998, 1.7169333243),
    ("below_one", 20, 400, 60, 600, 0.5000000000, 0.2854584646, 0.8414212952),
    ("rri_1p5", 12, 240, 18, 540, 1.5000000000, 0.6590726627, 3.2913951694),
]


@pytest.mark.parametrize(
    "name,events,total,base_events,base_total,exp_rri,exp_lo,exp_hi", FIXTURES
)
def test_rri_fixture(name, events, total, base_events, base_total, exp_rri, exp_lo, exp_hi):
    result = relative_rate_index(events, total, base_events, base_total)
    assert result.rri == pytest.approx(exp_rri, abs=1e-4), name
    assert result.ci_lower == pytest.approx(exp_lo, abs=1e-4), name
    assert result.ci_upper == pytest.approx(exp_hi, abs=1e-4), name


def test_rri_interval_brackets_the_point_estimate():
    for name, events, total, be, bt, *_ in FIXTURES:
        result = relative_rate_index(events, total, be, bt)
        assert result.ci_lower <= result.rri <= result.ci_upper, name


def test_rri_rejects_non_positive_counts():
    with pytest.raises(ValueError):
        relative_rate_index(0, 100, 10, 100)
    with pytest.raises(ValueError):
        relative_rate_index(10, 100, 10, 0)


def test_rri_rejects_events_above_total():
    with pytest.raises(ValueError):
        relative_rate_index(120, 100, 10, 100)


# --------------------------------------------------------------------------
# Output structure
# --------------------------------------------------------------------------
def test_build_rri_produces_six_series():
    rows = compute_rri.build_rri()
    # 5 ethnicities x: stop and search, arrest, adult sentencing, adult
    # remand, child remand, child sentencing (3 single years + 1 pooled)
    # = 9 blocks = 45 rows.
    assert len(rows) == 45
    series = {(r["decision_point"], r["provenance"]) for r in rows}
    assert series == {
        ("stop_search", "prism_r_derived"),
        ("arrest", "prism_r_derived"),
        ("custodial_sentence", "moj_published"),
        ("custodial_sentence", "prism_r_derived"),
        ("remand", "moj_published"),
        ("remand", "prism_r_derived"),
    }


def test_cascade_upstream_blocks_are_home_office_derived():
    """stop_search and arrest rows are prism_r_derived from Home Office data,
    carry Wald confidence intervals and use the Census child population as the
    rate denominator (total far larger than the event count)."""
    rows = [
        r for r in compute_rri.build_rri()
        if r["decision_point"] in ("stop_search", "arrest")
    ]
    assert len(rows) == 10
    for row in rows:
        assert row["provenance"] == "prism_r_derived"
        assert row["geo_id"] == "ew"
        assert row["period_basis"] == "year_ending_march_2025"
        assert row["source_publication"].startswith("Police powers and procedures")
        assert row["events"] < row["total"]  # events over a population base
        if row["ethnicity"] != "White":
            assert row["ci_method"] == "exact_poisson_conditional"
            assert row["ci_lower"] <= row["rri"] <= row["ci_upper"]


# Pooled fixture: three years of counts, summed, then RRI computed.
# Expected values computed independently of compute_rri.py, Z = 1.96.
POOLED_FIXTURE_YEARS = [(10, 200, 40, 1000), (15, 250, 50, 1100), (20, 300, 60, 1200)]
POOLED_FIXTURE_EXPECTED = (1.3200000000, 0.9241820620, 1.8529584202)


def test_pooled_rri_fixture():
    events = sum(y[0] for y in POOLED_FIXTURE_YEARS)
    total = sum(y[1] for y in POOLED_FIXTURE_YEARS)
    base_events = sum(y[2] for y in POOLED_FIXTURE_YEARS)
    base_total = sum(y[3] for y in POOLED_FIXTURE_YEARS)
    result = relative_rate_index(events, total, base_events, base_total)
    exp_rri, exp_lo, exp_hi = POOLED_FIXTURE_EXPECTED
    assert result.rri == pytest.approx(exp_rri, abs=1e-4)
    assert result.ci_lower == pytest.approx(exp_lo, abs=1e-4)
    assert result.ci_upper == pytest.approx(exp_hi, abs=1e-4)


def test_pool_counts_sums_across_years():
    by_year = {
        year: {e: {"events": n, "total": n * 10} for e in compute_rri.ALL_ETHNICITIES}
        for year, n in [(2023, 1), (2024, 2), (2025, 3)]
    }
    pooled = compute_rri._pool_counts(by_year)
    assert pooled["Black"] == {"events": 6, "total": 60}


def test_child_sentencing_has_pooled_and_single_year_rows():
    rows = [
        r for r in compute_rri.build_rri()
        if r["decision_point"] == "custodial_sentence" and r["provenance"] == "prism_r_derived"
    ]
    pooled = [r for r in rows if r["pooled"]]
    single = [r for r in rows if not r["pooled"]]
    assert len(pooled) == 5  # one pooled block of 5 ethnicities
    assert {r["period_basis"] for r in pooled} == {"pooled_3y_ending_march_2025"}
    assert {r["period_basis"] for r in single} == {
        "year_ending_march_2023",
        "year_ending_march_2024",
        "year_ending_march_2025",
    }
    # The pooled row reproduces the RRI of the summed counts.
    pooled_black = next(r for r in pooled if r["ethnicity"] == "Black")
    pooled_white = next(r for r in pooled if r["ethnicity"] == "White")
    recomputed = relative_rate_index(
        pooled_black["events"], pooled_black["total"],
        pooled_white["events"], pooled_white["total"],
    )
    assert pooled_black["rri"] == pytest.approx(recomputed.rri, abs=1e-9)


def test_adult_rows_have_no_confidence_interval():
    for row in compute_rri.build_rri():
        if row["provenance"] == "moj_published":
            assert row["ci_lower"] is None and row["ci_upper"] is None
            assert row["ci_method"] == "not_published"


def test_child_non_baseline_rows_have_confidence_intervals():
    for row in compute_rri.build_rri():
        if row["provenance"] == "prism_r_derived" and row["ethnicity"] != "White":
            assert row["ci_lower"] is not None and row["ci_upper"] is not None
            assert row["ci_method"] == "exact_poisson_conditional"
            assert row["ci_lower"] <= row["rri"] <= row["ci_upper"]


def test_white_baseline_rri_is_one():
    for row in compute_rri.build_rri():
        if row["ethnicity"] == "White":
            assert row["rri"] == 1.0


def test_adult_rri_matches_moj_published_values():
    # Adopted verbatim from MoJ Table 9.01 and Table 5.17a, 2024.
    rows = {
        (r["decision_point"], r["ethnicity"]): r["rri"]
        for r in compute_rri.build_rri()
        if r["provenance"] == "moj_published"
    }
    assert rows[("custodial_sentence", "Asian")] == pytest.approx(1.0946, abs=1e-4)
    assert rows[("custodial_sentence", "Other")] == pytest.approx(1.1697, abs=1e-4)
    assert rows[("remand", "Black")] == pytest.approx(1.2871, abs=1e-4)


# --------------------------------------------------------------------------
# Sanity check (not a validation; warns rather than fails)
# --------------------------------------------------------------------------
def test_child_sentencing_rri_sanity_check():
    """The pooled child custodial sentencing RRI should sit in a plausible
    range relative to the adult MoJ values: same direction, within a factor
    of three. A breach emits a warning for review and does not fail the suite.
    """
    rows = compute_rri.build_rri()
    adult = {
        r["ethnicity"]: r["rri"]
        for r in rows
        if r["decision_point"] == "custodial_sentence" and r["provenance"] == "moj_published"
    }
    child = {
        r["ethnicity"]: r["rri"]
        for r in rows
        if r["decision_point"] == "custodial_sentence"
        and r["provenance"] == "prism_r_derived"
        and r["pooled"]
    }
    issues = []
    for group in compute_rri.GROUPS:
        adult_rri, child_rri = adult[group], child[group]
        if (adult_rri > 1) != (child_rri > 1):
            issues.append(
                f"{group}: adult {adult_rri:.2f} and child {child_rri:.2f} "
                f"point in opposite directions"
            )
        ratio = child_rri / adult_rri
        if not (1 / 3 <= ratio <= 3):
            issues.append(
                f"{group}: child to adult ratio {ratio:.2f} is outside the "
                f"factor-of-three range"
            )
    if issues:
        warnings.warn(
            "pooled child custodial sentencing RRI sanity check, review advised: "
            + "; ".join(issues),
            stacklevel=2,
        )


# --------------------------------------------------------------------------
# Significance flag
# --------------------------------------------------------------------------
@pytest.mark.parametrize("lower, upper, expected", [
    (1.01, 1.07, "ci_excludes_1"),   # wholly above parity
    (0.58, 0.62, "ci_excludes_1"),   # wholly below parity
    (0.96, 2.18, "ci_includes_1"),   # straddles parity
    (1.0, 1.5, "ci_includes_1"),     # a bound at exactly 1 includes 1
    (0.5, 1.0, "ci_includes_1"),
])
def test_interval_significance_flag(lower, upper, expected):
    assert compute_rri.interval_significance_flag(lower, upper) == expected


def test_derived_rows_are_flagged_from_their_published_interval():
    """Every prism_r_derived row carries a flag that agrees with the interval
    published beside it; the White baseline carries none."""
    for row in compute_rri.build_rri():
        if row["provenance"] != "prism_r_derived":
            continue
        if row["ethnicity"] == "White":
            assert row["significance_flag"] is None
            continue
        excludes = row["ci_lower"] > 1 or row["ci_upper"] < 1
        assert row["significance_flag"] == (
            "ci_excludes_1" if excludes else "ci_includes_1")


def test_moj_rows_keep_the_moj_flag():
    """The MoJ p-value marker is carried as published, never recomputed."""
    for row in compute_rri.build_rri():
        if row["provenance"] != "moj_published":
            continue
        assert row["significance_flag"] not in ("ci_excludes_1", "ci_includes_1")
        if row["ethnicity"] != "White":
            assert row["significance_flag"] == "*"


def test_the_withdrawn_significance_claims_stay_withdrawn():
    """The two intervals the September 2026 correction widened across 1."""
    rows = {
        (r["ethnicity"], r["period_basis"]): r["significance_flag"]
        for r in compute_rri.build_rri()
        if r["decision_point"] == "custodial_sentence"
        and r["provenance"] == "prism_r_derived"
    }
    assert rows[("Other", "pooled_3y_ending_march_2025")] == "ci_includes_1"
    assert rows[("Asian", "year_ending_march_2024")] == "ci_includes_1"
    assert rows[("Black", "pooled_3y_ending_march_2025")] == "ci_excludes_1"


# --------------------------------------------------------------------------
# The counts do not depend on the suppression stage
# --------------------------------------------------------------------------
def _suppression_controlled_files() -> set[str]:
    """The processed files disclosure control rewrites, less rri.json itself."""
    from pipeline import build
    return {plan.filename for plan in build.SUPPRESSION_PLANS} - {"rri.json"}


def test_build_rri_reads_no_suppression_controlled_file(monkeypatch):
    """compute_rri takes its counts from the source tables.

    A count read from a processed file that the suppression stage rewrites
    is complete before that stage and short after it, so the RRI would
    depend on when the step ran. Every route to those files is made to fail
    here; build_rri must not notice.
    """
    controlled = _suppression_controlled_files()
    real_read_text = Path.read_text
    real_open = Path.open

    def guarded_read_text(self, *args, **kwargs):
        assert self.name not in controlled, (
            f"compute_rri read {self.name}, which disclosure control rewrites")
        return real_read_text(self, *args, **kwargs)

    def guarded_open(self, *args, **kwargs):
        assert self.name not in controlled, (
            f"compute_rri opened {self.name}, which disclosure control rewrites")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read_text)
    monkeypatch.setattr(Path, "open", guarded_open)
    rows = compute_rri.build_rri()
    assert len(rows) == 45


def test_the_guard_above_would_catch_a_read(monkeypatch):
    """The guard is live: reading a controlled file through it fails."""
    controlled = _suppression_controlled_files()
    real_read_text = Path.read_text

    def guarded_read_text(self, *args, **kwargs):
        assert self.name not in controlled
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read_text)
    with pytest.raises(AssertionError):
        (REPO_ROOT / "data" / "processed" / "context_indicators.json").read_text("utf-8")


def test_the_rri_step_declares_no_suppression_controlled_read():
    from pipeline import build
    step = build.step_by_name("rri")
    assert not set(step.reads) & _suppression_controlled_files()


def test_child_remand_counts_are_the_published_table_rows():
    """The remand denominator is YJB Table 6.1's "Total remand episodes" row
    and the numerator its remand to youth detention accommodation row, read
    from the source and compared with it here, not with a figure typed in."""
    from pipeline import ingest_yjb
    table = ingest_yjb._read_table_6_1(
        ingest_yjb._sheet_rows(ingest_yjb.REMAND_CHAPTER, "6.1"))
    counts = compute_rri.read_child_remand_counts()
    for ethnicity in compute_rri.ALL_ETHNICITIES:
        assert counts[ethnicity]["total"] == table["published_total"][ethnicity]
        assert counts[ethnicity]["events"] == table["counts"]["ydp"]["ethnicity"][ethnicity]
    # Every group's total is the whole of its remand decisions, which the
    # published, suppressed file cannot supply for a group with a hidden cell.
    remand = json.loads(
        (REPO_ROOT / "data" / "processed" / "remand_outcomes.json").read_text("utf-8")
    )["records"]
    for ethnicity in compute_rri.ALL_ETHNICITIES:
        cells = [r for r in remand if r["year"] == 2025
                 and r["breakdown"] == "ethnicity" and r["ethnicity"] == ethnicity]
        visible = sum(r["count"] for r in cells if r["count"] is not None)
        if any(r["count"] is None for r in cells):
            assert counts[ethnicity]["total"] > visible
        else:
            assert counts[ethnicity]["total"] == visible


def test_home_office_counts_are_whole_where_the_published_file_is_not():
    """National stop and search and arrest counts come from the source, so
    they are complete where the published file has force-level cells
    withheld: equal to the visible cells for a group with none withheld, and
    above them for a group with some."""
    context = json.loads(
        (REPO_ROOT / "data" / "processed" / "context_indicators.json").read_text("utf-8")
    )["records"]
    for indicator in ("stop_search_rate", "arrest_count"):
        counts = compute_rri.read_home_office_counts(indicator)
        for ethnicity in compute_rri.ALL_ETHNICITIES:
            cells = [r for r in context if r["indicator"] == indicator
                     and r["breakdown"] == "by_ethnicity" and r["ethnicity"] == ethnicity]
            visible = sum(r["value"] for r in cells if r["value"] is not None)
            if any(r["value"] is None for r in cells):
                assert counts[ethnicity]["events"] > visible
            else:
                assert counts[ethnicity]["events"] == visible
