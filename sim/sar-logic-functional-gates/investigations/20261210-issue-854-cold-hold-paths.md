# Issue #854 — cold ring and trial-latch capture traces

Evidence increment, not a sign-off record. All times below are measured in the
transistor-level standard-cell deck at −40 °C and 3.30 V. Output codes refer to
its single-ended loop (`se`); `clk` is the deck's 62.5 ns clock. No stimulus,
specification, scored bound or committed netlist was changed.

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
* ngspice 47 with KLU, gf180mcuD/open_pdks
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

To reproduce a candidate run, apply the patch in a scratch checkout and
run `synth_sar_ctrl.py --no-record --out-dir <scratch>`. Set
`gen_sar_ctrl_gates_tb.NETLIST_PATH` to that output's
`netlist/sar_ctrl.mcu7t5v0.synth.v` and write
`gen_sar_ctrl_gates_tb.functional_gates()` to a scratch testbench. Run the
same readout probes against that testbench (`Testbench.netlist` override).
Use `--nodes xse.phase_0,xse.phase_1,xse.phase_2,xse.phase_3,se_sel_in_n,se_samp_tp_n`
in place of `--ring` to read the candidate's stored state and sample
controls. Its four-bit word is not a measurement of analog decoder overlap.

Still open: qualify the candidate on the synthesis baseline, run the full
functional deck on the batch fleet with the existing limits, and regenerate
equivalence, multicorner STA, post-route and no-net evidence before replacing
the committed design. This worker has no provisioned batch submit profile.
