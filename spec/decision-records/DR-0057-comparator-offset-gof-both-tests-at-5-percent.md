# DR-0057: the comparator-offset goodness-of-fit check is read as both tests at 5 % — not met on the population of record, and carried to the §6.6 gate

- **Status**: ratified — option a
- **Date**: 2026-12-24
- **Decided by**: Operator ruling (@rjwalters), attended `/fleet:decide`
  round `20261223-r49`, question `r49-q53`, option a, recorded
  2026-12-24 01:42 UTC on issue #1369; drafted by a Builder agent, issue
  #1369
- **Supersedes**: none — first record for this decision. It decides a
  different question from [DR-0051](DR-0051-normality-gate-grouped-chi-square-on-bins.md),
  which fixes the test and level of the *ADC_BLOCK* offset campaign's own
  gate; this one fixes only how the comparator-only check in the methodology
  memo is read. DR-0051 and [DR-0038](DR-0038-offset-error-definition.md) are
  not edited.
- **Superseded by**: (none while this record stands; filled in when a later
  record replaces it — this is the one field ever edited after ratification)
- **Related**: #1369 (this record's issue and the ruling), #14 (the memo and
  its AC1), #593 (the re-qualification that produced the record of record),
  #655 (the gate this is carried to), `spec/monte-carlo-methodology-memo.md`
  §3.2 and §5 item 4, `spec/testbench-suite-memo.md` §2 (Offset error row),
  `sim/comparator-offset-gof/testbench/analyze_gof.py`, `sim/` records
  `20261223-105717-e393bd5`, `20260806-233111-56be937`,
  `20260801-093644-c033611`

## Context

Issue #14's AC1 requires a goodness-of-fit check before the comparator
offset's σ is used to extrapolate a 3σ claim, and §3.2 of
`spec/monte-carlo-methodology-memo.md` supplies it from
`sim/comparator-offset-gof/`: 300 mismatch draws at `tt`, 27 °C, three
supplies, `setseed 20260801`, tested by `analyze_gof.py` with Shapiro-Wilk
and Anderson-Darling. Neither AC1 nor §3.2 said which test governs or at
what level, and the memo only reported that neither rejected, on record
`20260801-093644-c033611`, taken on a macOS host.

The population of record is now `20261223-105717-e393bd5`: #593's
re-qualification at open_pdks `f6eeac7` on ngspice 47, run on the fleet.
It is draw for draw the same as the superseded
`20260806-233111-56be937` from a Linux host, and one seed draws different
sequences on different hosts: the Linux and macOS samples correlate +0.01.
On the population of record, at each of the three supplies
(`tt_27c_3.30v` quoted):

| Test | Statistic | 5 % critical value | 2.5 % critical value |
|---|---|---|---|
| Shapiro-Wilk | W = 0.9916, p = 0.085 | — | — |
| Anderson-Darling | A² = 0.806 | 0.750 | 0.871 |

Shapiro-Wilk does not reject at 5 %. Anderson-Darling rejects at 5 % and
does not at 2.5 %, so `analyze_gof.py` reports
`anderson_darling_rejects_normality_5pct: true`.

The departure has light extreme tails, not heavy ones. On the same 300
draws: skew +0.17 and excess kurtosis +0.06 (1.2 and 0.2 standard
errors); 22 draws beyond 2σ against 13.7 expected of a normal, 2 beyond
2.5σ against 3.7 and 1 beyond 3σ against 0.8; 0.5 % and 99.5 % quantiles
at −2.27σ and +2.28σ against ±2.58σ. σ(V_os) is 1.1992 mV (3σ is 1.116
LSB), inside the manifest's band, and the record's own verdict is PASS.

The Offset error row does not depend on the answer. It is Unmeasured and
is graded on #655's comparator-inclusive population
([DR-0038](DR-0038-offset-error-definition.md)).

## Decision

The §3.2 check is read as **both tests at 5 %**: met only when
Shapiro-Wilk does not reject at 5 % *and* Anderson-Darling does not
reject at 5 %. On the population of record, `20261223-105717-e393bd5`,
the check is **not met**.

- §3.2 of the methodology memo names `20261223-105717-e393bd5` as the
  population its goodness-of-fit statement describes, reports both of its
  test results, records the check as not met and states the direction of
  the departure. The 2026-08-01 result stays readable as the earlier macOS
  sample, on which neither test rejected.
- The memo makes no claim that the comparator offset is Gaussian. The
  comparator-only shape is an open limitation (§5 item 4) that points to
  #655's gate, `sim/adc-offset-mc/README.md` §6.6
  ([DR-0051](DR-0051-normality-gate-grouped-chi-square-on-bins.md)), which
  applies its own normality check to the comparator-inclusive population
  the Offset error row is graded on.
- No simulation is run for this decision. `analyze_gof.py`, the checks in
  `sim/comparator-offset-gof/testbench/tb.json`, every ratified bound and
  every `sim/` record are unchanged.

## Alternatives considered

The ruling ranked three readings of the check. The two it did not take,
better first:

- **A larger sample decides, under a rule written down before the draw** —
  it would settle whether the departure is real, since the two 300-draw
  samples disagree (macOS passes both tests, Linux fails one narrowly),
  but it costs the most: a ratified record fixing sample size, seed, tests
  and level before any draw, a bench-manifest change that the item 9
  inventory must attest, and a new run, all for a comparator-only claim
  the Offset row does not rest on. At a large sample both tests also
  reject harmless departures, so the rule would need a tail criterion
  instead.
- **Read the pair at a family-wise 5 % (2.5 % each): the check is met** —
  defensible on the numbers, since both tests pass at 2.5 % and a normal
  sample trips that pair 3.9 % of the time. It was not taken because the
  level is chosen after seeing the result it rescues, which the rule
  against relaxing a spec to pass exists to stop, and it would set that
  precedent for #655's gate.
- **Shapiro-Wilk alone governs** — the reading `analyze_gof.py`'s own
  docstring suggests (it names Shapiro-Wilk as the check and
  Anderson-Darling as a second, complementary one). The ruling did not
  list it, and it loses for the same reason as the family-wise reading: it
  keeps the one test that passed, chosen after the result was seen.

## Consequences

- Good: nothing is relaxed after the fact, and no new run or new gate is
  needed. The memo's goodness-of-fit statement now describes the population
  of record, which is the sequence the fleet draws, instead of a sample
  the fleet cannot draw.
- Bad: the memo gives up a passing comparator-only shape check. §3.2 no
  longer supports "confirmed-Gaussian" for the preamp offset, so §5 can no
  longer say the combined total inherits a confirmed-Gaussian shape. The
  comparator offset's shape stays open until #655's gate decides the
  question for the Offset error row.
- Bad: the reading is stricter than either test alone. For a truly normal
  300-draw sample, "both pass at 5 %" fails 7.3 % of the time, and the
  pattern seen here (Anderson-Darling rejects at 5 %, Shapiro-Wilk does
  not) occurs 2.3 % of the time (20,000 synthetic samples, seed 1369). A
  later re-run can trip it by chance. A re-run that passes does not by
  itself reverse this record; that takes a new record.
- The Offset error row stays Unmeasured, and no ratified bound, check or
  `sim/` record changes.
- The record's own measurements do not depend on the reading. What it
  withholds is the shape check a 3σ extrapolation of that σ would rest on.

## Spec lines affected

- `spec/monte-carlo-methodology-memo.md#32-what-is-new-the-goodness-of-fit-check-simcomparator-offset-gof`
  — Result and closing statement — changed: the population of record is
  `20261223-105717-e393bd5`, both of its test results are reported, and
  the check is recorded as not met under the reading above. The 2026-08-01
  result is kept as the earlier macOS record.
- `spec/monte-carlo-methodology-memo.md#5-known-limitations-carried-forward`
  — item 4, "confirmed-Gaussian shape" — changed: the comparator-only
  shape is an open limitation that points to #655's gate.
- `spec/testbench-suite-memo.md#2-coverage-map-every-ratified-row-to-a-testbench-and-a-record`
  — Offset error row, Record cell — changed
  (`sim/comparator-offset-gof/records/20260801-093644-c033611.md` ->
  `sim/comparator-offset-gof/records/20261223-105717-e393bd5.md`).
- `README.md#target-specification` — Offset error row — **none changed**:
  it stays Unmeasured, and no value, bound or binding condition moves.
- `sim/comparator-offset-gof/testbench/analyze_gof.py` and
  `sim/comparator-offset-gof/testbench/tb.json` — **unchanged, by
  decision**.
