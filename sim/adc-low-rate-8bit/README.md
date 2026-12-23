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

**Incomplete: schematic core only, and one supply is still missing.** So far the
condition works at 8 bits, with one transition at the edge at 125 °C. Whether it
meets the consumer's draft ± 2 LSB depends on how the 8 bits are taken.

| Question | Answer so far |
|---|---|
| Highest `V_CM` source resistance that settles | **At least 8.7 kΩ.** Going from 1 to 8.7 kΩ moves no transition by more than 0.035 LSB. The limit itself is not found: 12, 16 and 22 kΩ have not run |
| 10 kΩ input with no capacitor, 7.5 µs to sample | No sign of incomplete settling. It is part of every run here, not varied on its own |
| Total error, top 8 bits taken directly | **2.33 LSB, outside ± 2** (2.08 LSB up to 27 °C) |
| Total error, 2 added before dropping two bits | **1.83 LSB, inside ± 2** (1.57 LSB up to 27 °C) |

Worst values in LSB at 8 bits, with a 5 kΩ `V_CM` source, over 7 process corners,
−40/27/125 °C, and 2.97 and 3.30 V (42 points):

| | All temperatures | Up to 27 °C |
|---|---|---|
| Offset | +0.363 | +0.244 |
| Gain error | −0.874 | −0.498 |
| INL | 0.101 | 0.002 |
| DNL | 0.044 | 0.003 |
| Any transition, offset and gain left in | −0.505 | −0.253 |

Every worst value in the first column is at `ff`, 125 °C.

- **One check fails.** At `ff`, 125 °C, 3.30 V the last transition is 0.505 LSB
  late, so an input in the middle of code 255 reads 254. All other codes are right.
- **The extra error at 125 °C does not come from the `V_CM` source.** At `ff`,
  2.97 V the last transition is off by −0.48 LSB with 1 kΩ and −0.49 LSB with
  8.7 kΩ. Leakage while the top plate holds is the likely cause; no run separates
  it. The consumer rates its part to 85 °C, which was not simulated: the nearest
  points are 27 and 125 °C.
- **Up to 27 °C the error hardly varies:** +0.24 LSB at the first transition and
  −0.25 LSB at the last, at every process corner and both supplies.

### Records

| Record | `V_CM` source | Points | Status |
|---|---|---|---|
| [`20261223-083054-5538de3`](records/20261223-083054-5538de3.md) | 5 kΩ | 42 of 63; no 3.63 V | `ERROR`: the fleet refused the 3.63 V job. One check fails in the rest |
| [`20261223-082845-5538de3`](records/20261223-082845-5538de3.md) | 1 kΩ | `tt`/`ss`/`ff` × three temperatures at 2.97 V | `PASS` |
| [`20261223-082801-5538de3`](records/20261223-082801-5538de3.md) | 8.7 kΩ | the same nine | `PASS` |

### Still to run

- `ext-r5000`: the extracted core. Nothing here shows what the layout adds.
- 3.63 V at 5 kΩ.
- `sch-r12000`, `sch-r16000`, `sch-r22000`: the resistance limit. By hand, both
  array sides (36.5 pF) settling to ½ LSB in half a clock allow about 8.7 kΩ.
- `sch-r5000-err+1`, `sch-r5000-err-1`: how accurate the `V_CM` source must be.

```bash
python3 sim/adc-low-rate-8bit/collate.py 20261223-082845-5538de3 \
    20261223-082801-5538de3 20261223-083054-5538de3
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
at `26457bcc`, which was still open when this was written.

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
  was open when this was written.

## Files and re-running

| File | What it is |
|---|---|
| `testbench/tb.json`, `testbench/tb_adc_low_rate_8bit.spice` | written by `design/adc-top/gen_adc_top.py`; do not edit |
| `testbench/tb_adc_low_rate_8bit_extracted.spice` | the same bench around the extracted core, from `layout/adc-top/parasitics/gen_extracted_low_rate_tb.py` |
| `gen_variant.py` | the same decks with another `V_CM` resistance or DC error |
| `run_sweep.sh` | every run below, one recorded harness run per point |
| `collate.py` | the worst cases and totals quoted here, from the committed records alone |

```bash
./sim/adc-low-rate-8bit/run_sweep.sh                 # every point
./sim/adc-low-rate-8bit/run_sweep.sh sch-r5000       # one point
```
