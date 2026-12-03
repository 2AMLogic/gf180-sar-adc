# DR-0051: the §6.6 normality gate for the offset campaign is a grouped chi-square on the estimator's bins, not Anderson-Darling on the bin midpoints

- **Status**: proposed
- **Date**: 2026-11-30
- **Decided by**: (pending operator ratification); drafted by Builder agent, issue #655
- **Supersedes**: none — first record for this decision
- **Superseded by**: (none while this record stands; filled in when a later
  record replaces it — this is the one field ever edited after ratification)
- **Related**: #655 (the campaign), #427 / #454 (protocol text),
  [DR-0038](DR-0038-offset-error-definition.md) (option 1, "gated by
  normality"), `sim/adc-offset-mc/README.md` §6.6,
  `sim/adc-offset-mc/testbench/analyze_campaign.py` (`normality_gate`, both tests)

## Context

DR-0038 option 1 grades each corner's decision sample as `3σ_U` about the
mean, and §6.6 of `sim/adc-offset-mc/README.md` gates that on normality:
"Use Anderson-Darling at 5 %, plus skewness and excess kurtosis within the
sampling error of a normal of that N, plus the ratio of the empirical 99.5th
percentile of |x − mean| to 3s."

The estimator reports a **bin midpoint**: the threshold is known to
±0.25 mV (0.5 mV staircase step), and §6.6 itself says so and Sheppard-corrects
the variance for it. At the pilot's σ (1.18 mV) a 0.5 mV step puts ~90 % of
the mass on about ten atoms. A discrete distribution with ten atoms is not a
continuous normal, and an EDF test compares against exactly that.

Calibration, measured on 300–400 synthetic samples per cell with the
estimator's own quantisation (seeded, `analyze_campaign.py` test suite
reproduces it), before any decision draw was collected:

| Gate step applied to a **normal** population, quantised to 0.5 mV | N = 150, σ = 1.2 mV | N = 490, σ = 1.2 mV | N = 150, σ = 2.0 mV |
|---|---:|---:|---:|
| Anderson-Darling A2* on the raw midpoints (sum form and exact integral form agree) | **rejects 100 %** | **rejects 100 %** | rejects 33 % |
| Grouped χ² goodness-of-fit on the estimator's bins, tail bins pooled to expected ≥ 5, df = k − 3 | rejects 5.0 % | rejects 4.0 % | rejects 4.5 % |
| Skewness / excess kurtosis within 2 SE | 4.3 % / 3.3 % | 4.3 % / 4.7 % | — |

So the gate as written rejects every corner of a perfectly normal design at
the pilot's σ: the campaign's verdict would be "inconclusive (normality)" at
all 45 corners by construction, and the result would not depend on the
circuit. Power of the grouped χ² against real shape departures on the same
quantised data (N = 150 / 490): bimodal ±2 mV 100 % / 100 %, uniform
100 % / 100 %, lognormal 95 % / 100 %, 15 % mixture shifted +3 mV 40 % / 99 %.

A second property of the same gate, found while building the grader
(`sim/tests/test_adc_offset_mc_campaign.py` reproduces it): §6.3 requires a
valid bound at **every** corner for a block pass, and §6.6 gates each corner
separately at about 5 % per check. A normal design therefore clears all 45
corners only about 0.95⁴⁵ ≈ 10 % of the time with one check and about 1 %
with three; on a 45-corner synthetic normal population the grader returned
"inconclusive" with five chance-rejected corners. A per-corner 5 % gate and
an all-45 pass rule cannot both hold for a normal design.

## Decision

Replace the Anderson-Darling step of the §6.6 gate with a **grouped
chi-square goodness-of-fit test on the estimator's bins at 5 %**:
observed counts per 0.5 mV bin against a normal whose mean is the
midpoint mean and whose σ is the Sheppard-corrected standard deviation;
bins pooled from each tail until every expected count is ≥ 5;
df = (pooled bins) − 1 − 2; reject when χ² > χ²₀.₉₅,df. The skewness and
excess-kurtosis checks (each within two standard errors of a normal of that
N) and the reported 99.5th-percentile ratio are unchanged.

**Level.** So that a normal block can pass, every gate check runs at
**α = 0.05 / 45 ≈ 0.0011 per corner** (Bonferroni across the 45 separately
gated corners; a 5 % block-level gate), and the skewness / kurtosis bands
are the matching two-sided z = 3.07 standard errors. The operator may
instead ratify a different level or a pooled test; the grader reports every
check's statistic and p-value so the choice applies to the same draws.

`analyze_campaign.py normality_gate` computes and reports **both** tests on
every corner. Until this record is ratified, the block verdict uses the
gate as written (`--normality protocol --normality-alpha 0.05`) and the
record carries the grouped-χ² verdict at both levels beside it, so nothing
is graded on an unratified test.

## Alternatives considered

- **Keep Anderson-Darling and accept "inconclusive" everywhere** — the
  campaign then spends 6,750–22,050 fleet draws to learn that a discrete
  distribution is not continuous; DR-0038's fallback ("until a record
  specifies a justified confidence bound") would still be needed, with no
  evidence about shape.
- **Random jitter ±0.25 mV before Anderson-Darling** — the usual tie
  workaround, but it adds a random number to measured evidence and makes
  the verdict depend on a jitter seed; the binned χ² is deterministic and
  is the exact likelihood-based test for grouped data.
- **Finer staircase (0.1 mV step)** — makes the output effectively
  continuous, but quintuples the conversions per draw (five times the fleet
  cost) and changes the estimator the pilot and the screening stage used.
- **Drop the gate, grade 3σ unconditionally** — removes the one check that
  would catch a bimodal threshold from a latch metastability branch, which
  is the case §6.6 names.
- **Keep the per-corner 5 % level and accept a ~90–99 % "inconclusive"
  rate for a normal block** — the Offset row would then be Unmeasured in
  practice no matter what the circuit does; a re-sampling rule for
  chance-rejected corners would let a verdict be shopped for.

## Consequences

- Good: the gate discriminates. A normal corner passes it ~90 % of the time
  and a bimodal or heavy-tailed one essentially never does; at the
  Bonferroni level a normal block passes ~95 % of the time.
- Bad: at α = 0.05/45 the per-corner power is small at N = 150 (2–6 degrees
  of freedom at the pilot's σ, few bins clear the expected-5 floor); the
  skewness and kurtosis checks carry little at that level either. The gate
  then mainly catches gross departures (bimodal, heavy tail) at N = 150 and
  becomes sharp only at N = 490.
- Bad: this is a change to a step a ratified record (DR-0038) points at;
  it must be ratified before any decision sample is graded, and a record
  graded under the protocol-as-written must say so in its Claim note.
- `sim/adc-offset-mc/README.md` §6.6 needs a dated clarification pointing
  here once ratified; the README text is otherwise unchanged.

## Spec lines affected

- `sim/adc-offset-mc/README.md#66-estimator-assumptions-and-how-they-are-checked`
  — normality gate, first check — changed (`Anderson-Darling at 5 %` ->
  `grouped χ² goodness-of-fit on the estimator's bins at 5 %`); the ratified
  `Offset error ≤ 2 LSB` row and DR-0038's option 1 are unchanged.
