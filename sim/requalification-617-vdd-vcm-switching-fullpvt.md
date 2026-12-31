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
#1443) and DR-0014 sampling (#1436). That is what unblocked the INL / DNL preflight
gate. Pinned PDK open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, fleet
runner klt 0.10.0 `[match]` against submitting host `klt 0.10.14.dev1524`,
ngspice 47, `KLT_SIM_BACKEND=batch`. No local grid anywhere in this pass.

## Tooling: the DECKS gate re-pinned

`sim/vdd-full-pvt/run_full_pvt.sh`'s `adc-inl-dnl-extracted` row pinned a
September record whose deck sha256 no longer matched the committed deck, so
its preflight refused every run on `main` (the same state #1435 fixed for
`adc-power-extracted`). That row now pins `20261227-230925-d87a7b2`, the
governing record #1433 minted on exactly these bytes and the one
`sim/characterization-summary.md` cites. Preflight history of the four extracted rows, run per tag with each revision's
own files (exit 0 passes, exit 2 is a deck sha256 mismatch):

| revision | sampling | INL / DNL | Power | ENOB |
|---|---:|---:|---:|---:|
| `58677e0c` (the simulated commit) | 0 | 0 | 0 | 2 |
| `ae8853bd` (published sampling citation restored) | 2 | 0 | 0 | 2 |
| `6b9494e2` (after #1458) | 2 | 2 | 2 | 2 |

- At `58677e0c` the `dr0014-sampling-extracted` row pinned #1436's
  `20261227-221925-77e01c9`, which matches that revision's deck (`3fb22086…`).
  Its pass validated that record, not the published Gain error citation.
- From `ae8853bd` the row pins the published citation,
  `20261020-233008-0bf0747` (deck `4fea809d…`), and fails by design against the
  same deck: the summary does not cite the newer record yet (#886), and the
  preflight asserts reproduction of a published figure. Move the pin together
  with that citation.
- `adc-enob-fft-extracted` pins `20260923-111149-904af96` at all three
  revisions. #1434 has since merged a record on the `58677e0c` extraction; the
  pin has not been moved (below).

**Those results do not carry to this branch after merging #1458**, which
re-extracted the decks. At `e601fefa`, `PREFLIGHT_ONLY=1` run separately for each
of the four extracted tags exits 2 on a deck sha256 mismatch:

| tag | committed deck | pinned record's deck |
|---|---|---|
| `dr0014-sampling-extracted` | `64d51cda…` | `4fea809d…` |
| `adc-inl-dnl-extracted` | `db6abd10…` | `0ecb3eec…` |
| `adc-power-extracted` | `1569b5b9…` | `1e9ab821…` |
| `adc-enob-fft-extracted` | `4b2d461e…` | `b0baf132…` |

Because the
script is pinned by signoff item 9.analog, the edit was re-attested in the
same PR (`klt signoff --attest 9`, the pinned grader in a throwaway venv, then
`run_signoff.py --regen` with a new signoff record): signoff record
`signoff/records/20261228-051142-00213da4.md` (165/165 checks), no T1 row moved.

## Re-qualified

| experiment | new record(s) | supersedes | old-vs-new |
|---|---|---|---|
| vdd-full-pvt, adc-inl-dnl-extracted pair (the one arm #867 left this issue to run) | `sim/adc-inl-dnl/records/20261228-034026-58677e0.md` (ideal control) / `20261228-031735-58677e0.md` (V_DD network) | `20261007-044826-800bf53` / `20261007-044830-800bf53` | 27 + 27 points, both PASS at 27/27, both clean at `58677e0c`. Paired same-commit: worst \|INL\| 0.256979 → 0.256954 LSB, worst \|DNL\| 0.206147 → 0.206152 LSB (both `ss_125c_2.97v`); largest paired INL / DNL move 0.002695 LSB (`inl_t384_lsb`, `ff_125c_3.63v`), 282× inside its margin; `compare_vdd.py` reports no measurement leaving its bound under the network. Against October 7 (ngspice-46 / `c6d73a3`, so layout + engine + PDK mixed): network worst \|INL\| 0.517513 → 0.256954 (−50.4 %), \|DNL\| 0.681199 → 0.206152 (−69.7 %), same transitions and corner. The terms that set those worst figures moved toward zero by half or more; 9 of the 27 bounded measures moved slightly away from zero in both arms, largest `inl_t640_lsb` 0.1511 → 0.1786 LSB (+18 %, 5.6× inside its bound). The ideal control differs from #1433's governing record in 0 of 2,241 stored measurement cells (83 columns × 27 corners). Old-vs-new movement against October 7 and its disposition: "Movement beyond the reporting tolerance" below. Full tables: `sim/vdd-full-pvt/README.md`, "Re-take on the current extraction: the INL / DNL pair" |
| vdd-full-pvt, adc-power-extracted pair | `20261227-221712-77e01c9` / `20261227-223639-77e01c9` | `20260923-102440-904af96` / `20261007-072514-800bf53` | not run here: already re-qualified by #1435 (PR #1443), both arms at `77e01c9`, 27/27 PASS. Power verdict PASS unchanged; governing figure 218.6 → 229.5 µW (ideal) / 286.7 µW (network); the mid-scale comparator-current excursions are stated there, not absorbed |
| vdd-full-pvt, dr0014-sampling-extracted pair | `20261227-221925-77e01c9` / `20261227-223624-ee255f6` | `20261020-231428-0bf0747` / `20261020-235636-0bf0747` | not run here: already re-qualified by #1436, both arms on extraction `20261227-181227-015a77f8`, 27/27 PASS. Gain-error verdict unchanged; `sim/dr0014-sampling/investigations/20261227-issue-1436-extraction-refresh.md` |

No metric left a ratified bound in any of the three pairs, so no follow-up
decision record arises from this tranche.

### Movement beyond the reporting tolerance (INL / DNL, October 7 → 2026-12-28)

**Tolerance.** The one sibling #1436 used
(`sim/dr0014-sampling/requal_delta.py`): a term is *moved* when
|new − old| > max(0.001 LSB, 1 % of the larger magnitude) at any corner. It is
a reporting threshold, not a spec bound.

**Moved: 58 of the 83 measurement columns, in both arms**, each judged in its
own unit: 25 of the 27 `inl_t*`/`dnl_*` terms (only `inl_t1_lsb` and
`inl_t1023_lsb` stay inside), 18 `decerr_t*`, 14 `terr_t*` and
`vref_droop_mv`. The other 25 (`code_t*`, four `terr_t*`, `gain_err_lsb` and the
two `inl_t*` above) stay inside it. The per-term tables are
[below](#per-term-movement-inl--dnl-october-7--2026-12-28). The largest moves, all
at `ss_125c_2.97v` in the ideal arm, are `dnl_t767_t768_lsb` 0.681240 →
0.152897 LSB (0.528343), `inl_t768_lsb` 0.517545 → 0.066708 LSB (0.450837) and
`dnl_t768_t769_lsb` −0.462025 → −0.012506 LSB (0.449519). Against the 0.5 LSB
stretch target, each arm goes from one corner missing it (`ss_125c_2.97v`) to
none.

**Disposition (#617): accepted without attribution**, recorded in
[`sim/adc-inl-dnl/investigations/20261228-issue-1459-moved-measurement-disposition.md`](adc-inl-dnl/investigations/20261228-issue-1459-moved-measurement-disposition.md)
(#1459): layout, parasitic extractor, ngspice and open_pdks changed together
between the two baselines, no committed comparison splits that full interval by factor on the
extracted deck (partial isolations are listed in the note),
and the 58 columns are accepted on the records' own verdicts. That note's
companion script reproduces the two per-term tables below. Here,
`tb.json` defines 83 measurements and limits 65 of them; all 65 are inside their
bounds at every corner in both arms. The 18 `terr_t*` columns have no manifest
limit, and 14 of them moved beyond the reporting tolerance; the note covers them
too. The ratified
verdict is unchanged, and no bound moves. The movement is **not attributed**: the
October 7 baselines differ from these runs in layout (re-extracted since, #837 /
#867), extractor (klayout-tools 0.5.0 → 0.10.0), engine (ngspice-46 → 47) and
PDK (`c6d73a3` → `f6eeac7`) at once, and ran locally where these ran on the
batch fleet. The two
new INL / DNL records are excepted against their governing citations in
`sim/tools/characterization_citation_exceptions.json` (paired V_DD-network
arms, the same shape as the #1435 Power pair).

**Later change on `main`.** #1458 re-extracted the deck after these runs, so
`run_full_pvt.sh`'s `adc-inl-dnl-extracted` preflight (described above as
passing) fails again on the deck hash, and these records describe the
extraction current when they were measured (`20261227-181227-015a77f8`).

### Per-term movement (INL / DNL, October 7 → 2026-12-28)

Each cell is at the corner of that term's largest |new − old|. Ideal arm:
`20261007-044826-800bf53` → `20261228-034026-58677e0`. Network arm:
`20261007-044830-800bf53` → `20261228-031735-58677e0`. All values in LSB.

| term | ideal old → new | \|Δ\| | corner | moved | network old → new | \|Δ\| | corner | moved |
|---|---|---|---|---|---|---|---|---|
| `inl_t1_lsb` | 0.000000 → 0.000000 | 0.000000 | `tt_-40c_2.97v` | no | 0.000000 → 0.000000 | 0.000000 | `tt_-40c_2.97v` | no |
| `inl_t2_lsb` | -0.044847 → -0.045968 | 0.001121 | `ff_-40c_3.30v` | yes | -0.044862 → -0.045974 | 0.001111 | `ff_-40c_3.30v` | yes |
| `inl_t128_lsb` | -0.282174 → -0.238504 | 0.043670 | `ss_125c_2.97v` | yes | -0.282220 → -0.238482 | 0.043738 | `ss_125c_2.97v` | yes |
| `inl_t129_lsb` | -0.031193 → 0.009028 | 0.040221 | `tt_-40c_3.30v` | yes | -0.031204 → 0.009090 | 0.040293 | `tt_-40c_3.30v` | yes |
| `inl_t255_lsb` | -0.303182 → -0.256979 | 0.046203 | `ss_125c_2.97v` | yes | -0.303220 → -0.256954 | 0.046266 | `ss_125c_2.97v` | yes |
| `inl_t256_lsb` | -0.054189 → -0.058990 | 0.004801 | `ff_125c_3.30v` | yes | -0.054200 → -0.058987 | 0.004787 | `ff_125c_3.30v` | yes |
| `inl_t257_lsb` | -0.009280 → -0.013023 | 0.003742 | `ff_125c_3.63v` | yes | -0.009272 → -0.013012 | 0.003739 | `ff_125c_3.63v` | yes |
| `inl_t384_lsb` | -0.288811 → -0.239704 | 0.049107 | `ss_125c_2.97v` | yes | -0.288840 → -0.239686 | 0.049154 | `ss_125c_2.97v` | yes |
| `inl_t511_lsb` | -0.271988 → -0.224514 | 0.047474 | `ss_125c_2.97v` | yes | -0.272023 → -0.224501 | 0.047522 | `ss_125c_2.97v` | yes |
| `inl_t512_lsb` | -0.021602 → -0.029261 | 0.007659 | `ff_27c_2.97v` | yes | -0.021433 → -0.029414 | 0.007981 | `ff_125c_3.30v` | yes |
| `inl_t513_lsb` | 0.039138 → 0.031748 | 0.007390 | `ff_125c_3.63v` | yes | 0.039150 → 0.031754 | 0.007396 | `ff_125c_3.63v` | yes |
| `inl_t640_lsb` | -0.082016 → -0.178637 | 0.096621 | `ss_125c_2.97v` | yes | -0.081997 → -0.178514 | 0.096517 | `ss_125c_2.97v` | yes |
| `inl_t767_lsb` | -0.020154 → -0.112185 | 0.092031 | `ss_-40c_3.63v` | yes | -0.020186 → -0.112171 | 0.091985 | `ss_-40c_3.63v` | yes |
| `inl_t768_lsb` | 0.517545 → 0.066708 | 0.450837 | `ss_125c_2.97v` | yes | 0.517513 → 0.066719 | 0.450794 | `ss_125c_2.97v` | yes |
| `inl_t769_lsb` | 0.076351 → 0.050105 | 0.026245 | `ff_125c_3.63v` | yes | 0.076369 → 0.050094 | 0.026276 | `ff_125c_3.63v` | yes |
| `inl_t896_lsb` | -0.508205 → -0.192506 | 0.315699 | `ss_125c_2.97v` | yes | -0.508218 → -0.192478 | 0.315740 | `ss_125c_2.97v` | yes |
| `inl_t1022_lsb` | -0.205609 → -0.143953 | 0.061656 | `ss_125c_2.97v` | yes | -0.205614 → -0.143957 | 0.061657 | `ss_125c_2.97v` | yes |
| `inl_t1023_lsb` | 0.000000 → 0.000000 | 0.000000 | `ff_125c_3.63v` | no | -0.000000 → 0.000000 | 0.000000 | `ss_-40c_3.63v` | no |
| `dnl_t1_t2_lsb` | -0.046789 → -0.047904 | 0.001115 | `ff_-40c_3.30v` | yes | -0.046804 → -0.047909 | 0.001105 | `ff_-40c_3.30v` | yes |
| `dnl_t128_t129_lsb` | 0.250211 → 0.206147 | 0.044064 | `ss_125c_2.97v` | yes | 0.250212 → 0.206152 | 0.044060 | `ss_125c_2.97v` | yes |
| `dnl_t255_t256_lsb` | 0.252185 → 0.205125 | 0.047060 | `ss_125c_2.97v` | yes | 0.252196 → 0.205125 | 0.047071 | `ss_125c_2.97v` | yes |
| `dnl_t256_t257_lsb` | 0.038233 → 0.039858 | 0.001625 | `tt_27c_3.63v` | yes | 0.035612 → 0.037120 | 0.001508 | `ss_-40c_3.63v` | yes |
| `dnl_t511_t512_lsb` | 0.247704 → 0.200046 | 0.047658 | `ss_125c_2.97v` | yes | 0.247959 → 0.199524 | 0.048435 | `ss_125c_2.97v` | yes |
| `dnl_t512_t513_lsb` | 0.056467 → 0.057977 | 0.001510 | `ff_27c_2.97v` | yes | 0.056473 → 0.057968 | 0.001495 | `ff_27c_2.97v` | yes |
| `dnl_t767_t768_lsb` | 0.681240 → 0.152897 | 0.528343 | `ss_125c_2.97v` | yes | 0.681199 → 0.152916 | 0.528283 | `ss_125c_2.97v` | yes |
| `dnl_t768_t769_lsb` | -0.462025 → -0.012506 | 0.449519 | `ss_125c_2.97v` | yes | -0.462010 → -0.012512 | 0.449498 | `ss_125c_2.97v` | yes |
| `dnl_t1022_t1023_lsb` | 0.203653 → 0.142002 | 0.061651 | `ss_125c_2.97v` | yes | 0.203658 → 0.142006 | 0.061652 | `ss_125c_2.97v` | yes |

### Per-term movement (other columns, October 7 → 2026-12-28)

Same record pairs and tolerance as above; only the columns that moved are
listed. `decerr_t*` and `terr_t*` are in LSB, `vref_droop_mv` in mV.

| term | ideal old → new | \|Δ\| | corner | moved | network old → new | \|Δ\| | corner | moved |
|---|---|---|---|---|---|---|---|---|
| `decerr_t1_lsb` | 11.9709 → 12.2762 | 0.3053 | `ff_-40c_2.97v` | yes | 11.9712 → 12.2762 | 0.305 | `ff_-40c_2.97v` | yes |
| `decerr_t2_lsb` | 11.9433 → 12.248 | 0.3047 | `ff_-40c_2.97v` | yes | 11.9438 → 12.248 | 0.3042 | `ff_-40c_2.97v` | yes |
| `terr_t128_lsb` | 0.486778 → 0.531755 | 0.044977 | `ss_125c_2.97v` | yes | 0.486783 → 0.531753 | 0.04497 | `ss_125c_2.97v` | yes |
| `decerr_t128_lsb` | 8.56761 → 8.81225 | 0.24464 | `ff_27c_2.97v` | yes | 8.56767 → 8.81219 | 0.24452 | `ff_27c_2.97v` | yes |
| `terr_t129_lsb` | 0.735662 → 0.778959 | 0.043297 | `tt_-40c_3.30v` | yes | 0.735656 → 0.778982 | 0.043326 | `tt_-40c_3.30v` | yes |
| `decerr_t129_lsb` | 8.64209 → 8.8765 | 0.23441 | `ff_27c_2.97v` | yes | 8.64213 → 8.8767 | 0.23457 | `ff_27c_2.97v` | yes |
| `terr_t255_lsb` | 0.217347 → 0.265457 | 0.04811 | `ss_125c_2.97v` | yes | 0.217353 → 0.265462 | 0.048109 | `ss_125c_2.97v` | yes |
| `decerr_t255_lsb` | 5.52331 → 5.70079 | 0.17748 | `ff_125c_2.97v` | yes | 5.52331 → 5.70079 | 0.17748 | `ff_125c_2.97v` | yes |
| `decerr_t256_lsb` | 5.55977 → 5.7253 | 0.16553 | `ff_125c_3.30v` | yes | 5.55961 → 5.7253 | 0.16569 | `ff_125c_3.30v` | yes |
| `decerr_t257_lsb` | 5.53766 → 5.70267 | 0.16501 | `ff_125c_3.30v` | yes | 5.53764 → 5.70262 | 0.16498 | `ff_125c_3.30v` | yes |
| `terr_t384_lsb` | -0.0206179 → 0.0310061 | 0.051624 | `ss_125c_2.97v` | yes | -0.0206104 → 0.031008 | 0.0516184 | `ss_125c_2.97v` | yes |
| `decerr_t384_lsb` | 2.40065 → 2.50891 | 0.10826 | `ss_27c_2.97v` | yes | 2.40066 → 2.50891 | 0.10825 | `ss_27c_2.97v` | yes |
| `terr_t511_lsb` | -0.252218 → -0.201627 | 0.050591 | `ss_125c_2.97v` | yes | -0.252223 → -0.201626 | 0.050597 | `ss_125c_2.97v` | yes |
| `decerr_t511_lsb` | 5.10476 → 5.25861 | 0.15385 | `ff_-40c_3.63v` | yes | 5.10471 → 5.25851 | 0.1538 | `ff_-40c_3.63v` | yes |
| `terr_t512_lsb` | -0.00201191 → 0.000950199 | 0.00296211 | `ff_-40c_2.97v` | yes | -0.00201135 → 0.000952383 | 0.00296373 | `ff_-40c_2.97v` | yes |
| `decerr_t512_lsb` | 4.9997 → 4.71448 | 0.28522 | `ss_125c_2.97v` | yes | 4.99938 → 4.71465 | 0.28473 | `ss_125c_2.97v` | yes |
| `terr_t513_lsb` | 0.0564459 → 0.0593938 | 0.0029479 | `ff_27c_3.63v` | yes | 0.0564469 → 0.0593993 | 0.0029524 | `ff_27c_3.63v` | yes |
| `decerr_t513_lsb` | 4.99721 → 4.71258 | 0.28463 | `ss_125c_2.97v` | yes | 4.9971 → 4.71204 | 0.28506 | `ss_125c_2.97v` | yes |
| `terr_t640_lsb` | -0.314582 → -0.407476 | 0.092894 | `ss_125c_2.97v` | yes | -0.314541 → -0.407361 | 0.09282 | `ss_125c_2.97v` | yes |
| `decerr_t640_lsb` | 2.89204 → 2.96437 | 0.07233 | `ff_-40c_3.63v` | yes | 2.892 → 2.96429 | 0.07229 | `ff_-40c_3.63v` | yes |
| `terr_t767_lsb` | -0.495565 → -0.584512 | 0.088947 | `ss_-40c_3.63v` | yes | -0.495581 → -0.58449 | 0.088909 | `ss_-40c_3.63v` | yes |
| `decerr_t767_lsb` | 5.57999 → 5.73073 | 0.15074 | `ff_-40c_3.63v` | yes | 5.57995 → 5.73064 | 0.15069 | `ff_-40c_3.63v` | yes |
| `terr_t768_lsb` | 0.0345993 → -0.411905 | 0.446504 | `ss_125c_2.97v` | yes | 0.0345831 → -0.411899 | 0.446482 | `ss_125c_2.97v` | yes |
| `decerr_t768_lsb` | 5.51055 → 5.67281 | 0.16226 | `ff_-40c_3.63v` | yes | 5.5105 → 5.67279 | 0.16229 | `ff_-40c_3.63v` | yes |
| `terr_t769_lsb` | -0.405881 → -0.419495 | 0.013614 | `ff_125c_3.63v` | yes | -0.405885 → -0.41951 | 0.013625 | `ff_125c_3.63v` | yes |
| `decerr_t769_lsb` | 5.53179 → 5.6947 | 0.16291 | `ff_-40c_3.63v` | yes | 5.53173 → 5.69468 | 0.16295 | `ff_-40c_3.63v` | yes |
| `terr_t896_lsb` | -1.24153 → -0.920894 | 0.320636 | `ss_125c_2.97v` | yes | -1.24154 → -0.920866 | 0.320674 | `ss_125c_2.97v` | yes |
| `decerr_t896_lsb` | 8.33996 → 8.57218 | 0.23222 | `ff_-40c_3.63v` | yes | 8.33992 → 8.57209 | 0.23217 | `ff_-40c_3.63v` | yes |
| `terr_t1022_lsb` | -1.1854 → -1.11821 | 0.06719 | `ss_125c_2.97v` | yes | -1.18541 → -1.11821 | 0.0672 | `ss_125c_2.97v` | yes |
| `decerr_t1022_lsb` | 11.0893 → 11.4021 | 0.3128 | `ff_-40c_3.63v` | yes | 11.0893 → 11.402 | 0.3127 | `ff_-40c_3.63v` | yes |
| `terr_t1023_lsb` | -0.979312 → -0.963294 | 0.016018 | `ff_125c_3.63v` | yes | -0.979342 → -0.963296 | 0.016046 | `ff_125c_3.63v` | yes |
| `decerr_t1023_lsb` | 11.1549 → 11.4797 | 0.3248 | `ff_-40c_2.97v` | yes | 11.0217 → 11.3465 | 0.3248 | `ff_-40c_3.63v` | yes |
| `vref_droop_mv` | 0.602 → 0.549735 | 0.052265 | `ff_125c_3.63v` | yes | 0.602 → 0.549769 | 0.052231 | `ff_125c_3.63v` | yes |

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
  27/27 PASS, 679 s) matched #1433's governing record in every stored
  measurement cell, as the committed one does. Its manifest was not committed. The
  store addresses objects by content and object reachability was not checked, so
  no orphan count is given.

## Not re-qualified, with reason

| experiment | attempt | reason |
|---|---|---|
| vdd-full-pvt, adc-enob-fft-extracted pair (`20261007-072654/072721`) | `PREFLIGHT_ONLY=1 ./sim/vdd-full-pvt/run_full_pvt.sh adc-enob-fft-extracted`, 2026-12-28 | refused by the campaign's own preflight gate: the committed `tb_adc_enob_fft_extracted.spice` (sha256 `d9a196fa…`) has no governing record on the current extraction. The ENOB/SFDR campaign's own re-take, #1434, merged after this attempt: `sim/adc-enob-fft/records/20261228-041442-a70a81e.md` ran that deck and is the governing citation. #1458 has since changed the deck (now `4b2d461e…`), so that record does not match it either. The pair was not re-run here and remains under #617, to supersede the two #393 records named here (see "Follow-up") |
| vcm-full-pvt | README check only, as in both sections above -- no run needed now | every pair this campaign ran already carries an `f6eeac7` record minted by another issue: `adc-inl-dnl` schematic `vcmnet` `20261122-153841-58fdbe8` and `adc-power` schematic `vcmnet` `20261122-065245-908b343` (#594), `dr0014-sampling` schematic `vcmnet` `20261020-235634-0bf0747` (#615), and the extracted INL / DNL pair `20261227-230925` / `20261227-230945-d87a7b2` on extraction `20261227-181227-015a77f8` (#1433, before #1458). Its two never-run arms (`adc-power-extracted` and `adc-enob-fft` `vcmnet`) stay "wired, deferred" for the reasons its README already records; `PREFLIGHT_ONLY=1 ./sim/vcm-full-pvt/run_full_pvt.sh` passes. Nothing here depends on the old PDK |
| vdd-drive-impedance | none | unchanged: `gen_vdd_variant.py` is a deck generator with no records. Exercised for real again here: it generated this tranche's V_DD-network deck (variant sha256 `b8f8ac33…`) |

## Follow-up

When #886 moves the Gain error citation, re-pin the `dr0014-sampling-extracted`
row with it, to a record that ran the then-committed deck.

The `adc-enob-fft-extracted` pair is the last extracted pair of this campaign on
an old-PDK record. Do **not** pin it to `20261228-041442-a70a81e`: that record
ran deck sha256 `d9a196fa…`, and the committed deck is `4b2d461e…`. Before the
pair can run, both of these are needed:

1. **A governing ENOB / SFDR record for the committed deck.** None exists on this
   branch: no file under `sim/adc-enob-fft/records/` names `4b2d461e…`.
2. **A driver grid that matches that record's coverage.** `20261228-041442-a70a81e`
   covers 27 points (−40, 27 and 125 °C), while the two ENOB rows of
   `run_full_pvt.sh` pass `--temps 125` (9 points). If the next governing record
   also covers 27, either widen those rows to match or state that the pair
   reproduces only its 125 °C subset.

Then pin the row to that record and run the pair (`TIMEOUT=14400`, per the
README), superseding `20261007-072654` / `20261007-072721`. This section closes
out item 1 of the revised scope for the INL / DNL, Power and DR-0014 sampling
re-takes as of extraction `20261227-181227-015a77f8`, and item 2 as a README
check.

## Re-run (2026-12-29): `adc-enob-fft` extracted, ideal arm only

**The V_DD pair is still not complete.** The ideal-supply arm ran; the
V_DD-network arm was refused fleet capacity and minted no record.

**Extraction measured:** `20261227-181227-015a77f8`, deck sha256 `d9a196fa…`,
the deck of the published citation `20261228-041442-a70a81e`. **It is not
current:** #1458 has since changed the committed deck (`4b2d461e…`).

| arm | record | fleet jobs | outcome |
|---|---|---|---|
| ideal | `20261229-122211-a70a81e` (supersedes `20261007-072654-800bf53`) | `klt-sim-c3fafd735d5e`, `klt-sim-f0674a5f3365`, `klt-sim-0a701038147f` | 9/9 points, PASS (capture validity), open_pdks `f6eeac7`, batch fleet |
| V_DD network | none; `20261007-072721-800bf53` is **not** superseded | cancelled unfinished | `batch_no_capacity` / `batch_concurrency_cap`; the three supplies never ran together to completion |

No point ran on the dispatch host. How it was run: a clean clone at
`a70a81e05044108305e3ec361c1fa74b6435f4a2` (on `main`), with an untracked copy
of `run_full_pvt.sh` whose `adc-enob-fft-extracted` row named
`20261228-041442-a70a81e` as its governing record and added
`--backend batch --capacity-retries 8`; `TIMEOUT=14400`. The committed script
is unchanged. The new record's note calls it a paired control: **its pair does
not exist yet.**

### Ideal arm against the governing record

The grid is the campaign's 125 °C subset, 9 of the governing record's 27
points. On those 9 points all 675 numeric cells of the two result tables are
equal, and `sim/tools/fft_record_delta.py` shows no ENOB or SFDR move. No
mismatch. The other 18 points were not re-run.

### Old against new, ideal arm, 125 °C

`analyze_fft.py --sigma-extra-lsb 0.0488`. Old is `20261007-072654-800bf53`
(open_pdks `c6d73a3`, extraction of `20260923-111149-904af96`).

| corner | ENOB composed, bits, old → new | SFDR, dB, old → new |
|---|---|---|
| `tt_125c_2.97v` | 9.118 → 9.453 | 62.58 → 64.40 |
| `tt_125c_3.30v` | 9.227 → 9.490 | 62.82 → 65.69 |
| `tt_125c_3.63v` | 8.855 → 9.597 | 61.47 → 64.52 |
| `ss_125c_2.97v` | 8.969 → 9.213 | 61.09 → 61.27 |
| `ss_125c_3.30v` | 9.172 → 9.358 | 62.96 → 63.32 |
| `ss_125c_3.63v` | 9.125 → 9.413 | 64.08 → 65.56 |
| `ff_125c_2.97v` | 9.247 → 9.451 | 60.41 → 66.89 |
| `ff_125c_3.30v` | 9.281 → 9.234 | 63.64 → 64.55 |
| `ff_125c_3.63v` | 9.247 → 9.124 | 60.48 → 63.48 |

- Worst composed ENOB: 8.855 → 9.124 bits; points at or below 9.0: 2 → 0 of 9.
- Worst SFDR: 60.41 → 61.27 dB; points below 62 dB: 4 → 1 of 9. **The SFDR row
  still fails** (`ss_125c_2.97v`).

The PDK and the extraction both changed between the two records, so these moves
are not attributed to either. The new values equal the already published
citation at every shared point, so no new moved-metric follow-up is filed.

### Arm against arm

Not available: there is no V_DD-network record on `f6eeac7`. The old pair's
"identical" result is not carried over to this PDK or extraction.

### What is left under #617

Run the V_DD-network arm from `a70a81e0` on deck `d9a196fa…` (or, if a newer
governing ENOB / SFDR record exists by then, both arms on its deck),
superseding `20261007-072721-800bf53`.

## Re-run (2026-12-31): `adc-enob-fft` extracted, V_DD-network arm

This completes the V_DD pair that the 2026-12-29 section left open.

**Extraction measured:** `20261227-181227-015a77f8`, deck sha256 `d9a196fa…`,
the same as the ideal arm and the published citation
`20261228-041442-a70a81e`. **It is not current:** #1458 has since changed the
committed deck (`4b2d461e…`), and nothing here describes that layout.

| arm | record | fleet jobs | outcome |
|---|---|---|---|
| ideal | `20261229-122211-a70a81e` (supersedes `20261007-072654-800bf53`) | as in the 2026-12-29 section | 9/9 points |
| V_DD network | `20261231-173416-a70a81e` (supersedes `20261007-072721-800bf53`) | `klt-sim-316ce57fa104`, `klt-sim-a59c36fdc156`, `klt-sim-c61629976167` | 9/9 points, PASS (capture validity), open_pdks `f6eeac7`, batch fleet |

No point ran on the dispatch host. Run as the ideal arm was (clean clone at
`a70a81e0`, untracked copy of `run_full_pvt.sh` with the row re-pinned and
`--backend batch --capacity-retries 8`, `TIMEOUT=14400`), with `ARMS=vddnet`.
The arms were taken two days apart and under different toolchains: klt client
`0.10.16.dev169` with runner 0.10.0 (ideal), klt client `0.10.18.dev19` with
runner 0.10.9 (network). PDK and ngspice major version (47) are the same.

### Arm against arm

`analyze_fft.py --sigma-extra-lsb 0.0488` prints the same SNDR, ENOB, SFDR,
THD and amplitude for both arms at all 9 corners, so the table below is the
network arm's too. All 64 output codes match at every corner. Of the 675
numeric cells in the result tables (75 columns × 9 corners), 665 match and 10
differ, all in `vref_droop_mv` or a `decerr_*` column, by at most 0.002 in the
column's own units.

### Old against new, V_DD-network arm, 125 °C

Old is `20261007-072721-800bf53` (open_pdks `c6d73a3`, extraction of
`20260923-111149-904af96`).

| corner | ENOB composed, bits, old → new | SFDR, dB, old → new |
|---|---|---|
| `tt_125c_2.97v` | 9.118 → 9.453 | 62.58 → 64.40 |
| `tt_125c_3.30v` | 9.227 → 9.490 | 62.82 → 65.69 |
| `tt_125c_3.63v` | 8.855 → 9.597 | 61.47 → 64.52 |
| `ss_125c_2.97v` | 8.969 → 9.213 | 61.09 → 61.27 |
| `ss_125c_3.30v` | 9.172 → 9.358 | 62.96 → 63.32 |
| `ss_125c_3.63v` | 9.125 → 9.413 | 64.08 → 65.56 |
| `ff_125c_2.97v` | 9.247 → 9.451 | 60.41 → 66.89 |
| `ff_125c_3.30v` | 9.281 → 9.234 | 63.64 → 64.55 |
| `ff_125c_3.63v` | 9.247 → 9.124 | 60.48 → 63.48 |

- Worst composed ENOB: 8.855 → 9.124 bits; points at or below 9.0: 2 → 0 of 9.
- Worst SFDR: 60.41 → 61.27 dB; points below 62 dB: 4 → 1 of 9. **The SFDR row
  still fails** (`ss_125c_2.97v`).

The PDK and the extraction both changed between old and new, so these moves are
not attributed to either. The new values are the same as the ideal arm's and
equal the published citation at every shared point. The citation's own
comparison starts from a different baseline (`20261123-074332-78a2985`), so it
does not record this movement: at `ff_125c_3.63v` composed ENOB goes 9.076 →
9.124 bits there and 9.247 → 9.124 bits here. The old-to-new movement of the
network records is filed as
[#1502](https://github.com/2AMLogic/gf180-sar-adc/issues/1502), cause open. The
network itself moves no ENOB or SFDR figure on this extraction.

### What is left under #617

No run. The `adc-enob-fft` extracted pair was the last one outstanding.
