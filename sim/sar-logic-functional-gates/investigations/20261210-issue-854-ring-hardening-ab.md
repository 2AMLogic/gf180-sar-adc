# Issue #854 -- `ph` ring hardening: candidate and single-corner A/B (PARTIAL)

Status: **evidence for a candidate, not a landed fix.** The candidate RTL is
kept as `20261210-issue-854-ring-hardening-candidate.patch` (apply with
`git apply` at `4c0bd01d`); `design/sar-logic/rtl/sar_ctrl.v` is unchanged.

## Why it is not landed

`docs/environment-setup.md` section 8 pins the committed gate netlists to
Yosys 0.69+post (git `143eb14f`). The worker that ran this A/B has Yosys
0.67+post (git `b8e7da6f`, klt `0.10.1.dev1514+g361873286a7c`). Committing
netlists synthesized there would silently re-baseline every downstream
artifact (STA, P&R, the routed macro) with version-skewed goldens, which that
section forbids without a decision record and re-runs. So the netlists,
regenerated testbenches and synthesis records from this run were discarded
and only the RTL delta and the probe evidence are kept.

## Candidate (the patch)

Two structural rules; the normal one-hot walk is unchanged (a lone token at
k-1 always has ph[k-2] clear):

* stage k sets only if its predecessor is set and the predecessor's own
  predecessor is clear -- a block of adjacent ones collapses to one token on
  the next edge (the `tt_-40c` rotating multi-hot block);
* stage 0 also re-seeds when the whole ring is zero (the `sf_-40c` stall).

Rejected: a full one-hot checker (16-input popcount compare) -- larger, and
the observed failure shapes are adjacency growth and token loss; gated
`start` re-seed only -- needs a controller that detects the fault first.
Known gap: two non-adjacent tokens are still stable.

`klt equiv` (yosys-sequential) reported RTL == netlist on both libraries
(191 instances each, 0 unmapped) -- on the unpinned build, so indicative only.

## A/B (probe, 10 us, `sar-logic-functional-gates --tag se --ring`, Vdd 3.30)

A = main `4c0bd01d` netlist, B = candidate netlist (unpinned Yosys).
Popcount is scored from the first `drdy` rise.

| corner | netlist | ring popcount | conversions |
|---|---|---|---|
| tt -40C | A | 0..16, 5402/8186 timepoints != 1, longest bad run 5874 ns | conv 4-11 wrong (up to 523 LSB), cadence irregular |
| tt -40C | B | 0..2, 3 one-clock glitches (t=2751, 2876, 3500 ns), none after | conv 3,4,5 wrong (3, 11, 59 LSB); conv 6-9 exact, cadence 1.000 us |
| sf -40C | B | one one-clock all-zero at 3500 ns, re-seeded | no stall: 9 `drdy` rises in 10 us (A: last rise 7.06 us per #844); one conversion late (4.50 us) |
| ss -40C | A | popcount stays 1 (max 2 for 9 timepoints, <1 ns) | conv at exp 37 reads 52 (+15) -- reproduces #844 |
| ss -40C | B | max 3 for 16 timepoints, <1 ns | exp 37 reads 37; all 9 later conversions exact |

Probe output for these runs (ring summary + conversion table) is in
`20261210-issue-854-ring-hardening-ab.log.txt` (A_/B_ prefix = netlist A/B).

## Findings

1. The candidate fixes the tt degeneration (sustained multi-hot) and the sf
   terminal stall, but the **injection/loss events themselves still occur**
   (tt: three, sf: one, all inside the first ~3.5 us) -- the ring now
   recovers in one clock but the corrupted clock still ruins the conversion
   it lands in. So "popcount stays 1" is NOT met; the marginal shift path is
   a real cause the logic only masks. What precedes 2.7-3.5 us (conversions
   3-4) is the next thing to root-cause.
2. `ss_-40c`'s +15 LSB wrong decision is **independent of the ring**: on A
   the ring is healthy through the failing conversion. It clears on B, which
   is a different synthesized netlist, so the clearing is not attributable to
   ring hardening; it may be a gate-level timing change in the capture path.
   Needs a probe of the trial latch (`--analog --trials`), not this note.
3. Not done: 60-conversion window, full-deck fleet record, STA/P&R/no-net
   re-mint, DR-0003 sample-window timing check -- all require the pinned
   toolchain.

Provenance: probe `design/sar-logic/flow/probe_code_readout.py --ring`
(added by this change); commands are the ones above at the table's corners.
