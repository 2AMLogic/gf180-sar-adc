# Exact-tie solver comparison at `sf_27c_2.97v`

**Collected 2026-12-21.** The request below ran unchanged on fleet job `klt-sim-476e430d0ca5`: the default profile completed and the other three hit the 2400 s budget. See [the measured results](20261221-issue-1270-solver-comparison-results.md) and the [per-run record](../campaigns/20261221-solver-comparison-476e430d0ca5.md). Everything after this paragraph is the December 4 staging note.

**Collection pending, 2026-12-04.** The November reference completed the 8.5 µs transient on ngspice-47 and reported a maximum deviation of 0 LSB and a five-interval mean period of 1000 ns. On December 4, `klt sim` validated the four-profile request. Its first input upload failed because the launcher lacked the `batch-runner-submit` AWS profile. All four transients remain unrun, so the effect of either solver setting on this GF180 corner is unknown. [November single-corner record](https://github.com/2AMLogic/gf180-sar-adc/blob/d1979a6dcf5f766d1761292feb84f361c7e14fe5/sim/sar-logic-timing-gates-tie/records/20261125-193834-c361768.md)

| Profile | Extra SPICE card | Generated wrapper SHA-256 |
|---|---|---|
| `default` | none | `5be74bdc0e84cdf2652264dcbe43a25ac477742e5ccd2cee737fd26464b2ae73` |
| `reltol` | `.options reltol=1e-4` | `2271df598046b50bcba541a35dc0ea190f59a81cb6ebbc280e472586ba3ebc59` |
| `gear` | `.options method=gear` | `87bd30f461946f16faf07f5f17d21ae748cb9735fa12092fd56e714aa121b399` |
| `reltol-gear` | `.options reltol=1e-4 method=gear` | `cb49488381b348b141650cacac9ec1d7ec79daf12de591f55f9d903e3b28dbc0` |

The wrappers are byte-identical after removing the listed option cards. Each includes the same exact-tie fragment (SHA-256 `2a6bfef48cd5ae0cb9677219dd39c977a34e7b634986558248d565118e454fc1`) and uses the November manifest (SHA-256 `9964dee70c546b06eb02f053f7205dd7dec3f625e8d5df44ac93e24ffff5c2e9`). The request stages the gf180mcuD models from open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, including the reference model library with SHA-256 `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24`.

## Run on a batch launcher

From the repository root, use a launcher with the pinned PDK, the fleet provision script configured for `klt`, and the `batch-runner-submit` profile. The single deck-list request asks for four concurrent processes on the same worker, one ngspice thread and 2400 s per profile, and 3600 s for the job. The request SHA-256 is `e5c6221c9c3797734af38e38542b4ec1ee37a671023f1f154cb26618a25231c0`.

Prepare the inputs from the historical checkout `b471950cc27cfe011c238a30e023c93d9f3aac7e`, not from a later tree. The launcher refuses any `tb.json` whose SHA-256 differs from the November reference above, and later commits (from `2376f2db`, the DR-0033 Part B wording change) edit that file's `claim`, check descriptions and evidence notes with no change to its measurements or bounds. The pinned checkout keeps the November provenance and reproduces the request SHA-256 above.

```sh
run_dir=$(mktemp -d)
git worktree add --detach "$run_dir/src" b471950cc27cfe011c238a30e023c93d9f3aac7e
python3 "$run_dir/src/sim/sar-logic-timing-gates-tie/investigations/prepare_solver_comparison.py" "$run_dir/inputs"
git worktree remove --force "$run_dir/src"
klt sim "$run_dir/inputs/decks.json" --backend batch --wait-for-capacity 600 \
  -o "$run_dir/results" --format json > "$run_dir/report.json"
```

Record the fleet job ID, worker image or instance type, observed worker count, klt versions, and each unit's engine version and wrapper digest. Check for ngspice-47 before comparing to November. The December attempt used client `0.9.2.dev111+g978f7464fae1`. It returned `The config profile (batch-runner-submit) could not be found` before launch.

## Read the measurements

- **Completion and solver settings.** Read each unit's status, stdout and stderr. Check `last_time = 8.5e-6` s and record any timeout, convergence warning or transient abort. An aborted run may still print earlier measurements. The post-transient `option` listing gives the effective integration method and relative tolerance for runs that reach it.
- **Settled code.** Read `code_2` through `code_8` in order. Conversion 1 is discarded. Each sample reads `v(tie_code)` when the delayed `tie_drdyg` strobe rises through 2.2275 V (75% of VDD), inside its settled window. The manifest independently measures the continuous maximum `m_tie_code_deviation` from 1.5 µs, gated by settled data-ready. Its upper bound is 1 LSB.
- **Cadence.** Read `m_tie_conv_period_ns`, the time between the second and seventh rising crossings of `v(tie_drdy)=1.4` V, divided by five. The inclusive bounds on this mean are 999.9–1000.1 ns. Report unavailable values as such for an incomplete transient.

The motivating SKY130 coherent-sine run reported a 438 LSB default-settings error on conversion 9. Either tighter tolerance or Gear alone removed it on that deck. A comparison with GF180 requires the four measured traces above. [SKY130 DR-023](https://github.com/2AMLogic/sky130-sar-adc/blob/faac3832539b29b2de1b2b6c09ab3557a207d5c2/spec/decision-records/DR-023-full-conversion-transient-solver-policy.md)
