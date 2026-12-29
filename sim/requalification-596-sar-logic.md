# Re-qualification under open_pdks f6eeac7 — SAR-logic / extraction flow group (issue #596)

Part of #515 (grandparent #513). Old records stay untouched (append-only);
each new record names its `Supersedes` target and carries the fleet job ids in
its Environment section. Pinned PDK: open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; fleet engine ngspice 47, `klt sim`
backend `aws-batch-fleet`, client klt 0.9.2.dev885.

This issue is landing in tranches. **Tranche 1** was PR #747; **tranche 2**
regenerated the decks but executed no gate-level grid; **tranche 3** is the PR
this paragraph lands in (#753). The remainder is tracked in #753 and #754.

## Tranche 2: the gate-level decks did not describe the pinned PDK

The re-pin (#514, merged as #517) did more than change which model file the
grids read. `gf180mcu_fd_sc_mcu7t5v0`'s **SPICE library** changed with it:

| | open_pdks `c6d73a3` | open_pdks `f6eeac7` |
|---|---|---|
| device the standard cells bind | `nfet_06v0` / `pfet_06v0` (4809 occurrences) | `nfet_05v0` / `pfet_05v0` (4810) |
| `__clkbuf_1`'s pull-up | two parallel `W=5.25e-07` pfets | one `W=1.05e-06` pfet (upstream fix, "to properly match the layout", 2025-11-03) |

The seven gate-level decks **inline that library text**, so every one of them
still described the *old* standard cells. Both device models exist in the new
`sm141064.ngspice`, so the stale decks still simulated — they simply simulated
the wrong transistors. A grid run against them is not a re-qualification
under `f6eeac7`, which is why tranche 1's gate-level attempt is not counted as
one below even where it produced numbers.

Regenerated with `python3 design/sar-logic/flow/gen_sar_ctrl_gates_tb.py`.
The deck diff is **device-name-only**: all 1148 changed lines are a
`*fet_06v0` -> `*fet_05v0` swap, every `W`/`L` unchanged. The `__clkbuf_1`
geometry fix does not reach these decks — the synthesized `sar_ctrl` netlist
never instantiates that cell (0 occurrences in all seven decks).

**Consequence for the evidence tree**: the decks' sha256 moved, so every
record taken under `sim/sar-logic-*-gates*/records/` before this change stays
committed but is evidence for the **old** instrument — the same consequence
DR-0031 part 2 recorded for the previous deck change.

### How this went unnoticed for 29 days

`sim/tests/test_sar_ctrl_gates_tb.py`'s drift tests compare each committed
deck with a fresh generation. They `skipTest` when no gf180mcu PDK is
resolvable, which is the case on the PR CI runner (`.github/workflows/ci.yml`
installs no PDK) — so the PR path was green throughout. The nightly PDK job
(`.github/workflows/nightly-pdk.yml`, which does install the PDK) **did**
catch it and filed **#632**, open since the re-pin landed on 2026-10-15.
Regenerating the decks takes that suite from 9 failures to 916/916 passing and
closes #632.

T1 item 9 attests those decks' bytes, so its inventories, envelopes and
manifest pins moved with them (signoff record `20261113-093700-a699814d`,
18/22 met + 1 not applicable, row table byte-identical — no row moved). The
same pass corrected the open_pdks revision both item-9 inventories still
declared (`c6d73a3` -> `f6eeac7`), which is the `signoff/testbench-inventory.*.json`
line of this issue's scope.

## Re-qualified in tranche 1 (PR #747)

| experiment | new record | supersedes | old-vs-new |
|---|---|---|---|
| sar-logic-functional (rung-1 ideal XSPICE, 3 supplies) | `20261113-080421-3eed6a0` | `20260802-110241-131989b` | PASS. All 1023/0 codes, ±0 LSB error, conv_period 1000 ns, acq_window 187.522 ns unchanged; iso_gap 62.2133–62.2145 ns vs 62.2133–62.2137 ns (<0.001 ns); `sw_conflict` ~4.2e-14 vs ~4.2e-14 (limit 0.02). No metric moved beyond tolerance. |

`sar-logic-functional` and `sar-logic-timing` are rung-1 ideal-XSPICE decks
with no PDK device models, so the deck regeneration above does not touch them
and their records stand. `sar-logic-timing` already has a record under
`f6eeac7` (`20261031-191202-befcce4`, superseding `20260802-102758-d8a363d`).

## Re-qualified in tranche 2 (this PR)

Nothing. Both gate-level grids this tranche attempted were defeated by the
batch fleet, and per the no-local-fallback rule neither was re-run on the
dispatch host. The decks are now correct (above); what is missing is fleet
capacity to execute them.

| experiment | outcome | detail |
|---|---|---|
| sar-logic-functional-gates | **not launched** | `klt sim` accepted the per-supply set but none of `klt-sim-03fa4557dfd8` / `klt-sim-c33f3ce62b66` / `klt-sim-e40b2adc2814` left `pending` inside the 600 s `--wait-for-capacity` window. The harness recorded nothing; no point ran on this host. |
| sar-logic-timing-gates | **ran, no usable evidence** | All three jobs launched, then 45/45 points failed: 30 `batch_job_interrupted` (`klt-sim-fee52cb1f49f` and `klt-sim-752d46d96a11` were Spot-reclaimed and sat `interrupted` for 1821 s / 1817 s, past `batch.interrupted_grace_s=1800`, with no re-launch) and 15 `batch_job_timeout` (`klt-sim-204b1e17a0df` exceeded the 3600 s job ceiling). No point produced a result, so klt reported no engine identity and the pin check degraded to drift. |

**No record was committed for either.** `run_corners.py` writes the
`--supersedes` pointer even when every point errored, so committing the
`sar-logic-timing-gates` ERROR record would have put a measurement-free record
at the tip of that experiment's supersession chain, displacing
`20260915-210638-912a8ec` — the only record that has ever measured this deck.
The run's own output is reproduced above instead. That harness behaviour is
filed as **#755**; it already happened once, in tranche 1's
`20261113-080712-3eed6a0`, which declares `Supersedes: 20260917-044312-c7ff0ff`
even though every one of its 45 points timed out.

Both grids therefore remain open, alongside the five in #753.

## Re-qualified in tranche 3 (this PR, issue #753)

| experiment | new record | supersedes | old-vs-new |
|---|---|---|---|
| sar-logic-timing-gates-ok | `20261113-144745-9b2dea0` | `20260922-050206-81d166a` | PASS, 45/45 points, 548.27 s wall, on the regenerated `fet_05v0` deck (netlist sha256 `ed2615b4...`, against the old record's `191da09b...`). **No measurement moved.** All 45 points report `abs_err_delay_0ns` 0 and `ok_conv_period_ns` 1000 as before; comparing the two records point by point, `acq_window_ns` is identical at every one of the 45 corners to all printed digits, and `iso_gap_ns` differs by at most 1.0e-4 ns (at `tt_125c_2.97v`). Both ranges are unchanged: `acq_window_ns` 176.927 ns (`fs_125c_2.97v`) .. 197.182 ns (`sf_125c_2.97v`), `iso_gap_ns` 53.3054 ns (`sf_125c_2.97v`) .. 73.329 ns (`fs_125c_2.97v`). Every point is inside its DR-0028 bound and the worst slack is still 1.93 ns at `fs_125c_2.97v` on `acq_window_ns`'s 175.0 ns floor. |

This is the **first** gate-level grid of this issue to complete a full
45-point mos matrix under the pinned PDK, and the first on the regenerated
`fet_05v0` decks.

### What made it executable: splitting the grid across batch jobs

Tranche 2's gate-level grids were not defeated by the decks, by the deck cost,
or by bad luck. They were defeated by a **job shape** the harness could not
express. A 45-point mos grid exports as one `klt sim` request per supply, 15
corner units each, and `klt sim` bounds a batch job at
`options.timeout_s x units + 120 s`. The fleet kills anything past
`BATCH_MAX_JOB_SECONDS` (3600 s on 2am's default slice), so **any `--timeout`
above ~232 s already described a job that could not finish**: it was accepted,
it ran, and it was killed part-way with every one of its points reported
`batch_job_timeout`. That is exactly what `sar-logic-timing-gates` saw (15
`batch_job_timeout` on `klt-sim-204b1e17a0df`). The 30
`batch_job_interrupted` points on the other two jobs have the same root: a
15-unit job runs long enough that a Spot reclamation is likely, and `klt sim`
does not re-launch a reclaimed job.

`sim/run_corners.py` now passes the knobs klt already had
(`--max-units-per-job`, `--max-concurrent-jobs`, `--max-in-flight`,
`--capacity-retries`; see `sim/harness/README.md` § "Splitting a long grid
across batch jobs"). The run above used:

```
python3 sim/run_corners.py sar-logic-timing-gates-ok \
    --timeout 600 --max-units-per-job 5 --max-in-flight 1 \
    --max-concurrent-jobs 3 --capacity-retries 2 \
    --supersedes 20260922-050206-81d166a
```

Three jobs of 5 units per supply: a serial bound of `600 x 5 + 120 = 3120 s`,
inside the ceiling, and at most 3 instances occupied at a time. Measured, the
shards ran 94-130 s each — the fleet instance (`c7i.8xlarge` / `m6i.4xlarge`,
16-32 vCPU) is far faster per point than any host that produced the old
records, whose wall times were inflated by host contention (`-tie`'s own
record says so explicitly). **The old wall times are not a guide to fleet
cost**; the portable number is the per-point core-s each record states.

### Fleet concurrency is now the binding constraint, not job length

The first attempt at `-ok` this tranche asked for 9 instances (3 supplies x 3
shards, `--max-in-flight` left at klt's default 4) while a second experiment's
15 were also in flight. The fleet is vCPU-budgeted (`BATCH_MAX_VCPU=224`,
instances of 16-32 vCPU), so most of those jobs sat `pending` and came back
`not_launched` after the 600 s capacity wait: 15/45 points recorded, two whole
supplies lost. A concurrent read of the fleet during that window showed ~308
spot vCPU already running, i.e. the budget was oversubscribed by other work as
well as by this run.

The recipe that worked is therefore: **split to fit the ceiling, then bound
what you occupy**. `--max-in-flight x --max-concurrent-jobs` is the instance
count a run asks for; keeping it at 3 got every shard launched on a fleet busy
enough to refuse 9. Neither partial run was committed — a 15/45 record
carrying `Supersedes:` would have displaced a 45/45 one (the hazard #755
describes) — and nothing was re-run on the dispatch host.

### A split run's provenance had to be fixed to record it

`klt sim` reports a single batch job flat (`environment.remote` *is* the job
block) but reports a **split** request's jobs as a list under `remote.fleet`,
with no job identity at the top level. The harness knew only the flat shape,
so the first split run recorded ``fleet job `None` on None (None, None),
runner klt None [None], state None`` and an engine label naming no jobs at
all. The same blind spot silenced the runner/client skew check, which reads
`runner_compatibility` from that block. Both are fixed in this PR
(`harness.batch.fleet_blocks`), and the record above names each of its nine
shard jobs.

## Tranche 4 (issue #779): `sar-logic-functional-gates` — cost measured, grid still defeated by the fleet

**Nothing was recorded.** Both passes below were refused by the fleet before a
corner report existed, so `run_corners.py` wrote no record and no manifest, and
nothing was run on the dispatch host. `20261113-080712-3eed6a0` therefore
remains this experiment's chain tip, and its measurement-free `Supersedes:
20260917-044312-c7ff0ff` pointer is **still unrepaired** — the repair still
needs a measured successor naming `3eed6a0`, as `sim/README.md` says.

What this tranche *does* add is the number every previous tranche had to
guess: **this deck's per-point cost on a fleet instance.**

### Measured: 420.4 s per point at nominal; ~1223 s per unit at 2.97 V, 2 units in flight

A single-point batch probe (`--corners tt --temps 27 --supply-tol 0 --backend
batch --timeout 1700 --no-write`, fleet job `klt-sim-2487999b0924` on
`c7i.8xlarge`, us-east-1a spot):

| quantity | value |
|---|---|
| ngspice runtime for `tt_27c_3.30v` | **420.4 s** (`report.json` `corners[].runtime_s`) |
| fleet job launch → done | 467 s (15:33:24 → 15:41:11 UTC), i.e. ~47 s of provisioning |
| harness wall | 498.0 s |
| verdict | **PASS** |

The point also reproduces `20260917-044312-c7ff0ff`'s `tt` row on the
regenerated `fet_05v0` deck: `acq_window_ns` 186.186 vs 186.182, `iso_gap_ns`
64.0252 vs 64.0261, `iso_gap_df_ns` 64.0252 vs 64.0261, `err_se_*`/`err_df_*`
0, `code_se_max`/`code_df_max` 1013, `code_se_min`/`code_df_min` 0,
`conv_period_ns` 1000. That is a one-point result and not a re-qualification,
but it is direct evidence that the `fet_06v0` → `fet_05v0` deck regeneration
does not move this experiment's measurements at nominal.

A second figure came out of pass 1 below: shard `klt-sim-74f4498bc73a` ran
**2 units at 2.97 V, finishing in 1223 s**.

That 1223 s must **not** be divided by the unit count, because `klt` runs a
batch job's units *concurrently*. The job command the batch contract builds is
`klt sim ... --backend local-parallel --format json` with
`--max-workers "$EDA_PHYSICAL_CORES"` appended — "One ngspice per PHYSICAL core
on the job instance" (`klayout_tools/sim_batch_contract_jobspec.py:118`,
`:121`, `:131`) — and `--timeout` maps to `options.timeout_s`, which `klt`
documents as *per corner*, not per job (`klayout_tools/sim.py:2443`, `:2505`).
The only fully-serial quantity in the contract is `job.json`'s
`timeout_seconds`, and its own docstring says exactly that: "the fully-serial
worst case (every corner burns its own `options.timeout_s`, one after another)
... The job instance is concurrent (`$EDA_JOB_CONCURRENCY`), so a real run
finishes far inside this bound"
(`sim_batch_contract_jobspec.py:168`-`:177`). Every instance type this tranche
saw has at least 8 physical cores (`c7i.8xlarge` 16, `m6i.4xlarge` 8), so a 2-
or 3-unit shard holds all its units in flight at once. Toolchain for these
citations: `klt 0.9.2.dev1016+g606e5728939d`, the `which klt` copy under
`~/.local/share/uv/tools/klayout-tools`.

So the quantity `--timeout` is charged against is the **worst single unit's
wall — ~1223 s for that shard**, not a 610 s amortized figure, and that is
what the job shape below is sized from. Pass 1's own diagnosis already reads it
this way: what expired there was "the per-unit 1150 s budget on units that had
been running the whole ~1187 s".

Against the 420.4 s solo nominal point, ~1223 s is **~2.9x** — but the two are
not like-for-like, and that ratio must not be reused as a supply derate. The
1223 s carries the 2.97 V supply, 2-way concurrency on the instance, *and* an
instance type the shard records did not capture (the solo probe ran on
`c7i.8xlarge`), and this tranche cannot separate those three effects. Treat
~1223 s as an upper bound on a 2-up low-supply unit and 420.4 s as the only
clean single-unit measurement; a per-supply derate for this deck is still
unmeasured.

The grid total is independent of all of this, since instance-seconds =
wall x instances regardless of how units are packed: ~23 two-unit jobs at the
observed walls put the 45-point grid at about **21 000 instance-seconds**
(~5.9 instance-hours) of fleet compute — about 7000 s of wall at the three
instances the shared rule allows, before any provisioning or capacity wait.

### The job-shape window is narrower than the ceiling rule alone implies

A shape must satisfy **both** constraints, not just the documented first one:

* the fleet's whole-job ceiling — `job.json`'s `timeout_seconds` is
  `--timeout x N + 120` (`_BATCH_JOB_OVERHEAD_S = 120.0`) against
  `BATCH_MAX_JOB_SECONDS` (`DEFAULT_BATCH_MAX_JOB_SECONDS = 3600.0`, both in
  `klayout_tools/sim_batch_contract.py:228`, `:236`), so
  `--timeout <= 3480/N`; and
* `--timeout` is charged **per unit**, against units that run concurrently
  (previous section), so it must cover the *worst single unit's* wall under
  `N`-way concurrency — measured at **~1223 s** for this deck at 2.97 V with
  `N = 2`. It does **not** grow linearly in `N`: there is no serial queue to
  wait in while `N` stays under the instance's physical-core count.

Together `1223 <= 3480/N`, i.e. `N <= 2.8`, so **`--max-units-per-job <= 2`**
for this deck.

`--max-units-per-job 3` is outside that window, and that is a prediction this
model makes rather than a story fitted to the outcome: `N = 3` leaves only
`3480/3 = 1160 s` of per-unit budget, under the ~1223 s a low-supply unit of
this deck was measured to need. Pass 1 ran `N = 3` at `--timeout 1150` and
failed exactly there — accepted, launched, running, with the one unit slow
enough to exceed the budget truncated in each of the two shards that carried
one (`ss_novdd_n40C`, `fs_novdd_n40C`), while its two faster co-residents
completed; the `tt` shard's three units all fit and it returned 3/3. That the
casualty is the slowest *corner* and not a positional one is itself the
concurrency signature: units running at once have no "last" one to cut.

### Pass 1 — `--timeout 1150 --max-units-per-job 3` (stopped; mis-sized)

Three shards at 2.97 V ended at **1185 / 1187 / 1189 s**, a 4-second spread
against the 1150 s per-unit budget:

| shard | corners | outcome |
|---|---|---|
| `klt-sim-9d886ccfeea0` | tt, 3 temps | `done`, 3/3 units measured |
| `klt-sim-c4e7f220e13b` | ss, 3 temps | `failed`, 2/3 — `ss_novdd_n40C`'s `ngspice.log` truncated, no `.measure` output |
| `klt-sim-659a87f19761` | fs, 3 temps | `failed`, 2/3 — `fs_novdd_n40C` likewise |
| `klt-sim-641faf0fec7a` | — | launched 15:43:44, still `pending` 45 min later |
| `klt-sim-8efb707301fc` | — | not reached |

The jobs' requested `timeout_seconds` was `1150 x 3 + 120 = 3570 s`
(`klt`'s `_default_batch_job_timeout_s`, documented as "the fully-serial worst
case"), so nothing cut these jobs at the *job* level — what expired was the
**per-unit** 1150 s budget on units that had been running the whole ~1187 s.
This pass was stopped rather than recorded; it is listed because it is the
measurement behind the `N <= 2` result above.

### Pass 2 — `--timeout 1700 --max-units-per-job 2` (the sized shape; refused)

```
python3 sim/run_corners.py sar-logic-functional-gates \
    --timeout 1700 --max-units-per-job 2 --max-in-flight 1 \
    --max-concurrent-jobs 3 --capacity-retries 2 \
    --supersedes 20261113-080712-3eed6a0
```

`1700 x 2 + 120 = 3520 <= 3600`, inside the window above — but with only
**~1.39x** margin on the measured per-unit cost (`1700 / 1223`), which is
thinner than it looks: a unit more than ~39% slower than the 2.97 V shard's
worst would truncate silently. `3480/2 = 1740 s` is the most `--timeout` this
shape can carry, so the margin cannot be widened without dropping to
`N = 1`. 24 shards, 8 per supply. Final states:

| shard outcome | count | shards |
|---|---:|---|
| `collected` (units measured) | 8 | `74f4498bc73a`, `4cea4130ec6a`, `8fef5be7f3e3` (2.97 V); `351ea24dfbfb`, `26f6ff65af7d` (3.30 V); `ad1fc35a3dd2`, `f0c45f06e70c`, `c8cb6ed5cbff` (3.63 V) |
| Spot-reclaimed mid-run | 4 | `e2fa498edd34`, `68172462d31f` (2.97 V); `533925fa7f3e`, `78ea73ecbd97` (3.30 V) |
| never launched (`pending` past the 600 s wait) | 12 | `fec8a3bc1f9d`, `aefa6bc30208`, `d4ece335ccd0`; `2ca885a79744`, `e0b87802049b`, `8c798ac561e8`, `b1e60c14b520`; `823554f18fb1`, `54f427ec88af`, `fd77fe073a51`, `fd0b42b53307`, `feca65d47749` |

The four reclaimed shards were all `m6i.4xlarge` spot instances, in three
different AZs (us-east-1f, us-east-1d, us-east-1c), each reporting `spot
reclamation notice received; job did not complete — re-run it`. `klt sim` does
not re-launch a reclaimed job.

`run_corners.py` then exited 3 with

```
error: no request of the per-supply set produced a corner report;
nothing was simulated locally.
  vdd=2.97: not_launched: batch job klt-sim-fec8a3bc1f9d was accepted but did
            not launch within 600s (still pending)
  vdd=3.3:  not_launched: batch job klt-sim-2ca885a79744 ...
  vdd=3.63: not_launched: batch job klt-sim-823554f18fb1 ...
```

**16 of the 45 units did run and produce `ngspice.log` output**, but because
every per-supply member had at least one never-launched shard, `klt sim`
reported each member `not_launched` as a whole and emitted no corner report —
so those 16 measured points were discarded rather than banked as a partial
grid. That is the single biggest avoidable loss of this tranche.

### Fleet conditions

The fleet was carrying #778's calibration probes for `sar-logic-timing-gates-lt`
/ `-xl` and an unrelated repository's grid during both passes. Per the shared
rule the three children of #753 should not have grids in flight together; at
pass-2 submit time #777 was `loom:blocked` and #778 had only single-unit
`--no-write` probes running, which is why the window was taken.

One contributing factor is not a capacity shortage: **`--max-in-flight 1` did
not serialize the per-supply members.** All three were in flight at once
(2.97 V still had shards `submitted` when 3.30 V's launched at 17:01 and
3.63 V's at ~17:30), so the run asked for up to 9 instances rather than the 3
the shared rule intends — exactly the oversubscription that cost tranche 3 its
first `-ok` attempt. The flag is reaching `klt` on the command line; it is not
having the documented effect.

### Tool gaps filed

* **klayout-tools#5544** — `timeout_seconds` is computed as the fully-serial
  worst case (`per_corner_timeout x units + overhead`) while the runner charges
  `options.timeout_s` per unit against a job the fleet caps at 3600 s. This is
  what makes the window above `N <= 2`, and it fails silently as truncated
  units. The issue also asks for a loud submit-time refusal and per-unit wall
  times in the unit records.
* **#755** (a measurement-free record keeps its `Supersedes` pointer — the
  defect that put `3eed6a0` at the chain tip in the first place) is **closed**,
  fixed by #758: `build_record` now withholds the requested pointer when no
  point reached `ok` and records it as `supersedes_withheld` instead
  (`sim/harness/report.py:524`-`:531`). So the harness defect would not recur
  on a re-run; what still bites is the already-committed artifact — `3eed6a0`
  keeps the pointer it was written with, `sim/` is append-only, and only a
  measured successor naming it can repair the chain.

## Tranche 5 (issue #778): `sar-logic-timing-gates-lt` / `-xl` — cost measured above the fleet ceiling, nothing recorded

**Nothing was recorded, and the measurement below says no record is reachable
on this fleet slice at any legal job shape.** Everything here is a single-unit
`--no-write` batch probe — one ngspice per job, nothing written by the
harness, nothing run on the dispatch host. Probe points were chosen from the
old records' own scored rows (or, for row 1, a row they timed out on), so none
is a known-pathological corner.

| # | deck / point | old record said | `--timeout` | fleet job | instance | outcome |
|---|---|---|---:|---|---|---|
| 1 | `-lt` `tt_27c_3.30v` | ERROR (7200 s) | 900 | `klt-sim-04a1623057ab` | m6i.4xlarge, 8 phys. cores | **timeout** at 900.3 s |
| 2 | `-xl` `fs_-40c_3.30v` | FAIL (scored) | 900 | `klt-sim-0ad164c3f51c` | m7i.4xlarge, 8 phys. cores | **timeout** at 900.3 s |
| 3 | `-lt` `tt_27c_3.63v` | PASS (scored) | 3400 | `klt-sim-17867735ac6a` | c7i.8xlarge, 16 phys. cores | **timeout** at 3400.5 s (job elapsed 3456 s, exit 4) |
| 4 | `-xl` `fs_-40c_3.30v` | FAIL (scored) | 3400 | `klt-sim-6ed34855b358` | c7i.8xlarge, 16 phys. cores | Spot-reclaimed at 2501 s, unfinished |
| 5 | `-lt` `tt_27c_3.63v` | PASS (scored) | 3400 | `klt-sim-1b10b235c3c9` | m6i.4xlarge, 8 phys. cores | Spot-reclaimed at 779 s, unfinished |
| 6 | `-xl` `fs_-40c_3.30v` | FAIL (scored) | 3400 | `klt-sim-b912dcb9c099` | m7i.4xlarge spot, 8 phys. cores, concurrency 1 | **timeout** at 3400 s (state `failed`, exit 4; booted 14:30:11Z after ~4.6 h pending) |
| 7 | `-lt` `tt_27c_3.63v` | PASS (scored) | 3400 | `klt-sim-c82ec8daa10e` | never booted | `pending` 33 345 s+, no instance: `not_launched`, no datum |

Rows 3–7 pinned `num_threads=1` except rows 5 and 7 (default); with threads
pinned, wall seconds are core seconds.

**Measured per-point cost: > 3400 core-s on both decks** (rows 3 and 6) —
uncontended single-unit jobs, on the largest per-point budget any split can
carry (`3400 x 1 + 120 = 3520 <= 3600`), and ngspice was still integrating
when killed; row 3's log holds only the operating-point dump. That retires
this row's former "~570 core-s/point" extrapolation — wrong by at least 6x —
and is consistent with the #303 raw-log audit's estimate
(`sar-logic-timing-gates/investigations/20260921-issue-303-delay-line-decks-abort-mid-transient.md`
§4) that a point surviving to the end of the ratified window needs of order
15 000–30 000 s.

**A record is unreachable for a second, independent reason.** The #303
raw-log audit
(`sar-logic-timing-gates/investigations/20260921-issue-303-delay-line-decks-abort-mid-transient.md`
§§1, 3.1) established that both old records' scored rows (10 and 6) are
exactly their mid-transient `Timestep too small` aborts — seven of `-lt`'s
are false passes
— and the harness has since been fixed to score an aborted point `failed`
(issue #341; `harness/runner.py` applies the scan locally, `harness/batch.py`
to batch per-corner logs). Reaching `ok` therefore requires completing the
full `tran 5n 8.5u 0 5n`, which the 15 000–30 000 s estimate puts far beyond
the 3480 s per-point ceiling. The old "at least as many points" floor was
zero valid points all along. A `--timeout 900` pass (rows 1–2) measures
nothing at all, and its record would carry no `Supersedes:` pointer anyway
(#758 withholds it when no point reaches `ok`) — beside the shared rule
forbidding a record that scores below its predecessor. The attempt is
reported here instead of recorded, exactly as that rule prescribes.

**The common cost driver is the ideal lossless line.** The #343 investigation
(`sar-logic-timing-gates/investigations/20260922-issue-343-delay-line-abort-mechanism.md`)
established that mechanism: those decks' step control collapses because the
DUT's gate input hangs on the ideal line's termination node, not because of
the line's own numerics. `-lt` / `-xl` / `-bad`
are exactly the three per-loop decks carrying one (`z0=50`, `td=` 40/50/70 ns);
the two without one cost 1–2 orders of magnitude less per point (`-ok` ~132
core-s over a full 45/45 grid; `-tie` 233.7 core-s solo, its own 45-point
attempt scoring 29/45 on a contended host). `-tie`'s single mid-transient abort
is the one no-line data point the mechanism has to live with — the #303
raw-log audit dispositions it as honestly reported (one point of 45, not a
scored-row majority like the line decks' aborts). `-lt` and `-xl` therefore
join `-bad` in the ceiling-excluded row below, and re-qualifying them needs a
higher-ceiling fleet slice or a deck-level decision — #303's territory, not a
bigger budget here.

The prescribed 15-job `--timeout 900` pass per deck was **not** submitted:
rows 1–2 already bound its every row as a timeout, and the queue it would
enter is the one that held row 6 pending for ~4.6 h and never booted row 7 at
all — the same pressure that produced tranche 4's `not_launched` majority.
Total probe spend: ~5 instance-hours for both decks' ceiling datums.

## Re-qualified in tranche 6 (issue #779): `sar-logic-functional-gates`, nominal supply

| experiment | new record | supersedes | old-vs-new |
|---|---|---|---|
| sar-logic-functional-gates (15-point nominal-supply subset, 3.30 V, all five corners × three temps) | `20261116-012005-d0b5171` | `20261113-080712-3eed6a0` | On the five 27 °C points shared with `c7ff0ff`: no metric moved beyond 0.004 ns, err/code/conv_period identical — the `fet_06v0` → `fet_05v0` regeneration is measurement-neutral there. The fs/sf verdict flip (FAIL → PASS) is DR-0030's bound revision, not the deck change. 10 PASS / 4 FAIL / 1 ERROR of 15, the non-27 °C rows being this deck's first ever measured. |

The single-member pass the 2026-11-15 re-curation sized — one supply member,
so the klt#5849 capacity leak cannot fire, `--subset-reason` carrying the
subset justification the PVT-matrix gate requires — was accepted and
completed. Nothing ran on the dispatch host:

```
python3 sim/run_corners.py sar-logic-functional-gates \
    --supply-tol 0 \
    --subset-reason "nominal-supply (3.30 V) subset: the supply axis is descoped for fleet capacity (klt#5849). This record repairs the 20261113-080712-3eed6a0 chain tip; it does NOT re-qualify the supply axis -- see #779 AC 2b/2c." \
    --timeout 1700 --max-units-per-job 2 \
    --max-in-flight 1 --max-concurrent-jobs 3 --capacity-retries 2 \
    --supersedes 20261113-080712-3eed6a0
```

Record **`20261116-012005-d0b5171`** (14/15 scored: 10 PASS, 4 FAIL, 1
ERROR) supersedes `20261113-080712-3eed6a0`, so a measured record is the
chain tip again and the measurement-free pointer the tranche-4 section left
behind is repaired. 14 scored ≥ `c7ff0ff`'s 5, meeting the shared
do-not-commit-a-thinner-record rule. All 8 shard jobs launched inside the
600 s capacity wait on the first attempt — no `not_launched`, no Spot
reclamation, unlike either tranche-4 pass: `klt-sim-0e554f073740`,
`klt-sim-15dc52d71a87`, `klt-sim-782551e94ecf`, `klt-sim-3529382e012b`,
`klt-sim-877c575969c2`, `klt-sim-eb6e99af2b3c`, `klt-sim-91405b980ea5`
(fleet state `failed`, on its `sf_-40c` unit's error below — its other unit
completed clean), `klt-sim-c34523a43ca5`. Fleet cost, measured: 3496.6 s
harness wall, 15 800 s summed ngspice wall; the record's own FLEET COST note
carries the per-point figures.

### Old vs new on the five shared points (vs `20260917-044312-c7ff0ff`)

| corner | acq_window_ns old → new | iso_gap_ns old → new | err_*, code_*, conv_period_ns | c7ff0ff as written | new record |
|---|---|---|---|---|---|
| `tt_27c_3.30v` | 186.182 → 186.186 | 64.0261 → 64.0252 | identical (0; 1013/0; 1000) | PASS | PASS |
| `ff_27c_3.30v` | 186.742 → 186.745 | 63.4257 → 63.4227 | identical | PASS | PASS |
| `ss_27c_3.30v` | 185.525 → 185.526 | 64.7834 → 64.7828 | identical | PASS | PASS |
| `fs_27c_3.30v` | 179.743 → 179.744 | 70.3956 → 70.3963 | identical | FAIL (pre-DR-0030 bounds) | PASS |
| `sf_27c_3.30v` | 192.972 → 192.972 | 57.3198 → 57.3194 | identical | FAIL (pre-DR-0030 bounds) | PASS |

The fs/sf verdict movement is **DR-0030's bound revision, not the deck
change**: re-scored against the pre-DR-0030 bounds `c7ff0ff` was judged on
(`acq_window_ns` 185–190, `iso_gap_ns`/`iso_gap_df_ns` 60–65), the new fs/sf
values fail exactly as `c7ff0ff`'s own near-identical values did; re-scored
against the current `tb.json` bounds, all five of `c7ff0ff`'s rows pass. No
bound moved in this tranche. `iso_skew_ns` (±0.01, DR-0030) is measured here
for the first time — |skew| ≤ 3.5e-4 across the five 27 °C points — and has
no `c7ff0ff` counterpart.

### First temperature-axis measurements for this deck

`c7ff0ff` swept 27 °C only, so every −40/125 °C row is this deck's first
measured point at that temperature. Four of the nine scored non-27 °C points
FAIL ratified bounds — recorded as failing, no bound touched:

| point | outcome |
|---|---|
| `tt_-40c_3.30v` | FAIL, catastrophically: `err_se_max` 523 / `err_df_max` 506 (limit ±0.5), `acq_window_ns` 667.495, `conv_period_ns` 992.045, `sw_conflict_df` 26.5 (limit 20), `nside_cells_df` 15.56 (limit 9.1) — the loop misconverts at cold tt |
| `ss_-40c_3.30v` | FAIL: `err_se_max`/`err_df_max` 15 (limit 0.5), `nside_cells_df` 9.161 (limit 9.1) |
| `ss_125c_3.30v` | FAIL: `nside_cells_df` 9.847 (limit 9.1) |
| `sf_125c_3.30v` | FAIL: `nside_cells_df` 9.901 (limit 9.1) |
| `sf_-40c_3.30v` | ERROR, not scored: a `tdr_*` measure never fires at cold sf and cascades into "Cannot compute substitute" for the derived expressions (`conv_period_ns` reads `failed`), so the point is recorded as errored rather than measured — attempted and errored, with the ngspice diagnostic quoted in the record |

The 27 °C / 3.30 V claim itself is untouched: all five process corners pass
every current bound there. The cold/hot failures are a genuine temperature
axis finding first measured by this record; what to do about it belongs to
the deck's owners (#753 tree), not to a bound edit here.

### What remains descoped

The supply axis — 2.97 V and 3.63 V, 30 points — is **not attempted**
(descoped for fleet capacity per the single-member plan; klt#5849 still
forbids the three-member set), distinct from the one attempted-and-errored
point above. The record's *Corner matrix run* field says so via its subset
justification. Extension passes (`--supply 2.97 --supply-tol 0`, then
`--supply 3.63 --supply-tol 0`, each with its own `--subset-reason`,
`Supersedes` empty per the distinct-claim rule) run unchanged when capacity
allows; this pass measured a 15-point member at ~3500 s of harness wall over
three instances (2.97 V units run slower, per #787's ~1223 s worst-unit
wall).

## Tranche 7 (issue #777): `sar-logic-timing-gates-tie` — the deck fits the budget, the fleet window didn't

The tranche-3 re-run shape was executed verbatim on 2026-11-16 20:06–21:08 UTC
(harness wall 3715.7 s, attempt id `20261116-200656-2a77538`); nothing ran on
the dispatch host:

```
python3 sim/run_corners.py sar-logic-timing-gates-tie \
    --timeout 900 --max-units-per-job 3 --max-in-flight 1 \
    --max-concurrent-jobs 3 --capacity-retries 2 \
    --supersedes 20260920-020802-2043286
```

The attempt came back **22/45 `ok` — below the 29-point floor, so nothing was
committed** (record + manifest were deleted before any commit, per the shared
do-not-commit-a-thinner-record rule; the 22 points' raw unit logs survive only
in the gitignored work dir `sim/.work/sar-logic-timing-gates-tie/20261116-200656-2a77538/`).
Breakdown of the 23 lost points:

| loss | points | cause |
|---|---|---|
| 15 | every `*_3.30v` point | the whole `vdd1-3p3v` member was reported `not_launched`: its shard `klt-sim-087d3dfbc011` sat `pending` past the 600 s `--wait-for-capacity` window, and klt's set envelope returns **no member report at all** when a shard is missing — so the member's 4 *collected* shards (`klt-sim-8102c66c83c6`, `klt-sim-1367c351dcd3`, `klt-sim-73fbea1f55ea`, `klt-sim-4e9d1f99d595`, walls 467–623 s, 20:27–20:48 UTC) had their 12 computed points voided unreported. `klt sim --collect-partial` exists for exactly this and the harness recipe does not pass it — noted here, not changed here (harness changes are out of scope for #777). |
| 6 | `fs/sf` × −40/27/125 °C at 2.97 V | two shards of `vdd0-2p97v` (`klt-sim-a11f2bfa2635`, `klt-sim-d63e48ef3c6a`) were provision-refused: `256 vCPU already running + 1 instance(s) of up to 32 vCPU exceeds BATCH_MAX_VCPU=224` (quota shared with ci-spot) — `batch_no_capacity` after the run-wide 600 s wait budget |
| 2 | `ss_27c_3.63v`, `ss_125c_2.97v` | `ngspice timed out after 900s` — the same slow-ss behaviour the old record timed out on at 3600 s (`ss_-40c_2.97v`, `ss_27c_2.97v`, `ss_27c_3.63v`, `ss_125c_2.97v` there; `ss_-40c_2.97v` and `ss_27c_2.97v` ran in this attempt's collected `ss` shard and scored `ok` inside 900 s — unit walls 674 s and 722 s — host contention, not deck cost) |

Shard ledger: 12 of 15 shard jobs collected — `vdd0-2p97v`:
`klt-sim-2c3b44096527` (841 s), `klt-sim-266d45b84d22` (934 s),
`klt-sim-b31e897af2d4` (622 s); `vdd1-3p3v`: the four above (voided);
`vdd2-3p63v`: `klt-sim-176594bcb79a`, `klt-sim-30f8c0cf0232`,
`klt-sim-dfda228a7bfd`, `klt-sim-70cdd72bc9c6`, `klt-sim-b30e4c5b0ae5`
(14 of that member's 15 points `ok`; `ss_27c_3.63v` timed out at 900 s).
Three jobs were still sitting
`pending` and uncollected in the fleet queue at 21:42 UTC with no client to
attach to them (`klt-sim-087d3dfbc011`, `klt-sim-a11f2bfa2635`,
`klt-sim-d63e48ef3c6a`); `klt sim` has no cancel verb and no listing verb
(klayout-tools#5531), so an operator should cancel them by id.

What the attempt measured, durably:

- **The 900 s budget holds for this deck.** Worst observed shard wall was
  934 s for 3 concurrent units; because `klt` runs a job's units
  concurrently, that bounds the **worst single unit's wall** at ≤ ~934 s —
  a shard wall must not be divided by the unit count (concurrent-units
  model in the tranche-4 section above; #787's measured like-for-like
  inflation is the ~2.9x recorded there, not 1.3x). The per-unit walls in
  the klt reports (gitignored work dir) are sharper: worst **completed**
  unit wall was 792.4 s (`ff_125c_2.97v`, ≈3.4x the 233.7 core-s solo
  figure), and 34 of the 36 units that actually ran finished inside the
  900 s per-unit budget; the two ss points that exceeded it were killed at
  900 s with true walls unknown, bounded only by their shard walls — the
  same ss points the old record lost at 3600 s on a contended host. The 9
  units that never started (6 provision-refused, 3 in the never-launched
  shard) measured nothing either way. Measured, then: the budget held for
  all 34 units that completed and not for the two known-slow ss corners —
  consistent with the tranche-3 ~3.85x sizing, not a confirmation of
  headroom in it.
- **All 22 scored points PASS with `tie_code_deviation` ≤ 1**, including the
  four corners the old `fet_06v0` record scored 512 on and this attempt
  scored (`tt_-40c_3.63v`, `tt_27c_2.97v`, `ff_27c_3.63v`, `fs_27c_3.63v`) —
  preliminary, uncommitted evidence that the deck regeneration is
  measurement-changing on the tie axis, not measurement-neutral. A committed
  record must confirm it; the comparison is not evidence until it does.
- `sf_27c_2.97v` did not run at all this attempt (its shard was one of the
  two provision-refused), so the old `Timestep too small` abort there is
  neither reproduced nor cleared.

Conclusion: the recipe is correct as ratified and re-runs unchanged; the only
blocker was fleet capacity during a busy evening window (the tranche-6 pass
landed at 01:20 UTC on a quiet fleet). Issue #777 is parked transient
(`capacity:batch`) for an automatic retry in a quieter window.

**Resolved: the retry landed — see "Re-qualified in tranche 7" below.** Two
same-day retries preceded it without clearing the 29-point floor (03:32 UTC,
27/45 `ok`, sub-floor so nothing committed, per the shared rule; 04:40 UTC,
client interrupted mid-run, no set report) and left no issue trail; the
record below is the third attempt of 2026-11-17.

## Re-qualified in tranche 7 (issue #777): `sar-logic-timing-gates-tie`

The ratified recipe re-ran verbatim on 2026-11-17 09:47–11:15 UTC (harness
wall 5272.6 s, attempt `20261117-094722-0185db3`, nothing run on the dispatch
host) and cleared the do-not-commit floor: **39/45 points `ok`, every scored
point PASS** — against the superseded record's 29/45 (23 PASS, 6 FAIL).

| experiment | new record | supersedes | old-vs-new |
|---|---|---|---|
| sar-logic-timing-gates-tie | `20261117-094722-0185db3` | `20260920-020802-2043286` | PASS, 39/45 scored (39 PASS / 0 FAIL / 6 ERROR) vs 29/45 (23 PASS / 6 FAIL). On the 27 points both records score, **every point PASSes now** — including all six of the old record's `tie_code_deviation`=512 FAILs (`tt_-40c_3.63v`, `tt_27c_2.97v`, `ff_27c_3.63v`, `ss_27c_3.30v`, `fs_27c_3.30v`, `fs_27c_3.63v`), which score 0 or 1 here: the `fet_06v0` → `fet_05v0` regeneration is **measurement-changing on the tie axis**, confirming tranche-7's preliminary reading from committed evidence. No overlap point regressed — `tie_code_deviation` stays within 0..1 at every scored corner. 12 points are scored for the first time by this record, including `ss_-40c_2.97v` and `ss_27c_2.97v`, which the old deck lost at 3600 s. The 6 lost points: 3 × `ngspice timed out after 900s` (`ss_27c_3.63v`, `ss_125c_2.97v` — the same slow-ss family the old record timed out on at 3600 s — and `sf_27c_2.97v`, whose old-deck failure was the #332 `Timestep too small` abort; **that abort did not recur** — the point now integrates past the 900 s per-unit budget and is recorded as a timeout, not a convergence abort), and 3 × `batch_job_interrupted` on the single Spot-reclaimed shard `klt-sim-475afca7e317` (`sf_-40c_3.63v`, `sf_27c_3.63v`, `sf_125c_3.63v`; the two the old record scored were PASS there). klt reports the shard possibly still recoverable via `--resume`; recovery was not attempted — the recipe is complete and the floor met. Budget confirmation: worst **completed** unit wall 720.4 s, and 39 of the 42 units that ran finished inside the 900 s per-unit budget (the three that did not are exactly the timeouts above). |

## Tranche 8 (issue #854): `sar-logic-functional-gates` — explicit-edge clock, first complete 45-point grid

The deck differs from this PR's base deck (`0804c112`, sha256 `dc0bfdfd…`)
in one card: the functional deck's clock is the same 62.5 ns, 100 ps-edge
waveform written as PWL corner times instead of `pulse(...)` (DR-0054;
`dc0bfdfd…` → `3a386afe…`). Tranche 6's record `20261116-012005-d0b5171`
ran an earlier deck (`f73d1220…`): DR-0046 moved the start of four one-hot
measurements (`conf_se`, `conf_df`, `nside_se`, `nside_df`) from 0.1 µs to
1.5 µs between the two, so a comparison with tranche 6 is not clock-only for
those four. The clock-only comparison is against the base deck. No bound,
window, corner or `tran` setting moved in this PR and the controller netlist
is unchanged. The 45-point grid ran on the batch fleet on 2026-12-10
11:08–11:41 UTC (harness wall 1951.35 s, one point per instance, 12
instances in flight, 45 of 45 points completed, nothing run on the dispatch
host):

```
python3 sim/run_corners.py sar-logic-functional-gates --backend batch \
    --supersedes 20261116-012005-d0b5171 \
    --timeout 3300 --max-units-per-job 1 --max-in-flight 3 \
    --max-concurrent-jobs 4 --capacity-retries 2
```

| experiment | new record | supersedes | old-vs-new |
|---|---|---|---|
| sar-logic-functional-gates (45-point full grid, 5 processes × 3 temperatures × 3 supplies) | `20261210-110820-cc9f63b` | `20261116-012005-d0b5171` | **40 PASS / 5 FAIL / 0 ERROR of 45**, against 10 / 4 / 1 of 15. The three −40 °C failures of the chain tip are gone at every supply: `tt_-40c_3.30v` FAIL → PASS (`err_se_max` 523 → 0, `conv_period_ns` 992.045 → 1000), `sf_-40c_3.30v` ERROR → PASS (`tdr_b` fires at 60.063 µs), `ss_-40c_3.30v` `err_*` 15 → 0. Per point 331–512 s of ngspice (median 387 s), 18 035 s summed. |

### Old vs new on the fifteen shared points (3.30 V, vs `20261116-012005-d0b5171`)

- On the ten points both records PASS, `err_*`, `code_*` and `conv_period_ns`
  are identical; `acq_window_ns` moves +0.022…+0.101 ns and `iso_gap_ns`
  −0.048…+0.012 ns (a 100 ps ramp now integrated instead of stepped over).
- `ss_125c_3.30v` and `sf_125c_3.30v`: FAIL → PASS, the DR-0046 window, as
  `20261116-082605-974d249` already showed.
- `tt_-40c_3.30v` FAIL → PASS; `sf_-40c_3.30v` ERROR → PASS;
  `ss_-40c_3.30v` FAIL → FAIL on `nside_cells_df` alone (9.16096 → 9.15974).

### The five failing rows

The local probes in [parts B–F of the investigation](sar-logic-functional-gates/investigations/20261210-issue-854-full-grid-residue.md)
examine the two checks that fail in the fleet record.

| point | failing check | attribution | tracked in |
|---|---|---|---|
| `ss_-40c_2.97v` (9.16026), `ss_-40c_3.30v` (9.15974), `ss_27c_3.63v` (9.14065), `sf_125c_2.97v` (9.12987) | `nside_cells_df` max 9.1 | part B pairs all 18 leg voltages with the accepted raw-peak sample and finds no high/low overlap on the 20 accepted samples within ±0.4 ns of the four peaks. At SS, −40 °C, 3.30 V, capping the legs at VDD gives 9.006413 on the 9.159743 peak row | #1319 |
| `ss_125c_2.97v` | `err_se_min` = `err_df_min` = −1 | on the second conversion each loop's actual hold quantizes to 21 and its delayed reference to 22 under that loop's own normalization. Both settled outputs read 21 | #1320 |

## Not re-qualified, with reason

| scope | reason | tracked in |
|---|---|---|
| `sar-logic-timing-gates` | not attempted in tranche 3 or 4. The deck needs no further change and the job-split recipe above applies unchanged; what is missing is a fleet window. | #753 |
| `sar-logic-functional-gates` (supply axis: 2.97 V, 3.63 V — 30 points) | **re-qualified with the full 45-point grid in tranche 8 (#854)**: record `20261210-110820-cc9f63b` supersedes the tranche-6 tip `20261116-012005-d0b5171`; 40 PASS / 5 FAIL of 45. The 2.97 V and 3.63 V points are first data. Four slow-NMOS points exceed the 9.1 select-sum bound (#1319). Both loops reach −1 LSB code error at `ss_125c_2.97v` (#1320). | #1319, #1320 |
| `sar-logic-timing-gates-lt`, `-xl` | attempted in tranche 5 (#778) and **excluded by the fleet's per-point ceiling, like `-bad` below — measured, not inferred.** Single-unit `--no-write` fleet probes at `--timeout 3400` (the largest budget any split can carry) were still integrating when killed on both decks (`klt-sim-17867735ac6a` on `c7i.8xlarge`, `klt-sim-b912dcb9c099` on `m7i.4xlarge`, uncontended, `num_threads=1`), so the per-point cost is **> 3400 core-s** — at least 6x the ~570 core-s/point this row used to extrapolate from a 0.5 µs truncated calibration probe; that figure is retired. No record is reachable at any legal shape for a second reason: both old records' scored rows (10 / 6) are exactly their mid-transient `Timestep too small` aborts (the #303 raw-log audit, `sar-logic-timing-gates/investigations/20260921-issue-303-delay-line-decks-abort-mid-transient.md` §§1, 3.1; seven of `-lt`'s are false passes), the fixed harness (#341) scores an abort `failed`, and a full-window point needs ~15 000–30 000 s (same audit, §4) against the 3480 s ceiling — the old "at least as many points" floor was zero valid points all along. Both decks carry the ideal lossless line (`z0=50`, `td=` 40/50 ns) that `-ok` (~132 core-s, 45/45 grid) and `-tie` (233.7 core-s, its one 45-point attempt 29/45 on a contended host) lack; see the tranche-5 section for all seven probe jobs and outcomes. Re-qualification needs a higher-ceiling fleet slice or a deck-level decision (#303 territory). | #778 |
| `sar-logic-timing-gates-bad` | **excluded by the fleet's whole-job ceiling, not by effort.** Its last record is 0/45 with every point timed out at `--timeout 3400`, so it needs a per-point budget above 3400 s. `BATCH_MAX_JOB_SECONDS=3600` bounds a *one-unit* job at `3600 - 120 = 3480 s`, so no amount of splitting buys more than 80 s over the budget that already failed. Either the deck's per-point cost on a fleet instance turns out to be well under 3400 s (plausible — that record's host was the contended one, and the fleet is several times faster per point; measure it before assuming), or this grid needs a fleet slice with a higher ceiling (`BATCH_HEAVY_MAX_JOB_SECONDS`/`BATCH_LEAN_MAX_JOB_SECONDS` are 7200 s, but `klt sim` cannot select a slice). Do not widen a bound to make it pass: `-bad` is a negative control and is *expected* to violate its limit — it just has to produce a number to do so. | #753 |
| `design/sar-logic/flow/**` (STA/synth/P&R), `layout/adc-top/parasitics/**`, `layout/lvs/**` | **The P&R, LVS, baseline STA and no-net proof were re-qualified on the heavy fleet at #754** (section below), and again on the re-routed macro at #1305 (last section), together with the multi-corner and SPEF STA, the SDFs, the gate-level SDF replay and `klt erc`; the extraction records were already under `f6eeac7`, and the synthesis record is deliberately not re-run (its output is the committed netlist the others consume). LVS `--check` records the klayout-tools#1063 net-numbering caveat. | #754, #1305 |

## Fleet capacity during tranche 3

The batch fleet was saturated for part of the session. `klt sim` accepted the
`sar-logic-functional-gates` set but none of its three per-supply jobs
(`klt-sim-03fa4557dfd8`, `klt-sim-c33f3ce62b66`, `klt-sim-e40b2adc2814`)
launched within the 600 s `--wait-for-capacity` window; the harness recorded
nothing and nothing was run on this host, per the no-local-fallback rule.
2AMLogic/2am#6548 independently measured the same pressure the same day
(`240 vCPU already running ... exceeds BATCH_MAX_VCPU=64`).

## The OpenROAD-backed flows (issue #754): plumbing landed, fleet run refused at capacity

**Nothing was re-qualified in this increment.** The four flows below run on
the Spot batch fleet's heavy image (2AMLogic/2am#6548 closed 2026-12-07: the
heavy image carries OpenROAD and klt; a dispatch worker runs none of them),
and the one submit this increment made was refused at launch. Per the
no-local-fallback rule nothing ran on the dispatch host, the issue is parked
`capacity:batch`, and what lands here is everything the next dispatch does
not have to rebuild.

### The refusal, as reported

Submit `rs-20261208T025658Z-s00` (`repo-script` job kind, heavy profile,
`--wait-for-capacity 600`, source tarball sha256 `3571f9719e5d...` cut from
this increment's driver commit before it was reworded), 2026-12-08 02:56-03:06 UTC:

```
error: 64 vCPU already running in the heavy slice + 1 instance(s) of up to 32 vCPU
exceeds the heavy slice BATCH_HEAVY_MAX_VCPU=64
[repo-script-submit] rs-20261208T025658Z-s00: capacity wait exhausted after 600s
```

An admission probe at 03:12:46Z then refused on the **other** bound too:
`496 vCPU already running ... exceeds BATCH_MAX_VCPU=224`. At that moment the
fleet ran 27 instances (496 vCPU against the shared 224), the heavy slice
occupied by `ws3-precheck-a1-s00` (m6i.4xlarge, since 02:12Z) and
`ws3-precheck-a0-t4-s00` (c7i.8xlarge, since 02:49Z). A capacity window is a
fact about the moment (`2am infra/aws/repo-script-batch.md`), so the park is
transient, not a blocker on a person.

### What lands so the next dispatch only submits, collects and writes up

- **The drivers can say what they replace and where they ran.**
  `klt_env.source_commit` / `fleet_run_lines` (delegated by `flow_env`): under
  a `repo-script` job HEAD is a synthetic commit, so a record names the
  submitted commit (`RS_SOURCE_COMMIT`) and its id embeds that commit's
  abbreviation; the record's `Executed via` bullets name the fleet job and
  the tarball digest, never a path. `--supersedes` on `pnr_sar_ctrl.py`,
  `sta_sar_ctrl_postroute.py` (per-corner mode), `prove_no_net_sar_ctrl.py`
  and `layout/lvs/run_sar_ctrl_lvs.py` writes the `Supersedes` line.
- **`run_sar_ctrl_lvs.py` no longer mints two sentences that were false.**
  "item 4.digital / 11.digital stay uncited" (the manifest cites
  `gatelevel.lvs.json` for both since #559) and "the STA / SPEF records
  describe the PRE-repair geometry" (the committed DEF was re-timed) are gone;
  the klayout-tools#1063 anonymous net-numbering caveat is stated as what it
  is: #1063 was closed by klayout-tools#1072, a documentation-only change, so
  no build repairs it and `klt lvs` is unaffected because it compares
  topology, not labels.
- **A `repo-script` payload, `design/sar-logic/flow/fleet/`.** `stage.py`
  prunes the worker's gf180mcuD install (`klt pdk find`, refused unless it is
  `sim/toolchain.json`'s pin) to the one library the flows read -- 308 MB,
  151.5 MB as a tarball with the repository -- and prints the submit command.
  `run_flows.py` runs the drivers unchanged, LVS / STA / no-net first and P&R
  **last**, because `pnr_sar_ctrl.py` rewrites `sar_ctrl.{def,gds,v}` in place
  and the others must read the committed layout; it commits each flow's output
  in the job's work tree so the next record's dirty check reads clean, and
  collects records, reports and the regenerated trio's sha256 beside the
  committed ones under `build/requal`. `flows-754.json` names the four flows
  and the record each supersedes.

Checked locally, as a mechanics probe and not as evidence: in a scratch
extraction of the tarball the pruned deck resolved through `PDK_ROOT` at
`f6eeac7` with `compatibility: match`, and `prove_no_net_sar_ctrl.py` run
through `run_flows.py` minted a record whose id carried the submitted commit
and whose `Executed via` named the job. That record was discarded.

**What the next dispatch should expect from the image.** `ami-08688417b66e0c74d`
carries OpenROAD `26Q4-1310-g98c6045c72`, klt 0.9.0 and KLayout 0.30.13
(`2am infra/aws/repo-script-batch.md` "The proof run"); the records being
superseded were minted under OpenROAD `26Q3-1510-g6cb3f2b704` and klt
`0.7.1.dev*`. The old-vs-new delta table will therefore mix the open_pdks
re-pin with an OpenROAD bump, and must say so rather than attribute every
moved digit to the PDK.

### Items 1-3 (the fleet re-runs)

| flow | supersedes | state |
|---|---|---|
| P&R (`pnr_sar_ctrl.py`) | `20261015-221946-0a0ab20b.mcu7t5v0.pnr` | re-qualified 2026-12-08, record `20261208-195221-4fb91900.mcu7t5v0.pnr` (section below) |
| LVS (`run_sar_ctrl_lvs.py`) | `20261015-222058-0a0ab20b` | re-qualified, record `20261208-195154-4fb91900` (section below) |
| baseline STA (`sta_sar_ctrl_postroute.py`) | `20260915-093934-7ab8971.mcu7t5v0.sta_postroute` | re-qualified, record `20261208-195212-4fb91900.mcu7t5v0.sta_postroute` (section below) |

### Item 4 -- the remaining flow records under `c6d73a3`

| record | disposition | reason |
|---|---|---|
| `20260910-224930-2d1394f.mcu7t5v0` , `.mcu9t5v0` (synthesis) | not re-qualified | Its output is the committed `netlist/sar_ctrl.mcu7t5v0.synth.v` that items 1-3 consume as a fixed input. Re-synthesizing would mint a new netlist under a different Yosys (the record's `0.69+post`; the heavy image's `0.68`), hence a regenerated layout and a re-timing, which this issue excludes; `synth_sar_ctrl.py`'s bytes are also pinned by `signoff/freshness.json` 1.digital. |
| `20260914-235615-7022eab.mcu7t5v0.sta` (pre-route STA) | replaced | By `20260915-093934-7ab8971.mcu7t5v0.sta_postroute`, whose own `Supersedes` line names it; item 3 supersedes that one in turn. |
| `20260915-000027-3a9a8ba.mcu7t5v0.pnr` (first P&R) | replaced | By `20261015-221946-0a0ab20b.mcu7t5v0.pnr`, the #485 Metal4 supply-strap repair's re-route; item 1 supersedes that one in turn. |
| `20261009-131918-bf22e71c` , `20261016-173027-b36376fe` , `20261016-201820-0d4bba91` , `20261016-231433-2f9469f7` (`.sta_postroute_spef`) | replaced | Each is a **REJECTED** run at the annotation gate; the claim's accepted receipts are `20261104-195336-b4950aa2` and `20261104-212437-9cde5a64`, both already under `f6eeac7` and the two `signoff/README.md` item 5 cites. |
| `20261015-230646-1dbc6282.mcu7t5v0.cell_drc` | not re-qualified | It classifies the markers of the `0a0ab20b` P&R DRC report that item 1 supersedes; the driver hardcodes that report and a `c6d73a3` PDK path. Its subjects (`endcap`, `filltie`, `fill_1`, `fill_2`) are not the cell `f6eeac7` changed (`__clkbuf_1`, tranche 2 above), and the item-1 DRC report gives the per-cell marker attribution directly. The tap-distance family the 0.9.0 deck raised on the committed macro (#754) was cleared by the #1305 re-route: 0 markers, so there is nothing left to classify under this deck. |
| `20261016-182101-819b15b3.mcu7t5v0.no_net_prover` | re-qualified | In the same job: record `20261208-195220-4fb91900.mcu7t5v0.no_net_prover`, verdict and Liberty hashes unchanged (section below). It reads only Liberty, so it rides the deck the job carries. |

### Item 5 -- the parasitics records under `c6d73a3`

The extraction claim (issue #17 scope item 1) has nine later records under
`f6eeac7`, the current tip being `20261121-133413-c352cac`; every `c6d73a3`
record below was taken on an extraction that chain replaced.

| record | disposition | reason |
|---|---|---|
| `20260805-102856-1118e9a` , `20260805-122607-e8017f2` , `20260806-140411-968d138` , `20260806-193910-68ad582` , `20260806-230838-56be937` , `20260816-174824-539f5d9` , `20260817-153913-2494bd0` (extractions) | replaced | Earlier receipts of the extraction claim; `20260817-204449-076d545` and everything after it are under `f6eeac7`. |
| `20260805-extracted-core-mc` , `20260805-extracted-core-smoke` , `20260805-remediation-dc` , `20260806-adc-block-comparator-smoke` | not re-qualified | Bring-up and smoke receipts for the #89-era extracted-core testbenches on the August extractions; they are `klt sim` runs, not OpenROAD, and their standing claims are carried by the `sim/` records of the experiments themselves (the #593-#595 groups). |
| `20260806-adc-block-comparator-input-float` , `20260806-power-cmp-anomaly` , `20260806-power-cmp-metastability` | not re-qualified | Root-cause and diagnostic records ("no spec-line claim" in their own words) of anomalies on the August extractions; each names its input extraction. |
| `20260806-parasitic-topology` , `20260806-parasitic-topology-inpath` , `20260806-adc-block-resistor-markers-pass` | not re-qualified | Structural proofs about `klt extract --parasitics` at specific klt pins (`0.2.0`; `875eac3`), filed into klayout-tools#338 / #593 / #555; they are about the tool at that pin, not about the PDK revision, so a re-pin re-states none of them. |
| `20260805-layout-pin-dc` | replaced | The input-pin DC check on `ADC_TOP` exists under `f6eeac7` as `20261202-092208-1102256` (PASS). |

## Re-qualified on the heavy fleet (issue #754): P&R, LVS, baseline STA and the no-net proof under `f6eeac7`

**Re-qualified 2026-12-08**, nothing on a dispatch worker. Two `repo-script`
jobs ran the four flows of `flows-754.json` through
`design/sar-logic/flow/fleet/run_flows.py` on the heavy image
(`ami-08688417b66e0c74d`, built 2026-11-11, `pin_digest 82dfbbbf638f…`:
klt 0.9.0 at `5dbbad05ff42`, OpenROAD `26Q4-1310-g98c6045c72`, KLayout
0.30.13, Yosys 0.68+), each from a tarball cut at one commit with the
worker's gf180mcuD install pruned to the one library the flows read
(`klt pdk find` on the deck: open_pdks `f6eeac7`, `compatibility: match`).

| job | instance | commit | outcome |
|---|---|---|---|
| `rs-20261208T193712Z-d613a825-s00` | `m6i.4xlarge`, 93 s | `d613a825` | LVS stopped at a tooling error; the other three flows minted records, discarded with the job |
| `rs-20261208T194806Z-4fb91900-s00` | `m7i.4xlarge`, 98 s | `4fb91900` | **all four flows to a record** -- the records below |

The first job's LVS failure was the image's klt, not the design: klt 0.9.0's
`gf180mcu` reference table refuses the PDK standard cells' 5 V device
wrappers `nfet_05v0` / `pfet_05v0` as unknown devices ("pass
`reference.device_map` to map it explicitly" -- its own remedy). klt has
resolved them itself since klayout-tools#9070 (`e2192cbe1`, first in
v0.10.0), which the image predates, so no new klayout-tools issue was filed.
`layout/lvs/run_sar_ctrl_lvs.py` now states the binding in every request
(`REFERENCE_DEVICE_MAP`, recorded in the record) and the second job passed.

### The records

| flow | record | supersedes | verdict |
|---|---|---|---|
| P&R | `20261208-195221-4fb91900.mcu7t5v0.pnr` | `20261015-221946-0a0ab20b.mcu7t5v0.pnr` | `status: ok`, `stage_reached: route`, 0 route / 0 antenna violations; **fits** the reserved core box (7999.4 µm²); DRC 391 markers (below) |
| LVS | `layout/lvs/sar_ctrl/records/20261208-195154-4fb91900` | `20261015-222058-0a0ab20b` | committed GDS **`match`** against its transistor-level golden (1852 devices / 961 nets / 73 pins matched, one `VDD` and one `VSS` pin net); gate-level `match`, `power_connectivity: match`; every negative control detected; the klayout-tools#1063 caveat stated |
| baseline STA | `20261208-195212-4fb91900.mcu7t5v0.sta_postroute` | `20260915-093934-7ab8971.mcu7t5v0.sta_postroute` | **PASS** -- setup and hold met at all five 3.3 V corners, no SPEF |
| no-net proof | `20261208-195220-4fb91900.mcu7t5v0.no_net_prover` | `20261016-182101-819b15b3.mcu7t5v0.no_net_prover` | exempt set equals {`clkload0/Z`, `clkload1/ZN`} at all five corners |

Each record names `f6eeac7`, its `Supersedes` target and the fleet job
(`Executed via`). The job's own provenance -- image, tool versions, per-flow
exit code and files, the committed trio's hashes beside the regenerated
one's -- is
`design/sar-logic/flow/sar_ctrl/reports/rs-20261208T194806Z-4fb91900-s00.fleet.json`.

### Old vs new

Four things moved together in every row below, so no digit is attributed to
the PDK alone: **open_pdks** `c6d73a3` → `f6eeac7`; **OpenROAD**
`26Q3-1510-g6cb3f2b704` → `26Q4-1310-g98c6045c72`; **klt** 0.7.1.dev531
(LVS, P&R) / 0.4.0 (STA) → 0.9.0, with KLayout 0.30.12 → 0.30.13 (klt 0.9.0
still expects 0.30.12; the reports carry `klayout_version_mismatch: true`);
and, for P&R only, **the reserved footprint** (`layout/adc-top/area.json`,
`91b296ad` / DR-0050: `sar_logic_reserved` 8646.028 → 8679.198 µm², the
floorplan box 199.210 → 199.985 × 40 µm), a design input. What the re-pin did
*not* move: the `gf180mcu_fd_sc_mcu7t5v0` Liberty is byte-identical at all
five 3.3 V corners (the no-net record's sha256 column is unchanged from its
predecessor; the P&R and STA `tt_025C_3v30` deck hash is `f9dee07c…` in both
P&R records).

**P&R** (same synthesized netlist `69d5e68d…`, same seed, the same 188
logical cells in the as-built Verilog):

| metric | `0a0ab20b` (committed macro) | `4fb91900` | read |
|---|---|---|---|
| status / stage | ok / route | ok / route | unchanged |
| die / core area (µm²) | 7968.4 / 7792.96 | 7999.4 / 7836.86 | the wider reserved box; still exactly the box targeted |
| utilization (%) | 67.7183 | 67.3389 | same cells in a wider box |
| wirelength (µm) | 7285 | 6880 | −5.6 % |
| components / fillers | 460 / 246 | 455 / 241 | filler fragmentation of the new placement |
| route DRC / antenna | 0 / 0 | 0 / 0 | unchanged |
| nominal slack (ns) / Fmax (MHz) | 59.3335 / 315.801 | 59.4046 / 323.064 | informational, no SDC claim (DR-0008 / DR-0003's 62.5 ns met by both) |
| 15-corner worst setup / hold (ns) | 41.0121 / 0.51978 | 41.2714 / 0.49746 | both corners `ss_125C_1v62` / `ff_n40C_5v50`; no corner negative in either |
| estimated power (mW) | 0.3018 | 0.2793 | −7.5 %; `power_basis.activity_source: engine_default` |
| `klt drc --deck gf180mcu` | 208 = `nplus.space.pcomp.1` 104 + `pplus.enclosing.comp.1` 104 (all on `endcap`; klt 0.7.1 deck `9babf6fd…`) | 391 = `comp.tap_distance.nwell.mv.1` 196 + `comp.tap_distance.psub.mv.1` 195 (logical std cells; klt 0.9.0 deck `cf44de63…`) | **different rule families under different decks -- not a like-for-like delta.** The committed GDS under the 0.9.0 deck gives **365** (183 + 182; the job's own baseline, `…-s00.committed_drc.json`), so the re-route neither introduced nor cleared the family. Filed as #1305. |

No stated tolerance is crossed: the P&R record's timing is informational and
the only claim, "fits the reserved box at `route` with 0 route violations",
holds.

**The regenerated macro is not the committed one.** `pnr_sar_ctrl.py` writes
`sar_ctrl.{def,gds,v}` in place, so the job ran it last and collected the
trio under `build/requal/tree/` without copying it back; the committed
`layout/adc-top/sar_ctrl/` is byte-identical to before this issue.

| file | committed (`a90cb5ba`) | regenerated |
|---|---|---|
| `sar_ctrl.def` | `96c8e30acde436cbcbf6f700f057f3eba68983b16acce69611ccc970cd87e53f` | `2bcf9d6ec4c0205fcdc95cad30f82870d204d47a78f0542a9a39befb14691859` |
| `sar_ctrl.gds` | `b261719520ff0c769bd76c0851718ee4269e2ca27834dd263d4b0ebed205081a` | `e225bf81786d0e259c467819de3c070c32c29ce1652146a90c7d69f0a01299e4` |
| `sar_ctrl.v` | `6d32ab0ed1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b` | `e2fa406da2bf5c3d1e888dc9281bcf75b558717ed5b583eb790c26057f9d2016` |

The regeneration is deterministic under the image's toolchain: the two jobs
above, on different instance types, produced the same three hashes. Filed as
#1304 (adopt the re-route and re-take what the GDS hash binds, or pin the
committed trio as the shipped layout) -- a `spec/` decision, not made here.

**Baseline STA** (five corners, the committed DEF, no SPEF):

| corner | setup slack (ns) | hold slack (ns) | Fmax (MHz) | est. power (mW) `7ab8971` → `4fb91900` |
|---|---|---|---|---|
| `tt_025C_3v30` | +59.4791 | +1.1464 | 331.02 | 0.2787 → 0.2634 (−5.5 %) |
| `ss_125C_3v00` | +56.3650 | +2.3195 | 163.00 | 0.2360 → 0.2233 (−5.4 %) |
| `ff_n40C_3v60` | +60.7878 | +0.6512 | 584.03 | 0.3310 → 0.3122 (−5.7 %) |
| `ss_n40C_3v00` | +58.1701 | +1.6311 | 230.95 | 0.2260 → 0.2143 (−5.2 %) |
| `ff_125C_3v60` | +60.0932 | +0.9096 | 415.49 | 0.3476 → 0.3271 (−5.9 %) |

Setup slack, hold slack, TNS, violation counts, Fmax, clock skew and the
wire-load fields are identical to the last digit at every corner; only the
estimated power moved. The superseded record timed the **pre-#485** DEF (its
`input.content_hash` `1d88b614…`; the committed DEF, `96c8e30a…`, gained the
Metal4 supply straps at `a90cb5ba`), so this is also the first no-SPEF
post-route STA on the committed geometry: the straps are special nets and
moved no signal number. DR-0003's 62.5 ns period is met with ≥ 56 ns of setup
margin at every corner; the power estimate is the engine's own and carries no
tolerance in the spec.

**LVS** (the committed GDS `b2617195…`, unchanged): verdict `match` on both
sides; device / net / pin counts 1852 / 961 / 73 matched, as before; the
transistor-level extraction `sar_ctrl.extract.spice` is **byte-identical** to
the superseded run's (`0c83d8dd…`) despite the #1063 non-guarantee, and so is
the gate-level `gatelevel.extract.spice` (`6edcfa35…`, the manifest pin). The
golden `sar_ctrl.golden.spice` moved (`5c9d37c2…` → `3159caeb…`) because the
verbatim PDK cell subckts it embeds did (`fc988966…` → `0e126c5e…`); with the
same 1852 devices on both sides, the cell-internal change left the topology
intact. The negative controls all still fire, with klt 0.9.0 counting fewer
entries than 0.7.1 did: no-strap `mismatch` 3156 → 2653 entries
(`device.unmatched` 2274 → 2002), `negctrl_width` 271 → 99
(`device.property` 215 → 43, `topology` 51 → 51), `negctrl_wire` 7 → 7.
Same detection, different accounting; no tolerance is stated for either.

**No-net proof**: the record differs from its predecessor only in its
`Supersedes` and `Executed via` lines -- same verdict, same per-corner table,
same five Liberty hashes.

### `signoff/` re-pinned

`python3 signoff/run_signoff.py --regen` under the pinned klt
(`0.7.1.dev1744+g44cc42323184`, a throwaway venv): record
`signoff/records/20261208-195919-10c46c87.md`, **19/22 met, 1 not
applicable, no row moved**. `4.digital` and the LVS part of `11.digital` cite
the `4fb91900` gate-level LVS report (same `content_hash`, the extracted
netlist is byte-identical). `3.digital` cites the committed GDS's own DRC
under the 0.9.0 deck (365) rather than the re-route's (391): the committed
GDS is the stream item 2 pins, and `--regen` refuses an item-2 envelope whose
DRC citation read another stream. The P&R part of `11.digital` stays on the
`0a0ab20b` response, the run that produced the committed GDS. The row's
coverage disclosure (6 rule-free drawn layers, 54 inapplicable rules, 210
unmodeled DRM rules, 19-chapter scope) is quoted in that record.

## Re-routed and re-qualified for latch-up on the heavy fleet (issue #1305): 0 deck violations, `3.digital` to `met`

**Re-qualified 2026-12-08**, nothing on a dispatch worker except the two
flows named as such below. The section above left the committed macro at 365
`comp.tap_distance.*.mv.1` markers under klt 0.9.0's deck: the P&R request
named no tap pitch and took klt's built-in one, ORFS's 100 um, against a
foundry reach of 15 um (DRM DF.13 / DF.14, 5 V / 6 V devices). The request now
sets `power.tapcell.distance_um` to 15, and the macro was re-routed through
`fleet/run_flows.py` on the same heavy image as #754
(`ami-08688417b66e0c74d`: klt 0.9.0 at `5dbbad05ff42`, OpenROAD
`26Q4-1310-g98c6045c72`, KLayout 0.30.13; open_pdks `f6eeac7`, `compatibility:
match`). **The re-routed trio is committed** -- DEF `7887ab64…`, GDS
`6463fa6b…`, Verilog `acea9f25…` -- and every flow a new GDS hash binds was
re-taken on it.

| job | flows (`--flows`) | instance | commit | outcome |
|---|---|---|---|---|
| `rs-20261208T205314Z-59c91328-s00` | `flows-1305.json` | `m7i.4xlarge`, 133 s | `59c91328` | all five flows to a record; **discarded**: the P&R record read the placed tap count as `none` (klt 0.9.0 reports a count, the renderer read the later `{master: count}` map), fixed in `7c1e260f`. Same three layout hashes as the kept job. |
| `rs-20261208T210336Z-7c1e260f-s00` | `flows-1305.json` | `m7i.4xlarge`, 141 s | `7c1e260f` | **all five flows to a record -- the records below** |
| `rs-20261208T211833Z-6772bace-s00` | `flows-1305-sdf.json` | `c7i.8xlarge`, 58 s | `6772bace` | SDF minted; **discarded**: the no-net proof exited 2 on the previous route's pinned exempt set, the reader probe compared against klt's capped sample, and the gate replay found no Icarus on the image. Fixed in `f0fd954e`. |
| `rs-20261208T212907Z-f0fd954e-s00` | `flows-1305-sdf.json` | `c7i.8xlarge`, 53 s | `f0fd954e` | no-net proof, SDF and reader probe to a record; the gate replay did not run (no Icarus on the heavy image) and ran on the dispatch host instead |

Two things the first P&R job exposed that were not the design's:

- **The #754 tarball shipped no KLayout layer map.** `stage.py` pruned the
  deck to the library's views and `libs.tech/ngspice`; the DEF->GDS merge
  found no `libs.tech/klayout/tech/gf180mcu.map` and wrote the routing on
  KLayout's sequential default layer numbers. The #754 re-route's GDS carried
  its metal on `5/0`, `6/0`, ... , `klt drc` checked none of it (17 layers in
  the stream without a rule, against the committed macro's 6), and the P&R
  response warned that its own DRC was unreliable. The tarball now ships the
  667-byte map; this re-route merges with `layer_map.resolution: family`, as
  the `0a0ab20b` macro did, and its 365 -> 0 is a deck verdict on the whole
  stream.
- **klt 0.9.0's `functional-verification` takes no `--pdk-root`**, which
  `run_functional_gate.py` pins, and the heavy image carries no Icarus. The
  replay runs under released klt 0.10.0 with cocotb on the dispatch host's
  Icarus 13.0, the build the superseded replay and the RTL replay used.

### The records

| flow | record | supersedes | verdict |
|---|---|---|---|
| P&R | `20261208-210523-7c1e260f.mcu7t5v0.pnr` | `20261208-195221-4fb91900.mcu7t5v0.pnr` | `status: ok`, `stage_reached: route`, 0 route / 0 antenna violations; **fits** the reserved core box; `klt drc --deck gf180mcu` **clean, 0 violations** (`comp.tap_distance.nwell.mv.1` 0, `comp.tap_distance.psub.mv.1` 0, both in `coverage.checked`); `klt tap-distance` on the same GDS: n-well max 7.0365 um, p-substrate max 7.0070 um against 15 |
| LVS | `layout/lvs/sar_ctrl/records/20261208-210607-7c1e260f` | `20261208-195154-4fb91900` | **`match`** (1846 devices / 961 nets / 73 pins), gate-level `match`, `power_connectivity: match`; every negative control detected |
| baseline STA | `20261208-210627-7c1e260f.mcu7t5v0.sta_postroute` | `20261208-195212-4fb91900.mcu7t5v0.sta_postroute` | **PASS** at all five corners, no SPEF |
| multi-corner STA | `20261208-210631-7c1e260f.mcu7t5v0.sta_postroute_multicorner` | `20261027-011416-812549af.mcu7t5v0.sta_postroute_multicorner` | **PASS**, every corner `constrained` |
| SPEF STA | `20261208-210641-7c1e260f.mcu7t5v0.sta_postroute_spef` | `20261104-212437-9cde5a64.mcu7t5v0.sta_postroute_spef` | **ACCEPTED** 5/5 under the pinned klt 0.8.0 (a per-flow venv on the job), every control rejected for its own defect; bound by the driver to the job's own baseline (`--baseline-rid`) and P&R DRC report (`--drc-report`) |
| no-net proof | `20261208-213102-f0fd954e.mcu7t5v0.no_net_prover` | `20261208-195220-4fb91900.mcu7t5v0.no_net_prover` | exempt set {`clkload0/ZN`, `clkload1/ZN`, `clkload2/ZN`} at all five corners, 189 outputs examined |
| SDF | `20261208-213102-f0fd954e.mcu7t5v0.sta_sdf` | `20261123-084121-ef8cc306.mcu7t5v0.sta_sdf` | **PASS**: five SDFs from the re-route's qualified SPEF, every corner annotated, hash-pinned |
| SDF gate replay | `design/sar-logic/tb/reports/20261208-213541-55b4d70e` | `20261123-084213-2e9fed0e` | **PASS** 4/4 at all five corners, SDF-annotated, clean tree; klt 0.10.0, Icarus 13.0, **dispatch host** |
| ERC | `layout/erc/sar_ctrl/reports/20261208-211853-6772bace/` | `20261017-193247-9869b69` | `erc_status: clean`, 0 findings, `erc.missing_tie` checked; pinned klt `0.5.0+g67d617f899c7`, **dispatch host** |

The multi-corner and `--spef` modes and `sdf_sar_ctrl.py` write no
`Supersedes` line; the table is that line for them. Each fleet record names
its job under `Executed via`; the jobs' own `fleet.json` files are committed
beside the reports as `rs-<job>.fleet.json`.

### Old vs new

One design input moved and nothing else: the tap pitch. The netlist is the
same `69d5e68d…`, the seed the same, the image the same as the #754 job, the
open_pdks pin the same; the Liberty is byte-identical at all five corners.
What the re-route did to the macro, against the #754 re-route (the uncommitted
`4fb91900` trio, routed identically but at 100 um and merged without the layer
map):

| metric | `4fb91900` (100 um pitch) | `210523-7c1e260f` (15 um) | read |
|---|---|---|---|
| `filltie` placed / components | 6 / 455 | 78 / 531 | the pitch: about 8 tap columns across the 200 um die |
| die / core area (um^2) | 7999.4 / 7836.86 | 7999.4 / 7836.86 | the same reserved box; still exactly the box targeted |
| utilization (%) | 67.3389 | 71.2605 | +3.9 points, all of it tap cells |
| wirelength (um) | 6880 | 7611 | +10.6 %, the placement moved around the tap columns |
| route DRC / antenna | 0 / 0 | 0 / 0 | unchanged |
| nominal slack (ns) / Fmax (MHz) | 59.4046 / 323.064 | 59.426 / 325.31 | informational, no SDC claim (DR-0003's 62.5 ns met by both) |
| 15-corner worst setup / hold (ns) | 41.2714 / 0.49746 | 40.818 / 0.50481 | no corner negative in either |
| estimated power (mW) | 0.2793 | 0.2745 | -1.7 %; `power_basis.activity_source: engine_default` |
| `klt drc --deck gf180mcu` | 391 (196 + 195), routing unchecked (no layer map) | **0**; 16 layers checked incl. every routing layer | **the claim of this section** |
| `klt tap-distance` (n-well / p-substrate max, um) | not measured | 7.04 / 7.01 against 15 | a control run of the same two commands (klt 0.9.0) on the superseded committed GDS `b2617195`, on the dispatch host and not a committed report, measures 49.54 / 49.53 and fails both |

**The deck's coverage moved with the stream, and not because a rule got
stricter.** 72 rules checked and 54 inapplicable on the committed macro, 64
and 62 on this one: the eight that moved are Metal5 and Via4 rules, which the
superseded merge drew and this one does not (`layers_checked` 18 to 16). The
210 unmodelled foundry rules, the 19 DRM chapters in scope and the 6 rule-free
drawn layers are unchanged, and are disclosed in
`signoff/records/20261208-214429-eac08ee0.md`.

**The no-SPEF baseline barely moved.** At all five corners the per-corner
slack, TNS, violation counts and Fmax are identical to the last digit to the
`4fb91900` baseline (which timed the superseded committed DEF): without a
SPEF, `klt sta` times Liberty arcs and pin capacitance only, and the re-route
kept every timed path's cells. The clock skew moved (for example 0.0030 ->
0.0050 ns at `tt_025C_3v30`; the clock tree's cells changed, below) and so
did the estimated power, by -1.4 % to -1.6 % per corner.

**SPEF-annotated timing** (re-route receipt `210641-7c1e260f` against the
November receipt `9cde5a64` on the superseded geometry):

| corner | setup slack (ns) | hold slack (ns) | delta setup vs. no SPEF (ns) | `9cde5a64` setup / hold |
|---|---|---|---|---|
| `tt_025C_3v30` | +59.0830 | +1.2593 | -0.3961 | +59.1114 / +1.2665 |
| `ss_125C_3v00` | +55.6262 | +2.5299 | -0.7388 | +55.6796 / +2.5436 |
| `ff_n40C_3v60` | +60.5367 | +0.7206 | -0.2511 | +60.5632 / +0.7250 |
| `ss_n40C_3v00` | +57.6219 | +1.7863 | -0.5482 | +57.6609 / +1.7964 |
| `ff_125C_3v60` | +59.7520 | +1.0061 | -0.3412 | +59.7972 / +1.0120 |

Wire capacitance now costs 0.25 to 0.74 ns of setup slack per corner (0.22 to
0.69 before): the longer wires of a denser placement. Every corner is still
met with ≥ 55 ns of margin at the ratified 62.5 ns. The receipt keeps the
extraction-model limits of its predecessors (lumped star, no wire resistance,
ideal clock, one nominal extraction). The eleven aliased timed nets are the
same nets with the same drivers and loads, each carrying its extracted
parasitics; the per-net reconciliation is in `layout/adc-top/sar_ctrl/README.md`,
now from a driver-produced reader probe (`spef_reader_probe.py`) instead of a
hand-written session. The DR-0040 exemptions moved from two to three: CTS
left a third dummy load floating (`clkload2`), all on no net.

**LVS** (the re-routed GDS): verdict `match` on both sides; 1846 / 961 / 73
matched. The transistor-level extraction is new (the GDS is), the golden moved
with it, and the gate-level reference is the re-routed `sar_ctrl.v`
(`acea9f25…`). The negative controls all still fire: no-strap `mismatch` 2501
entries (`device.unmatched` 1888), `negctrl_width` 99, `negctrl_wire` 7. The
device count is 1852 -> 1846 because CTS chose different cells for the new
placement: the golden's instance table moved from 188 to 189 instances
(`buf_4` 6 -> 5, `clkinv_1` 25 -> 26, and `clkinv_2` as a new dummy load).
Tap and filler cells are not instances of the golden, so 72 more `filltie`
cells do not enter the count; both sides agree at 1846, which is what `match`
asserts.

### `signoff/` re-pinned

`python3 signoff/run_signoff.py --regen` under the pinned klt
(`0.7.1.dev1744+g44cc42323184`, a throwaway venv): record
`signoff/records/20261208-214429-eac08ee0.md`, **20/22 met, 1 not
applicable**. **`3.digital` moves `unmet` / `check_failed` -> `met`** on the
P&R run's own clean DRC report. `2.digital` re-mints over the new GDS;
`4.digital` and `11.digital`'s LVS part cite the new LVS report; `5.digital`
cites the new multi-corner response; `7.digital` cites the new SDF replay;
`11.digital` cites the new ERC report and the P&R response that produced the
committed GDS. No other row moved. The row's coverage disclosure (6 rule-free
drawn layers, 62 inapplicable rules, 210 unmodelled DRM rules, 19-chapter
scope) is quoted in that record, with what a clean run of a curated deck does
and does not say.

What remains open after this section: the macro is clean against klt's
curated deck, not a foundry deck (210 rules unmodelled); the analog block's
own item-3 envelope reads the same deck. #1304 (adopt the `f6eeac7` re-route
or pin the committed trio) is answered for the digital macro by the route
this section commits; its `spec/` decision is not made here.

### Erratum (issue #1304): the committed `sar_ctrl.v` hash in the #754 table

The "committed (`a90cb5ba`)" row for `sar_ctrl.v` in the table under
"Re-qualified on the heavy fleet (issue #754)" → "The regenerated macro is
not the committed one" reads
`6d32ab0ed1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b` (61
characters, a truncation of the digest). The SHA-256 of
`layout/adc-top/sar_ctrl/sar_ctrl.v` at `a90cb5ba` — the `0a0ab20b` route,
in the tree until the #1305 re-route (`6772bace`) — is
`6d32ab0ed1cd1ccb4b1d2c953060afbe3e5947bf634398661c2a04423023304b`
(`git show 4c0bd01d^1:layout/adc-top/sar_ctrl/sar_ctrl.v | sha256sum`; also
`routed_trio_sha256.committed` in
`design/sar-logic/flow/sar_ctrl/reports/rs-20261208T194806Z-4fb91900-s00.fleet.json`).
The `.def`, `.gds` and regenerated-column hashes in that table are
unaffected. Nothing else in this record is changed.
