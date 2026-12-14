# Methods and data

This page records how PRISM-R is built so that every figure can be traced to a public source. It is a working draft; it is completed across sprints 2 to 5 and published on the methods page of the site.

## Independent review

The methods on this page were independently evaluated in September 2026 by Dr Hope Kent, Research Fellow at the University of Nottingham, whose doctorate is in advanced quantitative methods for the social sciences. The evaluation covered the methods as described here: the application of the Ministry of Justice's Relative Rate Index method to children, the construction of the confidence intervals, the three-year pooling of the child custodial sentencing series, the disclosure control rules and the definition used to track the 25% target.

Dr Kent raised one substantive point. The Wald interval then in use relies on a normal approximation that behaves poorly at small cell counts, of the kind the "Other" ethnic group produces, and she recommended an exact Poisson-based interval as more stable. That recommendation was adopted; see [Confidence interval methodology](#confidence-interval-methodology). The intervals widened by around 8% at the median, and two results that had narrowly excluded 1 no longer do, both in the child custodial sentencing series. The change is recorded under [Corrections](#corrections).

What this is, and is not. One methodologist read the methods and commented on them. It is not journal peer review, it is not an audit of the underlying data or of the pipeline code, and it is not an endorsement of the conclusions drawn from the figures.

Readers are still asked to judge the work rather than take it on trust. Every figure is reproducible from public files: the pipeline, the tests and the raw data bundle are linked under [downloads](https://prism-r.howpreventionworks.com/methods#downloads), and the [corrections](#corrections) section below records the defects found so far, how each was found and when it was fixed. Correspondence pointing out errors is welcome at [admin@oxonadvisory.com](mailto:admin@oxonadvisory.com).

## Source files

Each source is listed with its retrieval date and version. See [data-sources.md](data-sources.md).

## Remand type partition

PRISM-R reports four remand types that are mutually exclusive and together sum to total remand episodes: bail, community_remand, rlaa, and ydp.

This differs from the YJB supplementary tables. The YJB groups Bail Supervision and Support, ISS Bail, and Remand to Local Authority Accommodation together under "community remand with intervention". PRISM-R keeps Remand to Local Authority Accommodation as its own type, rlaa, so community_remand here covers only Bail Supervision and Support plus ISS Bail. A user comparing PRISM-R figures to YJB Table 6.1 should note this: PRISM-R community_remand plus rlaa equals the YJB "community remand with intervention" total. bail and ydp match the YJB categories directly.

## What we cannot yet show

Remand data in v1 is held at England and Wales level only. The YJB publishes remand figures nationally; its local-level open data tables cover children, proven offences, and cautions or sentences, not remand. YOT-level remand data is held by the YJB but is not published openly.

PRISM-R therefore shows remand directly in the national picture, and at sub-national level shows the upstream drivers that pre-date the remand decision: the road to remand. Securing access to YOT-level remand data, so that remand can be shown sub-nationally, is a stated aim for v2.

The monthly remand tracker inherits a further limit: the Youth Custody Service monthly tables are one-dimensional, so the remand stock cannot be shown by age, ethnicity or region of youth justice service. The tracked stock is the whole youth secure estate, including the small number aged 18 who remain in the youth estate, and the ethnic composition published alongside it is the whole custody population, clearly labelled as such.

## Tracking the target

The Youth Justice White Paper Cutting Youth Crime. Changing Young Lives. (MoJ, 18 May 2026) commits to reducing custodial remand for children by 25% over this Parliament. The White Paper does not publish an operational definition, so PRISM-R tracks both readings and states which is which; the full definition is in [target-metric.md](target-metric.md).

The headline tracker is the stock: the youth secure estate remand population from the monthly Youth Custody Service report, presented as a trailing 12-month rolling average to remove seasonality, with the full series from April 2015 so the pre-commitment trend is visible. The baseline is the mean of the twelve monthly values April 2024 to March 2025, 215.75; the target line is 75% of that, 161.8. The accountable measure is the flow: remands to youth detention accommodation from Youth Justice Statistics chapter 6, baseline 988 in the year ending March 2025, target 741 or fewer. The rolling average had already fallen 16.1% between March 2025 and May 2026, before any White Paper effect could operate; progress claimed against the baseline must be read against that pre-existing trend.

Two markers anchor the series. February 2026 is the month cited to the Justice Committee on 18 May 2026: the published estate total was 412 and the published remand figure 149, a 36.2% share. The "about 185" remand figure quoted in that evidence applied the annual 44% remand share to the estate total rather than the published February remand count. The second marker is the White Paper's publication date itself.

The tracker is computed by `pipeline/compute_target.py` into `data/processed/target_tracker.json`, refreshed monthly when the YCS report is ingested; the latest month is provisional and is overwritten at the following ingest.

## Remand duration

The remand stock is the product of the flow and the duration of each remand, so duration is the third leg of the target's equity condition: a reduction in the stock achieved by shortening remands is assessed for whether the shortening is equal across ethnic groups.

YCS table 3.4 gives the length of legal-basis episodes ending in each year by ethnicity. The published ethnicity split is binary, ethnic minority groups against White including white minorities; PRISM-R carries it as published (`ethnicity_basis: "binary"`) and does not map it onto the YJB five groups. The measure counts episodes ending in the year, not children on remand, and makes no adjustment for offence mix or court tier. On that basis the median remand episode for children from ethnic minority groups has been longer than for White children in every year since the series begins in 2019: 74 nights against 40.5 in the year ending March 2025, and 70 against 48 in the provisional 2025-26 year.

HMI Prisons' thematic review Children on short-term remand (May 2026) reports 216 children on remand in YOIs and STCs. That figure cannot be reconciled from the published YCS tables: table 1.8 gives sector by month for the whole population only, with no legal-basis cross, and the whole-estate remand stock at March 2025 was 199, below 216, so the HMIP figure is on a different basis. It is recorded here so the difference is visible, not treated as an inconsistency.

HMI Prisons' annual survey Children in custody 2025-26 (22 September 2026) is quoted on the national picture page for the background and experience of children on remand, and for the ethnic composition of the surveyed custody population. It is quoted, not ingested. It is a self-report survey of 315 respondents at five inspections between April 2025 and March 2026; legal status is asked as "on remand or waiting to be sentenced", which includes convicted children awaiting sentence and 18-year-olds, so its 41% unsentenced is on a different basis from the YCS remand stock and is not reconciled with it. It carries no home geography and no community denominator, so nothing in it can enter the Relative Rate Index or the explorer, and per-establishment counts derived from its published percentages would fall below the disclosure threshold in several cells. Where the page quotes a difference between groups, it carries HMIP's own significance flag at the 1% level; differences HMIP does not flag are reported as differences in the survey, not as findings.

## Geography crosswalk

`data/processed/geo_crosswalk.json` maps every local authority in England and Wales to its parent youth justice service (YOT) and its parent police force. It is built by `pipeline/build_crosswalk.py`.

The local authority register and the local authority to police force mapping come from the ONS lookup table for UK Authority Codes 2024. The ONS code (E06, E07, E08, E09, W06) is the canonical local authority identifier. There are 318 local authorities: 296 in England and 22 in Wales.

The figure of 296 English authorities is lower than older counts of around 320 because of local government reorganisation since 2021. Northamptonshire was replaced by two unitary authorities in 2021. North Yorkshire, Somerset, and Cumbria, the last now Cumberland and Westmorland and Furness, were reorganised into unitary authorities in 2023. The crosswalk uses the 2024 authority geography throughout.

YOTs operate at upper-tier authority level, so each local authority is joined to a YOT through its ONS upper-tier authority. 275 of 318 local authorities match a YOT of the same name. The rest are partnership YOTs covering several authorities (22 authorities), cosmetic name variants (4), or derived assignments (17). The derived assignments for West Mercia, Northamptonshire, and Rutland were confirmed against the gov.uk youth justice services directory. The assignment of the Isles of Scilly to the Cornwall YOT is an assumption, not a confirmed mapping; the Isles of Scilly child population is immaterial.

No youth justice service spans more than one police force. Every YOT's constituent authorities sit within a single force.

### Gwynedd duplicate

The YJB local-level tables spell one Welsh service two ways, "Gwynedd & Ynys Mon" and "Gwynedd Mon", across their three files. Sprint 1 therefore produced two YOT records for a single service. Both spellings are now canonicalised to "Gwynedd and Ynys Môn", the spelling used in the gov.uk youth justice services directory, so the service appears once. geographies.json holds 155 youth justice services.

### Naming convention

Geography names use the English form, following YJB convention. The Welsh-language forms of Welsh authority and service names are deferred to v2. The one exception is the Gwynedd and Ynys Môn service, where the YJB's own published spelling is mirrored exactly.

## Relative Rate Index

The Relative Rate Index (RRI) compares the rate at which an ethnic group experiences an outcome with the rate for the White baseline group:

    RRI = (event rate for the group) / (event rate for the White group)

A value of 1 is parity. Above 1, the group is more likely to experience the outcome; below 1, less likely. The method was recommended in the Lammy Review (2017) and is used by the Ministry of Justice in Statistics on Ethnicity and the Criminal Justice System. It is computed by `pipeline/compute_rri.py` and written to `data/processed/rri.json`.

PRISM-R holds six RRI series across four decision points:

- Adult custodial sentencing and adult remand, `provenance: "moj_published"`. These are adopted verbatim from MoJ tables 9.01 and 5.17a. See "Reproducibility of MoJ-published RRIs" below.
- Child custodial sentencing and child remand, `provenance: "prism_r_derived"`. These are computed by PRISM-R.
- Child stop and search and child arrests, `provenance: "prism_r_derived"`. These are computed by PRISM-R from Home Office data. See "The road-to-remand cascade" below.

PRISM-R is therefore producing a child-specific RRI that does not exist in published official statistics. It is computed transparently from open data, applying the MoJ-recommended methodology to children specifically. Child custodial sentencing uses YJB Table 5.8, children sentenced for indictable offences by ethnicity and sentence type. Child remand uses YJB Table 6.1: the rate is the proportion of children subject to a remand decision who are remanded to youth detention accommodation, that is custodial remand. The remand counts are read from Table 6.1 itself, the denominator being its "Total remand episodes" row, and not from `remand_outcomes.json`, so the figure does not depend on whether disclosure suppression has yet run on that file; see the 14 December 2026 entry under [Corrections](#corrections).

The adult rows are calendar year 2024, as MoJ publishes them. The child remand rows are the year ending March 2025, the latest YJB year. The child custodial sentencing rows are the years ending March 2023, 2024 and 2025, each singly and the three pooled; the pooled row is the primary figure and is the one the cascade shows. The stop and search and arrest rows are also the year ending March 2025, the latest Home Office year. These period bases are recorded in the `rri.json` meta block.

### The withheld remand index

The child remand index for the "Other" ethnic group is not published. It is withheld to protect a secondary suppression: its denominator is the sum of the group's remand decisions across the four remand types, one of which is suppressed in `remand_outcomes.json`, and publishing the index, its interval or its counts would give that cell back by subtraction. The row is kept in `rri.json` and in the cascade CSV with a `disclosure_status` of `suppressed` and a `disclosure_note`, and every value on it is blank. The cascade chart does not draw the point, and the table beneath it marks the cell as withheld. The underlying counts are published in YJB Youth Justice Statistics 2024 to 2025, Table 6.1. See the 14 December 2026 entry under [Corrections](#corrections).

### The road-to-remand cascade

Spec section 6.2 frames the national picture as a cascade: stop and search, then arrest, then charge, then remand, then custodial sentence. Each stage is a point at which disproportionality can enter or compound. PRISM-R populates four of the five stages. Charge is omitted: no open data gives child charges by ethnicity at a usable granularity.

The stop and search and arrest RRIs differ from the youth-justice RRIs in their denominator. Custodial sentencing and remand are rates within the justice system: the denominator is a count of children already at that stage, for example children sentenced. Stop and search and arrests have no such prior stage, so the denominator is the resident child population aged 10 to 17 from the 2021 Census. The RRI is then the population-based event rate for an ethnic group divided by that for White children. This is the same denominator basis the Home Office itself uses for its published stop and search disparity figures.

The national event counts are summed across police force areas from the Home Office open data tables, by the same readers that write `context_indicators.json`, and not from that file, which the disclosure-control stage rewrites; the population denominator is summed from `populations.json`. Because these counts run to thousands, the confidence intervals are tight, narrower than those on the small-count youth-justice RRIs.

Spec section 4.6 will be revised after Task 3 to reflect what PRISM-R actually does: applying the MoJ-recommended methodology to youth-specific data and decision points, with explicit provenance labelling.

## What the cascade reveals

The cascade shows that the ethnic groups do not follow a single pattern across the decision points. For Black children the Relative Rate Index is above 1 at all four stages: 2.40 at stop and search and 1.76 at arrest, then 1.92 at remand and 1.59 at pooled custodial sentencing. For Asian children the policing stages are below parity, 0.60 at stop and search and 0.52 at arrest, and the court stages above it, 1.51 at remand and 1.38 at custodial sentencing. These are distinct empirical findings and PRISM-R reports them as such; they should not be merged into a single account of disproportionality.

The size of a policing-stage index cannot be ranked against the size of a court-stage index. Stop and search and arrest are rates per child in the Census 2021 population aged 10 to 17, while remand is the share of children subject to a remand decision who are remanded to youth detention accommodation, and custodial sentencing is the share of children sentenced for indictable offences who receive immediate custody. A court-stage index is conditional on a child having reached that stage, and is measured among a group already selected by the stages before it. An index of 1.92 at remand is therefore not a smaller disparity than 2.40 at stop and search, and the cascade cannot apportion the disparity seen at remand between the stages. The reference periods differ as well: stop and search, arrest and remand are the year ending March 2025, and custodial sentencing is pooled across the years ending March 2023, 2024 and 2025. The chart marks both differences, and draws the line between arrest and remand dotted because it joins figures on different denominators.

What the cascade does show is that disparity is present before any court involvement. For Black children it is marked at both policing stages: 2.40 at stop and search (95% confidence interval 2.35 to 2.46) and 1.76 at arrest (1.71 to 1.81). For children of Mixed Heritage the stop and search index is only slightly above parity, 1.04 (1.01 to 1.07), and the arrest index is 1.23 (1.19 to 1.27). Court-stage indices above 1 then show further disparity among the children who reach court. At remand the three groups for which an index is published, Black, Mixed Heritage and Asian children, are above parity and every interval excludes 1. At pooled custodial sentencing the intervals for Black and Asian children exclude 1; those for children of Mixed Heritage, 1.18 (0.93 to 1.48), and for the "Other" group, 1.47 (0.96 to 2.18), include it.

## Pooling for small-count stability

The YJB immediate-custody counts for children by ethnicity are small enough that single-year RRIs are statistically fragile, with confidence intervals that typically cross 1 and point estimates that swing year to year. The Black single-year RRI, for example, runs 1.52, 2.57 and 0.91 across the years ending March 2023, 2024 and 2025, the last driven by a fall in the count from 86 to 38.

PRISM-R therefore presents the child custodial sentencing RRI as a three-year pooled estimate, counts summed across the years ending March 2023, 2024 and 2025, as its primary figure. Single-year values are retained in `rri.json` for inspection, marked `pooled: false`. This follows standard practice for small-count disproportionality analysis. The child remand RRI is not pooled: those counts are stable and the single-year confidence intervals are tight.

v1 visualisation requirement: the chart of the pooled child custodial sentencing RRI must show the pooled estimate together with the three single-year points, so a reader sees the underlying instability rather than a smoothed-over headline. The requirement was set for Sprint 3 and was not met until 14 December 2026: the cascade drew the pooled estimate alone and no other chart showed the single years. It is now met by the chart "Custodial sentencing: the pooled estimate and the three years behind it" on the national picture page, `renderPooledCustody` in `site/src/lib/charts.mjs`, which draws each group's three single-year estimates beside its pooled estimate, all with their 95% intervals.

## Reporting periods

MoJ and YJB use different reporting calendars. The Criminal Justice Statistics Quarterly, the source of the adult RRIs, reports by calendar year. Youth Justice Statistics, the source of the child RRIs, reports by financial year, the year ending March.

PRISM-R does not force one calendar onto the other. The adult `moj_published` rows are calendar year 2024; the child `prism_r_derived` rows are years ending March. Each row records its `period_basis`. This difference should be borne in mind when comparing an adult value with a child value: they are close in time but not the same period.

## Confidence interval methodology

PRISM-R reports a 95% confidence interval for every `prism_r_derived` RRI. The interval is exact rather than an approximation.

The exact interval for a single Poisson count is Garwood's (1936). For a ratio of two rates the exact analogue conditions on the total of the two counts, which makes the group count binomial, so Clopper-Pearson limits on that proportion transform into limits on the ratio:

    p        = a / (a + b)
    RRI      = (p / (1 - p)) x (B / A)

where a and A are the event count and total for the group, and b and B those for the White baseline. The transformation is monotonic in p, so the limits carry through it. It is computed in `pipeline/exact_ci.py`, which carries its own implementation of the incomplete beta function rather than adding a SciPy dependency; `tests/test_exact_ci.py` checks it against published Clopper-Pearson limits.

Exact intervals are conservative: coverage is at least 95% rather than approximately 95%, so they are wider than approximate intervals by construction. That is the intended trade.

Interval bounds are published to six decimal places, and the reason is reproducibility rather than presentation. The incomplete beta function depends on `exp`, `lgamma`, `log` and `log1p`, which the IEEE 754 floating-point standard does not require to give identical results on every platform, unlike addition, division and square root. The bisection is deterministic for a given maths library, but a build on Linux in September 2026 produced bounds differing from a macOS build in the last few significant digits, far below any precision the interval supports. Rounding at serialisation, in `pipeline/serialise.py`, makes the published bounds identical on every platform. Point estimates use only division and are published at full precision.

References: Clopper and Pearson (1934), Biometrika 26, 404-413; Garwood (1936), Biometrika 28, 437-442; Breslow and Day, Statistical Methods in Cancer Research, Volume II, IARC, 1987, for the conditional approach to a ratio of rates.

### What changed in September 2026

Until September 2026 the interval was the Wald interval on the log of the rate ratio, `SE(ln RRI) = sqrt(1/a + 1/b - 1/A - 1/B)`, exponentiated, cited to Altman, Machin, Bryant and Gardner, Statistics with Confidence, 2nd ed., BMJ Books, 2000. That is a standard choice and is reliable at large counts, but it rests on a normal approximation which is poor at the counts in the child custodial sentencing series, where the "Other" group runs to single figures. It was overstating precision there. The change followed the methods evaluation described under [Independent review](#independent-review).

Recomputing all 28 intervals widened them by 7.5% at the median and 10.9% at most. The point estimates are unaffected: an RRI is a ratio of rates and does not depend on how its interval is constructed. At the thousands-scale stop and search counts the two methods agree to three decimal places; the difference is concentrated where it should be, at counts below about thirty.

Three points of method:

1. MoJ uses p-value-based significance flags rather than confidence intervals. PRISM-R adopts confidence intervals because they convey magnitude and uncertainty together in a single visual, whereas a p-value flag is binary. Both are valid; confidence intervals are the more informative choice for a public-facing tool. MoJ's flag is still carried, on the `moj_published` rows, in the `significance_flag` field. On the `prism_r_derived` rows the same field is read from the interval; see [Significance flag](#significance-flag) below.

2. The exact interval is trustworthy at small counts, which is why it replaced the Wald interval. Intervals computed near the suppression threshold are still wide, and should be read as such: a wide interval is an honest statement that the data cannot resolve the question, not a defect.

3. Ethnic groups with small underlying populations, the "Other" group in particular and at times "Mixed", carry wider confidence intervals as a structural feature of disaggregation, not a flaw in the analysis: a smaller denominator gives a larger standard error. Such results should be read as less precise, not less real. The pooled "Other" child custodial sentencing RRI is a case in point: 1.47 with a 95% interval of 0.96 to 2.18. The interval includes 1, so the point estimate above 1 is not statistically significant and should not be reported as though it were. Under the Wald interval used before September 2026 the same figure read 1.01 to 2.14 and so excluded 1 by a whisker; the exact interval does not support that claim. The single-year Asian estimate for the same series moved the same way.

### Significance flag

Every row of `rri.json` carries a `significance_flag`, and what it means depends on the row's provenance.

On `prism_r_derived` rows the flag is read from the row's own 95% exact interval, as published:

- `ci_excludes_1` where the interval lies wholly above 1 or wholly below 1;
- `ci_includes_1` where the interval includes 1, a bound exactly at 1 counting as including it;
- null for the White baseline, which is 1 by definition and has no interval, and for a row withheld under disclosure control.

The rule is applied to the bounds after they are rounded to six decimal places for serialisation, so the flag cannot disagree with the interval printed beside it. It is computed by `interval_significance_flag` in `pipeline/compute_rri.py` and held by tests in `tests/test_rri.py`. Of the 27 derived intervals published, 16 exclude 1 and 11 include it; all 11 are in the child custodial sentencing series, two of them pooled estimates ("Mixed" and "Other") and nine single-year estimates.

Two cautions. The flag restates the interval and adds nothing to it: it is the conventional reading of a 95% interval, not a separate test, and it carries no correction for the number of comparisons made. And `ci_includes_1` does not mean there is no disparity; it means these counts cannot distinguish the estimate from parity.

On `moj_published` rows the flag is MoJ's own p-value marker, an asterisk, carried exactly as published. It is a different test on counts PRISM-R cannot see, so the two vocabularies are kept distinct and should not be compared.

On the site, the cascade chart draws every interval, the table beneath it gives each to two decimal places, and an estimate whose interval includes 1 is marked with a dagger.

## Reproducibility of MoJ-published RRIs

The Ministry of Justice publishes RRI values in tables 9.01 (custodial sentencing) and 5.17a (remand in custody) of Statistics on Ethnicity and the Criminal Justice System 2024. It does not publish the underlying counts: the numbers of defendants sentenced, and sentenced to immediate custody, by ethnic group and offence type.

Those counts are derived from the Court Proceedings Database, which is not public. The published Criminal Justice Statistics outcomes tools hold the data only inside an embedded analytical model that is not machine-readable with an open toolchain, and the Ethnicity Facts and Figures service has not been refreshed past 2017.

End-to-end reproduction of the MoJ RRIs from public sources is therefore not possible. PRISM-R adopts the published values as reference, cited verbatim, with `provenance: "moj_published"`.

This is not a criticism of MoJ practice. It is a description of the disclosure environment: aggregate RRIs can be released where the underlying record-level data cannot. It explains why two of the six RRI series in `rri.json` carry `provenance: "moj_published"` rather than `prism_r_derived`, and why those two carry no confidence interval, since the interval needs the same withheld counts.

## Denominator basis

Population denominators use the 2021 Census basis, recorded per record in the `census_basis` field. The change from the 2011 Census affects comparability and is flagged where any 2011-based figure is used.

## Disclosure-aware coverage of LA-level population data

`data/processed/populations.json` is the child population denominator, built by `pipeline/ingest_ons.py` from ONS Census 2021 dataset RM032, pulled through the ONS filter service. Three filter requests produced the data: a 5-category ethnic group by sex by single-year age cube for all local authorities; a sex-aggregated top-up for authorities the first cube did not release; and a 20-category detailed cube retained as a raw audit artefact, not used in the pipeline. The exact requests, filter IDs, download URLs and checksums are recorded in `data/raw/ons-census-2021/filter_manifest.json`, so the artefacts are reproducible by anyone holding that manifest.

ONS disclosure control will not release a fine ethnicity-by-age cross-tabulation for the smallest authorities. Coverage therefore comes in three tiers, recorded per LA in a `disclosure_status` field:

- `full`, 314 LAs: ethnicity by age band by sex.
- `sex_aggregated`, 2 LAs (Melton and Merthyr Tydfil): ethnicity by age band, with the sex dimension suppressed by ONS.
- `unavailable`, 2 LAs (Isles of Scilly and City of London): ONS released no ethnicity-by-age cross-tabulation at any granularity attempted.

The national total reconciles against a separate national-level filter pull, which carries no disclosure restriction. The national figure is 5,635,559; the sum across the 316 covered LAs is 5,635,156; the gap of 403 is consistent, within cell-key perturbation noise, with the 409 children the two unavailable LAs hold according to an age-only ONS table. Those two LAs together are under 0.05% of the England and Wales population aged 10 to 17.

PRISM-R declines to model figures for the two unavailable LAs. A rate calculation for them returns null, with a documented reason, rather than a manufactured value. This is not a shortcoming to apologise for: ONS disclosure control is doing what it should, and PRISM-R's task is to respect that boundary visibly rather than paper over it.

## Geographic vintages

PRISM-R uses 2023 local authority boundaries throughout, via the ONS `ltla23` area type, aligned with the geography crosswalk built in Task 1. Census 2021 was collected on Census day, 21 March 2021; ONS re-publishes it through the filter service aggregated to several boundary vintages, including 2023. The population figures are therefore 2021 observations presented on 2023 boundaries. The two are distinct and should not be conflated: the count is from 2021, the geography is 2023.

## Context indicators

`data/processed/context_indicators.json` holds the upstream drivers for the sub-national explorer, built by `pipeline/ingest_dfe.py`: `permanent_exclusion_rate`, `suspension_rate` and `lac_count`. Exclusions and looked-after data are reported at upper-tier local authority level (around 153 authorities in England, 22 in Wales), not the 318 districts of `populations.json`; `geo_id` is the upper-tier authority.

### Rate harmonisation

English DfE exclusion rates are per 100 pupils; Welsh rates are per 1,000. Every rate record carries `rate_per_100` (the canonical, harmonised value used in all calculations and visualisations), `source_rate` (the original published value) and `source_rate_base` (100 for England, 1,000 for Wales). The original value is preserved alongside the harmonised one so any figure can be verified against its source.

### England-Wales methodological differences in context indicators

- **Rate base**: England per 100, Wales per 1,000, harmonised to per-100 as above.
- **Terminology**: Welsh "fixed-term exclusions" are the equivalent of English "suspensions"; PRISM-R uses `suspension_rate` for both.
- **No LA by ethnicity for Welsh exclusions**: DfE publishes English exclusions crossed by local authority and ethnicity. StatsWales publishes Welsh exclusions by local authority and by ethnicity in two separate tables, with no cross-tabulation. Welsh exclusion rows are therefore either local-authority level for all ethnicities (`breakdown: overall`) or all-Wales by ethnicity (`geo_id: rgn-wales`, `breakdown: by_ethnicity`). There is no Welsh LA by ethnicity exclusion figure. This is a documented gap, not an omission.
- **Welsh "Chinese"**: Welsh exclusion statistics report Chinese separately from Asian. The ONS and YJB schemes place Chinese within Asian, but the Welsh exclusion table is a rate table with no pupil denominator, so the two cannot be exactly recombined. The Welsh all-Wales Asian exclusion rate is the Welsh "Asian" category alone; Chinese, a small group, is not folded in.
- **Welsh looked-after rounding**: Welsh looked-after counts are rounded to the nearest 5, with counts below 5 suppressed. English counts are not rounded this way.
- **Reference year**: Welsh and English looked-after data are both for the year ending March 2025. The Welsh figures were re-ingested on 5 September 2026 from the full StatsWales export; until then they were a year behind England, for the year ending March 2024.

### Children looked after: counts rather than rates

`lac_count` is a count, not a rate. A true looked-after rate by ethnicity needs a 0 to 17 child population by ethnic group at local authority level. The Census denominator in `populations.json` covers ages 10 to 17, to match the youth justice age range, so it cannot serve as a 0-17 looked-after denominator. The indicator code is `lac_count`, not the spec's `lac_rate`, so the name does not misrepresent the figure. A v2 enhancement could re-ingest a 0-17 ethnic child population to support proper looked-after rate calculations.

v1 visualisation requirement, for Sprint 3: when `lac_count` is shown in the geographic explorer, the count must be contextualised against the area's total child population, for example a two-axis chart, a proportional-area mark, or a rate per 1,000 against the general 10-17 population as a proxy with an explicit caveat. A raw count alone invites misleading comparison across authorities of very different sizes.

### Stop and search and arrests

`stop_search_rate` and `arrest_count` come from Home Office Police powers and procedures open data, year ending March 2025. They are published by police force area, so their records are keyed to the `pf-` geographies, not local authorities. The 43 territorial forces of England and Wales map to PRISM-R's 42 police force areas: the Metropolitan Police and the City of London Police both fold into `pf-london`. British Transport Police is excluded, as it polices the rail network and has no resident-population base; this is a documented gap.

Both datasets are rolled up to the YJB 5 ethnic groups from self-defined ethnicity. The stop and search open data also carries a combined officer-and-self-defined ethnicity column, which has fewer "not stated" records, but it collapses Mixed and Other into one category. Self-defined ethnicity is used for both datasets so all five groups are distinguished and the two are consistent. Searches and arrests recorded with a "not stated" self-defined ethnicity are counted in the overall figure but cannot be assigned to a group; the national not-stated counts are recorded in the `context_indicators.json` meta block.

Rate base differs from the exclusion indicators. `stop_search_rate` is carried as `rate_per_1000` (canonical), the Home Office and ONS convention for stop and search, with `rate_per_100` also provided so the file stays cross-comparable with the exclusion rates. The denominator is the 2021 Census child population aged 10 to 17 for the ethnic group in the force area, aggregated from local authorities via the geography crosswalk. This is a PRISM-R derived rate: the Home Office open data publishes counts, not rates.

`arrest_count` is carried as a count, not a rate, by the same reasoning as `lac_count`. The arrests open data and the Census denominator do share the 10 to 17 age band exactly, so an arrest rate would be well founded; arrests nonetheless feed the RRI cascade as a rate, computed in `rri.json`. The count is the figure carried in the context layer for consistency with the v1 indicator set.

### Deprivation: child income, parallel English and Welsh scales

The spec context layer carries an `imd_score` indicator. PRISM-R uses a child-focused income deprivation measure rather than the overall index, to match its youth focus. For England this is the Income Deprivation Affecting Children Index (IDACI) average score from the English Indices of Deprivation 2025: the proportion of children aged 0 to 15 in income-deprived families, averaged across each lower-tier local authority's small areas, with income data for the 2022/23 financial year. For Wales it is the WIMD income deprivation for children (aged 0 to 15) indicator, the percentage of children in income-deprived households, carried as a proportion, with income data for 2016/17.

England and Wales are carried as parallel scales, deliberately not harmonised. They measure the same concept, child income deprivation among children aged 0 to 15, but the English measure is an index-transformed score and the Welsh is a direct rate; the two use different income definitions, benefit data and reference years. A figure from one jurisdiction cannot be compared with a figure from the other: the English values run to 0.713, the Welsh to 0.33, and the difference is method, not deprivation. Each record names its `jurisdiction`, `measure` and `source_release` so the scale it belongs to is explicit. Cross-jurisdiction deprivation harmonisation, including the ONS experimental work, is a v2 question; deprivation in PRISM-R is context, not a primary outcome, so a cross-border comparison is not analytically core.

The IDACI average score and the Welsh child income measure are proportions, not rates per population, so the rate-base harmonisation applied to the exclusion and stop and search rates does not apply here; the rate fields are null.

The Welsh figure is WIMD 2019, not WIMD 2025. WIMD 2025 was published in November 2025 as an index with domain ranks and LSOA-level indicator data, but the income-by-age indicator data at local authority level was not yet available when PRISM-R ingested it. WIMD 2019 is the most recent child income figure obtainable by Welsh local authority. This is recorded in `docs/data-sources.md` as a re-ingest flag. The gap means the Welsh income data, for 2016/17, is about six years older than the English, for 2022/23, a further reason the two are not compared.

## Disclosure control

See [disclosure-control.md](disclosure-control.md).

## Corrections

Defects found in PRISM-R's own published figures or methods are recorded here, dated, whether or not anyone outside the project noticed them. An entry stays permanently.

### 14 December 2026: the cascade's periods, two claims it could not support, the basis of a headline figure, and two totals that gave back suppressed cells

**What the defects were.** Five in how published figures were labelled, described or computed, and one disclosure defect that the fifth uncovered, set out further down. No point estimate and no confidence interval changed. One index, the "Other" group's at remand, is no longer published.

1. The cascade chart's subtitle gave "year ending March 2025" for all four stages. Custodial sentencing is the three-year pooled estimate, the years ending March 2023, 2024 and 2025, from YJB Table 5.8. The caption said "pooled" without the span, and the axis label did not say it at all.
2. The chart's summary, the national picture page and this page said that for Black children "the disparity is widest at the first point of contact", and that "much of the measured racial disparity is generated before a child reaches the court". Neither follows from the figures. The stop and search and arrest indices are rates per child in the population; the remand and custodial sentencing indices are shares of the children who reach those stages. An index conditional on reaching a stage cannot be ranked by size against a population-based one, and the cascade cannot apportion disparity between stages. "Generated" was also causal language in an analysis that reports co-occurrence.
3. The same passage named children of Mixed Heritage alongside Black children as showing "measurable disparity" at stop and search. Their stop and search index is 1.04 (95% confidence interval 1.01 to 1.07): above parity, but only slightly, and not comparable with 2.40 for Black children.
4. The home page gave "28% Black children as a share of children remanded" where the national picture page gave "about 26%", with nothing to say why. Both are correct and they measure different things. The 28% is a stock: the Black share of the monthly average population of children in custody on remand, year ending March 2025, YJS Table 6.3 (28.4%, of those whose ethnicity is known). The 26% is a flow: 252 of the 988 remands to youth detention accommodation in the same year, YJS Table 6.1 (25.5% of all, 25.7% of those whose ethnicity is known). Black children make up a larger share of the remand population than of remand decisions, which is consistent with the longer remand episodes recorded under [Remand duration](#remand-duration). The 18% and 16% figures beside it are from the same Table 6.3 column. The methods page had guessed that the gap between the White Paper's 26% and the 28% was "possibly stock against flow"; it is, and the page now says so.
5. `pipeline/compute_rri.py` summed the child remand denominator from `remand_outcomes.json`, skipping any suppressed cell, with a comment that a suppressed cell "is below 6" and so shifts a total by less than the threshold. That holds for a primary suppression only. A secondary suppression can be any size, and one of them is in this sum: the "Other" group's remand to local authority accommodation cell is withheld to protect the "Unknown" group's. The "Other" cells left in the published file therefore sum to less than the remand decisions Table 6.1 gives for the group. Inside a full build the step runs before suppression and used the whole total, which is correct and is what was published. Run against the published file, as the test suite does and as a partial build would, it used the smaller sum and would have produced a different "Other" remand index without any warning. No published figure was affected.

**What was added at the same time.** These are not corrections. The 95% exact intervals, computed since September 2026 and published in the data, were not shown on the cascade; they are now drawn on every point and tabulated beneath the chart. `significance_flag`, null until now on every `prism_r_derived` row, is populated from whether the interval excludes 1; see [Significance flag](#significance-flag). The chart of the pooled custodial sentencing estimate with its three single-year points, required by [Pooling for small-count stability](#pooling-for-small-count-stability) since Sprint 3, did not exist and has been added.

**How long they were present.** Items 1 to 4 from the first deployment of the site on 18 May 2026 to 14 December 2026. Item 5 from the first version of `compute_rri.py` that read remand counts, to the same date.

**How they were found.** By a review of the national picture page in December 2026, not by a test.

**What changed.** The cascade states both periods in its subtitle and caption and labels the last stage "Custodial sentence (pooled, 3 years)". The chart, the national picture page and [What the cascade reveals](#what-the-cascade-reveals) now say that disparity is present before any court involvement and that court-stage indices above 1 show further disparity among the children who reach court, and no longer rank the stages. The chart marks which stages are per child in the population and which are among children at the stage. The home page states the Table 6.3 basis of its three remand shares and the reason they differ from the national picture page. The remand denominator is read from Table 6.1's "Total remand episodes" row, and `tests/test_rri.py` checks it against that row with the published, suppressed file in place.

**The disclosure defect this uncovered, and how it was resolved.** Reading item 5 showed that two totals published in `rri.json`, and from 3 September 2026 in the cascade CSV served from the site, each gave back a suppressed cell by subtraction. This is the fourth instance of the failure recorded three times below: a suppression that held in the file where it was applied and was undone by a figure in a file derived from it.

*The "Other" remand index.* The denominator of the child remand index for an ethnic group is the sum of that group's remand decisions across the four remand types, and `rri.json` published it as the row's `total`. For the "Other" group one of those four cells, remand to local authority accommodation, is a secondary suppression in `remand_outcomes.json`. The published total less the three published cells was the suppressed one, and with it known, the primary-suppressed "Unknown" cell it protects followed from the published all-ethnicity total. Removing `total` and `events` alone would not have closed the route: the index and its interval, against the White counts published beside them, give the denominator back. The index is therefore withheld. The row stays in `rri.json` and in the cascade CSV with a `disclosure_status` of `suppressed`, a `disclosure_note` giving the reason, and its index, interval, significance flag, `events` and `total` blank; the cascade chart does not draw the point or join a line across it, and the table beneath marks the cell as withheld. The underlying counts are published in YJB Youth Justice Statistics 2024 to 2025, Table 6.1.

*National Mixed arrests.* The same check, run across every total in `rri.json`, found a second case. The `events` of the stop and search and arrest rows are national sums of force-level cells in `context_indicators.json`, where suppression was applied force by force. Across the 42 force areas exactly one Mixed arrest cell was suppressed, a primary suppression, so the national Mixed arrest count less the 41 published cells was that cell. Withholding the national index would have removed a figure the cascade depends on, so this one was closed the other way, in the suppression itself: a force-level arrest or stop and search cell now sits under two totals, its force and its ethnic group nationally, and the secondary rule is applied until neither holds exactly one suppressed cell. One further Mixed arrest cell, the next smallest, is now a secondary suppression. No national figure changed.

**Which cells, and for how long.** Three cells: the "Other" and "Unknown" remand to local authority accommodation cells for the year ending March 2025, one secondary and one primary, and one primary Mixed arrest cell for one police force area. The totals that exposed them were in `rri.json` in the public repository from 18 May 2026, commit `30f4ab3`, when suppression was first wired into the build, and in the cascade CSV served from the site from 3 September 2026, to 14 December 2026. The cascade chart drew the "Other" remand point from 18 May 2026 without printing its value. The figures remain in the repository's history, which has not been rewritten. The three earlier deployments still on Cloudflare Pages were deleted after the corrected site was deployed at 12:58 UTC on 14 December 2026, and their `pages.dev` preview addresses were checked afterwards: each returned 404 for the page, the cascade CSV and the suppression audit.

**The rule change that followed.** Rule 2 of the disclosure-control standard gains a third limb, 2c: a suppressed cell must not be recoverable from any total PRISM-R publishes over it, in whatever file that total sits. See [disclosure-control.md](disclosure-control.md). It is enforced in two places in `pipeline/build.py`: `PUBLISHED_NATIONAL_TOTALS` names the indicators whose national totals by ethnic group are published, so their force-level cells are protected along both dimensions, and `withhold_exposing_rri_rows` withholds an index whose total runs over exactly one suppressed cell. `tests/test_suppression.py` now holds a cross-file guard, `test_no_published_total_gives_back_a_suppressed_cell`, which sets up every published total over the suppressed remand, arrest and stop and search cells as a system of equations and fails if any suppressed cell is fixed by it. The guard needs only which cells each total covers, not their values, so it never reads or computes a suppressed figure. A companion test restores the withheld total and confirms the guard then fails.

*The explorer's national comparator.* `explorer/pfa.json` gives each stop and search and arrest row a `national_value` for comparison. It was the sum of the force cells left after suppression, so it fell short of the national figure by every withheld cell and disagreed with `rri.json`. It is now the Home Office national total for England and Wales, read from the source table, and the explorer labels it as such. This is safe only because no ethnic group has exactly one suppressed force cell under it, and the cross-file guard covers the comparator as one more published total.

At the same time `compute_rri.py` stopped reading any file the suppression stage rewrites. The stop and search and arrest counts had the same dependence on build order as the remand counts in item 5, and are now summed from the Home Office open data tables directly. `tests/test_rri.py` fails if the step reads a suppression-controlled file.

**Assessment.** All three cells are published by their producers: the two remand cells in YJB Table 6.1 and the arrest cell in the Home Office arrests open data table. PRISM-R suppresses them as an additional layer, so the defect disclosed nothing that was not already public at source. It is recorded in full regardless. The earlier guards could not see it because each looked at a suppressed record, or compared a derived file with its parent cell by cell; none asked what a published total, in another file, implies about the cells it sums.

### 23 September 2026: the suppression audit published the values it suppressed

**What the defect was.** The suppression audit, `suppression_audit.json`, records every disclosure-control decision so that a reader can see the rule applied. Each entry for a suppressed cell also carried the cell's value before suppression, in an `original_count` field, and each primary entry repeated it in words ("count 5 below threshold 6"). The audit was committed to the repository and served from the site, so every suppressed count it described was published beside the note saying it had been suppressed. The suppression held in the data files and was undone by the file documenting it.

**Which file and which cells.** `data/processed/suppression_audit.json`, and the same file served at `/data/suppression_audit.json`. At the time of the fix it disclosed 203 suppressed values: 143 from `context_indicators.json`, 54 from `custody_monthly.json` and 6 from `remand_outcomes.json`. 89 were primary suppressions, counts of 1 to 5 (59, 27 and 3 respectively); the other 114 were secondary. Earlier versions of the audit disclosed a partly different set: 147 values from 18 May 2026, 201 once the monthly custody data was added on 3 September 2026, and 203 after the Welsh looked-after children re-ingest on 5 September 2026, which replaced 20 values for the year ending March 2024 with values for the year ending March 2025. 223 distinct values were disclosed in all. The 154 entries for cells suppressed at source by the publisher carried no value, so no publisher's own withholding was breached.

The 141 context-indicator cells in the audit before 5 September are the same 141 cells recorded in the second 3 September entry below, and they include the 30 stop and search cells of the first. Both of those entries describe their exposure too narrowly: the same values were served from the site through the audit from 18 May 2026, not only for the periods those entries give.

**How long it was present.** The field was written by the suppression module from its first commit, `86001f4`, on 17 May 2026. The audit was first committed to the public repository on 18 May 2026 in commit `30f4ab3`, and was served from the site from the deployment made that day. It was corrected in commit `931beaa` and redeployed at 18:38 on 23 September 2026: 128 days. Cloudflare Pages keeps every earlier deployment reachable at its own `pages.dev` preview address, and all 27 earlier deployments were still serving the uncorrected audit after the fix. They were deleted through the Cloudflare API the same evening. Two of the 27 addresses stopped resolving at once; the other 25 were still being served by Cloudflare at 19:10 on 23 September 2026, although the API reports the deployments as deleted. Update, 14 December 2026: the one of those addresses that was recorded at the time, `90adb832.prism-r.pages.dev`, was checked and returned 404. The other 26 addresses were not recorded and could not be rechecked individually; the Cloudflare API lists no deployment other than the current one. The values remain in the repository's history before commit `931beaa`, which has not been rewritten. The Internet Archive's CDX index was checked on 23 September 2026 and holds no capture of `prism-r.howpreventionworks.com`, of `/data/suppression_audit.json`, or of any `prism-r.pages.dev` deployment preview.

**How it was found.** On 23 September 2026, while checking a stale sentence in `docs/disclosure-control.md` that said the audit file had not yet been written. Nobody outside the project reported it. The structural guard added on 3 September 2026 checks every processed output for a suppressed record that keeps a recoverable field, but it skipped `suppression_audit.json` by name, so the one published file that described every suppressed cell was the one file it did not read.

**When it was fixed.** The same day, in commit `931beaa`. Entries for suppressed cells now record the cell, its group, the rule and the reason, with `original_count` null; a primary entry says the count was between 1 and 5. A rate-threshold entry keeps its count, which is released, unless the cell is also suppressed.

**What followed.** Two tests in `tests/test_suppression.py` hold the change: one runs the rules and fails if any suppressed entry carries a value, and one reads the committed audit and fails on the same condition, so the published file is checked as well as the code that writes it. The live file was checked after deployment: its SHA-256 matches the repository's, and no entry with `resulting_state` "suppressed" has a non-null `original_count`. Every file in the corrected build was hashed against the live site and all matched. The earlier deployment previews were deleted, with the caveat above.

**Assessment.** Every disclosed value was checked against the publishers' own files in the raw data bundle. All 223 are published there: 171 as a single published cell (DfE and StatsWales looked-after children by local authority and ethnic group, YCS monthly custody tables 1.2 and 1.4, and YJB Table 6.1), and 52 as the sum of published rows in the Home Office stop and search and arrests open data tables. PRISM-R suppresses these counts as an additional layer on figures the DfE, StatsWales, the YCS, the YJB and the Home Office release themselves, so the defect disclosed nothing that was not already public at source. It is recorded in full regardless. It is the third instance of the same failure, a suppression lost in a file derived from the one where it was applied, and this time the derived file was the audit written to show that suppression had been done.

### 11 September 2026: two RRIs were reported as significant that are not

**What the defect was.** The confidence intervals on the Relative Rate Indices used the Wald interval on the log rate ratio, which rests on a normal approximation. That approximation is poor at small counts, and the child custodial sentencing series has counts in single figures for the "Other" ethnic group. It was overstating precision: two intervals excluded 1, and so read as statistically significant, when an exact method shows they do not.

This is not an arithmetic error. The Wald interval is a standard, published, correctly implemented choice, and it remains reliable at the larger counts elsewhere in PRISM-R. It was the wrong choice for this series, and the methods page had already flagged the result it produced as uncomfortably marginal without following that observation to its conclusion.

**Which figures.** Two of the 28 PRISM-R-derived intervals, both child custodial sentencing:

| series | RRI | was | now |
|---|---|---|---|
| Other, three-year pooled | 1.47 | 1.01 to 2.14, significant | 0.96 to 2.18, not significant |
| Asian, year ending March 2024 | 1.52 | 1.01 to 2.29, significant | 0.94 to 2.34, not significant |

The other 26 intervals widened by 7.5% at the median without changing what they support. No point estimate changed: an RRI does not depend on how its interval is constructed. The pooled "Other" figure was quoted in the methods page's own discussion of marginal results, and on no other page.

**How long it was present.** From the first publication of the child RRIs to 11 September 2026.

**How it was found.** By external review, and it is the first entry in this section found that way rather than by a test. Dr Hope Kent, Research Fellow at the University of Nottingham, evaluated the methods and observed that the Wald interval behaves unreliably at small cell counts, recommending an exact Poisson-based interval as a more stable drop-in. She was right, and the two affected intervals are the ones she predicted would be affected.

**When it was fixed.** The same day, by replacing the interval with the exact conditional method described under [Confidence interval methodology](#confidence-interval-methodology).

**What followed.** `pipeline/exact_ci.py` carries the exact interval, with its own implementation of the incomplete beta function rather than a new SciPy dependency, checked against published Clopper-Pearson limits in `tests/test_exact_ci.py`. The tests also hold the properties that matter: that the interval brackets the estimate, that it is wider than Wald at small counts and converges on it at large ones, and that a zero event count gives a lower limit of zero rather than the division by zero Wald produces.

**Assessment.** Two claims of statistical significance were withdrawn. Both were marginal, both were in the smallest series PRISM-R publishes, and neither carried an argument on its own. The wider lesson is the one this section exists for: the methods page had noticed the problem, described it accurately as "significant but only marginally", and stopped there. Noticing is not the same as acting, and it took someone outside the project to close the gap.

### 3 September 2026: the explorer payloads republished 141 suppressed cells

**What the defect was.** Disclosure suppression runs as a stage after the pipeline's ingest and compute steps. Two steps added the same day, `build_explorer.py` and `build_csv_exports.py`, derive their outputs from `context_indicators.json`, but they were placed in the ordinary step list and so ran before that stage. They read the pre-suppression figures and wrote them out. The resulting records carried no suppression flag at all: they looked released, because at the moment they were built nothing had yet been suppressed. This is the same underlying failure as the entry below, one layer further out: suppression held in the file where it was applied and was lost in the files derived from it.

**Which file and which cells.** `data/processed/explorer/utla.json` and `explorer/pfa.json`, and the same figures served from the live site at `/data/explorer/`. 141 cells: 85 `lac_count`, 30 `stop_search_rate` and 26 `arrest_count`. Of those, 52 were primary suppressions, cells whose own count was between 1 and 5; the other 89 were secondary. None was a source suppression, so no publisher's own withholding was breached. The CSV exports shared the defect structurally but were regenerated after suppression before release, so no CSV was published containing a suppressed figure.

**How long it was present.** Committed at 14:05 on 3 September 2026 in commit `ded0100`, and deployed to the live site shortly after 14:18 with the deployment accompanying commit `1991370`. Corrected and redeployed at 16:56 the same day, in the work released as `v0.5.0-explorer`. The exposure was about two and a half hours on the live site and just under three hours in the public repository. The Internet Archive was checked afterwards for a cached copy: its CDX index holds no capture of `prism-r.howpreventionworks.com`, of the `prism-r.pages.dev` deployment previews, or of any path beneath `/data`, so no snapshot of the affected payloads was taken and no exclusion request was needed.

**How it was found.** By the guard written for the first defect, applied one layer further out. At 16:49 on 3 September 2026, while testing the browser CSV export, the export for a police force area showed no suppressed rows where twelve were expected. Reading the explorer payload for a cell already known to be suppressed found its rate present and no suppression flag on the record. The cross-output test written immediately afterwards reproduced the defect at 141 cells, which is where the count in this entry comes from. Again nobody outside the project reported it; both entries in this section were found by tests written for this class of defect, and the second was found because the first had taught us where to look.

**When it was fixed.** The same hour: `Step` gained an `after_suppression` marker, the derived steps were marked with it, and `build.py` now runs the suppression stage between the ordinary steps and the derived ones. The corrected data was deployed before this entry was written.

**The rule change that followed.** No change to the disclosure rules themselves; the rules were right and the pipeline had not applied them in the correct order. The guards were changed in three ways.

`tests/test_suppression.py` now cross-checks every derived output against its parent file, because the existing test inspects suppressed records for stray values and cannot see a record that never claimed to be suppressed. A cell suppressed in `context_indicators.json` that carries a value in an explorer payload, a CSV export or the target tracker fails the suite.

`build.py` derives the ordering requirement rather than trusting it. Each step declares the processed files it reads, and `dependency_issues()` compares those against the files disclosure control rewrites: a step reading one of them must either produce an output the suppression stage also processes, as `compute_rri.py` does, or be marked `after_suppression`. The build refuses to run when that does not hold, and a step added later is checked without anyone remembering to extend a list.

`compute_target.py` was moved onto the same pattern on 3 September 2026. It had been carrying its own call to the suppression module, applying the rules a second time internally so that its output was correct whichever order it ran in. That worked, but it meant two patterns existed for the same problem, and the pattern that failed was the one used everywhere else. It is now an ordinary post-suppression step reading the flags already on its input; the tracker output is byte-identical before and after the move (`618092a3`), so the change is a refactor and not a correction to any published figure.

**Assessment.** More serious than the entry below, because these figures were served from the site rather than sitting in a repository, and because the affected set was wider: 85 of the 141 were counts of looked-after children by local authority and ethnic group, and 52 were counts between 1 and 5. They remain non-identifying at this granularity. The pattern of the two entries taken together is the useful lesson, and the reason both are recorded in full: a suppression is only as good as the last file derived from it, and each new derived output is a place it can be lost.

### 3 September 2026: suppressed stop and search counts were recoverable from their rates

**What the defect was.** The disclosure-control stage nulled a suppressed count but left the rate derived from it in place. Because the denominator, the ONS Census 2021 child population by police force area and ethnic group, is itself published by PRISM-R in `populations.json`, the suppressed count could be recovered exactly by multiplying the rate by that denominator and dividing by 1,000. Suppressing the count while publishing its rate hid nothing.

**Which file and which cells.** `data/processed/context_indicators.json`. Thirty cells of the `stop_search_rate` indicator, covering 15 of the 42 police force areas: 12 Asian, 13 Other, 3 Mixed and 2 Black. Twenty were primary suppressions, cells whose own count was between 1 and 5. The other ten were secondary suppressions, larger counts hidden to stop the primaries being back-calculated; recovering those re-opened the route that secondary suppression exists to close. No other indicator and no other output was affected, because no other suppressed count had a published rate alongside it.

**How long it was present.** From 18 May 2026, commit `30f4ab3`, which wired suppression into the build orchestrator, to 3 September 2026, commit `ded0100`: 108 days. Throughout that period the file was committed to the public repository at github.com/SGilr/prism-r. It was not served from this site: the site published `manifest.json` and the suppression audit, not `context_indicators.json`, and no chart or page on the site ever displayed the affected rates. The exposure was to anyone reading the repository.

**How it was found.** By a test written for this class of defect, not by inspection and not by anyone outside the project. While building the geographic explorer data layer on 3 September 2026 an integrity check was written asserting that no suppressed cell in any explorer record carried a value. It reported 30 failures, which traced back through the explorer to `context_indicators.json` itself. Nobody had reported the figures; without the check they would still be published.

**When it was fixed.** The same day, in commit `ded0100`, which nulls every field a suppressed count can be reconstructed from rather than the count alone.

**The rule change that followed.** Rule 2 of the disclosure-control standard covered within-table back-calculation only. It now has two limbs: 2a, the original secondary-suppression rule, and 2b, derived-field recovery, which requires that a suppressed count leave no published field it can be recovered from, including rates, shares and percentages computed against any denominator published by PRISM-R or by its sources. See [disclosure-control.md](disclosure-control.md). `tests/test_suppression.py` now carries a structural guard that reads every processed output and fails if any suppressed record retains a recoverable field, so a future indicator cannot reintroduce the pattern quietly.

**Assessment.** The recovered figures were counts of children stopped and searched, between 1 and 5 per force and ethnic group. They were low-sensitivity in isolation and are not individually identifying. The defect is recorded here in full regardless, because the standard PRISM-R sets is that a suppression either holds or it does not, and this one did not.

## Known limitations

Recorded here as the build proceeds. See spec section 12.

## Citing PRISM-R

PRISM-R is refreshed as its sources publish, so any citation should name the version and the date the figures were read. Each release is tagged in the repository and every page carries the date of the data it shows.

> Gilmour, S. (2026) *PRISM-R: an open analysis of remand disproportionality in the youth justice system of England and Wales* (version [tag]). Available at: https://prism-r.howpreventionworks.com (Accessed: [date]).

For a specific figure, cite the underlying source as well, which is named in the caption of every chart and in the provenance columns of every CSV. Where a figure is PRISM-R's own analysis rather than a published statistic, the chart caption says so.

The repository at [github.com/SGilr/prism-r](https://github.com/SGilr/prism-r) carries a `CITATION.cff` file, which GitHub renders as a citation block, and the raw data bundle used for each build is published as a release asset.
