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

**No grid has run yet, so there is no recorded result.** The testbench, its two
cores, the sweep and the collation script are ready. The batch fleet was refusing
launches when this was written
([2am#10100](https://github.com/2AMLogic/2am/issues/10100)). Nothing below says
whether the condition passes or fails.

The runs still owed, all in `run_sweep.sh`:

| Points | Core | `V_CM` source | Grid |
|---|---|---|---|
| `sch-r5000` | schematic | 5 kΩ | 7 process corners × −40/27/125 °C × 2.97/3.30/3.63 V |
| `ext-r5000` | extracted | 5 kΩ | `tt`/`ss`/`ff` × the same temperatures and supplies |
| `sch-r1000`, `sch-r8700`, `sch-r12000`, `sch-r16000`, `sch-r22000` | schematic | 1 to 22 kΩ | `tt`/`ss`/`ff` × three temperatures at 2.97 V |
| `sch-r5000-err+1`, `sch-r5000-err-1` | schematic | 5 kΩ, off by ± 1 LSB at 8 bits | the same nine points |

By hand, both array sides (36.5 pF) settling to ½ LSB at 8 bits in half a clock
allow about 8.7 kΩ, so the sweep covers both sides of that value.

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
