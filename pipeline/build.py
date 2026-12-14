"""Orchestrate the full PRISM-R pipeline: one command, reproducible build.

Runs every ingest and compute step in dependency order, validates each
output, and writes a provenance manifest. After this, the whole pipeline is
reproducible with:

    python pipeline/build.py

Step order (dependency-ordered; the order is checked at runtime):

  1. ingest_yjb.py        geographies.json, remand_outcomes.json
  2. build_crosswalk.py   geo_crosswalk.json        (needs geographies.json)
  3. build_force_boundaries.py  force_boundaries.json  (needs geographies.json)
  3b. build_explorer_boundaries.py  boundaries/*.topo.json (needs 1, 2)
  4. ingest_ycs.py        custody_monthly.json, custody_episodes_ending.json,
                          custody_episode_length.json
  5. ingest_ons.py        populations.json
  6. ingest_dfe.py        ethnicity_crosswalk.json, context_indicators.json
  7. ingest_home_office.py  context_indicators.json (merge; needs 2, 5, 6)
  8. ingest_imd.py        context_indicators.json   (merge; needs 6)
  9. compute_rri.py       rri.json                  (needs 1, 5, 6, 7, 8)
Disclosure control then runs as a stage. The steps that derive their
outputs from suppressed data run after it, and are marked
after_suppression; the requirement is derived from each step's declared
reads rather than trusted, see suppression_ordering_issues().

  10. compute_target.py   target_tracker.json       (needs 1, 4)
  11. build_explorer.py   explorer/*.json           (needs 2, 5, 6, 7, 8)
  12. build_csv_exports.py  csv/*.csv                (needs every output it
                          exports)

There is no separate Welsh ingest: ingest_dfe.py ingests English and Welsh
exclusions and looked-after children together, because context_indicators.json
is co-written by indicator code and a second writer owning the same codes
would overwrite the first. context_indicators.json is co-written by steps 4
to 6; each owns its indicator codes and preserves the others' records.

Outputs go to data/processed/ only; the build never writes to data/raw/.

CLI flags:
  --dry-run         print the planned step order and exit
  --only STEP       run a single step by name (yjb, crosswalk, boundaries,
                    ycs, ons, dfe, home_office, imd, rri, target,
                    explorer_boundaries, explorer, csv_exports)
  --from STEP       start at STEP and run every step after it
  --clean           remove every generated file in data/processed/ and exit
  --fetch           run the fetch layer (pipeline/fetch.py) first, so the
                    fast-refreshing raw sources are brought up to date before
                    ingest. Default behaviour stays offline, using the local
                    data/raw/ files.

The build writes data/processed/manifest.json (the provenance record) and
data/processed/build.log (the run log). build.log is a runtime artefact and
is git-ignored; manifest.json is the committed provenance record.

manifest.json is written only by a complete, successful build: every step in
STEPS ran and every validation gate passed. A build that fails part way, or
one narrowed by --only or --from, writes data/processed/manifest.partial.json
instead, which is git-ignored. The committed record therefore always describes
a whole build, and a failed run in a working copy cannot leave a truncated
provenance record staged for commit.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_DIR = REPO_ROOT / "pipeline"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
MANIFEST = PROCESSED_DIR / "manifest.json"
# An incomplete build writes here instead of over the committed record. See
# write_manifest: manifest.json is only ever written by a complete, successful
# build, so a failed or partial run cannot degrade the provenance of the last
# good one.
MANIFEST_PARTIAL = PROCESSED_DIR / "manifest.partial.json"
BUILD_LOG = PROCESSED_DIR / "build.log"
SUPPRESSION_AUDIT = PROCESSED_DIR / "suppression_audit.json"

SCHEMA_VERSION = "1.0.0"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from pipeline.suppress import Cell, apply_suppression  # noqa: E402

log = logging.getLogger("prism_r.build")


# --------------------------------------------------------------------------
# Pipeline definition
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Step:
    """One pipeline step: a script, what it produces, and what it needs.

    reads names the processed files the step consumes. It exists so the
    ordering rule below can be checked mechanically rather than trusted: a
    step that reads a file which disclosure control rewrites must run after
    that stage, or it will read the pre-suppression figures and republish
    what suppression is about to withhold. Leave it empty for a step that
    reads only raw sources.

    after_suppression marks such a step. dependency_issues() derives the
    requirement from reads and SUPPRESSION_PLANS, so a new step inherits the
    check without anyone remembering to add it to a list.
    """

    name: str
    script: str
    produces: tuple[str, ...]
    depends_on: tuple[str, ...]
    reads: tuple[str, ...] = ()
    after_suppression: bool = False


STEPS: tuple[Step, ...] = (
    Step("yjb", "ingest_yjb.py",
         ("geographies.json", "remand_outcomes.json"), ()),
    Step("crosswalk", "build_crosswalk.py",
         ("geo_crosswalk.json",), ("yjb",),
         reads=("geographies.json",)),
    Step("boundaries", "build_force_boundaries.py",
         ("force_boundaries.json",), ("yjb",),
         reads=("geographies.json",)),
    Step("explorer_boundaries", "build_explorer_boundaries.py",
         ("boundaries/lad.topo.json", "boundaries/utla.topo.json",
          "boundaries/pfa.topo.json", "boundaries/rgn.topo.json"),
         ("yjb", "crosswalk"),
         reads=("geographies.json", "geo_crosswalk.json")),
    Step("ycs", "ingest_ycs.py",
         ("custody_monthly.json", "custody_episodes_ending.json",
          "custody_episode_length.json"), ()),
    Step("ons", "ingest_ons.py",
         ("populations.json",), (),
         reads=("ethnicity_crosswalk.json",)),
    Step("dfe", "ingest_dfe.py",
         ("ethnicity_crosswalk.json", "context_indicators.json"), ("crosswalk",),
         reads=("geo_crosswalk.json",)),
    Step("home_office", "ingest_home_office.py",
         ("context_indicators.json",), ("dfe", "ons", "crosswalk", "yjb"),
         reads=("geographies.json", "geo_crosswalk.json", "populations.json")),
    Step("imd", "ingest_imd.py",
         ("context_indicators.json",), ("dfe",),
         reads=("geo_crosswalk.json",)),
    Step("rri", "compute_rri.py",
         ("rri.json",), ("yjb", "ons", "dfe", "home_office", "imd"),
         reads=("populations.json", "geographies.json")),
    Step("target", "compute_target.py",
         ("target_tracker.json",), ("yjb", "ycs"),
         reads=("custody_monthly.json", "custody_episode_length.json",
                "custody_episodes_ending.json", "remand_outcomes.json"),
         after_suppression=True),
    Step("explorer", "build_explorer.py",
         ("explorer/index.json", "explorer/rgn.json", "explorer/utla.json",
          "explorer/lad.json", "explorer/pfa.json"),
         ("crosswalk", "ons", "dfe", "home_office", "imd"),
         # The stop and search and arrest comparators are read from the Home
         # Office source tables, not from context_indicators.json.
         reads=("geographies.json", "geo_crosswalk.json", "populations.json",
                "context_indicators.json"),
         after_suppression=True),
    Step("csv_exports", "build_csv_exports.py",
         ("csv/road-to-remand-cascade.csv", "csv/remand-outcomes.csv",
          "csv/remand-target-tracker.csv", "csv/remand-duration.csv",
          "csv/context-indicators.csv", "csv/child-population.csv"),
         ("yjb", "ons", "dfe", "home_office", "imd", "rri", "target", "ycs"),
         reads=("rri.json", "remand_outcomes.json", "target_tracker.json",
                "custody_episode_length.json", "context_indicators.json",
                "populations.json"),
         after_suppression=True),
)

# Every processed output, in a stable manifest order.
PROCESSED_OUTPUTS: tuple[str, ...] = (
    "geographies.json",
    "geo_crosswalk.json",
    "force_boundaries.json",
    "boundaries/lad.topo.json",
    "boundaries/utla.topo.json",
    "boundaries/pfa.topo.json",
    "boundaries/rgn.topo.json",
    "custody_monthly.json",
    "custody_episodes_ending.json",
    "custody_episode_length.json",
    "remand_outcomes.json",
    "populations.json",
    "ethnicity_crosswalk.json",
    "context_indicators.json",
    "rri.json",
    "target_tracker.json",
    "explorer/index.json",
    "explorer/rgn.json",
    "explorer/utla.json",
    "explorer/lad.json",
    "explorer/pfa.json",
    "csv/road-to-remand-cascade.csv",
    "csv/remand-outcomes.csv",
    "csv/remand-target-tracker.csv",
    "csv/remand-duration.csv",
    "csv/context-indicators.csv",
    "csv/child-population.csv",
)

# Validation gate: minimum record count per output. ethnicity_crosswalk.json
# carries mappings rather than a records array and is validated separately.
MIN_RECORDS: dict[str, int] = {
    "geographies.json": 200,
    "geo_crosswalk.json": 300,
    "force_boundaries.json": 42,
    "custody_monthly.json": 2500,
    "custody_episodes_ending.json": 40,
    "custody_episode_length.json": 200,
    "remand_outcomes.json": 60,
    "populations.json": 9000,
    "context_indicators.json": 3700,
    "rri.json": 40,
    "target_tracker.json": 900,
    "explorer/rgn.json": 200,
    "explorer/utla.json": 4000,
    "explorer/lad.json": 2000,
    "explorer/pfa.json": 400,
}


# --------------------------------------------------------------------------
# Provenance, for the manifest
# --------------------------------------------------------------------------
_YJS = {
    "description": "YJB and MoJ Youth Justice Statistics 2024 to 2025",
    "url": "https://www.gov.uk/government/statistics/youth-justice-statistics-2024-to-2025",
    "reference_period": "year ending March 2025",
    "publication_date": "2026-01-29",
    "retrieval_date": "2026-05-16",
}
# The YCS entry is refreshed from the build's own outputs before the manifest
# is written, see _refresh_ycs_provenance: the report is monthly and fetched
# automatically, so a literal edition here would go stale on the first
# refresh and the manifest would describe a build that no longer existed.
_YCS = {
    "description": "MoJ Youth Custody Service, monthly youth custody report",
    "url": "https://www.gov.uk/government/publications/youth-custody-data",
    "reference_period": "monthly, April 2000 onward; the latest month is "
    "provisional",
    "publication_date": "",
    "retrieval_date": "",
}


def _refresh_ycs_provenance() -> None:
    """Fill the YCS provenance from custody_monthly.json and the fetch manifest.

    Updated in place because the PROVENANCE table holds references to this
    one dict for every output derived from the report. Falls back to the
    generic wording if the files are absent, which only happens in a build
    that failed before the ycs step and writes no complete manifest anyway.
    """
    try:
        meta = json.loads((PROCESSED_DIR / "custody_monthly.json")
                          .read_text(encoding="utf-8"))["meta"]
    except (OSError, ValueError, KeyError):
        return
    edition = meta.get("source_edition") or ""
    published = (meta.get("source_publication_date") or "")[:10]
    retrieved = ""
    try:
        entry = json.loads((REPO_ROOT / "data" / "raw" / "fetch_manifest.json")
                           .read_text(encoding="utf-8"))["sources"]["ycs"]
        retrieved = (entry.get("retrieved_at") or "")[:10]
    except (OSError, ValueError, KeyError):
        pass
    _YCS.update({
        "description": "MoJ Youth Custody Service, monthly youth custody "
                       f"report, {edition} edition" if edition else
                       _YCS["description"],
        "reference_period": f"monthly, April 2000 to {edition}; the latest "
                            "month is provisional" if edition else
                            _YCS["reference_period"],
        "publication_date": published,
        "retrieval_date": retrieved,
    })
_ONS_BOUNDARIES = {
    "description": "ONS Open Geography portal, December 2023 boundaries, "
    "ultra-generalised clipped (BUC)",
    "url": "https://geoportal.statistics.gov.uk/",
    "reference_period": "December 2023 administrative geography",
    "publication_date": "2024",
    "retrieval_date": "2026-09-03",
}
_HOME_OFFICE = {
    "description": "Home Office Police powers and procedures, stop and search and arrests",
    "url": "https://www.gov.uk/government/statistics/stop-and-search-arrests-and-mental-health-detentions-march-2025",
    "reference_period": "year ending 31 March 2025",
    "publication_date": "2025-11-06",
    "retrieval_date": "2026-05-17",
}

_CENSUS = {
    "description": "ONS Census 2021, dataset RM032, ethnic group by sex by age",
    "url": "https://www.ons.gov.uk/datasets/RM032",
    "reference_period": "Census day, 21 March 2021",
    "publication_date": "2023-03-28",
    "retrieval_date": "2026-05-17",
}
_DFE_EXCLUSIONS = {
    "description": "DfE Suspensions and permanent exclusions in England",
    "url": "https://explore-education-statistics.service.gov.uk/find-statistics/"
    "suspensions-and-permanent-exclusions-in-england",
    "reference_period": "academic years 2023/24 and 2024/25",
    "publication_date": "2026-07-09",
    "retrieval_date": "2026-09-03",
}
_EXPLORER_SOURCES = [_DFE_EXCLUSIONS, _CENSUS, _HOME_OFFICE, _ONS_BOUNDARIES]

PROVENANCE: dict[str, list[dict]] = {
    "geographies.json": [
        {**_YJS, "description": "YJB Youth Justice Statistics 2024 to 2025; "
         "gov.uk youth justice services directory"},
    ],
    "geo_crosswalk.json": [
        {
            "description": "ONS lookup table for UK Authority Codes 2024 (FOI-2024-2008)",
            "url": "https://www.ons.gov.uk/aboutus/transparencyandgovernance/freedomofinformationfoi/lookuptableforukauthoritycodes2024",
            "reference_period": "2024 local authority and police force geography",
            "publication_date": "2024-05-20",
            "retrieval_date": "2026-05-17",
        },
    ],
    "force_boundaries.json": [
        {
            "description": "ONS Open Geography portal, Police Force Areas "
            "(December 2023), generalised clipped boundaries (BGC)",
            "url": "https://geoportal.statistics.gov.uk/",
            "reference_period": "December 2023 police force geography, unchanged since",
            "publication_date": "2024",
            "retrieval_date": "2026-05-18",
        },
    ],
    "boundaries/lad.topo.json": [_ONS_BOUNDARIES],
    "boundaries/utla.topo.json": [_ONS_BOUNDARIES],
    "boundaries/pfa.topo.json": [_ONS_BOUNDARIES],
    "boundaries/rgn.topo.json": [_ONS_BOUNDARIES],
    "custody_monthly.json": [_YCS],
    "custody_episodes_ending.json": [_YCS],
    "custody_episode_length.json": [_YCS],
    "remand_outcomes.json": [
        {**_YJS, "description": "YJB Youth Justice Statistics 2024 to 2025, "
         "remand and outcomes tables"},
    ],
    "populations.json": [
        {
            "description": "ONS Census 2021, dataset RM032, ethnic group by sex "
            "by age, via the ONS filter service",
            "url": "https://www.ons.gov.uk/datasets/RM032",
            "reference_period": "Census day, 21 March 2021",
            "publication_date": "2023-03-28",
            "retrieval_date": "2026-05-17",
        },
    ],
    "ethnicity_crosswalk.json": [
        {
            "description": "ONS Census 2021 and DfE school census ethnicity "
            "classifications, rolled up to the YJB five groups",
            "url": "",
            "reference_period": "classification crosswalk, not a dated dataset",
            "publication_date": None,
            "retrieval_date": "2026-05-17",
        },
    ],
    "context_indicators.json": [
        {
            "description": "DfE Suspensions and permanent exclusions in England",
            "url": "https://explore-education-statistics.service.gov.uk/find-statistics/suspensions-and-permanent-exclusions-in-england",
            "reference_period": "academic years 2023/24 and 2024/25",
            "publication_date": "2026-07-09",
            "retrieval_date": "2026-09-03",
        },
        {
            "description": "DfE Children looked after in England including adoptions",
            "url": "https://explore-education-statistics.service.gov.uk/find-statistics/children-looked-after-in-england-including-adoptions",
            "reference_period": "year ending 31 March 2025",
            "publication_date": "2025-11-26",
            "retrieval_date": "2026-05-17",
        },
        {
            "description": "StatsWales, Welsh Government, permanent and fixed-term "
            "exclusions from schools",
            "url": "https://www.gov.wales/permanent-and-fixed-term-exclusions-schools",
            "reference_period": "academic year 2023/24",
            "publication_date": "2025-11-01",
            "retrieval_date": "2026-05-17",
        },
        {
            "description": "StatsWales, Children looked after on 31 March by ethnicity",
            "url": "https://www.gov.wales/children-looked-after-local-authorities",
            "reference_period": "year ending 31 March 2024",
            "publication_date": "2026-01-30",
            "retrieval_date": "2026-05-17",
        },
        {**_HOME_OFFICE, "description": "Home Office Police powers and procedures, "
         "stop and search open data tables"},
        {**_HOME_OFFICE, "description": "Home Office Police powers and procedures, "
         "arrests open data tables"},
        {
            "description": "MHCLG English Indices of Deprivation 2025, IDACI "
            "supplementary index",
            "url": "https://www.gov.uk/government/statistics/english-indices-of-deprivation-2025",
            "reference_period": "income data financial year 2022/23",
            "publication_date": "2025-10-30",
            "retrieval_date": "2026-05-17",
        },
        {
            "description": "Welsh Index of Multiple Deprivation 2019, income "
            "deprivation for children indicator",
            "url": "https://www.gov.wales/welsh-index-multiple-deprivation-2025",
            "reference_period": "income data financial year 2016/17",
            "publication_date": "2019-11-27",
            "retrieval_date": "2026-05-17",
        },
    ],
    "target_tracker.json": [
        _YCS,
        {**_YJS, "description": "YJB Youth Justice Statistics 2024 to 2025, "
         "remand episodes (chapter 6)"},
    ],
    # The explorer is a reshaping of context_indicators.json and
    # populations.json for the map, so it inherits their provenance.
    # The CSV exports are the same figures in another format, so each
    # inherits the provenance of the output it is derived from.
    "csv/road-to-remand-cascade.csv": [_YJS, _HOME_OFFICE, _CENSUS],
    "csv/remand-outcomes.csv": [_YJS],
    "csv/remand-target-tracker.csv": [_YCS],
    "csv/remand-duration.csv": [_YCS],
    "csv/context-indicators.csv": _EXPLORER_SOURCES,
    "csv/child-population.csv": [_CENSUS],
    "explorer/index.json": _EXPLORER_SOURCES,
    "explorer/rgn.json": _EXPLORER_SOURCES,
    "explorer/utla.json": _EXPLORER_SOURCES,
    "explorer/lad.json": _EXPLORER_SOURCES,
    "explorer/pfa.json": _EXPLORER_SOURCES,
    "rri.json": [
        {
            "description": "MoJ Statistics on Ethnicity and the Criminal Justice "
            "System 2024",
            "url": "https://www.gov.uk/government/statistics/ethnicity-and-the-criminal-justice-system-2024",
            "reference_period": "calendar year 2024",
            "publication_date": "2025-11-27",
            "retrieval_date": "2026-05-17",
        },
        {**_YJS, "description": "YJB Youth Justice Statistics 2024 to 2025, "
         "sentencing and remand tables"},
        {**_HOME_OFFICE, "description": "Home Office Police powers and procedures, "
         "stop and search and arrests open data"},
    ],
    "suppression_audit.json": [
        {
            "description": "PRISM-R disclosure control audit, every suppression "
            "decision across the count-bearing outputs, generated by the build",
            "url": "",
            "reference_period": "applies to the outputs of this build",
            "publication_date": None,
            "retrieval_date": "2026-05-18",
        },
    ],
}

# Files listed in the manifest: the seven step outputs plus the suppression
# audit, which is written by the build's suppression stage, not by a step.
MANIFEST_OUTPUTS: tuple[str, ...] = PROCESSED_OUTPUTS + ("suppression_audit.json",)

# Everything the build writes into data/processed/, which is everything
# --clean removes. Derived from the outputs above rather than listed again,
# because a clean that misses a file leaves stale data behind that looks
# freshly built: the subdirectories were missed for exactly that reason when
# the explorer and CSV steps were added.
GENERATED_FILES: tuple[str, ...] = MANIFEST_OUTPUTS + (
    MANIFEST.name, MANIFEST_PARTIAL.name, BUILD_LOG.name)


def clean_processed() -> int:
    """Remove every file the build generates, and any directory left empty.

    data/processed/.gitkeep is not generated and stays, so the directory
    survives in a clone with no build in it.
    """
    removed = 0
    for name in GENERATED_FILES:
        path = PROCESSED_DIR / name
        if path.exists():
            path.unlink()
            removed += 1
    for directory in sorted(
            (d for d in PROCESSED_DIR.rglob("*") if d.is_dir()),
            key=lambda d: len(d.parts), reverse=True):
        if not any(directory.iterdir()):
            directory.rmdir()
    leftover = sorted(
        p.relative_to(PROCESSED_DIR).as_posix()
        for p in PROCESSED_DIR.rglob("*")
        if p.is_file() and p.name != ".gitkeep")
    print(f"removed {removed} generated files from data/processed/")
    if leftover:
        print("left in place, not declared as generated: "
              + ", ".join(leftover))
    return 0


# --------------------------------------------------------------------------
# Dependency graph
# --------------------------------------------------------------------------
def dependency_issues() -> list[str]:
    """Check the step graph: unique names, known deps, valid acyclic order.

    Every dependency must reference a known step and must appear earlier in
    STEPS. If every dependency precedes its dependant, the listed order is a
    valid topological sort and the graph is therefore acyclic.
    """
    issues: list[str] = []
    names = [s.name for s in STEPS]
    if len(names) != len(set(names)):
        issues.append("step names are not unique")
    seen: set[str] = set()
    for step in STEPS:
        for dep in step.depends_on:
            if dep not in names:
                issues.append(f"step {step.name!r} depends on unknown step {dep!r}")
            elif dep not in seen:
                issues.append(
                    f"step {step.name!r} depends on {dep!r}, which is not run earlier"
                )
        seen.add(step.name)
    produced = {output for step in STEPS for output in step.produces}
    for output in PROCESSED_OUTPUTS:
        if output not in produced:
            issues.append(f"manifest output {output!r} is produced by no step")
    issues.extend(suppression_ordering_issues())
    return issues


def suppression_ordering_issues() -> list[str]:
    """Check that no step reads suppression-controlled data too early.

    Disclosure control rewrites the files named in SUPPRESSION_PLANS, as a
    stage between the ordinary steps and the derived ones. A step that reads
    one of those files therefore sees different data depending on when it
    runs, and there are exactly two correct answers:

      before  the step's own output is itself covered by a plan, so the
              suppression stage will process what it writes. compute_rri
              was of this kind until December 2026; it now reads its counts
              from the source tables and no suppression-controlled file.
      after   the step's output is not covered by any plan, so nothing
              downstream will clean it. It must therefore read data that has
              already been through the stage, or it will republish figures
              the stage is about to withhold.

    The requirement is derived from each step's declared reads and produces,
    not from a list of step names, so a new step is checked the moment it is
    added. The failure this catches is the 3 September 2026 defect recorded
    in docs/methods.md: two derived steps sat in the ordinary list and
    republished 141 suppressed cells.
    """
    controlled = {plan.filename for plan in SUPPRESSION_PLANS}
    issues: list[str] = []
    for step in STEPS:
        reads_controlled = sorted(set(step.reads) & controlled)
        output_is_controlled = bool(set(step.produces) & controlled)
        if reads_controlled and not output_is_controlled and not step.after_suppression:
            issues.append(
                f"step {step.name!r} reads suppression-controlled "
                f"{reads_controlled} and produces {list(step.produces)}, which "
                "disclosure control does not process, so it must be marked "
                "after_suppression or it will republish suppressed figures")
        if step.after_suppression and output_is_controlled:
            issues.append(
                f"step {step.name!r} is marked after_suppression but produces "
                f"{sorted(set(step.produces) & controlled)}, which the "
                "suppression stage processes; it would never be suppressed")
        unknown = sorted(set(step.reads) - set(PROCESSED_OUTPUTS))
        if unknown:
            issues.append(
                f"step {step.name!r} declares reads of {unknown}, which no "
                "step produces")
    return issues


def step_by_name(name: str) -> Step | None:
    return next((s for s in STEPS if s.name == name), None)


def planned_steps(only: str | None, from_: str | None) -> list[Step]:
    """The steps to run, given --only and --from."""
    if only is not None:
        step = step_by_name(only)
        return [step] if step else []
    if from_ is not None:
        names = [s.name for s in STEPS]
        if from_ not in names:
            return []
        start = names.index(from_)
        return list(STEPS[start:])
    return list(STEPS)


# --------------------------------------------------------------------------
# Running and validating a step
# --------------------------------------------------------------------------
def run_step(step: Step) -> dict:
    """Run one pipeline script as a subprocess. Returns a result dict."""
    started = time.monotonic()
    completed = subprocess.run(
        [sys.executable, str(PIPELINE_DIR / step.script)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    return {
        "name": step.name,
        "script": f"pipeline/{step.script}",
        "status": "ok" if completed.returncode == 0 else "failed",
        "return_code": completed.returncode,
        "duration_seconds": round(time.monotonic() - started, 2),
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def _validate_csv(filename: str, path: Path) -> tuple[bool, str]:
    """A CSV export: it must have the provenance columns, at least one data
    row, and no suppressed row carrying a figure."""
    import csv as csv_module
    text = path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    if len(lines) < 2:
        return False, f"{filename}: no data rows"
    reader = csv_module.DictReader(lines)
    required = {"source", "reference_period", "disclosure_status"}
    missing = required - set(reader.fieldnames or [])
    if missing:
        return False, f"{filename}: missing provenance columns {sorted(missing)}"
    figures = ("value", "count", "population", "remand", "numerator",
               "rate_per_100", "rate_per_1000", "source_rate",
               "rolling_avg_12m", "rri", "ci_lower", "ci_upper", "events",
               "total", "significance_flag")
    rows = list(reader)
    for row in rows:
        if row.get("disclosure_status") not in ("suppressed", "source_suppressed"):
            continue
        for field in figures:
            if row.get(field):
                return False, (f"{filename}: a suppressed row carries "
                               f"{field}={row[field]}")
    return True, (f"{filename}: {len(rows)} rows, provenance columns present, "
                  f"no suppressed figure")


def validate_output(filename: str) -> tuple[bool, str]:
    """Validate one processed output: it parses, and meets schema expectations.

    Every output must be a JSON object with a meta block. Record-bearing files
    must have a records array of at least the expected size; the ethnicity
    crosswalk must have a non-empty mappings object.
    """
    path = PROCESSED_DIR / filename
    if not path.exists():
        return False, f"{filename}: not written"
    if filename.startswith("csv/"):
        return _validate_csv(filename, path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return False, f"{filename}: invalid JSON ({error})"
    if filename == "explorer/index.json":
        geographies = payload.get("geographies")
        if not isinstance(geographies, list) or len(geographies) < 500:
            return False, f"{filename}: expected the full geography index"
        size_kb = path.stat().st_size / 1024
        return True, f"{filename}: {len(geographies)} geographies, {size_kb:.0f} KB"
    if filename.startswith("explorer/"):
        records = payload.get("records")
        minimum = MIN_RECORDS.get(filename, 1)
        if not isinstance(records, list) or len(records) < minimum:
            return False, (f"{filename}: {len(records) if isinstance(records, list) else 'no'} "
                           f"records, below the expected {minimum}")
        size_kb = path.stat().st_size / 1024
        if size_kb > 2048:
            return False, f"{filename}: {size_kb:.0f} KB exceeds the 2 MB budget"
        return True, f"{filename}: {len(records)} records, {size_kb:.0f} KB"
    if filename.startswith("boundaries/"):
        # TopoJSON: no meta/records block, but it carries a prism_r stamp and
        # must decode as a topology with at least one geography.
        stamp = payload.get("prism_r", {})
        objects = payload.get("objects", {}).get("data", {}).get("geometries", [])
        if payload.get("type") != "Topology" or not objects:
            return False, f"{filename}: not a TopoJSON topology with geographies"
        if len(objects) != stamp.get("features"):
            return False, (f"{filename}: {len(objects)} geographies but the "
                           f"stamp claims {stamp.get('features')}")
        size_kb = path.stat().st_size / 1024
        if size_kb > 400:
            return False, f"{filename}: {size_kb:.0f} KB exceeds the 400 KB budget"
        return True, f"{filename}: {len(objects)} geographies, {size_kb:.0f} KB"
    if not isinstance(payload, dict) or "meta" not in payload:
        return False, f"{filename}: missing meta block"
    if filename == "ethnicity_crosswalk.json":
        mappings = payload.get("mappings")
        if not isinstance(mappings, dict) or not mappings:
            return False, f"{filename}: missing or empty mappings"
        return True, f"{filename}: {len(mappings)} mappings"
    records = payload.get("records")
    if not isinstance(records, list):
        return False, f"{filename}: missing records array"
    minimum = MIN_RECORDS.get(filename, 1)
    if len(records) < minimum:
        return False, f"{filename}: {len(records)} records, below the expected {minimum}"
    return True, f"{filename}: {len(records)} records"


def suppression_warnings(filename: str) -> list[str]:
    """Non-fatal notes: indicators carrying source-suppressed cells."""
    if filename != "context_indicators.json":
        return []
    payload = json.loads((PROCESSED_DIR / filename).read_text(encoding="utf-8"))
    notes = []
    for indicator, counts in payload.get("meta", {}).get("indicators", {}).items():
        suppressed = counts.get("source_suppressed", 0)
        if suppressed:
            notes.append(
                f"{indicator}: {suppressed} source-suppressed cells carried as null"
            )
    return notes


# --------------------------------------------------------------------------
# Disclosure suppression
# --------------------------------------------------------------------------
# Suppression is the final build stage. It runs after every step, so the
# ingest and RRI computation work on complete data and national totals
# reconcile; suppression is then applied to the published outputs. It is
# deterministic, so the build stays reproducible.
@dataclass(frozen=True)
class SuppressionPlan:
    """How disclosure suppression applies to one processed output.

    count_field   the field holding the count protected by rules 1 and 2
    group_fields  fields that define a suppression group, that is every
                  dimension except the one being protected
    id_fields     fields whose values form a unique cell id
    indicators    if set, only records with one of these indicator values
                  are in scope; None means every record
    total_group_fields  fields defining a second group across the first,
                  for cells whose total along that second dimension is also
                  published; see PUBLISHED_NATIONAL_TOTALS
    total_indicators    the indicators the second group applies to
    """

    filename: str
    count_field: str
    group_fields: tuple[str, ...]
    id_fields: tuple[str, ...]
    indicators: tuple[str, ...] | None = None
    total_group_fields: tuple[str, ...] = ()
    total_indicators: tuple[str, ...] = ()


# Indicators whose national total by ethnic group PRISM-R publishes, as the
# events of a Relative Rate Index row in rri.json. A force-level cell of one
# of these sits under two published totals: its force, across ethnic groups,
# and its ethnic group, across forces. Suppression by force alone can leave
# an ethnic group with exactly one suppressed cell in the country, which the
# national total then gives back by subtraction. Found in December 2026 for
# Mixed arrests; see docs/methods.md, Corrections.
PUBLISHED_NATIONAL_TOTALS: tuple[str, ...] = ("arrest_count", "stop_search_rate")


SUPPRESSION_PLANS: tuple[SuppressionPlan, ...] = (
    SuppressionPlan(
        "remand_outcomes.json", "count",
        ("geo_id", "year", "breakdown", "remand_type"),
        ("geo_id", "year", "breakdown", "remand_type", "ethnicity", "sex", "age_band"),
    ),
    SuppressionPlan(
        "context_indicators.json", "value",
        ("geo_id", "year", "indicator", "breakdown"),
        ("geo_id", "year", "indicator", "breakdown", "ethnicity"),
        indicators=("lac_count", "arrest_count", "stop_search_rate"),
        total_group_fields=("year", "indicator", "breakdown", "ethnicity"),
        total_indicators=PUBLISHED_NATIONAL_TOTALS,
    ),
    SuppressionPlan(
        "custody_monthly.json", "count",
        ("month", "measure", "scope"),
        ("month", "measure", "scope", "category"),
    ),
    SuppressionPlan(
        "custody_episodes_ending.json", "count",
        ("year_ending_march", "ethnicity_group"),
        ("year_ending_march", "ethnicity_group", "legal_basis"),
    ),
    SuppressionPlan(
        "custody_episode_length.json", "value",
        ("year_ending_march", "ethnicity_group", "legal_basis"),
        ("year_ending_march", "ethnicity_group", "legal_basis", "indicator",
         "nights_band"),
        indicators=("episode_count",),
    ),
    SuppressionPlan(
        "rri.json", "events",
        ("geo_id", "decision_point", "provenance", "period_basis"),
        ("geo_id", "decision_point", "provenance", "period_basis", "ethnicity"),
    ),
)

# populations.json is not re-suppressed: its counts are ONS Census denominators,
# already subject to ONS disclosure control at source. The exclusion-rate and
# imd_score indicators carry no in-record count, so the count rules do not
# reach them; their rate and proportion values are released as published.


def suppress_records(records: list[dict], plan: SuppressionPlan) -> list[dict]:
    """Apply disclosure suppression to a records list, in place.

    A record on which a rule fires has its count field set to null and gains
    suppressed and suppression_rule fields. Records on which no rule fires are
    left untouched, so an output with no suppression is byte-identical to the
    unsuppressed build. Returns the audit entries.
    """
    scope = [
        i for i, record in enumerate(records)
        if plan.indicators is None or record.get("indicator") in plan.indicators
    ]
    cells: list[Cell] = []
    index_by_id: dict[str, int] = {}
    for i in scope:
        record = records[i]
        cell_id = "|".join(str(record.get(f)) for f in plan.id_fields)
        group = "|".join(str(record.get(f)) for f in plan.group_fields)
        source_suppressed = (
            record.get("disclosure_status") == "source_suppressed"
            or record.get("suppressed") is True
        )
        extra_groups: tuple[str, ...] = ()
        if (plan.total_group_fields
                and record.get("indicator") in plan.total_indicators
                and record.get("ethnicity") is not None):
            extra_groups = ("national|" + "|".join(
                str(record.get(f)) for f in plan.total_group_fields),)
        cells.append(Cell(
            cell_id=cell_id, group=group,
            count=record.get(plan.count_field),
            source_suppressed=source_suppressed,
            extra_groups=extra_groups,
        ))
        index_by_id[cell_id] = i
    result = apply_suppression(cells)
    for cell in result.cells:
        if not cell["suppressed"]:
            continue
        record = records[index_by_id[cell["cell_id"]]]
        record[plan.count_field] = None
        # Null every field the count can be recovered from. A rate published
        # against a known denominator, the Census child population in the
        # stop and search case, gives the count back exactly, so suppressing
        # the count alone would leak it.
        # The last five are the RRI's: an index against the published
        # White baseline counts gives its own numerator back.
        for derived in ("numerator", "rate_per_100", "rate_per_1000",
                        "source_rate", "share", "rri", "ci_lower",
                        "ci_upper", "significance_flag", "total"):
            if record.get(derived) is not None:
                record[derived] = None
        record["suppressed"] = True
        record["suppression_rule"] = cell["rule"]
        # Keep disclosure_status consistent with the suppression: a record
        # that says "released" while carrying suppressed: True invites a
        # reader, or a downstream export, to trust the wrong field. A
        # source suppression keeps its own label, being inherited.
        if record.get("disclosure_status") != "source_suppressed":
            record["disclosure_status"] = "suppressed"
    return [{**entry, "dataset": plan.filename} for entry in result.audit]


# Fields of an rri.json row that give its denominator back. The index and
# its interval are on this list as well as the counts: against the White
# baseline counts, which are published, an index is the denominator written
# differently.
RRI_WITHHELD_FIELDS = ("rri", "ci_lower", "ci_upper", "significance_flag",
                       "events", "total")
RRI_WITHHELD_NOTE = (
    "Withheld to protect a secondary suppression. The denominator of this "
    "index is the sum of the group's remand decisions by type, one of which "
    "is suppressed in remand_outcomes.json; publishing the index or its "
    "counts would give that cell back by subtraction. The underlying counts "
    "are published in YJB Youth Justice Statistics 2024 to 2025, Table 6.1."
)


def withhold_exposing_rri_rows(rri_records: list[dict],
                               remand_records: list[dict]) -> list[dict]:
    """Withhold a child remand RRI row whose total would expose a cell.

    The remand RRI's denominator for an ethnic group is the sum of that
    group's remand decisions across the four remand types. If exactly one
    of those cells is suppressed in remand_outcomes.json, the published
    total less the three published cells is the suppressed one. Two or more
    suppressed cells leave only their sum, which is the standard the
    secondary rule itself works to. The row is kept, so a reader can see
    that the figure exists and why it is absent, with every field that
    carries the denominator set to null. Applied in place, after the
    suppression plans have run. Returns the audit entries.
    """
    suppressed_cells: dict[tuple, int] = {}
    for record in remand_records:
        if record.get("breakdown") != "ethnicity" or record.get("suppressed") is not True:
            continue
        key = (record["geo_id"], record["year"], record["ethnicity"])
        suppressed_cells[key] = suppressed_cells.get(key, 0) + 1

    audit = []
    for row in rri_records:
        if row.get("provenance") != "prism_r_derived" or row.get("decision_point") != "remand":
            continue
        if suppressed_cells.get((row["geo_id"], row["year"], row["ethnicity"])) != 1:
            continue
        for field in RRI_WITHHELD_FIELDS:
            row[field] = None
        row["suppressed"] = True
        row["suppression_rule"] = "secondary"
        row["disclosure_status"] = "suppressed"
        row["disclosure_note"] = RRI_WITHHELD_NOTE
        plan = next(p for p in SUPPRESSION_PLANS if p.filename == "rri.json")
        audit.append({
            "cell_id": "|".join(str(row.get(f)) for f in plan.id_fields),
            "group": "|".join(str(row.get(f)) for f in plan.group_fields),
            "rule": "secondary",
            "reason": "total_exposes_suppressed_cell",
            "original_count": None,
            "resulting_state": "suppressed",
            "detail": (
                "index, interval and counts withheld: the row's total would "
                "give back the single suppressed remand cell for this group "
                "in remand_outcomes.json"),
            "dataset": "rri.json",
        })
    return audit


def _write_processed(path: Path, payload: dict) -> None:
    """Write a processed JSON file with the pipeline's standard formatting."""
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def suppress_outputs() -> dict:
    """Apply suppression to the count-bearing outputs and write the audit.

    Only sound immediately after a full build: the inputs must be freshly
    regenerated, unsuppressed outputs. Running it over already-suppressed
    files double-applies the rules, re-marking build-suppressed cells as
    inherited and cascading spurious secondary suppression, which is why
    main() calls it only when every step has just run.
    """
    audit: list[dict] = []
    by_dataset: dict[str, int] = {}
    for plan in SUPPRESSION_PLANS:
        path = PROCESSED_DIR / plan.filename
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        entries = suppress_records(payload["records"], plan)
        _write_processed(path, payload)
        audit.extend(entries)
        suppressed = sum(1 for e in entries if e["resulting_state"] == "suppressed")
        by_dataset[plan.filename] = suppressed
        if suppressed:
            log.warning("  suppression: %s, %d cells suppressed", plan.filename, suppressed)
        else:
            log.info("  suppression: %s, no cell suppressed", plan.filename)

    # A derived figure can undo a suppression in the file it was computed
    # from. The remand RRI is the case: see withhold_exposing_rri_rows.
    rri_path = PROCESSED_DIR / "rri.json"
    remand_path = PROCESSED_DIR / "remand_outcomes.json"
    if rri_path.exists() and remand_path.exists():
        rri_payload = json.loads(rri_path.read_text(encoding="utf-8"))
        remand = json.loads(remand_path.read_text(encoding="utf-8"))["records"]
        entries = withhold_exposing_rri_rows(rri_payload["records"], remand)
        if entries:
            _write_processed(rri_path, rri_payload)
            audit.extend(entries)
            by_dataset["rri.json"] = by_dataset.get("rri.json", 0) + len(entries)
            log.warning("  suppression: rri.json, %d index rows withheld to "
                        "protect a suppressed remand cell", len(entries))

    by_rule: dict[str, int] = {}
    for entry in audit:
        by_rule[entry["rule"]] = by_rule.get(entry["rule"], 0) + 1
    audit_payload = {
        "meta": {
            "dataset": "suppression_audit",
            "generated_by": "pipeline/build.py",
            "schema_note": (
                "One record per disclosure control decision, across every "
                "count-bearing output. rule is inherited, primary, secondary "
                "or rate-threshold; dataset names the output. The trail lets "
                "a reader see the rule applied, not just its effect. National "
                "figures rarely trigger suppression; sub-national cells do."
            ),
            "counts": {
                "decisions": len(audit),
                "by_rule": by_rule,
                "cells_suppressed_by_dataset": by_dataset,
            },
        },
        "records": sorted(
            audit,
            key=lambda a: (a["dataset"], a["group"], a["cell_id"] or "", a["rule"]),
        ),
    }
    _write_processed(SUPPRESSION_AUDIT, audit_payload)
    return audit_payload


# --------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------
def file_entry(filename: str) -> dict:
    """One manifest entry: integrity and provenance for a processed output."""
    path = PROCESSED_DIR / filename
    data = path.read_bytes()
    if filename.startswith("csv/"):
        lines = [line for line in data.decode("utf-8").splitlines()
                 if not line.startswith("#")]
        return {
            "file": f"data/processed/{filename}",
            "schema_version": SCHEMA_VERSION,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "records": max(len(lines) - 1, 0),  # less the header row
            "generated_by": "pipeline/build_csv_exports.py",
            "sources": PROVENANCE.get(filename, []),
        }
    payload = json.loads(data)
    records = len(payload["records"]) if isinstance(payload.get("records"), list) else None
    generated_by = payload.get("meta", {}).get("generated_by")
    if filename.startswith("boundaries/"):
        records = len(payload["objects"]["data"]["geometries"])
        generated_by = "pipeline/build_explorer_boundaries.py"
    if filename == "explorer/index.json":
        records = len(payload["geographies"])
        generated_by = "pipeline/build_explorer.py"
    return {
        "file": f"data/processed/{filename}",
        "schema_version": SCHEMA_VERSION,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "records": records,
        "generated_by": generated_by,
        "sources": PROVENANCE.get(filename, []),
    }


def git_state() -> dict:
    """Current git commit and whether the working tree is clean."""
    def _git(*args: str) -> str | None:
        try:
            out = subprocess.run(
                ["git", *args], cwd=REPO_ROOT,
                capture_output=True, text=True, check=True,
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None
        return out.stdout.strip()

    status = _git("status", "--porcelain")
    return {
        "commit": _git("rev-parse", "HEAD"),
        "working_tree": None if status is None else ("clean" if status == "" else "dirty"),
    }


def manifest_destination(complete: bool) -> Path:
    """Which manifest a build of this kind may write.

    Kept separate from write_manifest so both branches can be tested without
    writing over the committed record to prove where it would have gone.
    """
    return MANIFEST if complete else MANIFEST_PARTIAL


def write_manifest(step_results: list[dict], *, complete: bool) -> dict:
    _refresh_ycs_provenance()
    """Assemble and write the build manifest.

    A complete build writes data/processed/manifest.json, the committed
    provenance record. An incomplete one, whether it failed or was narrowed
    by --only or --from, writes manifest.partial.json and leaves the
    committed record untouched: its steps list would describe only the part
    that ran, while its outputs list would still name every file on disk, so
    it would read as a whole build that had somehow skipped most of its
    steps.
    """
    outputs = [file_entry(name) for name in MANIFEST_OUTPUTS
               if (PROCESSED_DIR / name).exists()]
    manifest = {
        "meta": {
            "dataset": "build_manifest",
            "generated_by": "pipeline/build.py",
            "schema_version": SCHEMA_VERSION,
            "build_timestamp": dt.datetime.now(dt.timezone.utc).isoformat(
                timespec="seconds"),
            "git": git_state(),
            "python_version": sys.version.split()[0],
            "schema_note": (
                "A provenance record of one pipeline build. steps lists each "
                "script run, in order, with its timing. outputs gives a "
                "SHA-256 checksum, byte size, record count and source "
                "provenance for every processed JSON file. build_timestamp "
                "changes each run, so the manifest is not byte-identical "
                "between builds. The processed outputs reproduce byte for "
                "byte: each step is deterministic for a given maths "
                "library, and the few values that depend on that library, "
                "the confidence interval bounds, are rounded to six decimal "
                "places at serialisation so they match across platforms."
            ),
        },
        "steps": [
            {
                "step": i + 1,
                "name": result["name"],
                "script": result["script"],
                "status": result["status"],
                "duration_seconds": result["duration_seconds"],
            }
            for i, result in enumerate(step_results)
        ],
        "outputs": outputs,
    }
    if not complete:
        manifest["meta"]["build_complete"] = False
        manifest["meta"]["schema_note"] = (
            "The provenance record of an incomplete build: it either failed "
            "or was narrowed by --only or --from. steps lists only the "
            "scripts that ran, while outputs describes every processed file "
            "present on disk, most of which this run did not produce. Not "
            "the committed provenance record; see manifest.json for that."
        )
    destination = manifest_destination(complete)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return manifest


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def setup_logging(to_file: bool) -> None:
    """Configure the build logger: stdout always, build.log on real runs."""
    log.setLevel(logging.INFO)
    log.handlers.clear()
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s",
                            datefmt="%Y-%m-%dT%H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    log.addHandler(stream)
    if to_file:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(BUILD_LOG, mode="w", encoding="utf-8")
        handler.setFormatter(fmt)
        log.addHandler(handler)


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
def run_pipeline(steps: list[Step]) -> tuple[int, list[dict]]:
    """Run the given steps in order, validating each. Returns (exit, results)."""
    results: list[dict] = []
    for index, step in enumerate(steps, start=1):
        log.info("step %d/%d: pipeline/%s", index, len(steps), step.script)
        result = run_step(step)
        results.append(result)
        for line in result["stdout"].splitlines():
            log.info("  %s", line)
        if result["status"] != "ok":
            log.error("step %r failed, exit code %d", step.name, result["return_code"])
            for line in result["stderr"].splitlines():
                log.error("  %s", line)
            return 1, results

        gate_failed = False
        for output in step.produces:
            ok, message = validate_output(output)
            if ok:
                log.info("  validated %s", message)
                for note in suppression_warnings(output):
                    log.warning("  %s", note)
            else:
                log.error("  validation failed: %s", message)
                gate_failed = True
        if gate_failed:
            return 1, results
        log.info("  step %r ok, %.2fs", step.name, result["duration_seconds"])
    return 0, results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the PRISM-R pipeline and write the build manifest.")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the planned step order and exit")
    parser.add_argument("--fetch", action="store_true",
                        help="run the fetch layer first; default is offline")
    parser.add_argument("--clean", action="store_true",
                        help="remove every generated file in data/processed/ "
                             "and exit; make clean-processed calls this")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--only", metavar="STEP",
                       help="run only the named step")
    group.add_argument("--from", metavar="STEP", dest="from_step",
                       help="start at the named step and run every step after it")
    args = parser.parse_args(argv)

    if args.clean:
        return clean_processed()

    issues = dependency_issues()
    if issues:
        setup_logging(to_file=False)
        for issue in issues:
            log.error("dependency graph: %s", issue)
        return 1

    steps = planned_steps(args.only, args.from_step)
    if not steps:
        setup_logging(to_file=False)
        valid = ", ".join(s.name for s in STEPS)
        log.error("no steps selected; valid step names are: %s", valid)
        return 1

    if args.dry_run:
        setup_logging(to_file=False)
        log.info("PRISM-R pipeline, planned execution (%d steps):", len(steps))
        for index, step in enumerate(steps, start=1):
            produces = ", ".join(step.produces)
            log.info("  %d. %s  (pipeline/%s -> %s)", index, step.name,
                     step.script, produces)
        return 0

    setup_logging(to_file=True)
    log.info("PRISM-R pipeline build")
    if args.fetch:
        log.info("--fetch: running the fetch layer")
        fetch_result = subprocess.run(
            [sys.executable, str(PIPELINE_DIR / "fetch.py")],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        for line in (fetch_result.stdout + fetch_result.stderr).splitlines():
            log.info("  %s", line)
        if fetch_result.returncode != 0:
            log.error("fetch layer failed; aborting before ingest")
            return 1
    else:
        log.info("offline build: using local data/raw/ files (run with "
                 "--fetch to refresh the fast-moving sources first)")
    if len(steps) != len(STEPS):
        log.warning("partial build: %d of %d steps; outputs of skipped steps "
                    "must already exist", len(steps), len(STEPS))

    # Disclosure suppression is a stage of the pipeline, not an afterthought:
    # the steps that derive their outputs from suppressed data run after it.
    before = [step for step in steps if not step.after_suppression]
    after = [step for step in steps if step.after_suppression]

    exit_code, results = run_pipeline(before)
    if exit_code == 0 and len(steps) == len(STEPS):
        log.info("applying disclosure suppression")
        audit = suppress_outputs()
        log.info("  suppression audit: %d decisions written to "
                 "suppression_audit.json", audit["meta"]["counts"]["decisions"])
    elif exit_code == 0 and before:
        log.warning("partial build: disclosure suppression skipped; "
                    "run a full build to refresh the suppressed outputs")
    if exit_code == 0 and after:
        log.info("post-suppression steps: deriving outputs from the "
                 "suppressed data")
        post_code, post_results = run_pipeline(after)
        exit_code = post_code
        results = results + post_results
    complete = exit_code == 0 and len(steps) == len(STEPS)
    manifest = write_manifest(results, complete=complete)
    total = sum(r["duration_seconds"] for r in results)

    if complete:
        log.info("build complete: %d steps in %.1fs", len(results), total)
        log.info("manifest.json written, %d processed outputs",
                 len(manifest["outputs"]))
        for output in manifest["outputs"]:
            records = output["records"]
            tag = f"{records:>7,} records" if records is not None else "       (mappings)"
            log.info("  %-38s %s  %s", output["file"], tag, output["sha256"][:12])
    elif exit_code == 0:
        log.warning("partial build: %d of %d steps in %.1fs; wrote %s and left "
                    "manifest.json untouched, because the committed provenance "
                    "record describes a whole build",
                    len(results), len(STEPS), total, MANIFEST_PARTIAL.name)
    else:
        log.error("build aborted after %d steps; wrote %s and left "
                  "manifest.json untouched", len(results), MANIFEST_PARTIAL.name)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
