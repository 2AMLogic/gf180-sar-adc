# ADC_BLOCK offset Monte Carlo: batch-path qualification (issue #427)

**Status of the ratified row: unchanged.** README.md target specification
"Offset error <= 2 LSB untrimmed (3-sigma mismatch)" stays **Unmeasured**.
This directory qualifies a *measurement path*. It contains a small pilot, not
a population, and nothing here is a pass/fail verdict on the spec. The pilot
spread must not be translated into a spec verdict (section 6 says why and says
what a verdict needs).

Outcome delivered: **(a) a reproducible off-host batch pilot**, with the
limitations in section 7 stated up front rather than buried: the pilot ran only
under `batch.runner_version_check = "warn"` on a fleet runner older than the
client, and the committed null/repeat evidence is described in section 5
exactly as obtained.

## 1. What was inspected (versions)

| Item | Value |
|---|---|
| Client `klt` | `0.7.0+g4cbdfa769875` (host tool; git rev `4cbdfa7698752b720c0e627163867de1e23475f3`, `released: false` in the report). Not modified. |
| Fleet runner `klt` | `0.5.0` (reported by the runner: `environment.remote.runner_klt_version`) |
| ngspice | fleet runner: `46`; this host (single local probe only): `42` |
| PDK | `gf180mcuD`, open_pdks `c6d73a35f524070e85faff4a6a9eef49553ebc2b`; model deck `sm141064.ngspice` sha256 `6edba54d...1b77b1aa` |
| KLayout | `0.30.12` |

`klt sim` request fields used, all documented in the pinned client
(`klayout_tools/sim.py`, `_validate_monte_carlo_spec`, `_expand_monte_carlo`,
`_write_corner_deck`). No field was invented and no control step was stripped:

* `monte_carlo: {"n": int>=1, "seed": int, "vary": "mismatch"|"process"|"both"}`.
  Optional `quantiles` / `k_sigma` statistics are not used (per-sample values
  are read directly).
* **Seed semantics.** For each corner point and `sample_index`, klt derives
  `process_seed`, `mismatch_seed` and a combined `rndseed` as
  `sha256("<seed>:<label>:<corner_index>:<sample or 'fixed'>")[:4] mod 2^31`.
  With `vary: "mismatch"` only `mismatch_seed` (and so `rndseed`) changes with
  the sample index; `process_seed` is fixed. The deck gets `.options seed=<rndseed>`
  before the `.lib` cards, plus `.param mc_sample_index/mc_process_seed/mc_mismatch_seed`.
  The same base seed reproduces the same schedule. Because `corner_index` is in
  the derivation, the same sample index is a *different* device realization at
  each corner (paired draws across corners are not available; upstream
  [klayout-tools#2929](https://github.com/2AMLogic/klayout-tools/issues/2929)).
* **Mismatch model inclusion.** klt does not turn mismatch on for gf180mcu; the
  PDK's own switch does. `tb_adc_offset_mc.spice` sets `sw_stat_mismatch=1`,
  `sw_stat_global=0` (mismatch-only population) after the model includes, the
  same mechanism `sim/comparator-offset-mc` uses; `tb_adc_offset_null.spice` is
  byte-identical except `sw_stat_mismatch=0`. In this PDK that switch drives the
  MOS `fets_mm` per-instance terms; poly-resistor and MIM-capacitor mismatch is
  **not** modelled (`sim/comparator-offset-mc` null control; klt's own
  `family_mismatch` table says the same). klt's `family_mismatch` report is no
  help here: it scans only the top-level netlist file, so for this wrapper
  testbench it lists `other / active: null` and omits the MOS devices that
  live in the `.include`d extracted deck (upstream
  [klayout-tools#2928](https://github.com/2AMLogic/klayout-tools/issues/2928)).
  The evidence that mismatch reached the devices is therefore the null control
  (section 5), not that field.
* **Per-draw scalar.** klt runs one analysis per unit and reads `.meas` cards. A
  Monte Carlo *unit* is one `ngspice -b` process = one mismatch draw. There is
  no cross-unit reduction inside one draw and no in-process `dowhile`/`reset`
  loop (that is why `sim/comparator-offset-mc/testbench/tb.json`, whose first
  control step is `setseed` followed by `dowhile`/`reset`, still cannot go
  through `sim/harness/batch.py`; `check_exportable` keeps refusing it and
  is deliberately unchanged). The scalar per draw is therefore recovered
  *inside one transient* (section 3).

### Reproducing the export/validation check

```
python3 -I -m unittest discover -s sim/tests -p 'test_batch.py'      # unsupported control steps still refused
python3 -I -m unittest discover -s sim/tests -p 'test_adc_offset_mc.py'
python3 -I sim/adc-offset-mc/testbench/gen_pilot.py --check          # committed netlists/requests are current
```

`test_batch.py` includes the negative controls that `setseed`/`let`/`dowhile`/
`reset` manifests raise `NotExportable`; they pass unchanged, which is the
documented evidence that this issue did not loosen the exporter.

## 2. Netlist provenance

The DUT is the existing extracted `ADC_BLOCK` (both CDAC sides, four-leg bottom
plate switch networks and drivers, the two top-plate V_cm switches, the
comparator), reused from the committed record
`sim/adc-block-pex/records/20261008-185501-c618a90d.md`:

| File | sha256 |
|---|---|
| `sim/adc-block-pex/netlist-snapshots/20261008-185501-c618a90d.spice` (extracted, 1349 devices, 172 nets) | `91c044dc66ce3e2fc3913abe634349e69a5838226a4f2691de81ae7ab5fcbaf0` |
| `testbench/tb_adc_offset_mc.spice` | `1b03ce18f18050fec9cdf684a4db720ec3052211db7f6860222f181bc301952c` |
| `testbench/tb_adc_offset_null.spice` | `20ef4ccf5acf795782f7c84415ef09554e9d8f431df811eafba6b286b5206237` |
| `testbench/request_pilot_warn.json` (run) | `3a6a8e942fe4adf69d8dc0e05f110c8f08948a113af7f28785099ae0a5d6abea` |
| `testbench/request_null_warn.json` (run) | `f2dc96e4c4e104c02f94d97fb1160c3065acbd83872532ed95ac95d39eca95fe` |

The extracted netlist is `.include`d unchanged; klt's `environment.netlist_closure`
in every report records both files and their hashes. One modelling choice is
added by the testbench: the extracted deck's parasitic capacitors reference the
global net `vsubs`, which the testbench ties to ground with a 0 V source (all
bodies are already tied inside the extracted netlist, DR-0035). This is the
only thing the testbench adds to the block. The comparator preamp DC estimator
of `sim/comparator-offset-mc` is *not* reused: it measures the preamp alone
and excludes the CDAC, switches, charge injection and the latch.

## 3. The ADC_BLOCK-inclusive offset estimator

**Definition.** The input-referred offset is the differential input
`d = V_inp - V_inn` (common mode held at V_cm = 1.65 V) at which the whole
sample / redistribute / decide chain, as built, balances. With `V_inp > V_inn`
the DR-0014 residue is negative and the comparator resolves `dout` LOW
(`sim/adc-block-pex` record), so `dout` is HIGH for `d` below the threshold and
LOW above it. The offset is that threshold. Sign convention: positive offset
means the block needs `d > 0` to balance; sigma and the bound care only about
magnitude.

**Stimulus (one transient = one mismatch draw).** 33 back-to-back DR-0014
conversions of a differential-input staircase `d_k = -4.0 mV + k * 0.5 mV`,
k = 0..32 (range -4.0 .. +12.0 mV), 200 ns per conversion with the pex-record
timing: acquisition with every bottom plate on its input leg and both top
plates at V_cm, `tp_gn` falls at 100 ns (the sampling instant), input legs open
at 110 ns, all bottom plates to V_cm at 115 ns, comparator strobe 150..180 ns,
`dout` read at 178 ns. Controls return to acquisition between conversions
(rel off 182 ns, `tp_gn` on 185 ns, `sel_in` on 188 ns) and the input steps
while the input legs are on (192 ns). Hi/lo reference legs stay off, as in the
pex record (no bit trial: this measures the sample-and-decide offset, not the
DAC levels). The range was centred after a single local probe of the
mismatch-off block (threshold between +3.0 and +3.5 mV).

**Estimator.** A healthy draw reads `1...1 0...0`. The offset is the midpoint
between the last 1 and the first 0 (`analyze_pilot.py`). Because every
conversion within a draw sees the same netlist instance, device mismatch is
preserved across all 33 conversions: a single `ngspice` process parses the
`agauss`/`fets_mm` expressions once, so no re-draw can happen between
conversions (this is the property `sim/comparator-offset-mc` had to check with
its `av_sigma_pct` self-check; here it is structural, and a re-draw would show
up as a non-monotone decision sequence, a failed draw).

**Separating input offset from quantization and conversion/readout error.**

* *Quantization.* The threshold is known to +/- 0.25 mV (half the 0.5 mV step),
  uniform, sigma_q = 0.5/sqrt(12) = 0.144 mV. The reported sample standard
  deviation is also given with Sheppard's correction
  `sqrt(max(s^2 - step^2/12, 0))`. This is not the ADC's own 10-bit
  quantization (3.2227 mV LSB_se), which is not in this measurement at all:
  the staircase is applied to the *comparison*, so the ADC quantizer never
  smears it. The step is 6.5x finer than an LSB, so the resolution budget is
  0.5 mV = 0.155 LSB_se per bin.
* *Conversion / readout error.* A draw fails (is reported, never dropped) when
  `dout` is not a clean rail (within 10 % of V_dd of 0 or V_dd), when the
  sequence has more than one flip or does not start high (conversion-to-
  conversion memory, hysteresis or a readout fault), when it never flips inside
  the range (censored: the offset is outside -4..+12 mV), or when klt reports
  the corner as anything but `pass`. Conversion-to-conversion memory is only
  detectable as non-monotonicity, not as a bias when monotone; the pilot
  tested one sweep direction. The full campaign must add the descending
  staircase (section 6) to put a number on hysteresis.
* *Gain / residue error.* Does not enter: the decision is a sign, taken at the
  residue zero crossing, so a gain error (C_arr/(C_arr+C_par) attenuation,
  record 20261008-185501-c618a90d) scales the *residue* at the comparator but
  not the input value at which it crosses zero, to first order.

**LSB conversion.** `LSB_se = V_REF/1024 = 3.2227 mV` at V_dd = V_REF = 3.3 V
(DR-0006), the same conversion `sim/comparator-offset-mc` uses, so numbers are
comparable with its 1.75 LSB preamp-only 3-sigma budget line. The bound
`<= 2 LSB` is `6.445 mV`, i.e. `sigma <= 2.148 mV` under a normal model.

**Declared pilot parameters.** Single corner `tt`, 27 C, V_dd = V_REF = 3.3 V,
V_cm = 1.65 V; mismatch only (`vary: mismatch`, `sw_stat_global=0`); enabled
population `n = 8`, base seed `20261009`; null control `n = 4`, same seed
schedule, `sw_stat_mismatch=0`. These numbers qualify the *path*; they are
deliberately not a campaign size.

**Declared acceptance checks** (`analyze_pilot.py`, each with a negative control
in `sim/tests/test_adc_offset_mc.py`):

| Check | Criterion |
|---|---|
| draws returned | all 8 requested |
| valid draws | at least 75 % of requested; failed draws listed |
| independent seeds | 8 distinct per-sample seeds (a duplicated draw is not an independent sample) |
| variation above resolution | sample sd >= 1 step (0.5 mV) and >= 3 distinct threshold values |
| null | all 4 valid; spread (max - min) <= 1 step; seeds distinct (the control varies the seed, only mismatch is off) |
| repeat | identical seed schedule; per-sample thresholds agree within 1 step (0.5 mV) |

## 4. Reproducible command (batch)

```
python3 -I sim/adc-offset-mc/testbench/gen_pilot.py --check
klt sim --backend batch -o <outdir> --format json sim/adc-offset-mc/testbench/request_pilot_warn.json   > <outdir>-report.json
klt sim --backend batch -o <outdir> --format json sim/adc-offset-mc/testbench/request_null_warn.json    > <outdir>-null-report.json
klt sim --backend batch -o <outdir> --format json sim/adc-offset-mc/testbench/request_pilot_warn.json   > <outdir>-repeat-report.json
python3 -I sim/adc-offset-mc/testbench/analyze_pilot.py --enabled <report> --null <null-report> --repeat <repeat-report> --out summary.json
```

(use `uvx --from "klayout-tools==X.Y.Z" klt ...` to pin a different client; do
not install into the host tool.) `request_pilot.json` / `request_null.json` are
the same requests without the `batch.runner_version_check` override; they are
what a fleet whose runner matches the client runs, and they are the committed
refusal evidence below.

## 5. Results (pilot, `tt` / 27 C / 3.3 V, mismatch only)

Evidence directory `corners/20261009-042900-2a4b3fac/` (append-only; never
edited). Everything below is read from the committed klt reports and
re-derivable with `analyze_pilot.py`; the machine summary is
`pilot-summary.json`.

| Run | Request | Backend / job | Result |
|---|---|---|---|
| enabled | `request_pilot_warn.json` | batch `klt-sim-1b1c9893bf86`, runner klt 0.5.0, ngspice 46, 2,725 s | 8/8 draws `pass` |
| null (mismatch off) | `request_null_warn.json` | batch `klt-sim-9399bbbf5e83`, 965 s | 4/4 draws `pass` |
| repeat of enabled | `request_pilot_warn.json` | batch `klt-sim-113f9cf46838`, 2,797 s | 8/8 draws `pass` |
| cross-host probe, sample 0 | `request_probe_sample0.json` (n=1; run from the same request with `n` edited, plus one comment line added here) | local single unit, ngspice 42 | same decision pattern as fleet sample 0 |

Per-sample thresholds (enabled run; `sample_index` : seed : offset):

| idx | seed | decision pattern k=0..32 | offset (mV) | offset (LSB_se) |
|---|---|---|---|---|
| 0 | 1189634286 | `1`x14 `0`x19 | 2.75 | 0.853 |
| 1 | 328376976 | `1`x17 `0`x16 | 4.25 | 1.319 |
| 2 | 1668344203 | `1`x12 `0`x21 | 1.75 | 0.543 |
| 3 | 754629558 | `1`x14 `0`x19 | 2.75 | 0.853 |
| 4 | 1279124369 | `1`x16 `0`x17 | 3.75 | 1.164 |
| 5 | 1287598088 | `1`x17 `0`x16 | 4.25 | 1.319 |
| 6 | 17532503 | `1`x18 `0`x15 | 4.75 | 1.474 |
| 7 | 1648114447 | `1`x19 `0`x14 | 5.25 | 1.629 |

Samples 0 and 3 landing in the same 0.5 mV bin, and 1 and 5, are distinct seeds
with distinct device draws that quantize to the same bin, not duplicated draws
(their seeds and mismatch seeds differ; `analyze_pilot.py` checks seeds, not
values, for duplication).

Checks (all declared in section 3 before the runs, all passed):

| Check | Observed |
|---|---|
| draws returned / valid | 8 of 8 / 8 of 8; no failed, censored or non-monotone draw |
| independent seeds | 8 distinct |
| variation above resolution | sd 1.178 mV (0.366 LSB_se) vs step 0.5 mV; 6 distinct bins; range 1.75 .. 5.25 mV |
| null | 4/4 valid, all at 3.25 mV, spread 0.000 mV (<= 0.5 mV); the 4 null seeds are the same schedule as enabled samples 0..3, so only the mismatch switch differs |
| repeat | identical seed schedule; max per-sample difference 0.0 mV over 8 pairs (<= 0.5 mV) |

Reading it. The mismatch-off block has a systematic threshold at +3.25 mV, so
nonzero spread in the enabled run is not an artefact of the stimulus or of a
numerically noisy comparator: with identical seeds and netlist, switching the
PDK's mismatch term off collapses it to one bin, and switching it on gives
sd 1.18 mV. Sample standard deviation after Sheppard correction is 1.169 mV.
The enabled mean is 3.69 mV, 0.44 mV above the null value; with n = 8 the
standard error of the mean is 0.42 mV, so that is not distinguishable from
zero shift. **None of this is the spec's number.** Eight draws at one PVT
point, one scan direction, bin-midpoint thresholds. The naive `3 * 1.18 mV =
3.5 mV = 1.1 LSB_se` is reported here only because a reader will compute it;
it is not a verdict, it has a 95 % upper confidence bound near 1.8x that value
at n = 8 (section 6), and the systematic +3.25 mV (1.0 LSB_se) offset is a
separate matter (6.2).

### 5a. Screening-readout probe (#454, one local single unit)

Evidence directory `corners/20261009-080236-c53a9b17/` (`run3/` is the result;
`screen-probe/` and `run2/` are the two failed attempts, kept). One unit, not a grid:
`request_screen_probe.json` (n = 1, tt / 3.30 V / 27 C, seed = the pilot base seed
so sample 0 is the pilot's sample 0), `klt sim --backend local`, ngspice 42,
5 min 36 s wall, klt status `pass`.

| Check | Observed |
|---|---|
| up threshold vs pilot sample 0 (seed 1189634286, same extracted netlist, different range and input wiring) | 2.75 mV, identical to the pilot's 2.75 mV |
| down threshold | 2.75 mV; hysteresis (up - down) 0.00 mV, within one step |
| readout | `1`x18 `0`x23 ascending, `0`x23 `1`x18 descending |

This is a repeat-seed re-check against committed evidence and a first look at the
descending readout. It is **not** a null-control re-run: the mismatch-off screening
netlist (`tb_adc_offset_screen_null.spice`) has not been simulated, so its null
threshold is still the pilot's +3.25 mV on the older netlist. One draw says nothing
about the hysteresis distribution.

Two attempts failed in about 0.3 s with every measurement `produced no value`
and a klt status of `error`, before ngspice ran. The cause was a relative `-o`
path (`-o corners/<id>/...`); the same request with an absolute `-o` ran. klt
gives no diagnostic naming the output directory (generic tool gap, see the PR).

### 5b. Screening qualification attempt (#478): refused, pending

The paired nominal qualification of the screening deck (enabled n = 8 and mismatch-off
null n = 4, pilot seed 20261009, `request_screen_qual_enabled.json` /
`request_screen_qual_null.json`) was **attempted and refused, not completed**. The null
request went to the batch fleet in default `enforce` mode: job `klt-sim-debb7f9fb0fb`,
exit 87, 4/4 draws `error`, because the fleet runner image still runs klt 0.5.0 while
the batch-capable client is 0.7.0 (the 0.5.0 client has no `batch` backend, so no
pinned client matches). No version enforcement was downgraded and nothing ran locally.
Evidence: `corners/20261009-123828-refusal-478/` (`REFUSAL.md`, `null-report.json`).

Consequently: the screening null, descending-readout hysteresis distribution, censoring
and measured per-draw runtime are all still **unmeasured**; the pilot's +3.25 mV null is
still the older deck's; the runtime plan in 6.7 item 3 is still an extrapolation. This
is a refusal record only and makes no claim; the Offset row stays Unmeasured.

### 5c. Screening stage (#655): 45/45 screens, decision size fixed

Record [`records/20261201-041316-8fc7dc36.md`](records/20261201-041316-8fc7dc36.md); campaign note
[`campaigns/20261130-232530-screen-655-sharded.md`](campaigns/20261130-232530-screen-655-sharded.md). The 45 screening requests ran on the
batch fleet as 5-unit shards (`--max-units-per-job 5 --max-concurrent-jobs 1`, `timeout_s` 600 s)
after two submissions were withdrawn for OOM kills (6.7 item 3). All 1,350 draws are valid; no
`engine_killed`. Per-corner sd over the 30 draws ranges 1.003 .. 1.966 mV and the
per-corner mean 1.317 .. 7.633 mV; hysteresis is at most one 0.5 mV estimator step (1,345 of 1,350 draws read 0.000 mV, 5 read ±0.500 mV across 5 corners, and no draw exceeds one step).

The largest screening ratio is `r_max = 1.3009` at `sf_v2.97_tp27` (7.546 mV against
B = 5.801 mV), so the one decision size fixed before any decision draw is
**N = 490 per corner** (6.5: every `r_max > 0.90` takes the largest size in the table, here at a TRUE ratio above 0.90 with less than 95 % assurance; the reducer's own rule string reads `r_max 1.300874 > 0.80: N = 490`). The 45 decision requests are
`testbench/request_decision_<point>.json` (`gen_pilot.DEC_N`), with the 6.3 reference (3.30 V at
V_DD = 3.63 V) and a fresh seed schedule (base 20261457, no draw seed shared with the screening stage).
The decision samples, the 6.6 normality gate (DR-0051, still `proposed`) and the block verdict are
**not** done: the Offset row stays Unmeasured. The decision stage was submitted to the batch fleet on
2026-12-01 after a passing compatibility gate
([`campaigns/20261201-070200-gate-655.md`](campaigns/20261201-070200-gate-655.md)) and is in progress across
sessions ([`campaigns/20261201-070934-decision-655.md`](campaigns/20261201-070934-decision-655.md)); its raw draws are recorded as they come back, without a verdict.
*(2026-12-27, pass 8: [`campaigns/20261227-162431-resume8-655.md`](campaigns/20261227-162431-resume8-655.md).)* The seventh
pass's 12 members (4,560 draws) **cannot be resumed on the current client**: klt `0.10.x` includes
klayout-tools#8390, which adds the drawn Monte Carlo seeds to the resume fingerprint, so every pre-#8390 shard
map is refused with `resume_fingerprint_mismatch` on `--resume` and on `--attach` alike, and the documented
recovery is a re-run from scratch (re-billing the 4,560). That choice is an operator decision, recorded in the
pass-8 note; the tool gap is klayout-tools#11555. Pass 8 instead submitted the next 12 untouched corners in §6.3 order (ranks 13–24) fresh on the
host client after a passing gate (`runner_compatibility: match`, runner klt `0.10.0`, ngspice 47) and recorded
their first **105 raw decision draws**. The maps klt wrote were not published; the stored ones were rebuilt from
the run's evidence and are accepted by klt `0.10.14.dev890`; the host client installed later that day (`dev1239`) refuses them. The population stands at 4,665 of 22,050 raw decision draws valid, 0 of 45 corners complete,
no grade, no verdict.
*(2026-12-27, pass 9: [`campaigns/20261227-204844-resume9-655.md`](campaigns/20261227-204844-resume9-655.md).)* The pass-8 maps
**could not be resumed as published**: `rebuild-maps.py` recomputed each map's `request_sha256` without the
`--capacity-retries 6` of the pass-8 submit, so the documented resume command refused all 12
(`differing request field(s): batch.capacity_retries`); klt's own `batch-run-history.json` had recorded the right
digest. Pass 9 re-derived only the two request-identity fields (checked equal to that record, 12/12), passed the gate
(`runner_compatibility: match`, runner klt `0.10.0`, ngspice 47) on klt `0.10.14.dev890`, and resumed ranks 13–24 in two
legs for **495 new raw decision draws** (the 600 draws on those ranks include pass 8's 105). A `launching` map entry
whose job never started is not launched by the first `--resume` over it; a second one that still cannot read it submits
the units under a fresh job id (klayout-tools#11574). Four members were abandoned on a first pass: three recovered in
leg 2 after their entries were re-marked `submitted`, and the fourth (`fs_v2.97_tm40`) was still abandoned at the stop.
The next resume input is the 12 `reports/` maps (the stop copies after a read-only collect); do not edit them. The
population stands at
5,160 of 22,050 raw decision draws valid, 0 of 45 corners complete, no grade, no verdict.
*(2026-12-28, pass 10: [`campaigns/20261227-234831-resume10-655.md`](campaigns/20261227-234831-resume10-655.md).)* The host client
installed overnight (`0.10.14.dev1254`) **refuses every stored map**: klayout-tools#11270 keyed the resume fingerprint on the
`options.ngspice_init` lines, and `--resume` and `--attach <shard map>` compare fingerprints before the request digest is
consulted, so a pre-#11270 map is refused with `resume_fingerprint_mismatch` although its `request_sha256` names the request (the
second fingerprint change to strand this campaign's maps in two days; recorded on klayout-tools#11555). Pass 10 ran on a scratch
venv pinned at `7f510ae0cc2a` (klt `0.10.14.dev890`), passed the gate (`runner_compatibility: match`, runner klt `0.10.0`, ngspice 47),
and resumed ranks 13–24 from the pass-9 `reports/` maps for **360 new raw decision draws**. This time `--resume` re-partitioned
every outstanding unit, the 16 `submitted`-unlaunched ids included, under fresh job ids (no re-launch under id), and waited out the
one unstamped `launching` entry, abandoning `ss_v3.63_tp125` in leg 1 as the pass-9 note predicted; leg 2 re-dispatched it. Three
leg-1 jobs were Spot-reclaimed between the legs and re-submitted; no collected draw was lost or re-billed. The fleet's stale launch
reservations (1,312 vCPU held against the 640 budget at the stop) bound the second leg to 10 shards. The population stands at
**5,520 of 22,050** raw decision draws valid, 0 of 45 corners complete, no grade, no verdict. The next resume input is the 12
`reports/` maps, and the pinned client is mandatory for them.
*(2026-12-28, pass 11: [`campaigns/20261228-023300-resume11-655.md`](campaigns/20261228-023300-resume11-655.md).)* The host client
moved on again (`0.10.14.dev1524`) and **refuses the maps exactly as `dev1254` did** (same `resume_fingerprint_mismatch`, same
fingerprint pair), so the scratch venv pinned at `7f510ae0cc2a` remains mandatory. Pass 11 passed the gate
(`runner_compatibility: match`, runner klt `0.10.0`, ngspice 47) and resumed ranks 13–24 from the pass-10 `reports/` maps in two
legs for **340 new raw decision draws**. One correction to pass 10: on the same client, 10 of the 29 inherited
`submitted`-unlaunched entries *were* re-launched under their job ids and collected, and 19 were re-minted; the split is per
entry, not per member. Every leg
abandoned the members that inherited an unstamped `launching` entry (`ff_v3.63_tp27` in leg 1, three more in leg 2) and the leg
after re-dispatched them; no Spot interruption, no failed job. Capacity bound the pass: 27 shards exhausted their 600 s
capacity-wait budget without launching, and the fleet read −480 vCPU at the leg-2 submit. The stop left ten `launching` entries,
seven unstamped, so the next session's first leg will abandon seven members before the second re-dispatches them. The population
stands at **5,860 of 22,050** raw decision draws valid, 0 of 45 corners complete, no grade, no verdict. The next resume input is
the 12 `reports/` maps of that note.
*(2026-12-28, pass 12: [`campaigns/20261228-110400-resume12-655.md`](campaigns/20261228-110400-resume12-655.md).)* Still on the
pinned `7f510ae0cc2a` client (the host client `0.10.15.dev183` refuses the maps with the same `resume_fingerprint_mismatch`),
the pass passed the gate and resumed ranks 13–24 from the pass-11 `reports/` maps for **385 new raw decision draws**. As the
pass-11 stop predicted, leg 1 waited out the seven unstamped `launching` entries and abandoned their members, and leg 2
re-dispatched them; leg 1's own stop left three more, whose members leg 2 abandoned in turn. Capacity bound the pass again (27
`no_capacity` refusals, 4 shards exhausted their 600 s capacity-wait budget), and there was 1 Spot interruption. The population
stands at **6,245 of 22,050** raw decision draws valid, 0 of 45 corners complete, no grade, no verdict. **The next resume input
is the 12 `reports/` maps of this pass**, fetched from manifest `adc-offset-mc-20261228-110400-resume12-655`; the pass-11 maps
are superseded. Four `launching` entries remain, only **one of them unstamped** (`tt_v2.97_tp125` shard 6), so the next
session's first leg will abandon one member, not seven; run the command at least twice.

**Owed first (6.6):** shard job `klt-sim-8ce6aadc0610` (`ss_v2.97_tm40` mc140–mc144), the decision stage's first `failed`
job, returned five `timeout` units that are not counted as valid draws. It is nevertheless marked `collected`, so `--resume`
will not run them (klayout-tools#11689): after its gate, the next session reruns that one slice explicitly with the identical
seeds listed in the note. The corner cannot be complete, and no 1 % comparison is made for it, until those reruns are in.

*(2026-12-28, pass 13: [`campaigns/20261228-183000-resume13-655.md`](campaigns/20261228-183000-resume13-655.md).)* The owed
§6.6 rerun of `ss_v2.97_tm40` mc140–mc144 has run: all five pass under their original ngspice seeds (a control draw
reproduced exactly). The recoveries are **provisional**: the archives do not verify every executed model file, so the failure
is expected but not shown to be transient, and that corner gets no spread or yield verdict until it is. With 110 further draws
on ranks 13–24 the population stands at **6,360 of 22,050** raw measurements (6,355 other draws plus the five provisional
replacements), 0 of 45 corners complete, no grade, no verdict. The next resume input is the 12 `reports/` maps of that note.

Two shards lost all five units to the 600 s kill on single instances (`ss_v3.63_tm40` shard 0 on
`i-0f59de265f06c8378`, `sf_v3.63_tp27` shard 5 on `i-0e0e6199139d7608f`, 613 s each). A two-draw probe of
the first corner at a 1,700 s budget ran in 313 s and 297 s, so the corner is not slow; both members were
re-run whole under the same seeds (6.6) and the ten units passed in 291-318 s, so both were transient; the
campaign note has the detail. Lag-1 autocorrelation of
the ordered offsets is outside the +/- 2/sqrt(30) = 0.365 sanity band at 1 of 45 corners
(`ss_v2.97_tp125`): with 45 corners a 95 % band is expected to exclude about
two by chance; the per-draw seeds are all distinct and the schedule is unchanged.

## 6. Full-campaign protocol (follow-on, not run here)

The pilot qualifies a path; it does not support a verdict. Eight draws give a
standard-deviation estimate with a one-sided 95 % upper bound about 1.8x the
sample value (chi-square, 7 d.o.f.), and the pilot is at one PVT point. The
campaign below is what a verdict needs. `testbench/sample_size.py`
(standard library only) reproduces every number in this section.

**6.1 What is claimed.** Two different claims need two different sample sizes
and must not be conflated. Both are about the *mismatch-only* population
(`sw_stat_global=0`); the global-process axis is covered by the corner set, not
by sampling.

* **Claim A, normal-model 3-sigma bound.** `3 * sigma_U <= 2 LSB`, with
  `LSB = V_REF / 1024` at the reference used for that sample. The 2 LSB
  limit is 5.801 mV at 2.97 V and 6.445 mV at 3.30 V (the nominal pilot).
  The high-supply screens use a 3.63 V reference, giving 7.090 mV for
  screening only. The decision-run references are specified in §6.3.
  Here `sigma_U` is the one-sided 95 % chi-square upper confidence bound on the
  population standard deviation, `sigma_U = s * sqrt((n-1) / chi2_{0.05, n-1})`.
  Each corner needs its own decision-stage sample and must pass the normality
  test in §6.6 before this bound can grade its spread.
* **Claim B, empirical tail yield.** `P(|offset| <= 2 LSB) >= p` at stated
  confidence, from the count of exceedances (one-sided Clopper-Pearson). No
  normality assumption, but a normal 3-sigma tail is `p = 0.9973`, which needs
  roughly a thousand draws with zero exceedances.

Under the ratified reading (DR-0038 option 1) the verdict is Claim A only,
gated by normality. If the gate fails, the corner's spread verdict is
*inconclusive* (reported as such, neither pass nor fail) until a decision
record specifies a justified confidence bound on the same spread about the
mean. Claim B uses raw `|offset|`, so it also charges the population mean,
which option 1 excludes; it is reported separately as an absolute-offset
yield and never enters the option 1 verdict.

**6.2 The offset-vs-total question must be decided first.** The mismatch-off
null control sits at a nonzero systematic threshold (about +3.25 mV = 1.0 LSB_se
in the local probe, and the enabled pilot mean is +3.69 mV); the spec row says
"untrimmed offset (3-sigma mismatch)" and does not say whether the systematic
mean counts. Which of `3*sigma` (spread about the mean), `|mean| + 3*sigma`, or a
quantile of `|offset|` is compared with 2 LSB changes the verdict, so it needs a
recorded decision (a `spec/` decision record, not this PR) before any
population is run. The decision is drafted as
[DR-0038](../../spec/decision-records/DR-0038-offset-error-definition.md)
(ratified 2026-11-26, option 1: `3*sigma` about the mean, per PVT corner, at
the worst corner, with the mean published per corner). This PR leaves the row
Unmeasured; it does not grade the population. The
campaign records mean, sigma and `|offset|` quantiles so all three can be read
off the same data.

**6.3 PVT coverage.** Mismatch sigma moves with process, supply and temperature
(threshold-voltage mismatch and bias currents), so a typical-corner population
is not a bound. Coverage:

* Screening stage, 45 points: the five MOS corners (tt, ff, ss, fs, sf) x
  V_dd {2.97, 3.3, 3.63} V (V_ref, V_cm and the input common mode following,
  as in `sim/adc-block-pex/testbench/request.json`) x T {-40, 27, 125} C, with
  `n = 30` draws each (1,350 simulations in total, budgeted in §6.7 item 3).
  The capacitor and resistor skews are held typical: this
  population has no cap/resistor mismatch (section 1) and they move the
  residue gain, not the decision threshold, to first order. If the
  screening step reveals sensitivity to them, they are added.
* Use the 30-draw screens to plan the decision runs. Rank corners by their
  screening estimate of `3 * sigma_U` in each corner's own LSB units (§6.1).
  Run the highest-ranked corner first and the corner with the largest
  `|mean| + 3 s` in LSB next if different. Then take the remaining
  screening-only corners in descending spread order. List any corner missing
  a usable screen estimate and complete its screen so it can be ranked.
* For each corner, collect the predeclared decision-stage N (§6.5) with fresh
  seeds (§6.4). Use the [specified reference and input range](../../README.md#target-specification)
  for the decision runs. At V_DD = 2.97 V use V_REF = 2.97 V. At V_DD = 3.30
  or 3.63 V use V_REF = 3.30 V, with V_CM = V_REF/2 throughout. Thus the
  high-supply decision bound uses 6.445 mV and requires samples at that reference.
  Apply §6.6 to that corner's decision sample and record its
  Claim A bound in local LSB if valid. A screening estimate alone leaves the
  corner ungraded. A pass across the 45-point grid therefore needs at least
  45 × 150 decision draws in addition to the 45 × 30 screening draws.
* **Block verdict.** Subject to the campaign data-quality rules in §6.6, a
  valid corner bound above 2 LSB fails the acceptance criterion. A pass
  requires a valid bound at or below 2 LSB at every required corner. Report
  the largest of those bounds and its corner. If no graded corner exceeds
  2 LSB and any corner is ungraded, publish **inconclusive** and list the
  unresolved corners and reasons. For example, if the first decision corner
  passes while another has only a screening result, publish **inconclusive**
  and run the next screening-only corner in the order above. If a decision sample fails normality, keep that
  corner inconclusive under §6.1.
* The seed derivation includes the corner index, so corners are independent
  populations, which suits per-corner bounds; same-die corner deltas would need
  paired draws (upstream klayout-tools#2929).

**6.4 Independent-draw unit and seed independence.** The independent unit is
one transient: one die-level mismatch realization of every MOS in the extracted
`ADC_BLOCK`. The 33 conversions inside a draw are *not* independent samples
(same instances), they are one measurement of one sample. Requirements before a
draw counts: its `seed` is unique within the corner and across the campaign
(duplicates are rejected, not averaged); the per-corner `mismatch_seed`
schedule comes from one declared base seed per campaign recorded in the
request; the lag-1 sample autocorrelation of the ordered offsets is reported
(expected within +/- 2/sqrt(n)) as a sanity check on the seed generator. A run
whose per-sample values are all identical is a failure of the path, not a
tight distribution.

**6.5 Sample size.** Normal-model planning table, 95 % one-sided, the chosen N
being the smallest that gives the stated probability of demonstrating
`3*sigma_U <= B` when the true `3*sigma` is `r * B`:

| true 3 sigma / B | true 3 sigma (LSB) | N at 80 % assurance | N at 95 % assurance | P(pass) at N=150 | true P(abs > B) |
|---|---|---|---|---|---|
| 0.50 | 1.00 | 10 | 14 | 1.000 | 1.97e-09 |
| 0.60 | 1.20 | 15 | 23 | 1.000 | 5.73e-07 |
| 0.70 | 1.40 | 28 | 45 | 1.000 | 1.82e-05 |
| 0.80 | 1.60 | 67 | 111 | 0.987 | 1.77e-04 |
| 0.90 | 1.80 | 287 | 490 | 0.546 | 8.58e-04 |

`sigma_U / s` falls from 1.28 (n=30) to 1.11 (n=150) and 1.04 (n=1000), so the
confidence penalty is paid in margin, not in N alone.

**Claim A decision size.** Once all 45 screens are usable, take the largest
unrounded screening ratio `r_max = max(3 * sigma_U / B)`, using each corner's
screening reference for its 2 LSB limit `B`. Choose one N for every corner
and record it before collecting any fresh decision draws.

* For `r_max <= 0.90`, take the first row whose ratio is at least `r_max`.
  Use its **95 % assurance** column, with a floor of 150 draws per corner for
  the normality test. This gives N = 150 through 0.80 and N = 490 for
  `0.80 < r_max <= 0.90`.
* For **every** `r_max > 0.90`, including `r_max >= 1`, fix N at 490 draws
  per corner, the largest sample size in the table. At a **true** ratio
  above 0.90 this cap can give less than 95 % assurance. Screening sets N
  and run order only. Grade the fixed, independent decision samples under
  §§6.3 and 6.6, using the same one-sided 95 % upper bound in every case.

For example, a 30-draw screen with uncorrected `s = 1.438390 mV` gives
`3 * sigma_U = 3 * 1.438390 * 1.279705 = 5.522 mV`. At 2.97 V the ratio
is 5.522 / 5.801 ≈ 0.952. If this is the largest screen, use 490 fresh
draws at each corner. If a corner's **true** ratio is 0.952, its probability
of meeting the bound is about 44.6 % (`pass_probability(490, 0.952, 0.05)`).
If the largest screen is instead 1.00, use the same 490 draws. At a true
ratio of 1.00, that probability is 5 % for any N. These are per-corner
probabilities under the normal model. Only decision data can establish a
corner verdict.

**Claim B sample size.** With zero exceedances, the one-sided Clopper-Pearson
bound gives the following sample sizes for absolute-offset yield.

| yield target | N (90 %) | N (95 %) | N (99 %) |
|---|---|---|---|
| 0.9500 | 45 | 59 | 90 |
| 0.9900 | 230 | 299 | 459 |
| 0.9973 | 852 | 1109 | 1704 |
| 0.9990 | 2302 | 2995 | 4603 |

With N = 150 and zero exceedances, the yield lower bound is 0.980 at 95 %
confidence (0.970 at 99 %). One exceedance drops the 95 % lower bound to
0.969. Reporting `p >= 0.9973` at 95 % confidence requires at least 1109
draws per decision corner with zero exceedances. Each exceedance raises the
needed N. Fix the stopping rule in advance.

**6.6 Estimator assumptions and how they are checked.**

* Apply the normality gate separately to each corner's decision-stage sample
  before using its bound in the block verdict. Use Anderson-Darling at 5 %, plus
  skewness and excess kurtosis within the sampling error of a normal of that
  N, plus the ratio of the empirical 99.5th percentile of `|x - mean|` to
  `3*s`. *(2026-11-30, #655: calibrated before any decision draw, the
  Anderson-Darling on these 0.5 mV bin midpoints rejects a **normal**
  population outright at the pilot's sigma -- a ten-atom discrete distribution
  is not a continuous normal -- and 45 separately gated 5 % corners pass as a
  block about 1 % of the time. [DR-0051](../../spec/decision-records/DR-0051-normality-gate-grouped-chi-square-on-bins.md)
  (proposed) replaces it with a grouped chi-square on the estimator's bins at
  a Bonferroni level; `testbench/analyze_campaign.py` computes both and every
  check's p-value on every corner, and grades on the protocol as written
  until the record is ratified.)* Failing the gate makes the option 1 spread verdict for that corner
  inconclusive; raw-`|offset|` empirical quantiles (Claim B) and the
  normal-model sigma are still reported, but neither is used for the verdict. A mixture-like or heavy-tailed result (for example a population
  with a bimodal threshold from a latch metastability branch) is reported
  and investigated, never trimmed.
* Quantization: each threshold is a bin midpoint with +/- 0.25 mV
  uncertainty. For Claim A the variance is Sheppard-corrected for reporting
  but the *bound* uses the uncorrected `s` (conservative). For Claim B an
  exceedance is judged on `|offset| + 0.25 mV` (the worse edge of the bin), so
  quantization can only add exceedances, never hide them.
* Hysteresis / conversion memory: each draw carries an ascending and a
  descending staircase; the half-difference of the two thresholds is
  reported per draw and added in quadrature to the bin uncertainty. A draw
  where it exceeds one step is flagged.
* Range censoring: the pilot range (-4 .. +12 mV) is wide for a mean near
  3.7 mV and sigma near 1.2 mV, but a tail draw outside it has no threshold.
  The campaign range is widened symmetrically about the measured mean to at
  least 3 LSB_se beyond it. A censored draw is counted as an exceedance for
  Claim B, and excluded from (and reported beside) the sigma estimate for
  Claim A together with the worst-case imputation of its bound.
* Failed simulations (klt corner `error`/`fail`, no convergence, indeterminate
  `dout`, non-monotone staircase): rerun once with the identical seed to
  separate transient infrastructure failure (spot interruption) from a
  deterministic circuit failure. A deterministic failure is a real outcome of
  that mismatch realization: it counts as an exceedance for Claim B and
  is reported with its seed. The campaign verdict may not be given with a
  failure rate above 1 %, and the failure count and seeds are in the record
  regardless.

**6.7 Remaining prerequisites before the population can run.**

1. The offset-vs-total decision of 6.2 (a recorded decision, then the row can
   be evaluated against it): DR-0038, ratified 2026-11-26 (option 1).
2. Use a compatible batch runner in default `enforce` mode for both stages.
   The pilot used a version override on `klt 0.5.0` (§7). Older runners may
   ignore `options.ngspice_init` (klayout-tools#2917), which matters for
   analog readout precision. The rebaked runner subsequently
   reported `runner_compatibility: match` on the nominal mismatch-off request.
   See the [#655 compatibility gate](campaigns/20261105-gate-655.md).
3. Budget one job per PVT corner in each stage. Once all 45 screens are usable,
   §6.5 fixes one decision size for every corner from the unrounded `r_max`.
   Submit the decision jobs in the order specified in §6.3. A full-grid pass
   needs the screening row below **plus one** of the two decision rows.

   | Stage | Draws per corner | Draws across 45 corners | Hours per job | Serial hours | Wall hours at 8 instances |
   |---|---:|---:|---:|---:|---:|
   | Screening | 30 | 1,350 | 7.05 | 317 | 42 |
   | Decision (`r_max <= 0.80`) | 150 | 6,750 | 35.3 | 1,587 | 212 |
   | Decision (`r_max > 0.80`) | 490 | 22,050 | 115.2 | 5,184 | 691 |

   *(2026-11-30, #655, measured: the rebaked runner draws about 250-390 s
   each single-threaded with a 4.84 GB peak, and its default pool on a
   c7i.4xlarge (32 GiB) is 8 workers, 39 GB at peak -- two screening
   submissions ran 30 draws in 4 waves and the OOM killer took 2-6 per job.
   The client drops `options.max_workers` on the `batch` backend
   (klayout-tools#8348), so the pool is bounded by submitting **5-unit
   shards**: `--max-units-per-job 5 --max-concurrent-jobs 1` for both
   stages, with `options.timeout_s` 600 s so a shard's serial bound
   (5 x 600 + 120 = 3120 s) fits the 3600 s whole-job ceiling. A 30-draw
   screen is then 6 shards of about 8 min each.)*

   These estimates use `runtime_plan(n=...)` in `testbench/sample_size.py`.
   The fleet pilot took 2,725 s for eight serial draws of 33 conversions each
   (about 340 s/draw). For both stages the model assumes the 82-conversion
   ascending and descending staircase, giving about 846 s/draw. Wall time
   assumes serial draws within each job and all eight fleet slots available
   (`BATCH_MAX_CONCURRENT_INSTANCES = 8`), so 45 jobs take six waves per stage.
   Queueing and retries add time.
4. Descending-staircase readout added to the testbench (6.6), and the range
   widened per 6.6. **Built (#454):** `tb_adc_offset_screen.spice` (and a
   mismatch-off `..._screen_null.spice`) reads 41 levels from -6.0 to +14.0 mV
   (at least 3 LSB_se beyond the pilot mean on both sides) ascending, then the same
   41 descending; the inputs are stacked on the `vcm` node so the per-point
   supply override moves V_cm with V_dd. `analyze_pilot.py` reports the up and
   down thresholds and `hysteresis = up - down` per draw (flag when it exceeds one
   step); a failed descending readout is a failed draw. The ascending threshold
   stays `vos_v` so values stay comparable with the pilot.
5. A harness-level record writer for this estimator, so the campaign is
   recorded as an append-only `sim/adc-offset-mc/records/<record-id>.md` with
   netlist hash, corners, toolchain versions and seeds like every other
   record. This PR commits the raw klt reports and a machine summary, not a
   `records/` entry: a record is a claim, and this is a qualification.
   **Built (#454):** `testbench/record_writer.py` writes `<record-id>.json`
   (schema `gf180-sar-adc/adc-offset-mc-record/1`) and `.md`, exclusive-create
   (never overwrites), with netlist hash and closure, model deck hash, klt /
   KLayout / ngspice / PDK versions, backend and job, corners, base seed and every
   per-sample seed. Duplicate or missing seeds are rejected, an all-identical
   mismatch-on population is flagged `path_failure`, failed and censored draws are
   listed with seed and reason, and lag-1 autocorrelation is reported with its
   2/sqrt(n) band. A `qualification` record has no claim and never touches the
   Offset row. The dry-run fixture `testbench/fixtures/dryrun-pilot-*.{json,md}`
   is the committed pilot reports pushed through the writer; it is deliberately
   not under a `records/` directory, because a record there is a claim.
6. Upstream: klayout-tools#2928 (mismatch report must cover the `.include`
   closure) so the report itself can carry the evidence that is now carried by
   the null control; klayout-tools#2929 if paired corner deltas are wanted.
7. Prepare separate decision requests for #655. `testbench/gen_pilot.py`
   emits the 45 per-corner screening requests with 30 draws each. Its
   `--check` verifies the grid, draw counts and per-request seeds derived
   from `SCR_BASE_SEED`. All 15
   `request_screen_*_v3.63_*.json` files set V_DD = V_REF = 3.63 V and
   V_CM = 1.815 V. The generator does not emit the required high-supply
   decision requests. For those five process corners at each of the three
   temperatures, set V_DD = 3.63 V, V_REF = 3.30 V and V_CM = 1.65 V (§6.3).
   Set the chosen N on all 45 decision requests and record a fresh seed
   schedule with draw seeds unique across corners and both stages (§6.4).

## 7. Limitations and what was not achieved

* **The first submission, in the default `enforce` mode, did not run.**
  `request_pilot.json` to the fleet: all 8 draws `error`, `batch_job_failed`,
  `runner_code: batch_runner_version_mismatch` (job `klt-sim-a330aa5096bf`,
  exit 87): the fleet runner image runs klt 0.5.0 and refuses the 0.7.0+g4cbdfa769875
  client ("the request was not run"). Report committed as
  `corners/20261009-042900-2a4b3fac/pilot-report.json`. This is the same skew
  `sim/adc-block-pex/records/20261008-185501-c618a90d.md` hit; it is a runner-image
  update, not a change here. Upstream: klayout-tools#2851, #2877, #2901.
* **The pilot ran only because the request sets `batch.runner_version_check =
  "warn"`** (a documented klt request field), and therefore on a runner that is
  older than the client. The report stamps `runner_compatibility: mismatch`.
  Whether a 0.5.0 runner honours the per-sample seeds was not assumed: it is
  exactly what the null/repeat/duplicate checks test, and the draws are distinct,
  seed-reproducible, and match a local ngspice-42 run of sample 0 bit for bit
  at the decision level. That bounds the risk for this request; it does not
  make the skew acceptable for a campaign (6.7 item 2).
* **Fleet capacity.** The null and repeat submissions were refused client-side
  several times (`9 instance(s) already running + 1 requested exceeds
  BATCH_MAX_CONCURRENT_INSTANCES=8`; log: `submit-attempts.log`) and resubmitted
  unchanged by a bounded retry loop. No run fell back to local execution; the one
  local run is the single-unit cross-host probe, which is not counted toward any
  pilot check.
* **Serial execution.** Each batch job ran its draws serially on one instance
  (`concurrency: 1`), about 340 s per draw. See 6.7 item 3.
* **Scope.** One PVT point; MOS mismatch only (no resistor, MIM or global
  process variation); one scan direction (hysteresis not quantified);
  `family_mismatch` not usable as evidence (klayout-tools#2928).
* **The ratified row is unchanged and Unmeasured.** No record under `records/`
  is written, `README.md` / `spec/` / `sim/characterization-summary.md` are not
  touched, and no completed-population or yield claim is made.

## 8. Files

| Path | What |
|---|---|
| `testbench/gen_pilot.py` | deterministic generator for the netlists and requests; `--check` verifies the committed files |
| `testbench/tb_adc_offset_mc.spice`, `tb_adc_offset_null.spice` | generated testbenches (mismatch on / off) |
| `testbench/request_pilot_warn.json`, `request_null_warn.json` | the requests that ran on the batch fleet |
| `testbench/request_pilot.json`, `request_null.json` | same requests in default `enforce` mode (refused, see section 7) |
| `testbench/request_probe_sample0.json` | n=1 local cross-host probe |
| `testbench/analyze_pilot.py` | estimator and declared checks; descending staircase and hysteresis for the screening layout |
| `testbench/tb_adc_offset_screen.spice`, `tb_adc_offset_screen_null.spice` | screening testbenches: widened range, ascending + descending staircase, inputs stacked on `vcm` |
| `testbench/request_screen_qual_{enabled,null}.json` | #478 nominal qualification requests (refused, 5b) |
| `corners/20261009-123828-refusal-478/` | #478 refusal evidence |
| `testbench/request_screen_<point>.json` (45), `request_screen_probe.json` | per-corner screening requests (not run); n=1 local probe request |
| `testbench/record_writer.py`, `testbench/fixtures/` | append-only record writer and its dry-run fixture (qualification, not a claim) |
| `testbench/sample_size.py` | the section 6 sample-size tables and the Claim B yield plan `claim_b_plan(N)` |
| `testbench/analyze_campaign.py` | #655 campaign grader: `screen` (ranking, `r_max`, decision N, run order), `decide` (6.6 checks, both normality gates, DR-0038 grading, block verdict), `record` (append-only screening-stage record) |
| `testbench/merge_rerun.py` | 6.6: ties single-unit identical-seed reruns to their original draws (deck and audited-closure comparison, all `--expect` draws required; recoveries are provisional and give their corner no verdict) and writes the `decide --rerun-dir` input |
| `testbench/request_decision_<point>.json` (45) | decision-stage requests at the 6.3 reference with the screening-fixed N and fresh seeds (not run by the generator) |
| `yield-evidence/` | Claim B (raw absolute-offset yield) sample set, spec limits and `klt yield` report, separate from the option 1 verdict |
| `corners/20261009-042900-2a4b3fac/` | klt reports (`*-report.json`), per-draw decks (`*/*/corner.cir`), refusal evidence, `pilot-summary.json`, `submit-attempts.log` |
| `../tests/test_adc_offset_mc.py`, `../tests/test_adc_offset_mc_record.py` | generator-currency test and negative controls for every check; screening schedule, descending estimator and record-writer negative controls |
| `../tests/test_adc_offset_mc_campaign.py` | decision-request generation, cross-stage seed schedule, screening reducer, both normality gates, rerun / censoring / failure-rate rules, block verdict, record writer and Claim B bundle, each with a negative control |

Upstream issues (generic tool gaps, filed under the friction protocol):
klayout-tools#2928 (mismatch family report ignores the `.include` closure),
klayout-tools#2929 (no shared mismatch-seed schedule across corners). Existing
and relevant: #2898, #2851, #2877, #2901, #2917.
