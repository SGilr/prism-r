"""Tests for disclosure control logic in pipeline/suppress.py.

Each of the five rules in specification section 5 is exercised with
synthetic inputs, together with the true-zero distinction and the
back-calculation protection that secondary suppression provides.
"""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from pipeline import suppress  # noqa: E402
from pipeline.suppress import Cell, apply_suppression, write_audit  # noqa: E402


def _by_id(result):
    return {c["cell_id"]: c for c in result.cells}


def _suppressed_per_group(result):
    counts = {}
    for cell in result.cells:
        counts.setdefault(cell["group"], 0)
        if cell["suppressed"]:
            counts[cell["group"]] += 1
    return counts


# --------------------------------------------------------------------------
# Rule 1: primary suppression (counts 1 to 5)
# --------------------------------------------------------------------------
def test_primary_suppresses_counts_one_to_five():
    # Two sub-threshold cells, so no single-cell secondary suppression fires.
    result = apply_suppression(
        [Cell("a", "g", 3), Cell("b", "g", 4), Cell("c", "g", 100), Cell("d", "g", 200)]
    )
    by = _by_id(result)
    assert by["a"]["suppressed"] and by["a"]["value_type"] == "suppressed_primary"
    assert by["b"]["suppressed"] and by["b"]["value_type"] == "suppressed_primary"
    assert by["a"]["count"] is None
    assert by["a"]["display"] == suppress.SUPPRESSED_LABEL
    assert not by["c"]["suppressed"] and by["c"]["count"] == 100
    assert by["c"]["value_type"] == "observed" and by["c"]["display"] == "100"


def test_primary_threshold_boundary():
    # 5 is below 6 and suppressed; 6 and above are not. 0 is handled separately.
    result = apply_suppression(
        [Cell("five", "g", 5), Cell("small", "g", 2), Cell("six", "g", 6), Cell("hi", "g", 11)]
    )
    by = _by_id(result)
    assert by["five"]["suppressed"]
    assert not by["six"]["suppressed"] and by["six"]["value_type"] == "observed"
    assert not by["hi"]["suppressed"]


# --------------------------------------------------------------------------
# True-zero distinction (Task 2 refinement)
# --------------------------------------------------------------------------
def test_true_zero_is_not_suppressed():
    # A count of exactly 0 is a true zero: shown as "0", not suppressed.
    result = apply_suppression([Cell("zero", "g", 0), Cell("obs", "g", 40), Cell("more", "g", 50)])
    by = _by_id(result)
    assert not by["zero"]["suppressed"]
    assert by["zero"]["value_type"] == "true_zero"
    assert by["zero"]["count"] == 0
    assert by["zero"]["display"] == "0"
    assert by["zero"]["rule"] is None


def test_true_zero_distinct_from_small_cell():
    # 0 stays visible; 1 to 5 are suppressed. The two are not conflated.
    # Separate groups, and a paired small cell, so secondary suppression
    # does not reclassify either cell under test.
    result = apply_suppression(
        [
            Cell("zero", "gz", 0),
            Cell("zero_partner", "gz", 80),
            Cell("one", "go", 1),
            Cell("one_partner", "go", 2),
        ]
    )
    by = _by_id(result)
    assert by["zero"]["value_type"] == "true_zero"
    assert by["one"]["value_type"] == "suppressed_primary"
    assert by["one"]["display"] == suppress.SUPPRESSED_LABEL


# --------------------------------------------------------------------------
# Rule 5: inherited suppression
# --------------------------------------------------------------------------
def test_inherited_suppression_is_flagged():
    result = apply_suppression(
        [Cell("a", "g", None, source_suppressed=True), Cell("b", "g", 4)]
    )
    by = _by_id(result)
    assert by["a"]["suppressed"] and by["a"]["value_type"] == "suppressed_inherited"
    assert by["b"]["suppressed"] and by["b"]["value_type"] == "suppressed_primary"


# --------------------------------------------------------------------------
# Rule 2: secondary suppression and back-calculation protection
# --------------------------------------------------------------------------
def test_secondary_suppresses_next_smallest():
    # One primary suppression in the group triggers a secondary one.
    result = apply_suppression(
        [Cell("a", "g", 3), Cell("b", "g", 8), Cell("c", "g", 50), Cell("d", "g", 100)]
    )
    by = _by_id(result)
    assert by["a"]["value_type"] == "suppressed_primary"
    assert by["b"]["value_type"] == "suppressed_secondary"  # 8 is the next-smallest
    assert not by["c"]["suppressed"] and not by["d"]["suppressed"]
    assert _suppressed_per_group(result)["g"] == 2


def test_secondary_picks_the_smallest_remaining_cell():
    # Four cells, one below 6: secondary must pick the smallest of the rest.
    result = apply_suppression(
        [Cell("a", "g", 2), Cell("big", "g", 40), Cell("mid", "g", 9), Cell("hi", "g", 30)]
    )
    by = _by_id(result)
    assert by["a"]["value_type"] == "suppressed_primary"
    assert by["mid"]["value_type"] == "suppressed_secondary"  # 9, smallest of 40, 9, 30
    assert not by["big"]["suppressed"] and not by["hi"]["suppressed"]


def test_secondary_closes_the_single_suppression_back_calculation_hole():
    # With one cell suppressed and a known group total, that cell would equal
    # total minus the visible cells. Secondary suppression hides a second
    # cell so the group never has exactly one suppressed cell.
    result = apply_suppression([Cell("a", "g", 3), Cell("b", "g", 8), Cell("c", "g", 50)])
    assert _suppressed_per_group(result)["g"] == 2


def test_two_primary_suppressions_prevent_back_calculation():
    # A small group where two cells are each below 6. Both are primary
    # suppressed, so an observer who knows the group total learns only the
    # hidden pair's sum (here 7); neither cell is individually recoverable.
    # Secondary suppression does not fire: the hole is already closed.
    result = apply_suppression([Cell("a", "g", 3), Cell("b", "g", 4), Cell("c", "g", 90)])
    by = _by_id(result)
    assert by["a"]["suppressed"] and by["b"]["suppressed"]
    assert by["a"]["count"] is None and by["b"]["count"] is None
    assert not by["c"]["suppressed"]
    assert _suppressed_per_group(result)["g"] == 2
    assert not any(c["value_type"] == "suppressed_secondary" for c in result.cells)


def test_four_cells_all_below_six_all_suppressed_no_secondary():
    # All four cells are below 6, so all are primary suppressed. Secondary
    # suppression does not fire: with every cell hidden, a known total
    # reveals only the total, never an individual cell.
    result = apply_suppression(
        [Cell("a", "g", 2), Cell("b", "g", 3), Cell("c", "g", 4), Cell("d", "g", 5)]
    )
    assert all(c["suppressed"] for c in result.cells)
    assert all(c["value_type"] == "suppressed_primary" for c in result.cells)
    assert not any(c["value_type"] == "suppressed_secondary" for c in result.cells)


def test_secondary_not_triggered_without_suppression():
    result = apply_suppression([Cell("a", "g", 10), Cell("b", "g", 20)])
    assert _suppressed_per_group(result)["g"] == 0


def test_secondary_records_when_no_further_cell_exists():
    # A single-cell group cannot be protected: the audit records that the
    # secondary rule could not be applied, surfacing the residual risk.
    result = apply_suppression([Cell("only", "g", 3)])
    by = _by_id(result)
    assert by["only"]["suppressed"]
    not_applied = [a for a in result.audit if a["resulting_state"] == "not applied"]
    assert len(not_applied) == 1
    assert not_applied[0]["group"] == "g"


def test_secondary_skips_true_zeros_when_a_nonzero_exists():
    # Secondary suppression prefers the smallest non-zero cell. The true zero
    # is left visible; the non-zero cell is suppressed instead.
    result = apply_suppression([Cell("a", "g", 3), Cell("z", "g", 0), Cell("c", "g", 50)])
    by = _by_id(result)
    assert by["a"]["value_type"] == "suppressed_primary"
    assert by["z"]["value_type"] == "true_zero"  # zero skipped, stays visible
    assert by["c"]["value_type"] == "suppressed_secondary"  # non-zero suppressed instead


def test_secondary_falls_back_to_zero_when_no_nonzero_available():
    # Degenerate case: the only remaining candidates are true zeros. A zero
    # is then suppressed to preserve the primary cell, and the audit records
    # the choice with reason "secondary_skipped_zero".
    result = apply_suppression([Cell("a", "g", 3), Cell("z1", "g", 0), Cell("z2", "g", 0)])
    by = _by_id(result)
    assert by["a"]["value_type"] == "suppressed_primary"
    secondaries = [c for c in result.cells if c["value_type"] == "suppressed_secondary"]
    true_zeros = [c for c in result.cells if c["value_type"] == "true_zero"]
    assert len(secondaries) == 1 and len(true_zeros) == 1
    assert _suppressed_per_group(result)["g"] == 2
    fallback = [
        a for a in result.audit
        if a["rule"] == "secondary" and a["reason"] == "secondary_skipped_zero"
    ]
    assert len(fallback) == 1


def test_secondary_is_per_group():
    result = apply_suppression(
        [
            Cell("g1a", "g1", 3),
            Cell("g1b", "g1", 9),
            Cell("g2a", "g2", 10),
            Cell("g2b", "g2", 20),
        ]
    )
    by = _by_id(result)
    assert by["g1a"]["suppressed"] and by["g1b"]["suppressed"]
    assert not by["g2a"]["suppressed"] and not by["g2b"]["suppressed"]


# --------------------------------------------------------------------------
# Rule 3: rate threshold
# --------------------------------------------------------------------------
def test_rate_hidden_below_denominator_threshold_with_moderate_numerator():
    # The numerator is moderate (45) and not itself suppressed, but the
    # denominator (70) is below 100, so the rate is not shown.
    result = apply_suppression(
        [Cell("small", "g", 45, denominator=70), Cell("ok", "g", 45, denominator=600)]
    )
    by = _by_id(result)
    assert not by["small"]["suppressed"]
    assert by["small"]["rate_suppressed"]
    assert by["small"]["rate_display"] == suppress.RATE_NOT_SHOWN_LABEL
    assert by["small"]["value_type"] == "rate_hidden"
    assert not by["ok"]["rate_suppressed"]
    assert by["ok"]["value_type"] == "observed"


def test_rate_threshold_boundary():
    result = apply_suppression(
        [Cell("a", "g", 50, denominator=99), Cell("b", "g", 50, denominator=100)]
    )
    by = _by_id(result)
    assert by["a"]["rate_suppressed"]
    assert not by["b"]["rate_suppressed"]


def test_rate_and_count_suppression_are_independent():
    # A count can be suppressed while its denominator is comfortably large,
    # and a count can be shown while its rate is hidden. The two rules act
    # independently. Separate groups keep secondary suppression out of it.
    result = apply_suppression(
        [
            Cell("count_suppressed", "g1", 3, denominator=500),
            Cell("count_suppressed_partner", "g1", 4, denominator=500),
            Cell("rate_hidden", "g2", 50, denominator=40),
        ]
    )
    by = _by_id(result)
    assert by["count_suppressed"]["value_type"] == "suppressed_primary"
    assert not by["count_suppressed"]["rate_suppressed"]  # denominator 500 is fine
    assert by["rate_hidden"]["value_type"] == "rate_hidden"
    assert by["rate_hidden"]["rate_suppressed"]
    assert not by["rate_hidden"]["suppressed"]  # the count itself is shown


# --------------------------------------------------------------------------
# Rule 4: audit trail
# --------------------------------------------------------------------------
def test_audit_records_every_rule():
    # g1: inherited suppression triggers a secondary one.
    # g2: primary suppression triggers a secondary one.
    # g3: a small denominator triggers the rate threshold.
    result = apply_suppression(
        [
            Cell("inh", "g1", None, source_suppressed=True),
            Cell("inh_partner", "g1", 20),
            Cell("pri", "g2", 3),
            Cell("pri_partner", "g2", 30),
            Cell("rate", "g3", 80, denominator=20),
        ]
    )
    rules = {a["rule"] for a in result.audit}
    assert {"inherited", "primary", "secondary", "rate-threshold"} <= rules
    for entry in result.audit:
        assert "original_count" in entry
        assert "resulting_state" in entry
        assert entry["detail"]


def test_write_audit_round_trip(tmp_path):
    result = apply_suppression([Cell("a", "g", 3), Cell("b", "g", 9)])
    path = tmp_path / "suppression_audit.json"
    write_audit(result.audit, path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["meta"]["dataset"] == "suppression_audit"
    assert payload["meta"]["counts"]["decisions"] == len(result.audit)
    assert len(payload["records"]) == len(result.audit)


# --------------------------------------------------------------------------
# value_type classification and determinism
# --------------------------------------------------------------------------
def test_value_type_covers_every_classification():
    result = apply_suppression(
        [
            Cell("observed", "g1", 50, denominator=500),
            Cell("zero", "g1", 0),
            Cell("primary", "g2", 3),
            Cell("primary_partner", "g2", 4),
            Cell("secondary_trigger", "g3", 2),
            Cell("secondary_target", "g3", 40),
            Cell("inherited", "g4", None, source_suppressed=True),
            Cell("inherited_partner", "g4", 70),
            Cell("rate", "g5", 30, denominator=20),
        ]
    )
    by = _by_id(result)
    assert by["observed"]["value_type"] == "observed"
    assert by["zero"]["value_type"] == "true_zero"
    assert by["primary"]["value_type"] == "suppressed_primary"
    assert by["secondary_target"]["value_type"] == "suppressed_secondary"
    assert by["inherited"]["value_type"] == "suppressed_inherited"
    assert by["rate"]["value_type"] == "rate_hidden"


def test_apply_suppression_is_deterministic():
    cells = [Cell("a", "g", 3), Cell("b", "g", 8), Cell("c", "g", 50)]
    first = apply_suppression(cells)
    second = apply_suppression(list(reversed(cells)))
    assert first.cells == second.cells
    assert first.audit == second.audit


# --------------------------------------------------------------------------
# Rule 2b: derived-field recovery, across every processed output
#
# Added after a defect in which suppressing a count left its rate in place.
# A rate against a published denominator is the count written differently, so
# these tests read the real build outputs rather than synthetic cells: they
# are the structural guard that fails if a future indicator reintroduces the
# pattern. See the "Corrections" section of docs/methods.md.
# --------------------------------------------------------------------------
PROCESSED_DIR = REPO_ROOT / "data" / "processed"

# Fields from which a suppressed count could be reconstructed. A rate needs a
# denominator; a numerator is the count itself under another name.
RECOVERABLE_FIELDS = ("numerator", "rate_per_100", "rate_per_1000",
                      "source_rate", "share", "percentage", "proportion",
                      "rri", "ci_lower", "ci_upper", "events", "total")

# Denominator bases a rate might have been computed against. rate_per_100 is
# a percentage of the denominator, rate_per_1000 a rate per mille.
RATE_BASES = {"rate_per_100": 100, "rate_per_1000": 1000, "share": 1,
              "percentage": 100, "proportion": 1}


def _processed_records():
    """Every record in every processed output that carries a records array."""
    for path in sorted(PROCESSED_DIR.rglob("*.json")):
        if path.name in ("manifest.json", "suppression_audit.json"):
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        records = payload.get("records")
        if not isinstance(records, list):
            continue
        for record in records:
            if isinstance(record, dict):
                yield path.relative_to(PROCESSED_DIR).as_posix(), record


def _population_denominators():
    """Child population by geography and ethnic group, and rolled up to the
    police force areas and upper-tier authorities the crosswalk defines.

    These are the denominators PRISM-R itself publishes, so they are exactly
    what an observer would multiply a leaked rate by.
    """
    populations = json.loads(
        (PROCESSED_DIR / "populations.json").read_text(encoding="utf-8"))["records"]
    crosswalk = json.loads(
        (PROCESSED_DIR / "geo_crosswalk.json").read_text(encoding="utf-8"))["records"]
    parents = {r["la_code"]: (r["parent_force"], r["utla_code"]) for r in crosswalk}

    totals: dict[tuple[str, str], int] = {}

    def add(geo_id, ethnicity, count):
        for key in ((geo_id, ethnicity), (geo_id, "overall")):
            totals[key] = totals.get(key, 0) + count

    for record in populations:
        if record["population"] is None or record["ethnicity"] is None:
            continue
        add(record["geo_id"], record["ethnicity"], record["population"])
        force, utla = parents.get(record["geo_id"], (None, None))
        for parent in (force, utla):
            if parent:
                add(parent, record["ethnicity"], record["population"])
    return totals


def test_suppressed_counts_leave_no_recoverable_field():
    """Rule 2b, the structural guard.

    For every suppressed record in every processed output, no numeric field
    may remain that reproduces a below-threshold count when multiplied by a
    denominator available either on the record itself or in populations.json.
    The strict form is asserted: a suppressed record carries none of the
    recoverable fields at all, because a rate whose denominator we cannot
    locate today may become recoverable the moment that denominator is
    published.
    """
    denominators = _population_denominators()
    offenders = []
    for filename, record in _processed_records():
        suppressed = (record.get("suppressed") is True
                      or record.get("disclosure_status") in
                      ("suppressed", "source_suppressed"))
        if not suppressed:
            continue
        for field in RECOVERABLE_FIELDS:
            value = record.get(field)
            if not isinstance(value, (int, float)):
                continue
            # Name the recovery route in the failure, so a future breakage is
            # actionable rather than merely red.
            denominator = record.get("denominator")
            if not isinstance(denominator, (int, float)):
                ethnicity = record.get("ethnicity") or "overall"
                denominator = denominators.get((record.get("geo_id"), ethnicity))
            base = RATE_BASES.get(field)
            recovered = (value * denominator / base
                         if denominator and base else None)
            offenders.append(
                f"{filename}: {record.get('geo_id')} "
                f"{record.get('indicator')} {record.get('ethnicity')} "
                f"is suppressed but carries {field}={value}"
                + (f", which against a published denominator of "
                   f"{denominator:.0f} recovers {recovered:.1f}"
                   if recovered is not None else ""))
    assert not offenders, (
        f"{len(offenders)} suppressed cells carry a recoverable field, "
        "breaching disclosure rule 2b:\n" + "\n".join(offenders[:12]))


def test_the_guard_would_catch_the_original_defect():
    """The defect this rule was written for: a stop and search count nulled
    while its rate survived. The denominator is the Census child population
    PRISM-R publishes, so the count multiplies straight back out."""
    denominators = _population_denominators()
    # A primary suppression from the affected set: Dorset, Asian children,
    # two searches, hidden as a count of 1 to 5 and then handed back by the
    # rate. Twenty of the thirty affected cells were primary like this one;
    # the other ten were secondary, hiding larger counts to protect these.
    force, ethnicity = "pf-dorset", "Asian"
    denominator = denominators.get((force, ethnicity))
    assert denominator, "the force-level Census denominator must be resolvable"

    # The shape of the original leaking record, reconstructed.
    leaking = {"geo_id": force, "ethnicity": ethnicity,
               "indicator": "stop_search_rate", "value": None,
               "rate_per_1000": 1.08225, "suppressed": True,
               "disclosure_status": "released"}
    recovered = leaking["rate_per_1000"] * denominator / 1000
    assert recovered < 6, (
        "the recovered count must be below the suppression threshold, "
        "which is what made this a disclosure and not merely untidy")
    assert round(recovered) == 2, "the exact suppressed count comes back"

    offending = [f for f in RECOVERABLE_FIELDS
                 if isinstance(leaking.get(f), (int, float))]
    assert offending == ["rate_per_1000"], (
        "the guard must flag the surviving rate field")


def _audit_suppressed_cells() -> set[tuple]:
    """Every cell the suppression stage withheld, from the audit trail.

    Keyed on the identifying fields a derived output would carry, so a
    suppression can be followed from the file where it was applied into every
    file built from it.
    """
    audit_path = PROCESSED_DIR / "suppression_audit.json"
    if not audit_path.exists():
        return set()
    entries = json.loads(audit_path.read_text(encoding="utf-8"))["records"]
    cells = set()
    for entry in entries:
        if not entry.get("suppressed"):
            continue
        cell_id = entry.get("cell_id") or ""
        # cell_id is the record's identity within its dataset, built by the
        # suppression plan; the geography, indicator and group are enough to
        # find the same cell in a derived output.
        cells.add((entry.get("dataset"), cell_id))
    return cells


def test_derived_outputs_do_not_republish_a_suppressed_cell():
    """A suppression applied upstream must hold in every output derived from
    it.

    The explorer payloads and the CSV exports are reshapings of
    context_indicators.json and its siblings. If a derived step runs before
    the suppression stage it will read the pre-suppression figures and
    republish exactly what suppression was about to withhold, while looking
    perfectly released. That is not caught by checking suppressed records for
    stray values, because these records do not claim to be suppressed at all,
    so it is checked here against the audit trail instead.
    """
    suppressed = {}
    context = json.loads(
        (PROCESSED_DIR / "context_indicators.json").read_text("utf-8"))["records"]
    for record in context:
        if record.get("suppressed") is True or record.get(
                "disclosure_status") == "source_suppressed":
            key = (record["geo_id"], record["indicator"], record["year"],
                   record.get("ethnicity") or "overall")
            suppressed[key] = record

    assert suppressed, "the fixture assumes some cell is suppressed"

    offenders = []

    # The explorer payloads.
    for level in ("rgn", "utla", "lad", "pfa"):
        path = PROCESSED_DIR / "explorer" / f"{level}.json"
        if not path.exists():
            continue
        for record in json.loads(path.read_text("utf-8"))["records"]:
            key = (record["geo_id"], record["indicator"], record["year"],
                   record.get("ethnicity") or "overall")
            if key in suppressed and record.get("value") is not None:
                offenders.append(
                    f"explorer/{level}.json: {key} is suppressed in "
                    f"context_indicators.json but carries value="
                    f"{record['value']}")

    # The CSV exports.
    csv_path = PROCESSED_DIR / "csv" / "context-indicators.csv"
    if csv_path.exists():
        import csv as csv_module
        lines = [line for line in csv_path.read_text("utf-8").splitlines()
                 if not line.startswith("#")]
        for row in csv_module.DictReader(lines):
            key = (row["geo_id"], row["indicator"], int(row["year"]),
                   row["ethnicity"] or "overall")
            if key not in suppressed:
                continue
            for field in ("value", "numerator", "rate_per_100",
                          "rate_per_1000", "source_rate"):
                if row.get(field):
                    offenders.append(
                        f"csv/context-indicators.csv: {key} is suppressed "
                        f"but carries {field}={row[field]}")

    assert not offenders, (
        f"{len(offenders)} suppressed cells are republished in a derived "
        "output, which means a derived step ran before the suppression "
        "stage:\n" + "\n".join(offenders[:12]))


def test_the_tracker_does_not_republish_a_suppressed_custody_cell():
    """target_tracker.json derives its ethnicity block from
    custody_monthly.json, so a cell suppressed there must stay hidden here,
    and must lose its share as well as its count: a share against the
    published estate total gives the count back."""
    monthly = json.loads(
        (PROCESSED_DIR / "custody_monthly.json").read_text("utf-8"))["records"]
    hidden = {(r["month"], r["category"]) for r in monthly
              if r["measure"] == "ethnicity"
              and (r.get("suppressed") is True
                   or r.get("disclosure_status") in
                   ("suppressed", "source_suppressed"))}
    assert hidden, "the fixture assumes some custody cell is suppressed"

    tracker = json.loads(
        (PROCESSED_DIR / "target_tracker.json").read_text("utf-8"))["records"]
    offenders = []
    for record in tracker:
        if record.get("block") != "whole_custody_ethnicity_monthly":
            continue
        if (record["month"], record["category"]) not in hidden:
            continue
        for field in ("count", "share"):
            if record.get(field) is not None:
                offenders.append(f"{record['month']} {record['category']}: "
                                 f"{field}={record[field]}")
    assert not offenders, (
        f"{len(offenders)} custody cells suppressed upstream are republished "
        "in the tracker:\n" + "\n".join(offenders[:10]))


def test_no_published_count_sits_below_the_primary_threshold():
    """Rule 1, checked on the outputs rather than on synthetic cells.

    The guard above asserts that a record marked suppressed retains nothing
    a reader could recover the count from. This asserts the converse: that no
    record left unmarked carries a count the rule says must be withheld.
    Without it, an output that never reached the suppression stage passes
    every disclosure test, because each record is internally consistent. It
    is only wrong against the source data, which the tests do not read.

    Found on 4 September 2026. Running the end-to-end smoke test with an
    incomplete data/raw/ aborted the build at step 4 of 13. Suppression is a
    stage after the ingest steps, so the three that had already succeeded had
    written their pre-suppression output to data/processed/, leaving three
    records in remand_outcomes.json with a count below six and suppressed
    false, one of them a count of 5. The full suite passed in that state.
    Nothing was committed and nothing was published, but the only thing
    standing between an aborted build and a commit was that the build had
    failed noisily.

    A count of exactly 0 is a true zero, not a small number, and is left
    alone: see the module docstring of pipeline/suppress.py.
    """
    def counts_in(record: dict):
        """Every value in this record that is a count subject to rule 1.

        Counts appear under a field named count or *_count, and in the
        context layer as the value and numerator of an indicator whose code
        names it a count, such as lac_count and arrest_count.
        """
        for key, value in record.items():
            if key == "count" or key.endswith("_count"):
                yield key, value
        indicator = record.get("indicator")
        if isinstance(indicator, str) and indicator.endswith("_count"):
            for key in ("value", "numerator"):
                if key in record:
                    yield f"{indicator}.{key}", record[key]

    offenders = []
    checked = 0
    for source, record in _processed_records():
        suppressed = (record.get("suppressed") is True
                      or record.get("disclosure_status") in
                      ("suppressed", "source_suppressed"))
        for field, value in counts_in(record):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            checked += 1
            if suppressed:
                continue
            if 0 < value < suppress.PRIMARY_THRESHOLD:
                where = {k: record[k] for k in ("geo_id", "ethnicity", "year")
                         if k in record}
                offenders.append(f"{source}: {field}={value} {where}")

    assert checked > 1000, (
        f"only {checked} counts examined; the guard is not reading the "
        "processed outputs it is meant to cover"
    )
    assert not offenders, (
        f"{len(offenders)} published counts sit below the threshold of "
        f"{suppress.PRIMARY_THRESHOLD} and are not marked suppressed. Run a "
        "complete build: an aborted or narrowed one leaves pre-suppression "
        "data in data/processed/.\n" + "\n".join(offenders[:10])
    )


def test_the_audit_never_carries_a_suppressed_value():
    """The audit is published. Until September 2026 it recorded each
    suppressed cell's original count, which published every figure the
    suppression hid. An entry for a suppressed cell may say which rule
    applied, never what the cell held."""
    result = apply_suppression(
        [
            Cell("inh", "g1", 44, source_suppressed=True),
            Cell("inh_partner", "g1", 23),
            Cell("pri", "g2", 3),
            Cell("pri_partner", "g2", 37),
            Cell("rate", "g3", 80, denominator=20),
        ]
    )
    hidden = {44, 23, 3, 37}
    suppressed = [a for a in result.audit if a["resulting_state"] == "suppressed"]
    assert len(suppressed) == 4
    for entry in suppressed:
        assert entry["original_count"] is None, entry
        numbers = {int(n) for n in re.findall(r"\d+", entry["detail"])}
        assert not numbers & hidden, entry
    # A rate-threshold entry hides the rate, not the count, so its released
    # count may stand.
    rate = next(a for a in result.audit if a["rule"] == "rate-threshold")
    assert rate["original_count"] == 80


def test_the_published_audit_carries_no_suppressed_value():
    """The same guard against the committed output itself."""
    path = REPO_ROOT / "data" / "processed" / "suppression_audit.json"
    records = json.loads(path.read_text("utf-8"))["records"]
    leaking = [
        r["cell_id"] for r in records
        if r["resulting_state"] == "suppressed" and r["original_count"] is not None
    ]
    assert leaking == []
    for r in records:
        if r["rule"] == "primary":
            assert "count between 1 and 5" in r["detail"], r


def test_a_rate_threshold_entry_on_a_suppressed_cell_carries_no_count():
    result = apply_suppression(
        [Cell("small", "g", 4, denominator=40), Cell("partner", "g", 12)])
    entries = [a for a in result.audit if a["cell_id"] == "small"]
    assert {a["rule"] for a in entries} == {"primary", "rate-threshold"}
    assert all(a["original_count"] is None for a in entries)


# --------------------------------------------------------------------------
# Rule 2 across more than one published total
# --------------------------------------------------------------------------
def test_a_cell_under_two_totals_is_protected_in_both():
    """A force-level cell sits in a row (its force) and a column (its ethnic
    group, whose national total is also published). Suppressing by row alone
    leaves column "m" with exactly one suppressed cell, which the national
    total gives back; the column rule suppresses a second."""
    cells = [
        Cell("f1|a", "f1", 3, extra_groups=("col|a",)),
        Cell("f1|m", "f1", 4, extra_groups=("col|m",)),
        Cell("f1|w", "f1", 900, extra_groups=("col|w",)),
        Cell("f2|a", "f2", 2, extra_groups=("col|a",)),
        Cell("f2|m", "f2", 40, extra_groups=("col|m",)),
        Cell("f2|o", "f2", 5, extra_groups=("col|o",)),
        Cell("f2|w", "f2", 800, extra_groups=("col|w",)),
        Cell("f3|m", "f3", 60, extra_groups=("col|m",)),
        Cell("f3|w", "f3", 700, extra_groups=("col|w",)),
    ]
    by = _by_id(apply_suppression(cells))
    # Column m: f1|m is primary; f2|m, the next smallest, joins it.
    assert by["f1|m"]["rule"] == "primary"
    assert by["f2|m"]["rule"] == "secondary"
    # No group of either kind is left holding exactly one suppressed cell.
    membership = {}
    for cell in cells:
        for group in (cell.group, *cell.extra_groups):
            membership.setdefault(group, []).append(cell.cell_id)
    for group, ids in membership.items():
        hidden = sum(1 for i in ids if by[i]["suppressed"])
        open_cells = sum(1 for i in ids if not by[i]["suppressed"])
        assert hidden != 1 or open_cells == 0, group


def test_extra_groups_cascade_until_every_group_is_settled():
    """Protecting a column can open a row, and that row is then protected."""
    cells = [
        Cell("f1|m", "f1", 3, extra_groups=("col|m",)),
        Cell("f1|o", "f1", 4, extra_groups=("col|o",)),
        Cell("f2|m", "f2", 30, extra_groups=("col|m",)),
        Cell("f2|o", "f2", 50, extra_groups=("col|o",)),
        Cell("f2|w", "f2", 500, extra_groups=("col|w",)),
        Cell("f3|w", "f3", 600, extra_groups=("col|w",)),
    ]
    by = _by_id(apply_suppression(cells))
    # f1's two primaries leave columns m and o with one hidden cell each, so
    # f2|m and f2|o are suppressed, which settles row f2 with two hidden.
    assert by["f2|m"]["suppressed"] and by["f2|o"]["suppressed"]
    assert not by["f2|w"]["suppressed"] and not by["f3|w"]["suppressed"]


def test_cells_without_extra_groups_behave_as_before():
    plain = [Cell("a", "g", 3), Cell("b", "g", 50), Cell("c", "g", 70)]
    result = apply_suppression(plain)
    assert [c["rule"] for c in result.cells] == ["primary", "secondary", None]


# --------------------------------------------------------------------------
# Rule 2 on the published outputs: nothing recoverable from a total
# --------------------------------------------------------------------------
def _determined(unknowns: list, equations: list[set]) -> set:
    """The unknowns a set of published totals fixes exactly.

    Each equation is the set of unknowns that one published total sums over,
    after the published cells are subtracted from it. Only the structure is
    needed, not the values: an unknown is recoverable when its unit vector
    lies in the row space of the system, whatever the totals are. The test
    therefore never reads, computes or prints a suppressed figure.
    """
    import numpy as np

    if not unknowns or not equations:
        return set()
    index = {u: i for i, u in enumerate(unknowns)}
    matrix = np.zeros((len(equations), len(unknowns)))
    for row, members in enumerate(equations):
        for member in members:
            matrix[row, index[member]] = 1.0
    rank = np.linalg.matrix_rank(matrix)
    found = set()
    for unknown, column in index.items():
        unit = np.zeros((1, len(unknowns)))
        unit[0, column] = 1.0
        if np.linalg.matrix_rank(np.vstack([matrix, unit])) == rank:
            found.add(unknown)
    return found


def _is_suppressed(record: dict) -> bool:
    return (record.get("suppressed") is True
            or record.get("disclosure_status") in ("suppressed", "source_suppressed"))


def test_determined_finds_a_cell_a_total_gives_back():
    """The helper itself, on the two shapes that matter."""
    # One hidden cell under a published total: recoverable.
    assert _determined(["a"], [{"a"}]) == {"a"}
    # Two hidden cells under one total: only their sum is known.
    assert _determined(["a", "b"], [{"a", "b"}]) == set()
    # A second total over one of them alone gives both back.
    assert _determined(["a", "b"], [{"a", "b"}, {"a"}]) == {"a", "b"}


def _remand_system(rri_rows: list[dict]):
    """Unknowns and published totals over the suppressed remand cells."""
    remand = json.loads((PROCESSED_DIR / "remand_outcomes.json").read_text("utf-8"))["records"]
    cell_id = lambda r: (r["year"], r["remand_type"], r["breakdown"],  # noqa: E731
                         r["ethnicity"], r["sex"], r["age_band"])
    unknowns = [cell_id(r) for r in remand if _is_suppressed(r)]
    equations = []
    # Each breakdown of a remand type sums to that type's published total.
    totals = {(r["year"], r["remand_type"]) for r in remand
              if r["breakdown"] == "total" and not _is_suppressed(r)}
    groups = {}
    for record in remand:
        if record["breakdown"] == "total":
            continue
        groups.setdefault(
            (record["year"], record["remand_type"], record["breakdown"]), []
        ).append(record)
    for (year, remand_type, _), members in groups.items():
        if (year, remand_type) in totals:
            equations.append({cell_id(r) for r in members if _is_suppressed(r)})
    # A remand RRI row's total sums one ethnic group across remand types.
    for row in rri_rows:
        if (row["provenance"] != "prism_r_derived" or row["decision_point"] != "remand"
                or row["total"] is None):
            continue
        equations.append({
            cell_id(r) for r in remand
            if r["breakdown"] == "ethnicity" and r["year"] == row["year"]
            and r["ethnicity"] == row["ethnicity"] and _is_suppressed(r)})
    return unknowns, [e for e in equations if e]


def _home_office_system(rri_rows: list[dict]):
    """Unknowns and published totals over suppressed force-level cells.

    A force's overall count also includes records of not-stated ethnicity,
    which PRISM-R publishes nationally but not by force, so each force with
    a suppressed cell carries one more unknown and the national not-stated
    figure is one more total.
    """
    context = json.loads((PROCESSED_DIR / "context_indicators.json").read_text("utf-8"))["records"]
    indicator_of = {"stop_search": "stop_search_rate", "arrest": "arrest_count"}
    unknowns, equations = [], []
    for decision_point, indicator in indicator_of.items():
        cells = [r for r in context
                 if r["indicator"] == indicator and r["breakdown"] == "by_ethnicity"]
        hidden = [r for r in cells if _is_suppressed(r)]
        cell_id = lambda r: (indicator, r["geo_id"], r["ethnicity"])  # noqa: E731
        unknowns += [cell_id(r) for r in hidden]
        forces = sorted({r["geo_id"] for r in hidden})
        unknowns += [(indicator, force, "not stated") for force in forces]
        for force in forces:
            equations.append(
                {cell_id(r) for r in hidden if r["geo_id"] == force}
                | {(indicator, force, "not stated")})
        equations.append({(indicator, force, "not stated") for force in forces})
        for row in rri_rows:
            if (row["provenance"] == "prism_r_derived"
                    and row["decision_point"] == decision_point
                    and row["events"] is not None):
                equations.append({cell_id(r) for r in hidden
                                  if r["ethnicity"] == row["ethnicity"]})
        # The explorer's national comparator is the Home Office national
        # total for the group: one more published total over its cells.
        for ethnicity in _explorer_national_groups(indicator):
            equations.append({cell_id(r) for r in hidden
                              if r["ethnicity"] == ethnicity})
    return unknowns, [e for e in equations if e]


def _explorer_national_groups(indicator: str) -> set:
    """Ethnic groups for which explorer/pfa.json publishes a national value."""
    rows = json.loads(
        (PROCESSED_DIR / "explorer" / "pfa.json").read_text("utf-8"))["records"]
    return {r["ethnicity"] for r in rows
            if r["indicator"] == indicator and r["ethnicity"] != "overall"
            and r.get("national_value") is not None}


def test_the_explorer_comparator_is_the_national_total_and_exposes_nothing():
    """explorer/pfa.json carries the Home Office national total as each
    arrest and stop and search row's national_value, the same figure as
    rri.json. That is safe only while no ethnic group has exactly one
    suppressed force cell, which is asserted here directly as well as
    through the system of totals above."""
    rri = json.loads((PROCESSED_DIR / "rri.json").read_text("utf-8"))["records"]
    context = json.loads(
        (PROCESSED_DIR / "context_indicators.json").read_text("utf-8"))["records"]
    pfa = json.loads(
        (PROCESSED_DIR / "explorer" / "pfa.json").read_text("utf-8"))["records"]
    population = {r["ethnicity"]: r["total"] for r in rri
                  if r["decision_point"] == "arrest"
                  and r["provenance"] == "prism_r_derived"}
    for decision_point, indicator in (("stop_search", "stop_search_rate"),
                                      ("arrest", "arrest_count")):
        events = {r["ethnicity"]: r["events"] for r in rri
                  if r["decision_point"] == decision_point
                  and r["provenance"] == "prism_r_derived"}
        groups = _explorer_national_groups(indicator)
        assert groups == set(events)
        for ethnicity in groups:
            values = {r["national_value"] for r in pfa
                      if r["indicator"] == indicator and r["ethnicity"] == ethnicity}
            expected = (events[ethnicity] if indicator == "arrest_count"
                        else round(events[ethnicity] / population[ethnicity] * 1000, 5))
            assert values == {expected}, (indicator, ethnicity)
            hidden = sum(1 for r in context if r["indicator"] == indicator
                         and r["ethnicity"] == ethnicity and _is_suppressed(r))
            assert hidden != 1, (
                f"{indicator}, {ethnicity}: one suppressed force cell under a "
                "published national total")


def test_no_published_total_gives_back_a_suppressed_cell():
    """Rule 2, checked across files: no suppressed cell may be recoverable
    by subtraction from any total PRISM-R publishes.

    The totals that matter sit in a different file from the cells. rri.json
    publishes, as the events and total of an index row, the national sum of
    force-level arrest and stop and search cells, and the sum of a group's
    remand decisions across remand types. Until December 2026 two of those
    sums ran over exactly one suppressed cell: the Other group's remand
    total, and national Mixed arrests. Both are recorded under Corrections
    in docs/methods.md.
    """
    rri = json.loads((PROCESSED_DIR / "rri.json").read_text("utf-8"))["records"]
    for name, (unknowns, equations) in {
        "remand_outcomes.json": _remand_system(rri),
        "context_indicators.json": _home_office_system(rri),
    }.items():
        cells = {u for u in unknowns if u[-1] != "not stated"}
        exposed = _determined(unknowns, equations) & cells
        assert not exposed, (
            f"{len(exposed)} suppressed cells in {name} are recoverable by "
            f"subtraction from published totals: {sorted(map(str, exposed))[:5]}")


def test_the_remand_total_that_was_withheld_would_expose_a_cell():
    """The test above has teeth: put the withheld total back and it fails.

    The row withheld from rri.json is given a placeholder total, which is
    all the structural check needs, and the suppressed remand cell it sums
    over becomes recoverable again.
    """
    rri = json.loads((PROCESSED_DIR / "rri.json").read_text("utf-8"))["records"]
    withheld = [r for r in rri if r.get("suppressed") is True
                and r["decision_point"] == "remand"]
    assert withheld, "expected a withheld child remand RRI row"
    restored = [dict(r, total=0) if r in withheld else r for r in rri]
    unknowns, equations = _remand_system(restored)
    assert _determined(unknowns, equations), (
        "restoring the withheld total should make a suppressed cell recoverable")


def test_a_withheld_rri_row_carries_nothing_and_says_why():
    rri = json.loads((PROCESSED_DIR / "rri.json").read_text("utf-8"))["records"]
    for row in rri:
        if row.get("suppressed") is not True:
            continue
        for field in ("rri", "ci_lower", "ci_upper", "significance_flag",
                      "events", "total"):
            assert row[field] is None, (row["decision_point"], row["ethnicity"], field)
        assert row["disclosure_status"] == "suppressed"
        assert "Table 6.1" in row["disclosure_note"]
