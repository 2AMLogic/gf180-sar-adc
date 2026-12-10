# DR-0052: DR-0023's "no 3.3 V-device standard-cell library" premise is false at open_pdks `f6eeac7` — its conclusion is re-affirmed on the device-rating argument alone

- **Status**: proposed
- **Date**: 2026-12-01
- **Decided by**: option (a) as recorded at the top of #765 (resolved
  2026-11-18 under `--yolo 70` at 75% confidence — per that record, not itself an
  operator ruling), written up by the Doctor agent revising Builder's record for
  issue #765. Ratification is via PR per `2AMLogic/2am#357` Class 1: the
  operator's PR approval is the ratification act.
- **Supersedes**: none. This record decides a different question from DR-0023 —
  whether DR-0023's decision survives the falsification of one of its premises —
  and re-affirms it. DR-0023's header is not edited (this directory defines no
  "amends" link; DR-0044 is the precedent).
- **Superseded by**: (none while this record stands)
- **Related**: #765, #757, PR #763, DR-0004, DR-0010, DR-0023, DR-0044,
  `design/sar-logic/README.md`, `spec/timing-budget-memo.md` §3.3

## Context

DR-0044 re-counted DR-0023's standard-cell device evidence under the current
`open_pdks` pin and recorded one claim of DR-0023's that no longer reproduces:
that the PDK ships no 3.3 V-device standard-cell library. It left that open;
issue #765 is its tracked home. This record corrects the premise and states
what does and does not follow. Nothing is simulated, synthesized, placed or
re-timed: it is a read of the pinned PDK.

An earlier draft of this record re-affirmed `mcu7t5v0` mainly on a claim that
the 3.3 V libraries ship a single Liberty corner and so cannot run the ratified
three-corner STA grid. **That claim is withdrawn.** It was measured only on the
two OSU libraries; the PDK's third 3.3 V library, `gf180mcu_as_sc_mcu7t3v3`, was
reported by review to ship all three ratified corners at this pin in the
`ciel` release asset, and its flow configuration sets all nine STA corners. This
record therefore makes **no corner-coverage claim about any 3.3 V library**, and
does not say the OSU libraries are the only ones.

## The premise, as DR-0023 wrote it

> **No 3.3 V-device standard-cell library exists in this PDK** — no GDS, no
> LEF, no Liberty, at any of the four installed PDK variants (A/B/C/D).

and, in its first rejected alternative: "No GDS, LEF, or Liberty exists for a
3.3 V-device digital library in this PDK at any of the four installed variants".

## Evidence, re-taken under the pinned PDK

Revision `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
(`docs/environment-setup.md` §3; `$PDK_ROOT/gf180mcuD/SOURCES`).

**Install qualifier.** Library presence is a property of the install, not the
revision hash: `ciel enable -l/--include-libraries` selects a library set, and
the OSU libraries are outside `ciel`'s default set for `gf180mcu`. These
listings were taken on a host installed with the seven-library bootstrap set
that `docs/environment-setup.md` §3 documents — `ciel enable --pdk-family
gf180mcu -l default -l gf180mcu_osu_sc_gp9t3v3 -l gf180mcu_osu_sc_gp12t3v3
f6eeac7…` — which resolves to exactly the seven `libs.ref/` entries listed
below. A default or restricted install of the same revision will not list
them, so re-running the `ls` below there will not reproduce this record and
does not refute it; `-l all` is not a match either (at this pin it resolves to
14 libraries, `gf180mcu_as_sc_mcu7t3v3` included, so its listing differs from
the one below). (That §3 command is the one #772 — closed 2026-11-13 — put
there; before it, §3 documented an install that carried neither OSU library.)

```
$ ls gf180mcuD/libs.ref/
gf180mcu_fd_io  gf180mcu_fd_ip_sram  gf180mcu_fd_pr  gf180mcu_fd_sc_mcu7t5v0
gf180mcu_fd_sc_mcu9t5v0  gf180mcu_osu_sc_gp12t3v3  gf180mcu_osu_sc_gp9t3v3
$ ls -d gf180mcu{A,B,C,D}/libs.ref/gf180mcu_osu_sc_* | wc -l
8
```

This listing is not exhaustive of the PDK's 3.3 V libraries: it shows the two
OSU libraries because the third, `gf180mcu_as_sc_mcu7t3v3`, is not installed on
the hosts these listings were taken on. See Context — this record makes no claim
that the OSU libraries are the only ones, and none about any library's corners.

Two OSU libraries at all four variants, each built from the 3.3 V device only:

```
$ grep -ohE '\b(nfet|pfet)_[0-9a-z_]+' \
    gf180mcuD/libs.ref/gf180mcu_osu_sc_gp9t3v3/spice/*.spice | sort | uniq -c
    270 nfet_03v3
    270 pfet_03v3
$ grep -ohE '\b(nfet|pfet)_[0-9a-z_]+' \
    gf180mcuD/libs.ref/gf180mcu_osu_sc_gp12t3v3/spice/*.spice | sort | uniq -c
    275 nfet_03v3
    275 pfet_03v3
$ ls gf180mcuD/libs.ref/gf180mcu_osu_sc_gp9t3v3/ | tr '\n' ' '
gds lef lib mag maglef spice techlef verilog xschem
$ ls gf180mcuD/libs.ref/gf180mcu_osu_sc_gp12t3v3/ | tr '\n' ' '
gds lef lib mag maglef spice techlef xschem
```

Zero `*_05v0`/`*_06v0` references in either, against DR-0044's 4810/4816
references and zero `*_03v3` on `mcu7t5v0`/`mcu9t5v0`. GDS, LEF and Liberty all
exist, so both of DR-0023's quoted statements are false.

| file (under `$PDK_ROOT/gf180mcuD/`) | sha256 |
|---|---|
| `libs.ref/gf180mcu_osu_sc_gp9t3v3/spice/gf180mcu_osu_sc_gp9t3v3.spice` | `b625b79062caac28a0782fd473c0d37c5a05028bcb94625090e1a3b113820846` |
| `libs.ref/gf180mcu_osu_sc_gp12t3v3/spice/gf180mcu_osu_sc_gp12t3v3.spice` | `12a0be9d71286eadc30a31a4156290e0fbdcf2ab85ce5f58cbc4b6454b573705` |
| `libs.ref/gf180mcu_osu_sc_gp9t3v3/lef/gf180mcu_osu_sc_gp9t3v3.lef` | `7a01bd22186bbaf1edb829c87e23f77c22eedbe79f6ec084af2ceca6b92e9a50` |
| `libs.ref/gf180mcu_osu_sc_gp12t3v3/lef/gf180mcu_osu_sc_gp12t3v3.lef` | `f340d2ae067bba68fda583743360a19d92b4a11403cf688ca5a8066e9fb8ca1e` |

## Decision

1. **The premise is corrected.** DR-0023's two statements are false at
   `open_pdks f6eeac7` on an install that includes the OSU libraries. Live prose
   repeating the premise as current fact is corrected (see "Spec lines
   affected"). DR-0023's and DR-0044's bodies are not edited.

2. **DR-0023's decision is re-affirmed on the device-rating argument alone.**
   Two separate decisions are in play and are kept apart here. (a) DR-0023
   legalized *both* thick-oxide libraries, `gf180mcu_fd_sc_mcu7t5v0` and
   `gf180mcu_fd_sc_mcu9t5v0`, for the digital rail at the block's 3.3 V supply
   (DR-0023 lines 95-109), and explicitly deferred the 7-track / 9-track choice.
   Its argument that a 6 V-oxide transistor operating at a 3.3 V rail is well
   within its voltage rating applies equally to both and is confirmed by
   DR-0044's model-card evidence (`*fet_05v0` binds the `*fet_06v0` model
   card). That is the argument re-affirmed here, and it does not depend on the
   false premise. (b) The later selection of `mcu7t5v0` over `mcu9t5v0` was made
   by the synthesis comparison in `design/sar-logic/rtl/README.md` (lines
   681-692: smaller area and better fit to the reserved footprint), not by
   DR-0023. Nothing is re-targeted at any 3.3 V library, and option (a) on #765
   is preserved.

3. **What is not established.** This record does **not** measure or claim
   anything about the area or power of a 3.3 V-device library for `sar_ctrl`,
   its timing across corners, its cell coverage for the synthesized netlist, or
   the cost of retargeting. It does not claim `mcu7t5v0` is better than any
   3.3 V library on any axis; DR-0023's Consequences already concede it is
   worse on area and power than a purpose-built 3.3 V library would be, and
   that concession now has concrete candidates that were not compared. The
   re-affirmation says only that the existing choice remains within device
   rating and that no evidence here motivates reversing it.

4. **No number, bound, margin or budget is changed.** No netlist, flow script,
   Liberty path, corner list or testbench changes.

## What the false premise did, and did not, carry

DR-0023 used the premise to reject "commission a custom 3.3 V-device library".
The corrected alternative is "retarget `sar_ctrl` to a shipped 3.3 V library".
This record does not evaluate it (point 3). DR-0023's Decision section does not
cite the premise, which is why correcting it does not reverse the decision.

## Not determined

- Whether the OSU libraries were present at `c6d73a3`, the revision DR-0023
  graded: `c6d73a3` is not installed on the hosts consulted and no committed
  artifact lists its `libs.ref/`. It changes no decision here.
- Corner coverage, area, power and usability of any 3.3 V library for
  `sar_ctrl`, including `gf180mcu_as_sc_mcu7t3v3`.

## Alternatives considered

- **Re-affirm on a corner-coverage gap** — withdrawn; not true of all 3.3 V
  libraries at this pin (see Context).
- **Retarget `sar_ctrl` to a 3.3 V library now** — not chosen: unmeasured, a
  device-flavor reversal is not an agent's call (#765), and it would discard
  the closed `sar_ctrl` synthesis/P&R/STA/LVS evidence on `mcu7t5v0`. The
  alternative remains open for a future record that measures it.
- **Leave DR-0044's "Open question" as the only record** — not chosen: a
  known-false premise in a record awaiting ratification should be closed by a
  record, and this repository is public and exists to be checked.
- **Amend DR-0023 in place** — not chosen: records are append-only.

## Consequences

- DR-0023's ratification can proceed knowing which supporting statement is
  false and that its conclusion stands on the rating argument only.
- **Bad consequence**: the re-affirmation is weaker than a decision justified
  by comparison. The 3.3 V libraries exist and were not compared; whether
  `mcu7t5v0` would be chosen against them is unknown.
- Three records (DR-0023, DR-0044, DR-0052) now concern one question, the cost
  of the append-only rule.
- No `sim/` record, flow script, Liberty path, corner list or testbench is
  touched; no simulation or physical-design evidence needs re-running. The one
  `signoff/` change is the T1 item 10 re-attestation
  (`signoff/records/20261201-040935-a212857b.md`), needed only because
  `docs/environment-setup.md`, an item-10 attested input, was edited.

## Spec lines affected

- `spec/timing-budget-memo.md#33-t_logic_delay--still-open-flagged-not-silently-absorbed`
  — the library-availability citation corrected (no value change), with a
  pointer to this record. DR-0010's quoted wording is left verbatim.
- `README.md#target-specification` — none.

Non-spec prose corrected (same false premise): `design/sar-logic/README.md`,
`design/sar-logic/rtl/README.md`, `docs/chipalooza/challenge-3-proposal.md`.

**Not corrected, deliberately** — the same sentence without the word "device"
("ships no 3.3 V standard-cell library"), found with `git grep -ln "ships no 3.3
V"`. These are generated header comments on committed artifacts and append-only
evidence, not live prose:

- `design/adc-top/gen_adc_top.py` (the `Fidelity (DR-0010)` header it emits) and
  its committed output `design/adc-top/adc_top.spice`, which
  `signoff/design-source/inventory.analog.json` lists with a `--check`;
- `layout/adc-top/gen_adc_top.py` (the `SAR_RESERVED_W` rationale) and the 8
  `layout/adc-top/candidates/*/adc_top.candidate.spice` carrying that header;
- 6 `sim/*/testbench/*.spice` and 76 `sim/*/netlist-snapshots/*.spice` that
  inline it, and `sim/t1-checklist-reread-20260825.md`,
  `sim/t1-drc-lvs-spec-verification.md`;
- DR-0010, DR-0023 and DR-0044 (append-only records).

Correcting the two generators and regenerating would move hash-pinned artifact
bytes and force a re-attestation of the analog design-source envelope, which
this record's "no simulation or physical-design evidence needs re-running"
(the item-10 re-attestation above is separate) does not cover. The generators' stated
reason for keeping the sequencer at rung 1 is the withdrawn premise; the reason
that survives is Decision 3 — no 3.3 V library has been shown usable for
`sar_ctrl`, and nothing here is re-targeted. That is what the next regeneration
should say.
