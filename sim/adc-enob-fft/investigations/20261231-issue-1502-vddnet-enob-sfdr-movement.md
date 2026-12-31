# Issue #1502 -- why the extracted V_DD-network ENOB/SFDR moved from October to December

**Finding.** At the four corners tested, the movement between
`20261007-072721-800bf53` and `20261231-173416-a70a81e` comes entirely from the
**deck**, and within the deck entirely from the extracted `ADC_TOP` subcircuit.
The open_pdks revision, the ngspice compatibility mode and the simulator /
capture environment contribute **zero**: not a single code changes with any of
them. Which change *inside* `ADC_TOP` is responsible is **not** resolved here
(see "What is not resolved").

This is an investigation, not a record. It makes no spec verdict and describes
neither arm's deck as the current layout.

## Method

The two historical network decks and the two PDK model sets were crossed, and
each cell was run under both compatibility settings the two eras used:

| factor | old | new |
|---|---|---|
| network deck (source sha256) | `a26ae38e406297db57f92d4a253f66596506c1ae67c71ecf7472903c7446339c` | `1101f1422d857f579e92dd3c55523ecffd60346521c8a7b7922b490ce7f92d42` |
| base extracted deck (sha256) | `b0baf1325167d110677bf5f5d8ce4156c8b138ba9d6c9f64fe1846ef5c04ef75` | `d9a196fa4268965921e34b5b574e9048314686d6a5a788c1a4f636ad7b88c69f` (at `a70a81e05044108305e3ec361c1fa74b6435f4a2`) |
| extraction | `20260923-094816-904af96` | `20261227-181227-015a77f8` |
| open_pdks (gf180mcuD) | `c6d73a35f524070e85faff4a6a9eef49553ebc2b` | `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` |
| compat mode | `ngbehavior=hsa` (October) | none (December) |

2 decks x 2 model sets x 2 compat modes x 4 corners = **32 units**, all 125 °C:
`tt_125c_3.63v`, `ff_125c_2.97v`, `ff_125c_3.63v`, `ss_125c_2.97v`.

Common to all 32: batch fleet, `c7i.4xlarge` spot, ngspice 47 (binary sha256
`8b94cdad49b3cf0e3ff5ce20421ac44e9051e6aa4f1756d1d6144542ac3aaa3c`),
runner klt 0.10.9, client klt 0.10.18.dev50+g53f9c568d1d1, `num_threads=1`,
`numdgt=10`, and one analysis/measurement tail
([`capture-tail.cir`](20261231-issue-1502-data/capture-tail.cir)). Figures are
the 64-code, coherent bin 31, no-window FFT of
`testbench/analyze_fft.py` with a constant `--sigma-extra-lsb 0.0488`.

**PDK provenance.** The old models are the `common.tar.zst`
(`94b61a86fe0280fb9db568d853e3f2830f344579187cccc1af728ca24044a125`) and
`gf180mcu_fd_pr.tar.zst`
(`b930662ec308bf3e66507e8abcdd66a6fb54d399b42da3f6603ef9e994f46af2`) assets of
the chipfoundry/volare release
`gf180mcu-c6d73a35f524070e85faff4a6a9eef49553ebc2b`; both downloads match the
release's published digests. The new models are the worker's installed
`f6eeac7` set. Both were staged with each unit, so the runner's own PDK install
was not what either arm read:

| model file | c6d73a35 sha256 | f6eeac7 sha256 |
|---|---|---|
| `sm141064.ngspice` | `6edba54d23b38a2c60f8ffdbaa3eb75a7568c615e4820808969bd1121b77b1aa` | `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24` |
| `sm141064_mim` | `b7918b5ad4f4dad0ce5cb2fc08114e25b10ff5f9f827754334bb0bdfe2a89767` | `9b85cd009968d9aeb6b61046b24a63f39d6a463c4e4aee3949c8fd183c06666f` |
| `design.ngspice` | `091cb530bf85160a1f07878fb81f789ca367d018991c8ab41a584cd1a85c6692` | `7e222f050318388f37543a64fbd0be55cc15e4b93f57501a09f7c159c4c9e561` |

**Three kinds of digest.** The deck table above gives *source* digests (the
netlist without the snapshot's four-line provenance header). The *snapshot*
files including that header are
`6437e7fdf4ea27df23f01a63f29f611ed6d530c3ee62caad809e7dcf5fb6eae9` (October,
in git) and
`9a331c7aea841321f6998fa57c0b3661f15db9b6f5c1d82b4afcf64aba1a7a7d` (December,
manifest). The *generated execution bodies* this investigation ran are
different files again; every unit's deck and include digests, job id and engine
digest are in
[`results.json`](20261231-issue-1502-data/results.json) under `units.<id>.run`.

## Baselines, recomputed from raw logs

October logs are the ones committed under
`corners/20261007-072721-800bf53/`. December logs were restored from
`manifests/artifacts/adc-enob-fft-20261231-173416-a70a81e.manifest.json`; all
20 entries match their SHA-256.

| corner | ENOB composed, bits, old → new | delta | SFDR, dB, old → new | delta |
|---|---|---|---|---|
| `tt_125c_2.97v` | 9.118 → 9.453 | +0.335 | 62.58 → 64.40 | +1.82 |
| `tt_125c_3.30v` | 9.227 → 9.490 | +0.262 | 62.82 → 65.69 | +2.87 |
| `tt_125c_3.63v` | 8.855 → 9.597 | +0.742 | 61.47 → 64.52 | +3.05 |
| `ss_125c_2.97v` | 8.969 → 9.213 | +0.245 | 61.09 → 61.27 | +0.18 |
| `ss_125c_3.30v` | 9.172 → 9.358 | +0.186 | 62.96 → 63.32 | +0.36 |
| `ss_125c_3.63v` | 9.125 → 9.413 | +0.288 | 64.08 → 65.56 | +1.48 |
| `ff_125c_2.97v` | 9.247 → 9.451 | +0.204 | 60.41 → 66.89 | +6.48 |
| `ff_125c_3.30v` | 9.281 → 9.234 | −0.046 | 63.64 → 64.55 | +0.91 |
| `ff_125c_3.63v` | 9.247 → 9.124 | −0.123 | 60.48 → 63.48 | +2.99 |

Every endpoint value agrees with the table in the issue. A few deltas differ
from it in the last digit (`tt_125c_3.30v`, `ss_125c_2.97v`, `ff_125c_3.30v`
ENOB; `ff_125c_3.63v` SFDR) because the deltas here are taken before rounding,
not between the rounded endpoints.

The supply network itself changes no code in either era: at all nine corners
the October network codes equal the October ideal-arm codes
(`20261007-072654-800bf53`), and the December network codes equal both the
December ideal arm (`20261229-122211-a70a81e`) and the governing
`20261228-041442-a70a81e`.

## Controlled comparison

Values are identical in both compat modes.

| corner | metric | old deck, old PDK | old deck, new PDK | new deck, old PDK | new deck, new PDK | deck effect | PDK effect | interaction |
|---|---|---|---|---|---|---|---|---|
| `tt_125c_3.63v` | ENOB, bits | 8.855 | 8.855 | 9.597 | 9.597 | +0.742 | 0 | 0 |
| `tt_125c_3.63v` | SFDR, dB | 61.47 | 61.47 | 64.52 | 64.52 | +3.05 | 0 | 0 |
| `ff_125c_2.97v` | ENOB, bits | 9.247 | 9.247 | 9.451 | 9.451 | +0.204 | 0 | 0 |
| `ff_125c_2.97v` | SFDR, dB | 60.41 | 60.41 | 66.89 | 66.89 | +6.48 | 0 | 0 |
| `ff_125c_3.63v` | ENOB, bits | 9.247 | 9.247 | 9.124 | 9.124 | −0.123 | 0 | 0 |
| `ff_125c_3.63v` | SFDR, dB | 60.48 | 60.48 | 63.48 | 63.48 | +2.99 | 0 | 0 |
| `ss_125c_2.97v` | ENOB, bits | 8.969 | 8.969 | 9.213 | 9.213 | +0.245 | 0 | 0 |
| `ss_125c_2.97v` | SFDR, dB | 61.09 | 61.09 | 61.27 | 61.27 | +0.18 | 0 | 0 |

- **Code level.** For each deck and corner, the four (PDK x compat) units give
  the same 64 codes. Old deck against new deck differs in 57 or 58 of 64 codes.
- **Why the PDK effect is zero.** The two model files differ as bytes, but
  comparing `sm141064.ngspice` section by section as parameter/value pairs,
  after joining continuation lines and removing quoting and whitespace, leaves
  no difference in any of the 50 sections. This is a textual comparison; the
  matching codes are the measured control.
- **Capture witnesses.** All 32 units pass the `tb.json` checks on the
  testbench's full-window measures: `code_max` 989 to 990 (900 to 1023.5),
  `code_min` 33 to 34 (−0.5 to 124), V_REF droop 3.35 to 4.48 mV (ceiling
  50 mV). The droop process spread, taken at fixed supply within each
  deck/PDK/mode, is at least 8.1 % (floor 3 %). A capture PASS says the capture
  is valid; it is **not** a spec verdict.

## Matched endpoints against their historical records

| matched configuration | historical record | codes differing | max \|Δ\| of the compared analog `.meas` values |
|---|---|---|---|
| old deck, c6d73a35, `hsa`, ngspice 47, fleet | October (ngspice 46, local harness) | 0 / 64 at all 4 corners | 0 |
| new deck, f6eeac7, no compat, ngspice 47, fleet | December (ngspice 47, fleet) | 0 / 64 at all 4 corners | 0 |

The analog values compared are the eight `decerr_*` points, `vrefhi` and
`vreflo`. The residual is zero, so the ngspice 46 → 47 change and the local →
fleet change have no visible effect on these captures. That is a **joint**
control: ngspice 46 was not run on the fleet, so the two are not separated from
each other.

**The remaining miss.** `ss_125c_2.97v` was 61.27 dB on the December deck,
**below the 62 dB SFDR floor** (and 61.09 dB on the October deck).

## What is in the deck change, and what is not resolved

Outside `ADC_TOP` the two network decks are identical (258 non-comment lines).
Inside it:

All counts below are inside `ADC_TOP` only:

| | October deck | December deck |
|---|---|---|
| `pfet_03v3` instances | 148 | 220 |
| of which L = 0.28 µm: | 74 at W = 20 µm | 2 at W = 20 µm, 144 at W = 10 µm |
| total `pfet_03v3` / `nfet_03v3` width, µm | 2072 / 1036 | 2072 / 1036 |
| `R` lines | 3233 | 3521 |
| `C` lines | 586 | 576 |

So 72 decode-bank PMOS devices of W = 20 µm became 144 of W = 10 µm (the
DR-0050 shared-S/D fold, commit `91b296ad`) at unchanged total width, and the
extracted parasitic network was rebuilt along with other layout changes (the
DR-0048 tap lattice, `7d8c0329`, among them). **This investigation does not
separate those.** Attributing the movement to the fold, the tap lattice or the
re-routed parasitics would need intermediate extractions held otherwise fixed.

Also out of scope or untested: the other five corners (their baselines are
recomputed above, but no factor cross was run), temperatures other than
125 °C, and the current layout (the committed deck has changed since
`a70a81e0`).

## Evidence and reproduction

Raw stdout of all 32 units, the netlist bodies, unit decks and klt reports are
in the artifact store:
`manifests/artifacts/adc-enob-fft-20261231-issue-1502.manifest.json`
(`klt artifact get <manifest> --all -o <dir>`).

Jobs: `klt-sim-5a41d8617b4d` (the 16 `hsa` units), `klt-sim-1b6c65e982f8` (the
16 no-compat units), `klt-sim-d0a6b44ce369` (rerun). The first two jobs ran
8 workers and lost 5 units to exit −9 (3 `hsa`, 2 no-compat); those 5 were
rerun with unchanged decks at 3 workers and all passed.

An earlier first form of the matrix (24 corner requests via `--batch-set`) was
abandoned: the f6eeac7 requests were refused until the `.spice` files their
models reference were staged, and the set was interrupted with only two
requests returned (`klt-sim-756ac0dbec2005fb9cd9feffbbec`,
`klt-sim-238253c5d235c3918ab488127c67`; 6 units, c6d73a35 models on the new
deck). Those 6 are not in the 32 or in the stored evidence; their codes matched
the December record.

To rebuild, from the repo root, with the December manifest restored into
`$REST` (`klt artifact get <manifest> --all -o $REST`), `$D` =
`sim/adc-enob-fft/investigations/20261231-issue-1502-data`:

```bash
python3 $D/build_requests.py --repo . --restored $REST \
    --pdk-old <c6d73a35>/gf180mcuD/libs.tech/ngspice \
    --pdk-new <f6eeac7>/gf180mcuD/libs.tech/ngspice --out $REQ
python3 $D/build_decks.py --req $REQ --template $D/capture-tail.cir
for m in hsa nocompat; do
  klt sim $REQ/decks-$m.json --backend batch -o $RUNS/$m \
      --report-out $RUNS/$m.report.json --wait-for-capacity 600
done
# rerun any killed ids from a third deck list with options.max_workers = 3,
# into $RUNS/rerun with --report-out $RUNS/rerun.report.json
python3 $D/collate.py --repo . --restored $REST --runs $RUNS --out results.json
```

To re-collate the archived captures without simulating, restore the issue #1502
manifest into `$EV` and pass `--runs $EV/$D`.

Rebuilding the decks this way was checked against the job reports: all 32 unit
decks and every file they include are byte-identical to what ran.
