# Four-profile exact-tie solver comparison at `sf_27c_2.97v`: one of four profiles completed

Append-only evidence for #1270, collected 2026-12-21 by running the request
staged in [`20261204-issue-1270-solver-comparison.md`](../investigations/20261204-issue-1270-solver-comparison.md).
The reading of these numbers, the discrepancies against the November
reference and the comparison with SKY130 DR-023 are in
[`20261221-issue-1270-solver-comparison-results.md`](../investigations/20261221-issue-1270-solver-comparison-results.md).

| Item | Value |
|---|---|
| Run | `klt sim inputs/decks.json --backend batch --wait-for-capacity 600 -o results --format json`; submitted 2026-12-21T03:10:27Z, returned 03:51:22Z with exit 4 |
| Dry run | `--dry-run --backend batch`: `valid (4 unit(s), engine=ngspice, backend=batch)`, no warnings |
| Request | one deck-list job, 4 units on one worker (`max_workers` 4), `timeout_s` 2400 per unit, `batch.job_timeout_s` 3600; `decks.json` sha256 `e5c6221c9c3797734af38e38542b4ec1ee37a671023f1f154cb26618a25231c0` |
| Inputs | `prepare_solver_comparison.py` from commit `b471950cc27cfe011c238a30e023c93d9f3aac7e`; fragment `2a6bfef48cd5ae0cb9677219dd39c977a34e7b634986558248d565118e454fc1`; model library `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24`. The fragment and the four staged PDK model files are not stored here; each `unit.json` records their sha256 |
| Fleet job | `klt-sim-476e430d0ca5`, provider `aws-batch-fleet`, c7i.4xlarge spot, us-east-1, image profile `sim`, state `failed` (exit 4), 2412 s elapsed, capacity wait 0 s of the 600 s requested |
| Compatibility | `runner_compatibility: match`; runner klt `0.10.0`; client klt `0.10.10.dev18+g2522b78a3791`; request features required `decks`, none missing |
| Engine | fleet ngspice 47, banner creation date 2026-12-07T11:16:27Z; `Note: No compatibility mode selected!`; `Using SPARSE 1.3 as Direct Linear Solver`; every deck sets `num_threads=1` |
| PDK | worker stamp `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, `pdk_stamp_comparison: match`; `models_staged: false` (the stamp describes the image). Each unit's `unit.json` names the deck it ran and confirms `tb.spice` and the four staged model files, with `inputs` equal to `includes` |
| Launcher | `host-d073dde8` (Linux x86_64, release 7.0.0-1018-aws); `klt env-provenance emit` from the submitting build: python 3.13.18, klt `0.10.10.dev18+g2522b78a3791` (klayout 0.30.14) |
| Outcome | klt status `error`: `default` passes; `reltol`, `gear` and `reltol-gear` time out (`ngspice did not complete within 2400s, killed -- partial streams preserved`). Each unit's stderr stream is empty (0 bytes, not stored) |

## Per-unit readout

Output of `read_solver_comparison.py` on the stored run, abridged to the
per-run record. An em dash is a value the unit never reached: the
measurements and the post-transient `option` listing run after `tran`, so a
killed unit has none. For those units the card below is what the deck
requested, not a setting the engine echoed back.

| unit | extra card | status | duration s | engine | deck sha256 | diagnostic |
|---|---|---|---:|---|---|---|
| `default` | `none` | pass | 2329.469 | 47 | `5be74bdc0e84…` | none |
| `reltol` | `.options reltol=1e-4` | timeout | 2400.005 | not probed | `2271df598046…` | timeout |
| `gear` | `.options method=gear` | timeout | 2400.004 | not probed | `87bd30f46194…` | timeout |
| `reltol-gear` | `.options reltol=1e-4 method=gear` | timeout | 2400.004 | not probed | `cb49488381b3…` | timeout |

| unit | code_2 | code_3 | code_4 | code_5 | code_6 | code_7 | code_8 | dev_tie | tie_a | tie_b | m_tie_code_deviation | m_tie_conv_period_ns | last_time | rows |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `default` | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 512.000000 | 0.000000 | 0.000002 | 0.000007 | 0.0000000 | 1000.0004000 | 0.0000085000 | 48616 |
| `reltol` | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| `gear` | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| `reltol-gear` | — | — | — | — | — | — | — | — | — | — | — | — | — | — |

| unit | Integration Method | MaxOrder | reltol | itl4 | trtol |
|---|---|---|---|---|---|
| `default` | TRAPEZOIDAL | 2 | 0.001 | 10 | 7.000000 |
| `reltol` | not reached | not reached | not reached | not reached | not reached |

## Read the evidence back

From the repository root:

```sh
klt artifact get manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-comparison-476e430d0ca5.manifest.json --all -o <dir>
python3 sim/sar-logic-timing-gates-tie/investigations/read_solver_comparison.py \
    <dir>/sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5
```

`cadence-probe/` holds two short transients run on the launcher with its own
ngspice 47 (banner creation date 2026-11-13) to establish what the
`Reference value` lines in a control-block transcript are: `probe.spice`
(3,000,008 accepted points in 5.33 s) and `ladder.spice` (300,008 points in
9.57 s).

## Stored evidence

The bytes of this run are in the fleet artifact store, not in git (issue #636). Manifest: `manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-comparison-476e430d0ca5.manifest.json` (22 objects, 1089157 B). Paths above are the manifest `name`s. Fetch one, hash-verified, with:

```
klt artifact get manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-comparison-476e430d0ca5.manifest.json#<name> -o <out>
python3 scripts/check_artifact_manifests.py verify manifests/artifacts/sar-logic-timing-gates-tie-20261221-solver-comparison-476e430d0ca5.manifest.json
```

| name | size (B) | sha256 |
|---|---:|---|
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/cadence-probe/ladder.spice` | 8731 | `b332db98569d25c882de354f044fb762a7b8eeca42475262fa42570cb629d9ff` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/cadence-probe/ladder.stdout` | 15868 | `df8a0a6c0cf3621e1acd5e54f5492b4101d4452cd5f6adb4afdb15010d22d86a` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/cadence-probe/probe.spice` | 323 | `2ff4e8f164934554f0e70380b9abeac8f6019b304c72dc5e351509ffa5a9399d` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/cadence-probe/probe.stdout` | 1344 | `4720eb3a3beddf303e136c486256c8db6d0b0d487637397fd5cbfcb25a443581` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/dryrun.json` | 1400 | `e947d6fd12c8434a4f1347724b20589ffba9aada2cb5edbbc472819d1423323e` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/dryrun.txt` | 672 | `23b87e12992663e8bb590a32b75cef48f244293302801cc04e1b9befd34a764e` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/inputs/decks.json` | 2651 | `e5c6221c9c3797734af38e38542b4ec1ee37a671023f1f154cb26618a25231c0` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/inputs/default.spice` | 2381 | `5be74bdc0e84cdf2652264dcbe43a25ac477742e5ccd2cee737fd26464b2ae73` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/inputs/gear.spice` | 2402 | `87bd30f461946f16faf07f5f17d21ae748cb9735fa12092fd56e714aa121b399` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/inputs/reltol-gear.spice` | 2414 | `cb49488381b348b141650cacac9ec1d7ec79daf12de591f55f9d903e3b28dbc0` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/inputs/reltol.spice` | 2402 | `2271df598046b50bcba541a35dc0ea190f59a81cb6ebbc280e472586ba3ebc59` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/report.json` | 5780 | `6045f2e2224269252761fb65afd56e5bc00083cdb58800359194f1c489abf3ed` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/default/stdout.bin` | 256693 | `b46da4b4ae3cbc3d1efc44a5472c7662ce169e4f366ce0a1261d029db51387ae` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/default/unit.json` | 1539 | `4af32ea10b7785f637ed5dafecad9e7502f2c15d2468e60edb2964f1886e2284` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/gear/stdout.bin` | 258362 | `a5f0a9ce7071a5ccade19b53dfcc22986fd282b8bb82fc630ef0f552bc582251` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/gear/unit.json` | 1658 | `f9dff3051136049ba4df42db9f0c7ff5e3245fd9ac4d5f37450a801d35da691a` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/reltol-gear/stdout.bin` | 258234 | `44571f57cb4b6403fa78a9338af09500a3eba5b605626f0b812196331433a7de` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/reltol-gear/unit.json` | 1693 | `014e4a030e5aa65bb95ad5e80fd96f242651e32bfce750efbc7dceb1195e9cb0` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/reltol/stdout.bin` | 262042 | `0a45091ee78004927b4e7e4fc3b1794bfbe2767ba904a03b6406abf8d43e144a` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/results/reltol/unit.json` | 1668 | `9492fcba0058fa3be2358870ce3d3f2e81480e007a045cad2844d0f84bc29e57` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/submit.stderr` | 829 | `80f6a97007d57aa666659e155c070a071e7b14ef74863e27028353e987ce79c3` |
| `sim/sar-logic-timing-gates-tie/campaigns/20261221-solver-comparison-476e430d0ca5/timeline.txt` | 71 | `66e2fb462fff5c10d3108ae4d10e46a99e6c1bc904a22d0024ca6fc9e57559a1` |
