# Issue #854 — cold ring and trial-latch capture traces

Evidence increment, not a sign-off record. All times below are measured in the
transistor-level standard-cell deck at −40 °C and 3.30 V. Output codes refer to
its single-ended loop (`se`). The nominal clock period is 62.5 ns. All probe
arms use the same specified stimulus waveform and scoring bounds.

**Disposition.** The stored waveforms show same-edge captures. The clock
source comparison below reproduces all three failures on the committed
controller and clears them in the same windows by resolving the testbench
clock edges. These traces establish a numerical sensitivity. They do not
establish a hold-time violation in silicon. The Gray sequencer remains an
experimental alternative pending full-deck and physical timing evidence.

## TT — the second token comes from a same-edge capture

The first sustained non-one-hot interval on the baseline `tt` trace starts at
3.500 µs. Before this rising clock edge, `ph[5]=1` and `ph[6]=ph[7]=0`. The
expected transition is 5 → 6. Instead, the receiving flop for phase 7 sees the
**new** phase 6 value launch and samples it on the **same** edge. The trace
shows the launch, the destination D transition and the destination master-latch
transition, in addition to the two tokens visible at the outputs.

| ns | clk (V) | ph[5] (V) | ph[6] (V) | phase-7 D (V) | phase-7 master net4 (V) | ph[7] (V) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3500.00000 | 0.000 | 3.300 | 0.000 | 0.001 | 3.299 | 0.000 |
| 3500.31399 | 3.300 | 0.298 | 2.493 | 2.881 | 0.538 | −0.005 |
| 3500.94197 | 3.300 | −0.161 | 3.513 | 3.484 | −0.117 | 2.716 |

Phase 7's D is `xse._009__7`; the inverting internal master node is
`xse.x_237_.net4`. `se_start` stays at 0 V. Both tokens persist to the next
rising edge and then propagate. This is a measured hold race in this deck,
not a new start pulse or a phase-decode threshold excursion. A self-reseeding
ring can bound the recovery, but checking the ring after an edge does not
prevent a same-edge capture.

## SF — the same receiver loses the only token

The baseline SE loop has seven exact conversions, ending at
`drdy = 7.062991 µs`. The ring still advances normally after that rise.
It loses its only token at the **7.5625 µs rising edge**, at the 6 → 7
handoff. Phase 7's D is high before the edge, but falls with phase 6. The
same master node that followed a too-early D rise at TT now follows a
too-early D fall. Phase 7 never asserts and the ring stays zero through
8.2 µs. `se_start` stays at 0 V throughout the handoff.

| ns | clk (V) | ph[6] (V) | phase-7 D (V) | phase-7 master net4 (V) | ph[7] (V) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 7562.50000 | 0.000 | 3.300 | 3.297 | −0.011 | 0.000 |
| 7562.77819 | 3.300 | 0.440 | 0.179 | 2.126 | 0.000 |
| 7563.33457 | 3.300 | −0.194 | −0.096 | 3.360 | 0.000 |

## SS — the 3.4375 µs jump is conversion 4, not conversion 3

The earlier [trial-level probe](20261210-issue-854-ss-cold-trial-probe.md)
correctly records 52 vs 37 on conversion 3 but misassigns its time window.
Conversion 3's `drdy` rises at **3.063244 µs** with 52 already present.
At 3.3750 µs the next conversion is in phase 3, the fourth sampling clock
(`se_sel_in_n=3.3000 V`). At 3.4375 µs it is in phase 4, the free-MSB trial
(`ph[4]=3.3002 V`, `se_sel_in_n≈0 V`). The 1.477 V residue is a normal
consequence of releasing the bottom plates in conversion 4. It is not a
mid-conversion restart. All nine single-ended n-side release/select pairs are
in release at 3.4375 µs, as expected with the n side disabled in this mode.

The first wrong capture in this waveform is instead **`q4` at 2.7500 µs**,
inside conversion 3. This reproduces the phase-enable hold race found in the
differential loop in [PR #912's investigation, §4](20261118-issue-910-above-rail-ringing.md).
The comparator is settled high and `q4`'s D is low at the edge. When
`ph[9]` falls, the mux returns to the old `q4=1` before the destination has
captured a durable low. The 8-weight p-side leg goes to HI rather than LO
when `eng4` sets. The 8-weight contribution therefore drives the residue
up by 25.781 mV (33.405 → 59.186 mV), instead of down by that amount.

| ns | cmp (V) | ph[9] (V) | q4 D (V) | q4 (V) | eng4 (V) | 8p release (V) | 8p HI (V) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2750.00000 | 3.300 | 3.300 | −0.001 | 3.300 | 0.000 | 3.300 | 0.000 |
| 2750.28099 | 3.301 | 0.896 | 2.182 | 3.298 | −0.005 | 3.300 | 0.000 |
| 2812.50000 | 3.300 | 0.000 | 3.300 | 3.300 | 3.300 | 0.000 | 3.300 |

This is the same class of timing failure as TT (a too-early post-edge D
transition), but not a consequence of a corrupt ring state. SS stays one-hot
apart from sub-nanosecond transitions through the failing conversion. A change
that only recovers lost or extra tokens need not fix the trial latch.

## Hold-path intervention

In scratch copies of the same 4.1 µs testbench, insert a 1 kΩ series resistor
between each named driver's net and the flip-flop's D pin and a 1 pF shunt
capacitor from the **pin side** to ground. Keep the two closed-loop instances
and all other deck content. This deliberately changes the driver's loading
and slows D. It is a diagnostic perturbation, not a proposed buffer value or
a characterized hold fix.

* **SS**, `X_204_` (q4) and `X_202_` (q2): conversion 3 changes from 52
  to the expected **37**, with the same 3.063244 µs `drdy` rise. Conversion
  1 remains 6 vs 5 and conversions 2 and 4 remain exact. The longest
  non-one-hot pulse remains 0.87 ns. This isolates the conversion-3 error
  from both ring state and engage-flop initialization.
* **TT**, `X_237_` (phase 7) alone: **not a fix**. The first sustained
  two-token state instead starts at 2.5635 µs, on phases 7 and 8. The figures
  do not support padding one receiver or choosing a fixed delay from the
  3.500 µs baseline snapshot.

## Reproduce the baseline

* Source: `b9af0f0f7266bddd53900c2e5cf683919a3acb6b`.
* mcu7t5v0 netlist SHA-256:
  `69d5e68d54947621d734c75a17e23d20905a869fee5c41d0967a34776bacad2a`.
* Functional gate testbench SHA-256:
  `dc0bfdfddfb1ece7d2de696a9f1e85c6acabf65b58ab41275ce9a2e77ed4eedb`.
* ngspice 47 (KLU compiled in, run logs report the SPARSE 1.3 solver), gf180mcuD/open_pdks
  `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, default deck options and
  `tran 20n <stop> 0 20n`. The probes are independent single-corner runs.

```sh
probe=design/sar-logic/flow/probe_code_readout.py
tt_nodes='se_start,xse._009__7,xse.x_237_.net4'
python3 "$probe" sar-logic-functional-gates --tag se --corner tt \
  --temp -40 --vdd 3.30 --until 4.1u --analog --ring \
  --nodes "$tt_nodes" --keep /tmp/854-tt-hold
python3 "$probe" sar-logic-functional-gates --tag se --corner sf \
  --temp -40 --vdd 3.30 --until 8.2u --analog --ring \
  --nodes "$tt_nodes" --keep /tmp/854-sf-hold
ss_nodes='se_start,se_sel_in_n,xse._025_,xse.q4,xse.eng4,se_rel_n_8p,se_sel_hi_n_8p'
for weight in 256 128 64 32 16 8 4 2 1; do
  ss_nodes="$ss_nodes,se_rel_n_${weight}n,se_sel_hi_n_${weight}n"
done
python3 "$probe" sar-logic-functional-gates --tag se --corner ss \
  --temp -40 --vdd 3.30 --until 4.1u --analog --ring --bits \
  --nodes "$ss_nodes" --keep /tmp/854-ss-hold
```

The tables above use accepted ngspice timepoints, not interpolation. The raw
log under each `--keep` directory labels each table with the measured node.

## Clock-source control on the committed controller

At the three failing edges, the first accepted point after the clock started
rising came **after the entire 100 ps rise**. Arm A uses the committed
`PULSE`. Arm B describes the same voltage as a piecewise-linear source (PWL)
with the four corner times of each pulse written explicitly. Both use the same
supply, phase, 62.5 ns period, 100 ps rise and fall, 31.25 ns high plateau,
initial voltage, two-loop netlist and `tran 20n <stop> 0 20n`. Only the clock
source card differs. The explicit waveform covers the manifest's 64.5 µs.

| SE loop at −40 °C, 3.30 V | First accepted sample after the implicated edge, A → B | Settled code or last conversion, A → B | Longest phase popcount ≠ 1 after first `drdy` rise, A → B |
| --- | --- | --- | --- |
| TT through 4.1 µs, extra token in phase 7 at 3.5000 µs | +314 ps → +10 ps | Conversion 3: 48 → 37 (expected 37). B gives 5, 21, 37, 53 on cadence. | 161.64 ns → 0.37 ns |
| SF through 8.2 µs, token loss at 7.5625 µs | +278 ps → +10 ps | Seven rises → eight. Rise 8 at 8.062992 µs carries 117 (expected 117). | 637.22 ns through end of trace → 0.27 ns |
| SS through 4.1 µs, `q4` capture at 2.7500 µs | +281 ps → +10 ps | Conversion 3: 52 → 37 (expected 37). Both arms give 6 vs 5 on the discarded first conversion. | 0.87 ns → 0.37 ns |

In all three B traces the first sample on that edge reads 0.330 V, followed
by samples along the ramp. In A it already reads 3.300 V. The circuits differ
in which D input miscaptures, but a change to the representation of their
common test clock clears every reported failure in these windows. In
particular, B captures the SS decision with the original ring, trial mux,
comparator and loading. The RC intervention above is therefore insufficient
evidence for changing the trial-register hold path.

An independent check kept the original `PULSE` and changed only the maximum
transient step from 20 ns to 1 ns, then to 500 ps. At **both** finer settings,
TT and SS give 37 on conversion 3. TT's longest non-one-hot interval is
0.37 ns in both runs. SS's is 0.37 and 0.38 ns respectively. A 1 kΩ resistor
driven by the clock alone reproduces the stepping discrepancy without any ADC
or PDK. Of the 1,031 complete rising ramps after time zero and before 64.5 µs,
64 have no accepted point in `(start, start + 100 ps]` with `PULSE` (including
the three table edges), versus zero with explicit PWL. The largest offset to
the first accepted point is 1.6721 ns versus 0.0100 ns.

### Reproduce the clock comparison

From the repository root, generate both arms and run the baseline probe
commands above against each. The script prints a complete deck and refuses to
print one whose SHA-256 is not the recorded value. Arm A is the original
`PULSE` deck (merge base `0a5d969b`, `dc0bfdfd…`); arm B is the committed PWL
deck (`3a386afe…`). `--netlist` selects a testbench fragment for both loop
discovery and ngspice deck composition. Without it the probe reads the live
deck, which is arm B. Add `--netlist "$clock_a"` or `--netlist "$clock_b"` and
a fresh `--keep` directory to each command. For example, this is the stall
check:

```sh
scratch=$(mktemp -d)
clock_a="$scratch/pulse-clock.spice"
clock_b="$scratch/explicit-clock.spice"
script=sim/sar-logic-functional-gates/investigations/20261210-issue-854-explicit-clock.py
python3 -I "$script" pulse > "$clock_a"
python3 -I "$script" pwl > "$clock_b"
sha256sum "$clock_a" "$clock_b"
# dc0bfdfddfb1ece7d2de696a9f1e85c6acabf65b58ab41275ce9a2e77ed4eedb  .../pulse-clock.spice
# 3a386afecccf3c537f18bfff5e6681341ceeac3d4ff1e24fbd66a2bc2a1a914c  .../explicit-clock.spice
for arm in a b; do
  deck="$scratch/pulse-clock.spice"; [ "$arm" = b ] && deck="$clock_b"
  python3 design/sar-logic/flow/probe_code_readout.py sar-logic-functional-gates \
    --corner sf --temp -40 --vdd 3.30 --tag se --until 8.2u --analog --ring \
    --nodes se_start,xse._009__7,xse.x_237_.net4 --netlist "$deck" --keep "$scratch/sf-$arm"
done
```

To repeat the step-size control, copy the kept TT or SS baseline
`readout_*.spice`, change only the last field of `tran 20n 4.1u 0 20n` to
`1n` or `500p`, and run `ngspice -b` on each copy. The `---READOUT core`
table carries `drdy`, code and expected code on every accepted timepoint.
For the clock-only control, use each arm's `vclk` card verbatim in a deck
with `.param vdd_val=3.3` and `rload clk 0 1k`. Run
`tran 20n 64.5u 0 20n` and `print v(clk)` with `set numdgt=10`.
For rising edges `k = 1…1031`, read the printed times as exact decimals and
count an edge as sampled if any time `t` satisfies
`0 < t − k × 62.5 ns ≤ 100 ps`. This excludes the 0 V sample at the start.
Binary floating-point arithmetic can move that sample inside the window on
nine missed edges and give a count of 55. As a cross-check, 967 `PULSE` ramps
and all 1,031 PWL ramps have a sample with `0 < v(clk) < 3.3 V` in the window.

The [original cold-corner investigation](20261116-issue-844-cold-corner-sequencing.md)
and [DR-0046](../../../spec/decision-records/DR-0046-one-hot-checks-power-up-window.md)
give the baseline and scoring windows. The short probes do not establish
continuous one-hot overlap or a 60th `drdy` rise. The full 45-point fleet
submission of B stopped before dispatch because `KLT_ARTIFACT_BROKER` was
unset. On a provisioned worker the following records the 64.5 µs test with
the existing checks and the harness's 600-second capacity wait:

```sh
python3 sim/run_corners.py sar-logic-functional-gates --backend batch \
  --netlist "$clock_b" --netlist-provenance 'schematic (committed controller, explicit clock edges)' \
  --ngspice-threads 1 --save-measured-vectors --max-units-per-job 1 --timeout 3300
```

## Gray-coded candidate

The [candidate patch](20261210-issue-854-gray-phase-candidate.patch) retains
the 16 rising-edge phases but stores the phase in four cyclic Gray-coded
bits rather than 16 independently clocked tokens. Every settled code
decodes to exactly one phase. Normal advancement flips just one bit,
including at wraparound. This removes the persistent multi-token and
zero-token states of the old encoding. It also changes the D path into both
the phase state and the trial registers. The encoding alone does not prove
those paths meet hold time or that the synthesized decoders never glitch.
The earlier neighbor filter leaves the same-edge capture in place, padding
one receiver moved the TT error, and falling-edge retiming is outside the
existing rising-edge-only design.

A 128-clock Icarus comparison against the original RTL matched all 67
outputs after initialization and checked the 4-clock bottom-plate sample
window and 3-clock top-plate sample window, including three mid-conversion
starts. Seeding each of the 16 binary encodings decoded to one phase and
`start` returned each to phase 0. This is RTL coverage, not PVT evidence.

In the scratch mcu7t5v0 netlist (Yosys 0.67+post `b8e7da6f`,
klt `0.9.2.dev111+g978f7464fae1`), `klt equiv` reported equivalent to the
candidate RTL. Netlist SHA-256
`a3d04611f73603988cae784c47a1fddfa08b4b496778800574a6cab454d1ad64`, generated
functional deck SHA-256
`4ce7d9e5ef0c83d959997f9efb0903dbd63fd841fc87b8eb6c8763a2208cc61d`.

| −40 °C, 3.30 V | Baseline SE | Gray candidate SE (unpinned) |
| --- | --- | --- |
| TT, 4.1 µs | Conversion 3 gives 48 vs 37, extra token at 3.50094 µs | Four rises on cadence, all four codes exact |
| SS, 4.1 µs | Conversion 3 gives 52 vs 37 | Four rises on cadence, all four codes exact |
| SF, 8.2 µs | Seven rises, last at 7.06299 µs, ring drops the token at 7.56278 µs | Eight rises on cadence, eighth at 8.06398 µs, conversions 2–8 exact |

SF's candidate conversion 1 was 8 vs 5. The discarded power-up conversion
is disclosed under [DR-0031](../../../spec/decision-records/DR-0031-power-up-first-conversion-validity.md).
The legacy `--ring` monitor reports its phase-node tables missing on this
arm because the candidate's combinational phase decode was folded into its
consumers. Its accepted conversion tables are present in all three runs,
but no analog phase-popcount measurement can be inferred from them.

The candidate was also synthesized from the **pinned Yosys and ABC source
commits** (`143eb14f9cc55d6f8927e68523b0c9d2166ed02c` and
`a51bf4a7bb38ce06ea3a544b1463b40832213917`, respectively) using the
klt 0.4.0 tagged source checkout
(`34548dc1353cc6ff71e89ed2a91db7f6902b4b27`). This Linux CMake
build reports `Yosys 0.69+ (git sha1 143eb14f9, Release, GNU /usr/bin/c++ 13.3.0)`,
not the committed `0.69+post` banner. Synthesizing the unmodified RTL
reproduced the committed mcu7t5v0 netlist after removing the banner.
The mcu9t5v0 replay has the same cell count and area but is not byte-identical
even after stripping the banner. Treat this as a source-pinned replay, not
a replacement for the qualified binary.

The candidate is fully mapped and passes sequential equivalence to its RTL
in both libraries: 154 cells in mcu7t5v0 and 159 in mcu9t5v0. Its mcu7t5v0
netlist SHA-256 is
`48fd6f248297dfe9c3209284bcf27ad9663d20b5d9dddecc322ad8758f96cf23`.
The functional deck SHA-256 is
`316dc034cc90300f07a2fe75e68afbef74690b469870731c0bc1a105d0d8dddd`.

| Source-pinned replay, SE | `drdy` rises | Last rise (µs) | Exact settled codes | Checked phase/sample clocks |
| --- | ---: | ---: | ---: | ---: |
| TT, 4.1 µs | 4 | 4.063718 | 4/4 | 48 |
| SS, 4.1 µs | 4 | 4.064211 | 4/4 | 48 |
| SF, 8.2 µs | 8 | 8.063754 | 8/8 | 114 |

From the first `drdy` rise, the sample nearest 0.75 clock periods after
each nominal rising edge matches the expected phase and both sample
control levels at every checked clock. Observed rise-to-rise spacing is
999.905–1000.103 ns across these short captures. The source-pinned SF
run also produces the correct first word. Neither these windows nor the
point-in-cycle state check substitute for the 60-conversion `tdr_b` check
or continuous select/decode timing verification.

To reproduce a Gray run, apply the patch in a disposable checkout, then run
`python3 design/sar-logic/flow/synth_sar_ctrl.py --no-record` there.
Write `python3 design/sar-logic/flow/gen_sar_ctrl_gates_tb.py --stdout functional-gates`
to a scratch fragment and pass that file to the readout probe with `--netlist`.
Use `--nodes xse.phase_0,xse.phase_1,xse.phase_2,xse.phase_3,se_sel_in_n,se_samp_tp_n`
in place of `--ring` to read the candidate's stored state and sample
controls. Its four-bit word is not a measurement of analog decoder overlap.

Run the full clock-source control on the batch fleet first. If a design
change is still indicated, qualify it on the synthesis baseline and regenerate
equivalence, multicorner STA, post-route and no-net evidence before replacing
the committed design.
