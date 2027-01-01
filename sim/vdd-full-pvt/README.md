# `sim/vdd-full-pvt/` — the ratified rows, re-run against a real `V_DD` pin network

**This directory holds no testbench and mints no records of its own.** It is
the *driver* and the *findings* for issue #393: re-running the decks that own
ratified spec rows against a real external `V_DD` drive network at
[DR-0036](../../spec/decision-records/DR-0036-vdd-decoupling-budget.md)'s
derived budget (`C_dec ≥ 40 nF` at the pin, `Z_vdd ≤ 3 Ω` in the switching
band), over each deck's **own governing PVT grid**, and reading the result
against the **ratified rows**. It is the `V_DD` counterpart of
[`sim/vcm-full-pvt/`](../vcm-full-pvt/README.md) (issue #358, DR-0026) and
follows its method exactly; the records it mints land in each target deck's
own `sim/<deck>/records/` directory.

**DR-0036 is *proposed — requires operator sign-off*.** This campaign grades
the converter against that proposed budget; it does not ratify it, and it
changes no bound, target or manifest check.

## Why this exists

Every ADC-level deck in `sim/` sources its three supply islands from ideal,
zero-impedance DC sources:

```spice
vddt vddt 0 dc {vdd_val}     * track / top-plate switch island
vddd vddd 0 dc {vdd_val}     * CDAC bottom-plate drivers
vddc vddc 0 dc {vdd_val}     * comparator
```

DR-0036 derived a drive requirement for the `V_DD` pin from a measured rail
current (`sim/adc-rail-current/records/20260923-002945-1cefe83.md`: a
34.383980 mA peak against a 39.5421 µA average at `ff_-40c_3.63v`), but no
deck had ever run the converter *behind* such a source — so what the budget
buys, and what missing it costs the ratified rows, was unmeasured
(`sim/characterization-summary.md`'s `Supply` row said so and pointed here).

## The modelling decision: one `V_DD` pin, not three independent islands

This had to be settled before the variant generator was written, because the
wrong choice would still produce self-consistent, plausible-looking PASS
results that nothing downstream would catch.

**Chosen: ONE shared pin network feeding every island.**
[`sim/vdd-drive-impedance/gen_vdd_variant.py`](../vdd-drive-impedance/gen_vdd_variant.py)
replaces the island sources with:

```spice
vddsup  vdd_ext 0       dc {vdd_val}   * ideal supply behind the pin
rvddpin vdd_ext vdd_pin 3              * R ‖ L: the source impedance,
lvddpin vdd_ext vdd_pin 477.46n        *   corner at 1 MHz
cvddpin vdd_pin 0       40n            * the external decoupling at the pin
vddt    vddt    vdd_pin dc 0           * } 0 V ammeters, one per island:
vddd    vddd    vdd_pin dc 0           * } every i(vddX) keeps its name
vddc    vddc    vdd_pin dc 0           * } AND its sign
```

Why:

1. **DR-0036 budgets one pin, off the summed current.** Its step 1 bounds the
   per-conversion charge from the window average of
   `i(vddc)+i(vddd)+i(vddt)`, and its budget is "external decoupling ≥ 40 nF
   at **the** `V_DD` pin". The ratified table carries a single `V_DD`.
2. **The drawn layout has one supply rail.** The extracted `.SUBCKT ADC_TOP`
   exposes a single `vdd` pin
   (`sim/adc-power/testbench/tb_adc_power_extracted.spice`'s header: *"The
   drawn layout has ONE supply rail"*); the three islands are a testbench
   **instrumentation** split — one ammeter per block — not three package pins.
3. **Three independent networks would silently grade against 3× the budget.**
   Patching each island with its own 40 nF / 3 Ω network (the literal
   generalisation of `gen_vcm_variant.py`'s one-line patch) models three
   off-chip pins: 120 nF of total decoupling and three 3 Ω sources in
   parallel (1 Ω effective). It would also **hide the one real coupling a
   shared pin has** — the CDAC drivers' switching sag (`vddd`, 99.75 % of the
   peak) landing on the comparator's supply (`vddc`). The shared network is
   both the faithful choice and the conservative one.

The ammeters are what make the shared node safe for the existing manifests:
each island keeps its instance name, so `sim/adc-power/`'s per-block
`i(vddc)`/`i(vddd)`/`i(vddt)` measurements still resolve, and each keeps its
`+` terminal on the island node exactly as the ideal line it replaces did, so
the sign every `p_*` expression derives on is preserved (issue #395's failure
mode on the `V_cm` generator, designed out here up front;
`sim/tests/test_vdd_variant.py::AmmeterTests` checks it from connectivity).

### The `R ‖ L` corner sits at the 1 MHz conversion rate, not the 16 MHz bit clock

DR-0002 (`V_REF`) and DR-0026 (`V_CM`) apply their settling convention to the
62.5 ns **bit** cycle, so their networks corner at 16 MHz. DR-0036 step 5
applies the same convention to the 1 µs **conversion** period
(`τ_max = 1 µs / ln 2¹¹`, `Z_vdd,max = τ_max / C_dec`), because the `V_DD`
transient happens once per conversion and `C_dec` must be recharged between
conversions. The band where `Z_vdd ≤ 3 Ω` must hold therefore starts at
1 MHz, and the corner is placed there (`L = R / 2π·1 MHz = 477.46 nH`).

That is also the **pessimistic** placement. Above the corner the network is
`R`; below it, the smaller `ωL`. At the recharge frequency
`1/(2π·Z·C_dec) ≈ 1.33 MHz` this network presents ≈ 2.4 Ω — at the budget —
where a 16 MHz corner would present ≈ 0.25 Ω and grade the converter against a
source ~10× stiffer than DR-0036 allows. It also damps the `L`–`C_dec`
resonance (`Q = R·√(C/L)` ≈ 0.87 vs ≈ 3.5). `L` shorts at DC, so the DC
operating point is identical to the ideal arm and the paired delta is the
network's dynamic behaviour alone.

### What the network does NOT model — the result is a statement about the external budget only

- **No package inductance.** This repo has no package model (DR-0036 open
  question 2); DR-0036 step 7 already shows an off-die path cannot supply the
  sub-ns edge through any realistic package.
- **No on-die rail resistance** between the pin and each island (the
  `layout/power/` flow's domain, DR-0036 step 8). Every island sits directly
  on the pin node.
- **No on-die decoupling.** DR-0036 clause 3 requires it; the block as drawn
  has none, so this models the block as drawn.

All three would make the real supply *worse* than this network. A clean
result here therefore says the **external** ≥ 40 nF / ≤ 3 Ω budget is not
what limits the ratified rows — not that the block as integrated is immune to
its supply.

## The decks, and which ratified row each one answers for

The issue enumerated seven testbenches. Reporting against the **ratified
rows** requires one more: `Gain error, systematic` is cited from the
**extracted** `sim/dr0014-sampling/` record, and that deck lives in its own
`testbench-extracted/` directory (with its own manifest, and only two islands
— the extracted core has one `vdd` pin and its generator wires no `vddt`).

| tag | Deck | Ratified row | Grid | Points | Governing record the ideal arm must reproduce |
|---|---|---|---|---|---|
| `dr0014-sampling-extracted` | `sim/dr0014-sampling/testbench-extracted/` | **Gain error, systematic** (≤ 0.5 LSB) | manifest default `tt`/`ss`/`ff` × 3 T × 3 V | 27 | [`20261020-233008-0bf0747`](../dr0014-sampling/records/20261020-233008-0bf0747.md) |
| `dr0014-sampling` | `sim/dr0014-sampling/testbench/` (schematic) | Gain error, systematic | manifest default | 27 | — |
| `adc-inl-dnl-extracted` | `tb_adc_inl_dnl_extracted.spice` | **INL / DNL** (< 1 LSB) | `--corners tt ss ff` × 3 T × 3 V | 27 | [`20261227-230925-d87a7b2`](../adc-inl-dnl/records/20261227-230925-d87a7b2.md) |
| `adc-inl-dnl` | `tb_adc_inl_dnl.spice` (schematic) | INL / DNL | manifest default `cdac` 7 × 3 T × 3 V | 63 | — |
| `adc-power-extracted` | `tb_adc_power_extracted.spice` | **Power @ 1 MS/s** (< 1 mW) | `--corners tt ss ff` × 3 T × 3 V | 27 | [`20261227-221712-77e01c9`](../adc-power/records/20261227-221712-77e01c9.md) (moved here from `20260923-102440-904af96` by issue #1435: the committed deck now hashes to the `20261227-181227-015a77f8` extraction; see *Re-take on the current extraction* below) |
| `adc-power` | `tb_adc_power.spice` (schematic) | Power @ 1 MS/s | `--corners tt ss ff` (load-bearing, #266) | 27 | — |
| `adc-enob-fft-extracted` | `tb_adc_enob_fft_extracted.spice` | **ENOB / SFDR** | `--corners tt ss ff --temps 125` (two-stage, §5) | 9 | [`20260923-111149-904af96`](../adc-enob-fft/records/20260923-111149-904af96.md) |
| `adc-enob-fft` | `tb_adc_enob_fft.spice` (schematic) | ENOB / SFDR | same | 9 | — |

Every grid is the one that deck's own governing record uses; none is narrowed
here. `run_full_pvt.sh`'s preflight refuses to start an extracted row whose
committed deck no longer hashes to the sha256 its governing record pins, and
it reads the ideal arm's `--netlist-provenance` **verbatim** out of that
record, so "the control reproduces the citation" is a comparison of the same
bytes.

`Offset error` is not reachable, for the reason `sim/vcm-full-pvt/` gives: its
row is cited from comparator-only decks with no array, no switching event and
a single ideal comparator supply. The array-level offset term
(`bp_inj_mis_lsb`) lives in `sim/dr0014-sampling/`, which this campaign runs.

## Paired arms — the control is re-taken, not read off an older record

Every deck that was run was run **twice at the same commit (`800bf53`), same
grid, same host**:

- **`ideal`** — the committed deck, unmodified. For a schematic row that is
  the manifest's own default deck; for an extracted row it is the same
  extracted deck passed with `--netlist`, byte-identical to its governing
  record's.
- **`vddnet`** — the same deck with its island sources replaced by the one
  shared pin network above, via `gen_vdd_variant.py --deck`.

### Which pairs were run, and which were deferred

**Run: the four extracted (governing) pairs — eight arms, 27 + 27 + 27 + 9 =
90 grid points per side, all PASS.** **Deferred: the four schematic pairs** (`dr0014-sampling`,
`adc-inl-dnl`, `adc-power`, `adc-enob-fft`). They are wired into
`run_full_pvt.sh` under the identical recipe and need no new code.

Why those four and not the others (the margin-triage precedent of
[`sim/vcm-full-pvt/README.md`](../vcm-full-pvt/README.md), applied):

1. **Every ratified row this campaign can touch is cited from an extracted
   record** (the table above names each one), so the extracted pair is the one
   whose verdict a ratified row rests on. A schematic pair adds a second
   opinion on a row whose citation it is not.
2. **The extracted pairs came back with the V_DD network moving every bounded
   quantity by ≥ 33× less than its remaining margin** (table below), so
   nothing in the extracted result points at the schematic deck as a place the
   network would bite harder. That is an argument for deferral, not a
   measurement of the schematic decks.
3. **Cost.** On this shared host (load average 25–65 on 18 cores while the
   campaign ran) one extracted arm took 2.1–2.9 h wall at 4 concurrent
   `ngspice`; the schematic `adc-inl-dnl` pair alone is 63 points per arm.
   Compute went to the arms that decide a row.

This is a deferral, **not** a claim that the schematic decks are unaffected:
no schematic arm was measured.

`Offset error` and the comparator-only rows are not reachable, for the reason
given above.

## Reproducing this campaign

```bash
./sim/vdd-full-pvt/run_full_pvt.sh                           # every deck, both arms
./sim/vdd-full-pvt/run_full_pvt.sh adc-inl-dnl-extracted     # one deck, both arms
ARMS=vddnet ./sim/vdd-full-pvt/run_full_pvt.sh adc-power     # one deck, one arm
PREFLIGHT_ONLY=1 ./sim/vdd-full-pvt/run_full_pvt.sh          # hash/provenance/generator checks only
```

The preflight writes each selected row's network deck to
`sim/.work/vdd-full-pvt/variants/tb_<tag>_vddnet.spice`, and the network arm
runs that file: the generator is called once per row (#1506;
`sim/tests/test_vdd_full_pvt_preflight_deck.py`).

That path does not depend on `Z_OHM`, `C_DEC_NF` or `CORNER_HZ`, so only one
`run_full_pvt.sh` may be active per checkout. It holds a lock from before
generation until `sim/run_corners.py` exits. A second one, including
`PREFLIGHT_ONLY=1`, exits 2 without generating or running anything.

**Run each arm from its own clean clone.** `sim/run_corners.py` stamps a
dirty tree into the record, and every arm writes into the tracked evidence
tree. The committed records were taken with one `git clone --shared -b
feature/issue-393` per arm, all at `800bf53`, each arm run as
`JOBS=4 ARMS=<arm> ./sim/vdd-full-pvt/run_full_pvt.sh <tag>`, four arms
concurrently (16 `ngspice` processes, the sweep's CPU budget), and the minted
`records/<id>.md`, `corners/<id>/` and `netlist-snapshots/<id>.spice` copied
out afterwards. **The ENOB/SFDR pair needs `TIMEOUT=14400`**: its first
attempt at the script's default 3600 s per-point timeout lost 8 of 9 points
per arm to `ngspice timed out after 3600s` on this contended host, so it was
re-run (`TIMEOUT=14400 JOBS=9`, one clean clone per arm) and only that second
pair is committed. The first attempt's two partial records were not kept: 1 of
9 points each, they measured the host, not the converter (the one point each
that did complete, `ff_125c_3.63v`, agreed with the committed pair).

Then difference each pair (`--manifest` only for the deck whose manifest is
not `sim/<slug>/testbench/tb.json`):

```bash
python3 sim/vdd-full-pvt/compare_vdd.py --experiment adc-inl-dnl \
    --ideal sim/adc-inl-dnl/records/20261007-044826-800bf53.md \
    --vddnet sim/adc-inl-dnl/records/20261007-044830-800bf53.md
python3 sim/vdd-full-pvt/compare_vdd.py --experiment dr0014-sampling \
    --manifest sim/dr0014-sampling/testbench-extracted/tb.json \
    --ideal sim/dr0014-sampling/records/20261007-071907-800bf53.md \
    --vddnet sim/dr0014-sampling/records/20261007-072143-800bf53.md
python3 sim/vdd-full-pvt/compare_vdd.py --experiment adc-power \
    --ideal sim/adc-power/records/20261007-072338-800bf53.md \
    --vddnet sim/adc-power/records/20261007-072514-800bf53.md
python3 sim/vdd-full-pvt/compare_vdd.py --experiment adc-enob-fft \
    --ideal sim/adc-enob-fft/records/20261007-072654-800bf53.md \
    --vddnet sim/adc-enob-fft/records/20261007-072721-800bf53.md
```

`compare_vdd.py` is `sim/vcm-full-pvt/compare_vcm.py`'s arithmetic, imported
rather than copied (that script's `compare()` gained label and manifest
keyword arguments whose defaults reproduce its own output byte-for-byte —
checked against both committed #358 pairs). It creates no numbers beyond the
subtraction. The ENOB/SFDR rows are not `meas` scalars, so they are compared
with that deck's own post-processor over both arms' raw logs:

```bash
python3 sim/adc-enob-fft/testbench/analyze_fft.py \
    sim/adc-enob-fft/corners/<id>/ --markdown --sigma-extra-lsb 0.0488
```

### Why this ran on the dispatch host and not the batch fleet

`klt sim --backend batch` takes a `klt sim` *request* and composes its own
per-corner decks; this repo's evidence is minted by `sim/run_corners.py` from
decks it composes itself, and the ideal arms exist precisely to reproduce
records that harness minted. A request-based re-expression would mint a
different artifact. That tool gap is filed generically as
[klayout-tools#2804](https://github.com/2AMLogic/klayout-tools/issues/2804)
(a corrected re-filing of #2464).

## Re-take on the current extraction (issue #1435, part of #886)

*Measured 2026-12-27. The findings above are the September campaign on the
`20260923-094816-904af96` extraction and stand as history; this section is the
same pair on the deck as it stands.* Between #381 and this pass the committed
extracted decks were regenerated several times (`layout/adc-top/README.md`,
"What this made stale") and nothing was re-simulated. Issue #1435 re-ran the
Power pair on `tb_adc_power_extracted.spice` sha256 `1e9ab821…` (extraction
`20261227-181227-015a77f8`: 1392 devices, 3520 R + 156 C, against the
September deck's 1320 / 3232 / 156). Both arms: same commit `77e01c9`,
`--corners tt ss ff`, 27/27 PASS, Spot batch fleet via
`sim/run_corners.py --submit-only` / `--collect` (the fleet was over its vCPU
budget; the blocking path's 600 s launch wait expired on the first attempt and
one single-corner `--no-write` probe, both withdrawn and re-queued — no local
grid). `run_full_pvt.sh`'s `adc-power-extracted` row now pins the new governing
record, so its preflight passes on the committed deck again.

| arm | new record | supersedes | fleet jobs | wall |
|---|---|---|---|---|
| ideal | [`20261227-221712-77e01c9`](../adc-power/records/20261227-221712-77e01c9.md) (clean) | `20260923-102440-904af96` (governing Power) | `klt-sim-e354a3f55767` / `klt-sim-29513d388b50` / `klt-sim-ee0aa5edf0f2` | 361.72 s |
| V_DD network | [`20261227-223639-77e01c9`](../adc-power/records/20261227-223639-77e01c9.md) | `20261007-072514-800bf53` | `klt-sim-eee77a2a932e` / `klt-sim-bc3996dc8728` / `klt-sim-dc6ea4e7d609` | 831.57 s |

The network record's git line reads `(dirty)`: the ideal arm's own record and
artifact manifest sat **untracked** in the worktree when it was submitted
(collected four minutes earlier). No tracked file differed from `77e01c9`; its
netlist (`5935884…`) and manifest sha256 are pinned in the record.

**Attribution.** The September baselines ran locally on ngspice-46 / open_pdks
`c6d73a35`; this pair ran on the fleet's ngspice-47 / open_pdks `f6eeac7`.
Every before/after number below mixes layout, engine and PDK changes and is
not attributable to layout alone — unlike the September pair, whose delta
carried the network and nothing else. The same-commit paired difference
shares commit, engine and PDK pins and differs in the netlist only by the
network, but it is one run per arm, and at `tt_-40c_3.63v` the two arms ran on
different worker types (`c7i.4xlarge` ideal, `c6i.4xlarge` network). For the
threshold-sensitive mid-scale window it therefore cannot, on its own, separate
a supply response from run or worker sensitivity.

**Before/after, each arm against its own September record** (per-window worst
`p_total`, µW; full tables in `sim/extracted-delta-summary.md` §4.15):

| window | ideal: `…072338` → `…221712` | network: `…072514` → `…223639` |
|---|---|---|
| f000 | 196.399 → 198.322 (`ff_125c_3.63v`) +0.98 % | 196.392 → 198.319 (same) +0.98 % |
| f025 | 211.437 → 212.815 (`ff_125c_3.63v`) +0.65 % | 211.417 → 212.748 (same) +0.63 % |
| **f050** | **218.627 (`ff_125c_3.63v`) → 229.476 (`tt_-40c_3.30v`) +4.96 %** | **218.554 (`ff_125c_3.63v`) → 286.672 (`tt_-40c_3.63v`) +31.17 %** |
| f075 | 202.468 → 203.024 (same) +0.27 % | 202.446 → 203.054 (same) +0.30 % |
| f100 | 177.566 → 177.991 (same) +0.24 % | 177.631 → 177.992 (same) +0.20 % |

**Paired same-commit difference** (`compare_vdd.py`): every deterministic
window moves by ≤ 0.78 µW at every corner — September's nil-sensitivity result,
reproduced on the new netlist. The mid-scale window does not:

- `tt_-40c_3.30v` reads `p_cmp_f050_uw` **146.09 µW under the ideal supply and
  146.09 under the network** (September: 94.27 ideal, 94.24 network). That excursion is the
  netlist's, not the network's (§4.15.1).
- `tt_-40c_3.63v` reads **114.58 → 183.16 µW** under the network: a second
  excursion, observed in the network arm only, the largest paired move this
  campaign has recorded on any deck (September Power pair: 2.555 µW). It is 16.8 µW under
  `p_cmp_f050_uw`'s 200 µW manifest ceiling — a bias-sanity check, not a spec
  row — and the remaining margin is 0.25× the move.
- `ff_125c_3.30v` reads **117.34 → 100.35 µW** under the network
  (`p_total` 201.663 → 184.669 µW, −16.994 µW; September ideal: 102.07). It
  does not set either arm's maximum. The next-largest paired `p_total` move is
  −2.720 µW (`tt_125c_3.63v`); every other corner is within 0.839 µW.

**Result.** Worst `p_total` is **229.5 µW ideal / 286.7 µW network** (was
218.6 / 218.6), margins **4.36× / 3.49×** against 1 mW and **2.18× / 1.74×**
against the 500 µW stretch (were 4.57× / 4.57× and 2.29× / 2.29×). Both arms
PASS at 27/27 and `compare_vdd.py` reports no measurement leaving its manifest
bound under the network that the control leaves. The Power row's verdict is
unchanged and its governing citation moves to `20261227-221712-77e01c9`. What
changed is the *reading*: "the external budget is not what limits any ratified
row" still holds for every deterministic term; the mid-scale comparator
current differed between the arms at `tt_-40c_3.63v` (+68.6 µW) and
`ff_125c_3.30v` (−17.0 µW), and whether the network caused either is not
established. None of these observations has been re-run and no open
issue tracks a repeat (#107, closed 2026-08-07, covered an earlier excursion
of this class). No bound, budget or DR-0036 value moves.

## Re-take on the current extraction: the INL / DNL pair (issue #617)

*Measured 2026-12-28.* The October 7 INL / DNL row above ran on the
`20260923-094816-904af96` extraction and is history. Between then and this
pass the deck was re-extracted several times (#381, #837, #1382) and this
pair was not re-simulated; issue #1433 then re-took the governing ideal-`V_cm`
record on the current extraction ([`20261227-230925-d87a7b2`](../adc-inl-dnl/records/20261227-230925-d87a7b2.md),
deck sha256 `0ecb3eec…`, extraction `20261227-181227-015a77f8`), which is
what let this pair's preflight pass at `58677e0c`: `run_full_pvt.sh`'s
`adc-inl-dnl-extracted` row pins that record, whose deck sha256 matched the deck
committed then. (At `58677e0c` `dr0014-sampling-extracted` also passed, pinned to #1436's
`20261227-221925-77e01c9`. From `ae8853bd` it pins the published Gain error
citation, `20261020-233008-0bf0747`, and fails against the same deck. No
extracted row passes after #1458; see below.) Both arms ran from a clean clone of `58677e0c`,
`--corners tt ss ff`, 27/27 PASS, Spot batch fleet (runner klt 0.10.0
`[match]`, ngspice 47, open_pdks `f6eeac7`), no local grid. `58677e0c` is kept
reachable as a merged parent in this repository's history.

**How the committed records were produced.** Not by the wrapper: its blocking
run is the partial attempt described below. Each arm was submitted and then
collected with `run_corners.py`, using the arguments `run_full_pvt.sh`
assembles (`fpvt_arm_args`):

```bash
# network arm only: generate the variant deck first
python3 sim/vdd-drive-impedance/gen_vdd_variant.py \
    --deck sim/adc-inl-dnl/testbench/tb_adc_inl_dnl_extracted.spice \
    --z-ohm 3 --c-dec-nf 40 --corner-hz 1e6 \
    --out sim/.work/vdd-full-pvt/variants/tb_adc-inl-dnl-extracted_vddnet.spice

# DECK: that variant (network arm) or the committed deck (ideal arm).
# PROV / NOTE: the record's own `Netlist provenance` field and its
# `ISSUE #393` / `PAIRED IDEAL-V_DD CONTROL` note, verbatim.
# OLD: 20261007-044830-800bf53 (network) or 20261007-044826-800bf53 (ideal).
python3 sim/run_corners.py adc-inl-dnl --corners tt ss ff --backend batch \
    --netlist "$DECK" --netlist-provenance "$PROV" --note "$NOTE" \
    --timeout 1200 --ngspice-threads 1 \
    --supersedes "$OLD" --submit-only
python3 sim/run_corners.py --collect <submission dir printed by the submit>
```

`--timeout 1200` and `--ngspice-threads 1` are both written into the fleet
request, so they are needed to reproduce the request sha256 each record lists
(the script's own `TIMEOUT` default differs). Its `-j` is host-side only and is
not shown.

**Since these runs, #1458 has re-extracted the deck.** The records here ran deck
sha256 `0ecb3eec…`. After merging `main`, the committed deck differs, so
`PREFLIGHT_ONLY=1` no longer passes for `adc-inl-dnl-extracted`, and "current
extraction" in this section means the one current when measured. To reproduce
these runs, use a checkout of `58677e0c`.

| arm | new record | supersedes | fleet jobs | wall |
|---|---|---|---|---|
| ideal (paired control) | [`20261228-034026-58677e0`](../adc-inl-dnl/records/20261228-034026-58677e0.md) | `20261007-044826-800bf53` (the #393 control) | `klt-sim-53204520170c` / `klt-sim-4dbc18bef7fe` / `klt-sim-c39fa3be52c3` | 603.23 s |
| V_DD network | [`20261228-031735-58677e0`](../adc-inl-dnl/records/20261228-031735-58677e0.md) | `20261007-044830-800bf53` | `klt-sim-11ccc52cd7c3` / `klt-sim-5e166941772a` / `klt-sim-458bfef94a61` | 849.64 s |

**Fleet-infrastructure trail.** The blocking path's 600 s launch window expired
on the 3.63 V member of *both* arms on the first attempt (4 of 6 jobs launched;
`not_launched`), so `run_corners.py` minted two 18/27 `ERROR` records. Those
were never committed (a partial rail is not a grid), and the two orphaned
fleet jobs were cancelled (`klt-sim-1fd4656afd8f`, still pending;
`klt-sim-dfd738510e2a`, which had just launched). Both arms were re-submitted
through the deferred `--submit-only` / `--collect` path (issue #1373) with the
argv the script assembles, captured verbatim from that attempt's record. The
two collects then reserved the *same* record id (`20261228-031735-58677e0`:
one start second, one commit), so the first ideal collect was discarded and
the ideal arm submitted once more for a distinct id. It is worth recording
what that discarded control showed: 27/27 PASS, and it differed from #1433's
governing record in **0 of 2,241 stored measurement cells** (83 × 27), as does
the committed control below.

**Paired same-commit difference** (`compare_vdd.py`, control
`…034026…` → network `…031735…`): the V_DD network moves the governing
linearity figures by less than the printed precision of the row.

| | worst \|INL\| | worst \|DNL\| | at | margin to < 1 LSB |
|---|---|---|---|---|
| ideal control | 0.256979 LSB (`inl_t255_lsb`) | 0.206147 LSB (`dnl_t128_t129_lsb`) | `ss_125c_2.97v` | 3.89× / 4.85× |
| V_DD network | 0.256954 LSB (same) | 0.206152 LSB (same) | `ss_125c_2.97v` | 3.89× / 4.85× |

The largest paired move over all 27 bounded `inl_*`/`dnl_*` measures is
**0.002695 LSB** (`inl_t384_lsb`, `ff_125c_3.63v`), 282× inside its margin;
next `inl_t640_lsb` 0.002405 LSB (342×) and `dnl_t767_t768_lsb` 0.000595 LSB. `gain_err_lsb` moves ≤ 9e-5 LSB and `vref_droop_mv` ≤ 3.4e-5 mV.
`compare_vdd.py` reports **no measurement leaving its manifest bound under the
network that the control leaves**. The October 7 reading — the static-linearity
row is insensitive to the external V_DD budget — holds on this netlist at the
same order (was 0.0018 LSB largest move, 407× tightest).

**Before/after, each arm against its own October 7 record**
(`schematic_vs_extracted.py`, both sides extracted, columns so relabelled;
both October 7 records ran locally on ngspice-46 / open_pdks `c6d73a35`, so
every delta mixes layout, engine and PDK and is reported, not attributed):

| arm | Oct 7 worst \|INL\| → now | Oct 7 worst \|DNL\| → now | largest per-corner move |
|---|---|---|---|
| ideal `…044826` → `…034026…` | 0.517545 → 0.256979 LSB (`inl_t768` → `inl_t255`, `ss_125c_2.97v`) −50.3 % | 0.681240 → 0.206147 LSB (`dnl_t767_t768` → `dnl_t128_t129`, same corner) −69.7 % | `dnl_t767_t768_lsb` 0.681240 → 0.152897 at `ss_125c_2.97v` |
| network `…044830` → `…031735…` | 0.517513 → 0.256954 LSB (same transitions, same corner) −50.4 % | 0.681199 → 0.206152 LSB (same) −69.7 % | `dnl_t767_t768_lsb` 0.681199 → 0.152916 at `ss_125c_2.97v` |

At #1436's reporting tolerance (max(0.001 LSB, 1 % of the larger magnitude)),
25 of the 27 terms moved in each arm (58 of all 83 measurement columns, counting
decision-error, transition-error and droop terms); the per-term tables are in
[`sim/requalification-617-vdd-vcm-switching-fullpvt.md`](../requalification-617-vdd-vcm-switching-fullpvt.md#movement-beyond-the-reporting-tolerance-inl--dnl-october-7--2026-12-28)
and the disposition is open in #1459.

The measures that set the row's worst figures moved *toward* zero by half or
more, and the #1433 ideal re-take found the same direction on its own arm
(−3.69 % / −4.64 % against its immediate predecessor) — the direction is the
current extraction's, not the network's. Not every measure did: 9 of the 27
bounded `inl_*`/`dnl_*` terms moved slightly away from zero in both arms,
largest `inl_t640_lsb` 0.1511 → 0.1786 LSB (+18 %, still 5.6× inside its
1 LSB bound), the other eight by ≤ 0.0044 LSB. `gain_err_lsb` moves ≤ 0.0137
LSB per corner (±60 LSB bound) and `vref_droop_mv` ≤ 0.052 mV (50 mV bound).

**Result.** The INL / DNL row's verdict is unchanged (PASS at 27/27 in both
arms) and its governing citation stays #1433's `20261227-230925-d87a7b2`; the
two records here are excepted against it in
`sim/tools/characterization_citation_exceptions.json` as the paired V_DD-network
arms, the same shape as the #1435 Power pair. No bound, budget or DR-0036
value moves. The ENOB / SFDR extracted pair is **not** re-taken here. #1434 has
since merged a governing record for the deck of that extraction
(`20261228-041442-a70a81e`, deck `d9a196fa…`), but #1458 has changed the deck
again (`4b2d461e…`), so that record cannot be pinned for it. At `e601fefa` all
four extracted rows fail the preflight on a deck mismatch. What the ENOB pair
needs first is listed under "Follow-up" in
[`sim/requalification-617-vdd-vcm-switching-fullpvt.md`](../requalification-617-vdd-vcm-switching-fullpvt.md).

## Provenance

| item | value |
|---|---|
| commit under test | `800bf53` (`feature/issue-393`; every arm ran from a clean clone) |
| network | `Z_vdd = 3 Ω`, `C_dec = 40 nF`, `R ‖ L` corner 1 MHz (`L = 477.46 nH`), one shared pin, three `0 V` island ammeters |
| toolchain | `ngspice-46`; PDK `gf180mcuD @ c6d73a35f524070e85faff4a6a9eef49553ebc2b` (MIM `m4m5`) |
| decks | the four extracted decks named in the table above; each sha256-checked against its governing record by the preflight |
| governing records the ideal arms were checked against | `20260923-095400-904af96` (INL/DNL), `20260923-104443-904af96` (gain error), `20260923-102440-904af96` (power), `20260923-111149-904af96` (ENOB/SFDR) |

## Findings

### Result (extracted, governing netlists; 90 points per side, every point PASS in both arms)

| ratified row (bound) | records (ideal → network) | ideal arm worst | network arm worst | largest single paired move | verdict |
|---|---|---|---|---|---|
| **INL / DNL** (< 1 LSB) | [`…044826`](../adc-inl-dnl/records/20261007-044826-800bf53.md) → [`…044830`](../adc-inl-dnl/records/20261007-044830-800bf53.md) | INL 0.517545, DNL 0.681240 LSB (`ss_125c_2.97v`) | INL 0.517513, DNL 0.681199 LSB (same corner) | 0.0018 LSB across all 27 INL/DNL measures (`inl_t256_lsb`, `tt_27c_3.63v`) | **inside, margin unchanged**; every bound-carrying measure moves by under 1/400 of its margin (tightest 407×, `dnl_t255_t256_lsb`) |
| **Gain error, systematic** (≤ 0.5 LSB) | [`…071907`](../dr0014-sampling/records/20261007-071907-800bf53.md) → [`…072143`](../dr0014-sampling/records/20261007-072143-800bf53.md) | `tp_inj_signal_dep_lsb` 0.0010063 LSB (`ff_-40c_3.63v`) | 0.000834 LSB (same corner; the network arm's worst is `-0.00115` on `tp_inj_mis_l4_lsb`) | 0.000766 LSB (`tp_inj_mis_l0_lsb`) | **inside, ~500× margin on this row's own term**; the five bounded deck checks move by ≤ 0.0068 LSB, ≥ 101× inside their margins |
| **Power @ 1 MS/s** (< 1 mW) | [`…072338`](../adc-power/records/20261007-072338-800bf53.md) → [`…072514`](../adc-power/records/20261007-072514-800bf53.md) | `p_total` 218.627 µW (`ff_125c_3.63v`, f050 window) | 218.554 µW (same) | 2.555 µW (`p_total_f050_uw`, `ff_-40c_3.30v`), 1.2 % of the window | **inside, 4.57× margin against 1 mW, 2.29× against the 500 µW stretch, unchanged**; `p_cmp_f050_uw` (20…200 µW window) 115.459 → 115.388 µW |
| **ENOB / SFDR** (> 9.0 / ≥ 62 dB) | [`…072654`](../adc-enob-fft/records/20261007-072654-800bf53.md) → [`…072721`](../adc-enob-fft/records/20261007-072721-800bf53.md) | ENOB 8.860 bits (`tt_125c_3.63v`), SFDR 60.41 dB (`ff_125c_2.97v`) | **identical** at every one of 9 points, to the 0.01 dB / 0.001 bit printed precision | all 64 output codes identical at all 9 points; three diagnostic residue rows (`decerr_c008/c032/c040_lsb`) move 0.001 LSB | **no change**; rows already FAIL in both arms (ENOB below 9.0 at 2 of 9 points, SFDR below 62 dB at 4 of 9) and stay exactly as they were |

`compare_vdd.py` reported, for all four pairs, **no measurement leaving its
manifest bound under the network that does not already leave it under the
control arm**. No ratified row changed status, no bound or budget was
touched, and nothing here threatens a ratified bound.

### Do the ideal control arms reproduce the cited records?

The criterion was *same PASS/FAIL, same headline figures*:

| row | cited record | control arm vs cited, over every measurement |
|---|---|---|
| INL / DNL | `20260923-095400-904af96` | worst \|Δ\| 2e-5 on any of 83 rows; same worst corners; **reproduces** |
| ENOB / SFDR | `20260923-111149-904af96` | all 75 rows Δ = 0 at every point; **reproduces exactly** |
| Power | `20260923-102440-904af96` | worst \|Δ\| 0.235 µW (`p_total_f075_uw`, 0.12 % of the window); worst figure 218.628 vs 218.627 µW; **reproduces** to the cited precision |
| Gain error | `20260923-104443-904af96` | headline term `tp_inj_signal_dep_lsb` 0.000981002 → 0.0010063 LSB (+2.6 %, 2.5e-5 LSB absolute); worst `samp_span_lsb` move 0.01 LSB in 1831; **same PASS, same worst corner, not bit-identical** |

The two non-exact controls are the reason the pairs are same-commit pairs: the
cited records were taken at `904af96` on a dirty tree (`compare_vdd.py` prints
that), these at `800bf53` clean, on a different host load. Both differences
are two to four orders of magnitude below the effect size the network is
graded on, and the paired difference — which carries the network and nothing
else — is unaffected by them. I have not isolated what the residual
difference is (`ngspice` thread/scheduling versus a harness change between the
two commits); it is stated, not explained.

*2026-10-09, issue #459: since explained, and the hypothesis above was
wrong.* The harness did not change between the two commits, and thread count
does not change results within an environment. The four cited records ran on
the `/home/ubuntu` host family (no ngspice compatibility mode), and these
control arms ran on a `/Users/rwalters` workstation (`hs a` mode); the OS
of each is not recorded and is inferred from those install paths only. So
this was a different host, not a different load. Same-environment repeats
are bit-identical. Every cross-environment pair differs, including the
INL/DNL and power control arms. The gain-error residue was traced to a
different transient timestep path. The INL/DNL and power residues follow the
same cross-environment pattern but were not traced individually. See
[`sim/dr0014-sampling/investigations/20261009-issue-459-gain-error-control-arm-delta.md`](../dr0014-sampling/investigations/20261009-issue-459-gain-error-control-arm-delta.md).

### What this does and does not establish

- **It establishes** that, on the governing extracted netlists, over each
  deck's own PVT grid, a single external pin network at the **edge** of
  DR-0036's budget (`40 nF`, `3 Ω`, `R ‖ L` corner at the conversion rate) does
  not move any ratified row measurably, and does not flip any verdict. The
  external budget is **not what limits** `INL / DNL`, `Gain error`, `Power` or
  `ENOB / SFDR`.
- **It does not establish the 0.5 LSB denominator in DR-0036 step 3 can be
  relaxed**, and DR-0036 is not changed. These decks measure the converter's
  *DC-to-conversion-rate* response to the source; the ≥ 40 nF figure is sized
  from a per-conversion charge that is **bounded** from a window average, not
  integrated (#386). The network above has no package inductance, no on-die
  rail resistance between pin and island, and no on-die decoupling (see
  *What the network does NOT model*), all of which make the real rail worse.
  A measured near-zero sensitivity at the pin is a necessary condition for a
  relaxation, not a sufficient one.
- **It does not integrate the switching event.** DR-0036's `ΔQ_event` is
  still bounded from a window average (#386), and this campaign adds no
  per-pin droop measurement for `V_DD`: it grades the ratified rows against the
  network, not the network's own instantaneous sag.
- **Schematic arms were not run** (above).

### Does anything need to change in `spec/`?

No. No ratified row is outside its bound under the network, and nothing here
relaxes a row or DR-0036's `≥ 40 nF` / `≤ 3 Ω`. DR-0036's open question 3
is updated with this evidence by that record itself (its `≥ 40 nF` / `≤ 3 Ω`
values and the 0.5 LSB denominator are unchanged).

### Flow friction

None that is new. The batch-dispatch gap this driver works around is the
already-filed klayout-tools#2804; the per-point `TIMEOUT` default needing a
raise for the ENOB deck on a contended host is a property of this repo's
driver, noted above.
