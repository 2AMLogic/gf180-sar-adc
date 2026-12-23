# `sim/adc-low-rate-8bit/`: 8-bit conversions with no external reference parts

**This is an extra condition, not a ratified row.** It changes nothing in the
[target specification](../../README.md#target-specification). The external-pin
contract for `V_REF`, `V_CM` and the inputs
([DR-0002](../../spec/decision-records/DR-0002-reference-source.md),
[DR-0013](../../spec/decision-records/DR-0013-input-pin-charge-split.md),
[DR-0026](../../spec/decision-records/DR-0026-vcm-drive-source.md)) stays as it
is, and nothing here says the block meets its 10-bit rows this way.

[gf180-tiny10-mcu](https://github.com/2AMLogic/gf180-tiny10-mcu) has six pins. It
wants 8-bit, single-ended conversions at about 15 kSPS with the supply as
reference, and has no pin for a reference, a mid-supply decoupling capacitor or
an input capacitor (issue #1359).

## Result

**The block works this way at 8 bits. It meets the consumer's draft ± 2 LSB only
if the result is rounded to 8 bits, not truncated.**

| Question | Answer |
|---|---|
| Total error, top 8 bits taken directly | **2.32 LSB, outside ± 2** (2.08 LSB up to 27 °C, also outside) |
| Total error, 2 added before dropping two bits | **1.81 LSB, inside ± 2** (1.57 LSB up to 27 °C) |
| Highest `V_CM` source resistance that settles | **At least 22 kΩ**, the highest value run |
| `V_CM` accuracy | **± 1 LSB (0.39 % of the supply) keeps the rounded total inside ± 2**, with 0.12 LSB left at 2.97 V. Truncated, it reaches 2.84 LSB |
| 10 kΩ input with no capacitor, 7.5 µs to sample | No sign of incomplete settling. It is part of every run here, not varied on its own |

The two totals are for the extracted core with a 5 kΩ `V_CM` source;
[Total error](#total-error) says what they add up. The two `V_CM` answers are from
the schematic core at 2.97 V.

### Offset, gain, INL and DNL

Worst values in LSB at 8 bits, with a 5 kΩ `V_CM` source, at −40/27/125 °C and
2.97/3.30/3.63 V. The extracted core ran at `tt`, `ss` and `ff` (27 points), the
schematic at all 7 process corners (63 points).

| | Extracted, all | Extracted, up to 27 °C | Schematic, all | Schematic, up to 27 °C |
|---|---|---|---|---|
| Offset | +0.350 | +0.229 | +0.369 | +0.244 |
| Gain error | −0.856 | −0.487 | −0.910 | −0.499 |
| INL | 0.102 | 0.012 | 0.102 | 0.002 |
| DNL | 0.048 | 0.007 | 0.048 | 0.003 |
| Any transition, offset and gain left in | −0.499 | −0.254 | −0.533 | −0.253 |

- **Over all temperatures the worst case is always `ff`, 125 °C, 3.63 V**, for every
  row and both cores. The four corners the extracted core did not run (`fs`, `sf`,
  `mim_ff`, `mim_ss`) are milder than `ff` on the schematic.
- **The layout hardly changes the result.** No transition moves by more than
  0.034 LSB between the two cores, and at the worst corner the extracted one is
  better. Single decisions are further off in the extracted core (up to 2.97 LSB,
  against 1.14), but none of them changes a code.
- **The top code is at its limit at `ff`, 125 °C.** On the schematic the last
  transition is 0.505 LSB late at 3.30 V and 0.533 LSB late at 3.63 V, so an input
  in the middle of code 255 reads 254 and the code check fails. The extracted core
  passes every check, but its last transition is 0.499 LSB late against a limit of
  0.5. All other codes are right in both.
- **The extra error at 125 °C does not come from the `V_CM` source**: it is there
  with 1 kΩ too (first row of the next table). Leakage while the top plate holds is
  the likely cause; no run separates it.

### `V_CM` source resistance

Schematic core, `tt`/`ss`/`ff` at three temperatures, 2.97 V. "Largest move" is the
largest change of any transition against the 1 kΩ run.

| Source | Largest move | Largest move up to 27 °C | Last transition at `ff`, 125 °C | Rounded total |
|---|---|---|---|---|
| 1 kΩ | reference | reference | −0.481 | 1.80 |
| 5 kΩ | 0.020 | 0.006 | −0.488 | 1.81 |
| 8.7 kΩ | 0.035 | 0.006 | −0.492 | 1.81 |
| 12 kΩ | 0.049 | 0.006 | −0.495 | 1.81 |
| 16 kΩ | 0.065 | 0.010 | −0.499 | 1.81 |
| 22 kΩ | 0.094 | 0.054 | −0.509 | 1.84 |

- **Threshold: ½ LSB at 8 bits**, the same one the hand figure of 8.7 kΩ used. At
  22 kΩ the largest move is still under a fifth of it. The hand figure assumed a
  full-scale step on `V_CM`.
- **Do not extrapolate past 22 kΩ.** Up to 27 °C the move stays within 0.010 LSB to
  16 kΩ and is five times that at 22 kΩ, so settling starts to matter there.
- **The 22 kΩ run fails one check**, code 255 at `ff`, 125 °C. That is the top-code
  limit described above, reached after a move of 0.028 LSB, and not a settling
  failure.
- **Not run:** this sweep on the extracted core, or at 3.30 and 3.63 V.

### `V_CM` accuracy

The source was moved by ± 1 LSB at 8 bits (± 12.9 mV at 3.3 V), with 5 kΩ, on the
same nine points.

| `V_CM` error | Transition at code 128 | At codes 64 and 192 | Truncated total | Rounded total |
|---|---|---|---|---|
| none | reference | reference | 2.31 | 1.81 |
| + 1 LSB | 0.99 later | 0.49 later | 2.84 | 1.84 |
| − 1 LSB | 0.99 earlier | 0.49 earlier | 2.37 | 1.88 |

- **The error goes straight into the first decisions.** With + 1 LSB, codes 128 and
  192 read one low at all nine points. With − 1 LSB, codes 63 and 127 read one high.
  Both runs therefore fail their code checks, and INL and DNL reach about 1 LSB.
- **Rounding hides about half of it.** Adding 2 moves the output steps half an LSB
  away from the decisions that a `V_CM` error disturbs.
- **At 3.63 V there is less room.** That was not run. Without a `V_CM` error the
  rounded total is 0.055 LSB higher there than at 2.97 V, which would put the
  − 1 LSB case near 1.94. *Estimate.*

### Records

| Record | Core, `V_CM` source | Points | Status |
|---|---|---|---|
| [`20261223-095250-b874f01`](records/20261223-095250-b874f01.md) | extracted, 5 kΩ | 27: `tt`/`ss`/`ff`, all temperatures and supplies | `PASS` |
| [`20261223-095300-b874f01`](records/20261223-095300-b874f01.md) | schematic, 5 kΩ | all 63 | `FAIL`: code 255 at `ff`, 125 °C, 3.30 and 3.63 V |
| [`20261223-082845-5538de3`](records/20261223-082845-5538de3.md) | schematic, 1 kΩ | 9: `tt`/`ss`/`ff`, all temperatures, 2.97 V | `PASS` |
| [`20261223-082801-5538de3`](records/20261223-082801-5538de3.md) | schematic, 8.7 kΩ | the same nine | `PASS` |
| [`20261223-095406-b874f01`](records/20261223-095406-b874f01.md) | schematic, 12 kΩ | the same nine | `PASS` |
| [`20261223-100542-241911a`](records/20261223-100542-241911a.md) | schematic, 16 kΩ | the same nine | `PASS` |
| [`20261223-100012-ad6a8d3`](records/20261223-100012-ad6a8d3.md) | schematic, 22 kΩ | the same nine | `FAIL`: code 255 at `ff`, 125 °C |
| [`20261223-100945-87a4d6b`](records/20261223-100945-87a4d6b.md) | schematic, 5 kΩ, + 1 LSB | the same nine | `FAIL`: codes 128 and 192 |
| [`20261223-100954-87a4d6b`](records/20261223-100954-87a4d6b.md) | schematic, 5 kΩ, − 1 LSB | the same nine | `FAIL`: codes 63 and 127 |

[`20261223-083054-5538de3`](records/20261223-083054-5538de3.md) is an earlier
5 kΩ run without 3.63 V. `20261223-095300-b874f01` supersedes it.

The figures above come from these two commands. The first compares the resistances
with 1 kΩ, the second compares the extracted core and the `V_CM` errors with the
schematic 5 kΩ run:

```bash
python3 sim/adc-low-rate-8bit/collate.py 20261223-082845-5538de3 \
    20261223-095300-b874f01 20261223-082801-5538de3 20261223-095406-b874f01 \
    20261223-100542-241911a 20261223-100012-ad6a8d3
python3 sim/adc-low-rate-8bit/collate.py 20261223-095300-b874f01 \
    20261223-095250-b874f01 20261223-100945-87a4d6b 20261223-100954-87a4d6b
```

## The condition

| Item | In the deck | Where it comes from |
|---|---|---|
| Sampling | all 4 sample clocks inside 7.5 µs, 1.875 µs each | consumer's draft: 1.5 cycles of a 200 kHz ADC clock |
| Conversion | the other 12 clocks in 47.5 µs, 3.958 µs each | same draft: 9.5 cycles |
| Period | 55 µs, back to back (18.2 kSPS) | faster than the 15 kSPS asked for |
| Input | 10 kΩ, no pin capacitor | issue #1359 |
| `V_REF` | the `V_DD` node itself, with no network of its own | issue #1359 |
| `V_DD` network | 3 Ω and 40 nF ([DR-0036](../../spec/decision-records/DR-0036-vdd-decoupling-budget.md), proposed) | **assumption**: the consumer states none |
| `V_CM` | an ideal half-supply source behind a resistor, with no capacitor | issue #1359 |
| Negative input | the same resistive `V_CM` node | six pins leave no other source |

The consumer's numbers are from its draft,
[gf180-tiny10-mcu PR #11](https://github.com/2AMLogic/gf180-tiny10-mcu/pull/11)
at `c3431103`, which was still open when this was written. In that draft the 200 kHz
ADC clock needs an external 6.4 MHz clock. From its own 8 MHz clock the part runs
the ADC at 125 kHz (9.6 kSPS), which was [not simulated](#what-these-runs-cannot-show).

**Which reading of 7.5 µs.** The block has four sample clocks, but its top-plate
switch is closed for only three of them
([`design/sar-logic/README.md`](../../design/sar-logic/README.md)). This deck fits
all four in 7.5 µs, so the input has 5.6 µs to settle: about 31 time constants of
10 kΩ and the 18.254 pF array. A consumer that counts only the three closed
clocks as sampling time has more room than this.

## How it is measured

Each run converts 18 inputs, one just above each probed 8-bit transition, in an
order that jumps between the lower and upper half of the range every time. One
warm-up conversion comes first. As in `sim/adc-inl-dnl/`, a shadow converter
follows the real decisions and gives the error at each decision, so one
conversion locates its transition without a ramp.

- **Units.** Every `_lsb8` value is in LSB at 8 bits, 1/256 of the supply.
- **Sign.** Positive means the transition comes early, so the code reads high.
- **Offset and gain** come from the first and last probed transitions (codes 1
  and 255). **INL** is the distance from the line through those two. **DNL** uses
  neighbours one 8-bit step apart, such as 252/256/260 in 10-bit codes.
- **Code check.** The top 8 bits must be exactly right at every probed input. This
  is much tighter than the ± 45 LSB window of the 10-bit deck, because one wrong
  early decision cannot be recovered (DR-0009).
- **`err_*`** is the absolute error of a transition with offset and gain left in.
  **`rnd_*`** is the same for the transitions that matter when 2 is added to the
  10-bit code before dropping two bits.

The converter's comparator is in the simulation, but its own offset is not in
these errors: the shadow reads the comparator's input. Mismatch, noise and
quantization are not in them either. [Total error](#total-error) adds them.

## Total error

The consumer's draft bound is ± 2 LSB absolute at 8 bits, including quantization.
`collate.py` adds the simulated error, quantization, and these terms from records
that already exist:

| Term | LSB at 8 bits | Record |
|---|---|---|
| Comparator offset, 3σ | 0.298 | [`20260816-050001-d002e66`](../comparator-offset-mc/records/20260816-050001-d002e66.md), `vos_3sig_lsb` |
| Extracted comparator's fixed offset | 0.338 | [`20260814-215626-f613571`](../comparator-regeneration/records/20260814-215626-f613571.md), −4.3549 mV at `ff_125c_3.3v` |
| CDAC mismatch, INL, 3σ | 0.069 | [`20260816-125421-737d16e`](../mc-cdac-mismatch/records/20260816-125421-737d16e.md), its `summary_n20000.json` |
| CDAC mismatch, gain, 3σ | 0.120 | the same run |
| **Sum** | **0.825** | |

This is a plain sum of worst cases, not a root-sum-square, so it is an upper
estimate. No new Monte Carlo was run.

**Quantization has two forms, and they cost different amounts.** Dropping the two
lowest bits truncates: the first transition is at 1 LSB instead of ½ LSB, so the
code can be a full LSB low before any other error. Adding 2 to the 10-bit code
first (and holding the result at 255) makes quantization ± ½ LSB. `collate.py`
prints both totals.

## What these runs cannot show

- **A 125 kHz ADC clock, and 85 °C.** The consumer's draft uses both. At 125 kHz the
  conversion takes 76 µs instead of 47.5 µs, so the top plate holds 1.6 times
  longer. The nearest temperatures here are 27 and 125 °C.
- **Several `V_CM` faults at once.** Resistance and DC error were varied one at a
  time, on the schematic core at 2.97 V.
- **Hold error is a lower bound.** The top plate holds for about 50 µs here, and
  the PDK models have no junction leakage
  ([devchar §2.3](../device-characterization-report.md)). About 5 nA on one side
  would cost 1 LSB at 8 bits.
- **The supply network is assumed.** `V_REF` is `V_DD`, so a different supply
  network, or other loads on it, changes the result directly.
- **18 of the 255 transitions are probed**: the major carries, their neighbours
  and both ends.
- **The mid-supply source itself is not designed here.** It is an ideal voltage
  behind a resistor, with no noise and no drift of its own.
- **The extracted core predates the layout re-extraction** in issue #867, which
  was open when this was written. The recorded extracted-core runs used a deck
  built from the klt 0.6.0 extraction (`20261223-095250-b874f01` names its
  sha256, `0f3d6e6b…`). Issue #652 then regenerated the committed extracted deck
  from the klt 0.10.0 extraction of the same GDS. That deck has not been
  simulated, so no number here describes it.

## Files and re-running

| File | What it is |
|---|---|
| `testbench/tb.json`, `testbench/tb_adc_low_rate_8bit.spice` | written by `design/adc-top/gen_adc_top.py`; do not edit |
| `testbench/tb_adc_low_rate_8bit_extracted.spice` | the same bench around the extracted core, from `layout/adc-top/parasitics/gen_extracted_low_rate_tb.py` |
| `gen_variant.py` | the same decks with another `V_CM` resistance or DC error |
| `run_sweep.sh` | every run above, one recorded harness run per point |
| `collate.py` | the worst cases and totals quoted here, from the committed records alone |

```bash
./sim/adc-low-rate-8bit/run_sweep.sh                 # every point
./sim/adc-low-rate-8bit/run_sweep.sh sch-r5000       # one point
# one point, whose record replaces an earlier one:
SUPERSEDES=<record id> ./sim/adc-low-rate-8bit/run_sweep.sh sch-r5000
```
