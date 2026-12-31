# DR-0060: `start` clears the nine engage flags, so the first conversion after `start` is valid

- **Status**: proposed
- **Date**: 2026-12-31
- **Decided by**: Builder agent, issue #328, implementing the operator's
  2026-10-02 scheduling ruling on that issue. Ratification is two-key
  (2AMLogic/2am#1056) and has not happened.
- **Supersedes**: DR-0031, part 1 (the discard-one-conversion contract), from
  the date this record is ratified, **only for a controller that has the
  `& ~start` clear** (the #328 rebuild; mcu7t5v0 netlist sha256
  `2b0a8cc04f29e5c281bdcb2602dadd42d5e4a50a284c45b910f977903225793c`, routed GDS
  `5db702c38e109347947c7bcd821244497ba39eb9a74580c534715a3e3bafb356`). Every earlier implementation keeps the
  discard-one-conversion contract. DR-0031 part 2 (the code-error
  instrument: settled `drdy`, `FROM=1.5u` on the existing checks) stands.
- **Superseded by**: (none while this record stands)
- **Related**: #328, #320, #327, DR-0031, DR-0046; records listed below

## Context

`start` seeded the phase ring but did not reach `eng[9:1]`, which cleared only
at `endconv = ph[13]`. The first conversion after power-up could therefore
search against weights left engaged by the power-up state (8 of 45 points,
1 to 252 LSB, #320). The ruling deferred the fix to the next required rerun of
the `sar_ctrl` netlist; #1305 was that trigger.

## Decision

Each engage flag updates as `eng <= (arm | eng) & ~endconv & ~start`.

**Contract on ratification:** after power-up, hold `start` high across at
least one rising `clk` edge. The first `drdy` word after `start` is released
does not depend on controller state from before `start`, so no conversion
needs to be discarded on that account. This contract claims no code accuracy:
the functional grid below reads -1 LSB at one corner, and no first-word result
exists with delayed comparator decisions (witnessed first-word results cover
the added-delay-0 `ok` loop only). A `start` during a
conversion aborts it and suppresses its `drdy`. The output bus is valid only
when qualified by `drdy`: the register loads whenever `ph[14]` is high, so a
`start` sampled on the edge leaving phase 14 still loads the interrupted
conversion's word; from any other phase the previous word is held until the
next load. Normal release at `endconv` and `drdy` timing are unchanged.

**Validity boundary:** this covers the controller's own state only. `start` is
synchronous and must meet setup and hold. It does not cover settling of the
reference, input or comparator after power-up, and nothing is claimed before
the first sampled `start`. `q[9:0]` and `c[9:0]` are not cleared: the switch
decode gates `q<bit>` with `eng<bit>`, every `q` is rewritten before use, and
`c` is loaded (`ph14`) before the first `drdy` (`ph15`).

The rung-1 XSPICE model (`sar_ctrl.spice`) is unchanged. It starts from
initial conditions with the flags clear and never drives `start`.

**Until ratification, keep discarding exactly one conversion (DR-0031).**
`design/sar-logic/tb/test_sar_ctrl.py` discards nothing in warm-up because it
tests the new RTL; that does not change the integrator rule above.

## Alternatives considered

- **Keep the discard contract only.** Leaves a silent wrong first word for any
  integrator who misses the note.
- **Clear `q` and `c` as well.** 20 additional state bits to clear that cannot
  reach a valid word.
- **Flops with a reset pin.** Needs a reset net and a port the pin-out lacks.

## Consequences

- DR-0055 (proposed) pins the hashes of the route this rebuild replaces. Its
  15 um tap-pitch choice still holds; its pinned hashes do not.
- The netlist was re-synthesized with Yosys 0.67+post
  (`docs/environment-setup.md`) and klt `0.10.17.dev612`, which is not on PyPI.
  It installs from the public repository into a throwaway venv as
  `klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@d79ae9d6c83a7ff5ead7818a4696fad749807c47`.
  That build, with the Yosys above first on `$PATH`, reproduced both committed
  netlists byte for byte on 2026-12-31 (`synth_sar_ctrl.py --out-dir <tmp>
  --no-record`).
- 45 flops per library, unchanged. Synthesis now names `ph[4..13]` by their
  RTL aliases (`arm9..arm1`, `endconv`).
- Evidence, per-library synthesis and register-correspondence equivalence:
  `design/sar-logic/flow/sar_ctrl/records/20261231-002958-e20d67f1.{mcu7t5v0,mcu9t5v0}.md`.
- Routed macro (DRC, route and antenna violations 0, 15 um tap pitch):
  `.../records/20261231-003504-19b7a87c.mcu7t5v0.pnr.md`; LVS
  `layout/lvs/sar_ctrl/records/20261231-003555-19b7a87c.md`.
- Post-route STA, five corners, and extracted SPEF:
  `.../records/20261231-0036{13,20,32}-19b7a87c.*`; SDF
  `.../20261231-005100-4c6f7543.mcu7t5v0.sta_sdf.md`; SDF replay
  `design/sar-logic/tb/reports/20261231-010021-2e694f69/record.md`.
- 45-point gate-level grids with conversion 1 scored and no forced state:

  | Loop (`sim/sar-logic-...`) | Record | Result |
  | --- | --- | --- |
  | `timing-gates-ok` | `20261231-035509-265f51f` | PASS, 45/45 scored, with the comparison enable witnessed inside the first-word window at every point; first-word and later-word error 0 at every point, which includes the eight #320 first-conversion cases |
  | `functional-gates` | `20261231-004454-53f2645` | **FAIL**, 45/45 scored, 34 pass (below) |
  | `timing-gates-tie` | `20261231-003939-53f2645` | 42 scored, all pass; 3 ngspice timeouts (`tt_-40c_2.97v`, `tt_-40c_3.30v`, `fs_-40c_2.97v`), unknown. No ready witness in this run. The re-run with it, `20261231-031901-4bb49c4`, scored only 11 (34 timeouts at 300 s) |
  | `timing-gates-lt` | `20261231-015012-f51130e` | **0 of 45 scored** (44 timeouts, 1 aborted analysis): unknown |
  | `timing-gates-xl` | `20261231-015259-f51130e` | **0 of 45 scored** (timeouts): unknown |
  | `timing-gates-bad` (negative control) | `20261231-015452-f51130e` | **0 of 45 scored** (timeouts): unknown |

  `lt`, `xl` and `bad` ran with a 1400 s per-point timeout so that each fleet
  job fits its 3600 s ceiling (an attempt at 3000 s recorded nothing). The
  earlier, longer local runs scored 10, 6 and 0 points on `lt`, `xl` and `bad`;
  those are for the old netlist. **The first word under delayed comparator
  decisions is therefore not verified on this netlist.**

  The functional-grid failures are not first-word decode transients:
  - `ss_125c_2.97v`: `err_*_min` = -1 LSB in both modes, in the first word and
    in later words. The earlier grid `20261220-045145-1088783` shows the same
    -1 LSB in later words at this point.
  - 10 points exceed the `sw_conflict_se` budget of 15 (DR-0027), up to 15.77;
    `sw_conflict_df` stays under its budget of 20. The earlier grid peaked at
    12.86 but drove a different control-leg load (DR-0056).
  - **Same-load baseline:** `20261230-151521-1e6c235` (PR #1489, commit
    `244bdadd`) ran testbench sha256 `086b8919...`, the deck this change
    started from. All 45 points were within 15 (peak 14.3066; 44 passed, the
    miss being the -1 LSB point). The ten excursions are therefore a
    regression of the rebuilt netlist, not of the load: at `fs_-40c_2.97v`
    14.3066 became 15.7749. No bound was changed. It needs either a netlist
    fix or the design-owner disposition of DR-0056 section 6 before the new
    macro is accepted; neither has happened.
- The `first_cmp_en*` witness (the error comparator's own enable was true
  inside 0.1 to 1.5 us, measured per mode where a loop runs both) is in the `ok`, `lt`, `xl`, `tie` and
  `functional-gates` manifests. Without it a missing or very short first strobe
  scored a first-word error of 0. Only `ok` has a complete grid with it, and
  `ok` ties `ok_mode` low, so that 45/45 first-word result is single-ended only:
  `functional-gates`, `lt` and `xl` have not been re-scored, so their
  first-word values alone do not show a word was compared. The `tie` records
  above predate it.
- The five-loop parent deck `sim/sar-logic-timing-gates` was regenerated and
  not run.
- The switch-decode checks (`sw_conflict_*`, `nside_cells_*`) still start at
  `FROM=1.5u`, so decode during the first conversion is not measured.
- The pre-layout grids simulate the synthesized netlist, not the routed one.

## Spec lines affected

None in `spec/`. Power-up note: `design/sar-logic/rtl/README.md`, "Real
hardware note".
