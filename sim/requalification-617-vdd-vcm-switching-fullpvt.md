# Re-qualification under open_pdks f6eeac7 — V_DD switching / full-PVT group (issue #617)

Part of #595 / #515. Old records stay untouched (append-only). Pinned PDK:
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; submitting host
`klt 0.7.1.dev2379+g28c56ed58269`, `KLT_SIM_BACKEND=batch`.

**Outcome: nothing in this tranche could be re-qualified.** The Spot batch
fleet refused every submit on 2026-10-20 (`batch_concurrency_cap`:
`BATCH_MAX_CONCURRENT_INSTANCES=8` with 10–12 instances already running
fleet-wide, plus `no capacity in any of the 30 pools`). Per host policy no grid
was run on this host, and no error/partial record was minted. No new
measurement record exists, so there is no old-vs-new comparison and no moved
metric.

## Not re-qualified, with reason

| experiment | attempt | reason |
|---|---|---|
| vdd-switching-event (supersedes target `20261007-060000-7965f24`) | `klt sim request_{2v97,3v30,3v63}.json --backend batch --hosts 9`, two full rounds | round 1: 2v97 8/9 points done, 1 `lost_shard` (cap: 12 running); 3v30 4/9 done, 5 `lost_shard` (`no capacity in any of the 30 pools`); 3v63 0/9 (cap: 11 running). round 2: 0/27 (cap: 10 running). A rail with a lost shard is not a complete 9-point grid, so no record was minted from the partial rounds |
| vdd-full-pvt (4 extracted decks + 4 schematic decks, ideal and V_DD-network arms, 27/27/27/9 points per extracted deck) | preflight `PREFLIGHT_ONLY=1` passed (decks hash to their governing records); one 9-point probe (`adc-enob-fft` extracted, `--no-write`) | all three per-supply requests refused with `batch_concurrency_cap` (10 running + 1 requested > 8); no point simulated anywhere. The remaining 15 arm runs were not attempted: they are far heavier than the probe |
| vcm-full-pvt | README check only | the script wraps `run_corners.py` and mints into each target deck's `records/`; the README's ideal-arm controls and citations are the governing records of `adc-inl-dnl`, `adc-power`, `dr0014-sampling`, `adc-enob-fft`, which are themselves old-PDK records not yet re-qualified. Re-running this campaign under `f6eeac7` is only meaningful after those decks are. `git grep c6d73a3` finds no hit in its directory |
| vdd-drive-impedance | none | no records; `gen_vdd_variant.py` is a deck generator only |

## Tooling change deferred

`sim/vdd-switching-event/testbench/make_record.py` has no `--supersedes`
option yet. The file is pinned by the signoff testbench inventory (item
9.analog), so adding the option belongs in the PR that re-runs the experiments
and regenerates signoff. Until then the superseding record's "Supersedes:"
line is set by hand.

## Follow-up

Re-submit once the fleet has headroom (check the cap first), in this order:
vdd-switching-event (3 requests, then mint the record superseding
`20261007-060000-7965f24`), then vdd-full-pvt per deck (`run_full_pvt.sh <tag>`,
superseding the matching old record where one exists), then vcm-full-pvt
after its source decks are re-qualified.

---

# Re-run (2026-11-17, verified on `feature/issue-617` @ `e32592eb`)

The fleet had headroom this time; the grids went to it with the harness's own
`--wait-for-capacity 600` and no local fallback. Pinned PDK open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, fleet engine ngspice 47, runner
klt 0.9.0 `[match]`, submitting host `klt 0.9.3.dev234+g5ed4e55bffbd`,
`KLT_SIM_BACKEND=batch`. All bytes of the recorded runs are in the artifact
store (DR-0041); each record's Environment section carries the fleet job ids.

## Re-qualified

| experiment | new record(s) | supersedes | old-vs-new |
|---|---|---|---|
| vdd-switching-event | `sim/vdd-switching-event/records/20261117-031359-bed915f.md` (minted through the evidence store, DR-0041: record + manifest committed, the snapshot/logs/reports stored) | `20261007-060000-7965f24` | 27/27 PASS both; 7 of 270 result-table cells differ — 6 are last-digit rounding; the one real move is `ss_-40c_2.97v` `i_max` (rail absorption excursion, a diagnostic with no spec row) 2.036 → 3.890 mA. The bounded sanity checks (`dq_event_pc`, `t_eq_ns`, `i_pk_ma`) pass at all 27 points as before; overall stays PASS |
| vdd-full-pvt, dr0014-sampling schematic pair (first measured — #393 ran extracted pairs only and deferred these) | `20261117-023138-9318a2c` (ideal) / `20261117-023531-9318a2c` (V_DD net) | none — first measured pair of this arm on this deck | 27+27 points; no manifest bound crossed under the network; `compare_vdd.py` bounded rows move ≤ 0.11 Ω against ≥ 556× margins. The ideal arm reproduces the committed #615 schematic citation `20261020-231040-0bf0747` exactly (0 of 1620 cells differ) |
| vdd-full-pvt, adc-inl-dnl schematic pair (first measured) | `20261117-023919-9318a2c` / `20261117-024356-9318a2c` | none — first measured | 63+63 points; no bound crossed; every bounded INL/DNL measure moves ≤ 0.00024 LSB (≥ 3800× inside its margin). Ideal arm vs the committed #594 schematic record `20261105-065009-758b973`: 5 of 93 grid-summary cells differ, all last-digit |
| vdd-full-pvt, adc-power schematic pair (first measured) | `20261117-024911-9318a2c` / `20261117-025158-9318a2c` | none — first measured | 27+27 points; no bound crossed; `p_total` moves ≤ 1.07 µW against the 1000 µW bound. Ideal arm vs `20261105-050939-bca53f9`: 4 of 34 summary cells differ, last-digit |
| vdd-full-pvt, adc-enob-fft schematic pair (first measured) | `20261117-025418-9318a2c` / `20261117-025940-9318a2c` | none — first measured | 9+9 points, compared with `analyze_fft.py` over both arms' store-fetched raw logs: 8 of 9 corners byte-identical; `tt_125c_3.30v` moves SFDR 62.94 → 62.38 dB and ENOB 9.402 → 9.347 bits — still above both ratified bounds (≥ 62 dB, > 9.0), row statuses unchanged (`ss_125c_2.97v` remains the FAIL worst at 8.506 bits / 56.41 dB in both arms). Ideal arm matches the #594 citation's worst figures at printed precision |

No metric left a ratified bound anywhere in this tranche, so no follow-up
decision record is needed from it. The ENOB `tt_125c_3.30v` SFDR move is
flagged, not absorbed: it is the only corner where the V_DD network changes a
bounded figure at all, and it keeps 0.38 dB of margin.

The eight vdd-full-pvt records were taken one clean clone per arm at
`9318a2c`; the `characterization-summary.md` citation checker classes them
via 24 exact entries in `sim/tools/characterization_citation_exceptions.json`
(paired-arm campaign records, the same class issue #437 gave the #393
records). Two evidence-plumbing changes rode along in the same PR because
both were hit by this tranche's own mints and neither experiment could be
recorded without them: the runner no longer stores staged bytes that are
already committed (`drop_committed_duplicates`, first hit: the byte-identical
dr0014 batch-body snapshots), and `make_record.py` mints through the evidence
store instead of committing corners/ files (first hit: this tranche's
vdd-switching-event mint).

## Not re-qualified, with reason

| experiment | attempt | reason |
|---|---|---|
| vdd-full-pvt extracted pairs, adc-inl-dnl / adc-power / adc-enob-fft (`20261007-044826/044830`, `-072338/072514`, `-072654/072721`) | `run_full_pvt.sh adc-power-extracted` preflight, 2026-11-17 | **refused by the campaign's own preflight gate, not by the fleet**: #837 (PR #873, landed 2026-11-16) regenerated the five extracted decks over the new parasitics record, and no record pins the current bytes (`tb_adc_power_extracted.spice` sha256 `91c95d4c…` ≠ `85fbb272…` pinned by `20260923-102440-904af96`; same for the other two decks). The gate exists precisely to stop an "ideal arm reproduces the citation" claim from running different bytes, and its own remedy — "update the governing record in DECKS" — needs a fresh plain extracted record that only a post-#837 re-take can mint. That re-take is issue #867's scope (block PEX + the five extracted campaigns); re-run these three pairs after it lands, superseding the #393 records above |
| vdd-full-pvt extracted pair, dr0014-sampling | none needed here | already re-qualified by #615: `20261020-231428-0bf0747` supersedes the ideal arm `20261007-071907-800bf53` and `20261020-235636-0bf0747` supersedes the V_DD-network arm `20261007-072143-800bf53` (on the then-current remediated extraction; its own post-#837 re-take is likewise #867's) |
| vcm-full-pvt | none (README check only, as in the #620 section above) | unchanged: its governing records are `adc-inl-dnl`, `adc-power`, `dr0014-sampling`, `adc-enob-fft` records not yet re-qualified post-#837; re-running this campaign stays deferred until those are (#867 then this issue's remaining scope) |
| vdd-drive-impedance | none | unchanged: `gen_vdd_variant.py` is a deck generator, no records; `git grep c6d73a3` still has no hit in its directory. It WAS exercised for real: it generated the eight schematic V_DD-network decks this tranche ran |

## Tooling change (landed in the same PR)

`make_record.py` gained `--supersedes <record-id>` (with run_corners.py's
withholding rule: a run with no `ok` corner supersedes nothing), and signoff
item 9.analog was re-attested over the edit — report
`signoff/reports/20261117-005756-01e5d46f/`, record
`signoff/records/20261117-005756-01e5d46f.md`, no T1 row moved. This retires
the "Tooling change deferred" section above; the superseding
vdd-switching-event record's `Supersedes:` line is set by the tool, not by
hand.

## Follow-up

After #867 mints fresh governing records for the extracted decks, re-run the
three remaining vdd-full-pvt extracted pairs (`run_full_pvt.sh
<tag>-extracted` with `SUPERSEDES=<matching 20261007 record>`) — preflight
will pass once DECKS cites the new records. vcm-full-pvt follows after its
source decks are re-qualified post-#837. Issue #617 stays open for that
remainder; this section closes out items 1, 2 and the schematic half of
item 3 of its revised scope.


---

# Re-run (2026-12-28, verified on `feature/issue-617` @ `58677e0c`)

The #867 block is cleared (closed through #1440, which landed the 117-corner
block PEX on the current GDS and refreshed the 7.analog citation), and the
three #886 campaign re-takes this remainder waited on have minted fresh
clean-tree governing records on the current extraction
(`20261227-181227-015a77f8`): INL / DNL (#1433, PR #1444), Power (#1435, PR
#1443) and DR-0014 sampling (#1436). That is what unblocked the preflight
gate. Pinned PDK open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, fleet
runner klt 0.10.0 `[match]` against submitting host `klt 0.10.14.dev1524`,
ngspice 47, `KLT_SIM_BACKEND=batch`. No local grid anywhere in this pass.

## Tooling: the DECKS gate re-pinned

`sim/vdd-full-pvt/run_full_pvt.sh`'s extracted rows pinned September records
whose deck sha256 no longer matched the committed decks, so
`PREFLIGHT_ONLY=1 ./sim/vdd-full-pvt/run_full_pvt.sh` refused every run on
`main` (the same state #1435 fixed for `adc-power-extracted`). The
`dr0014-sampling-extracted` row now pins `20261227-221925-77e01c9` and the
`adc-inl-dnl-extracted` row pins `20261227-230925-d87a7b2`, the governing
records #1436 and #1433 minted on exactly these bytes; preflight passes for
those two rows and for `adc-power-extracted`. It still fails, by design, on
`adc-enob-fft-extracted`: that row pins `20260923-111149-904af96` because no
record on the current extraction exists for its deck (below). Because the
script is pinned by signoff item 9.analog, the edit was re-attested in the
same PR (`klt signoff --attest 9`, the pinned grader in a throwaway venv, then
`run_signoff.py --regen` with a new signoff record): signoff record
`signoff/records/20261228-040708-58677e0c.md` (165/165 checks), no T1 row moved.

## Re-qualified

| experiment | new record(s) | supersedes | old-vs-new |
|---|---|---|---|
| vdd-full-pvt, adc-inl-dnl-extracted pair (the one arm #867 left this issue to run) | `sim/adc-inl-dnl/records/20261228-034026-58677e0.md` (ideal control) / `20261228-031735-58677e0.md` (V_DD network) | `20261007-044826-800bf53` / `20261007-044830-800bf53` | 27 + 27 points, both PASS at 27/27, both clean at `58677e0c`. Paired same-commit: worst \|INL\| 0.256979 → 0.256954 LSB, worst \|DNL\| 0.206147 → 0.206152 LSB (both `ss_125c_2.97v`); largest bounded paired move 0.002695 LSB (`inl_t384_lsb`, `ff_125c_3.63v`), 282× inside its margin; `compare_vdd.py` reports no measurement leaving its bound under the network. Against September (ngspice-46 / `c6d73a3`, so layout + engine + PDK mixed): network worst \|INL\| 0.517513 → 0.256954 (−50.4 %), \|DNL\| 0.681199 → 0.206152 (−69.7 %), same transitions and corner. The terms that set those worst figures moved toward zero by half or more; 9 of the 27 bounded measures moved slightly away from zero in both arms, largest `inl_t640_lsb` 0.1511 → 0.1786 LSB (+18 %, 5.6× inside its bound). The ideal control reproduces #1433's governing record on 0 of 85 × 27 cells. Full tables: `sim/vdd-full-pvt/README.md`, "Re-take on the current extraction: the INL / DNL pair" |
| vdd-full-pvt, adc-power-extracted pair | `20261227-221712-77e01c9` / `20261227-223639-77e01c9` | `20260923-102440-904af96` / `20261007-072514-800bf53` | not run here: already re-qualified by #1435 (PR #1443), both arms at `77e01c9`, 27/27 PASS. Power verdict PASS unchanged; governing figure 218.6 → 229.5 µW (ideal) / 286.7 µW (network); the mid-scale comparator-current excursions are stated there, not absorbed |
| vdd-full-pvt, dr0014-sampling-extracted pair | `20261227-221925-77e01c9` / `20261227-223624-ee255f6` | `20261020-231428-0bf0747` / `20261020-235636-0bf0747` | not run here: already re-qualified by #1436, both arms on the current extraction, 27/27 PASS. Gain-error verdict unchanged; `sim/dr0014-sampling/investigations/20261227-issue-1436-extraction-refresh.md` |

No metric left a ratified bound in any of the three pairs, so no follow-up
decision record arises from this tranche. The two new INL / DNL records are
excepted against their governing citations in
`sim/tools/characterization_citation_exceptions.json` (paired V_DD-network
arms, the same shape as the #1435 Power pair).

## Fleet-infrastructure trail (re-submitted, nothing partial recorded)

- First attempt, the blocking path through `run_full_pvt.sh` itself: 4 of 6
  jobs launched; the 3.63 V member of each arm sat `pending` past the 600 s
  launch window (`not_launched`) and `run_corners.py` minted two 18/27
  `ERROR` records (`20261228-030142-58677e0`, `20261228-030143-58677e0`).
  Never committed: a partial rail is not a grid. The two orphaned fleet jobs
  were cancelled before the re-run (`klt-sim-1fd4656afd8f`, pending;
  `klt-sim-dfd738510e2a`, just launched) -- infrastructure, not a result.
- Re-submitted through the deferred `--submit-only` / `--collect` path (issue
  #1373) with the argv the script assembles, its provenance and note strings
  captured verbatim from that attempt's record; the script has no hook for
  `--submit-only`, which is the gap #1435 hit too. All six jobs `done`.
- The two collects reserved one record id between them (`20261228-031735-58677e0`:
  one start second, one commit), so the first ideal collect was discarded and
  the ideal arm submitted once more (jobs `klt-sim-53204520170c` /
  `klt-sim-4dbc18bef7fe` / `klt-sim-c39fa3be52c3`). The discarded control
  (jobs `klt-sim-6debc24499a1` / `klt-sim-c2a373cfd03c` / `klt-sim-5e79f29c5598`,
  27/27 PASS, 679 s) reproduced #1433's governing record exactly, as the
  committed one does. Its 37 stored objects are orphaned in the artifact
  store, referenced by no committed manifest.

## Not re-qualified, with reason

| experiment | attempt | reason |
|---|---|---|
| vdd-full-pvt, adc-enob-fft-extracted pair (`20261007-072654/072721`) | `PREFLIGHT_ONLY=1 ./sim/vdd-full-pvt/run_full_pvt.sh adc-enob-fft-extracted`, 2026-12-28 | refused by the campaign's own preflight gate: the committed `tb_adc_enob_fft_extracted.spice` (sha256 `d9a196fa…`) has no governing record on the current extraction. The ENOB/SFDR campaign's own re-take is #1434 (open, part of #886); until it mints one, the ideal arm cannot "reproduce the citation" and the row stays pinned to `20260923-111149-904af96` on purpose. Re-run this pair after #1434 lands, superseding the two #393 records named here |
| vcm-full-pvt | README check only, as in both sections above -- no run needed now | every pair this campaign ran already carries an `f6eeac7` record minted by another issue: `adc-inl-dnl` schematic `vcmnet` `20261122-153841-58fdbe8` and `adc-power` schematic `vcmnet` `20261122-065245-908b343` (#594), `dr0014-sampling` schematic `vcmnet` `20261020-235634-0bf0747` (#615), and the extracted INL / DNL pair `20261227-230925` / `20261227-230945-d87a7b2` on the current extraction (#1433). Its two never-run arms (`adc-power-extracted` and `adc-enob-fft` `vcmnet`) stay "wired, deferred" for the reasons its README already records; `PREFLIGHT_ONLY=1 ./sim/vcm-full-pvt/run_full_pvt.sh` passes. Nothing here depends on the old PDK |
| vdd-drive-impedance | none | unchanged: `gen_vdd_variant.py` is a deck generator with no records. Exercised for real again here: it generated this tranche's V_DD-network deck (variant sha256 `b8f8ac33…`) |

## Follow-up

After #1434 mints the ENOB/SFDR governing record on the current extraction,
re-pin `run_full_pvt.sh`'s `adc-enob-fft-extracted` row to it and run that
pair (`TIMEOUT=14400`, per the README) superseding `20261007-072654` /
`20261007-072721`; that is the last extracted pair of this campaign on an
old-PDK record. This section closes out item 1 of the revised scope for the
three decks whose re-takes have landed, and item 2 as a README check.
