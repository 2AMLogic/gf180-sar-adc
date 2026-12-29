# Re-qualification under open_pdks f6eeac7 — comparator offset-gof / offset-mc / preamp-noise (issue #609)

Part of #593. Old records stay untouched (append-only). Pinned PDK: open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the host's `~/.ciel/gf180mcuD`
`SOURCES` matches it). Submitting client: `klt 0.9.2.dev271+gbb7f8c253c87`
(`aws-batch-fleet` backend). Fleet runner klt: `0.9.0`.

## Re-qualified

| experiment | new record | supersedes | job ids | result |
|---|---|---|---|---|
| comparator-preamp-noise | `20261108-031240-6ba19f6` | `20260806-233123-56be937` (latest of the three old records, `90d7e67` / `033b56b` / `56be937`, all under `c6d73a3`) | `klt-sim-c34c71935837`, `klt-sim-cfa9a305ab07`, `klt-sim-ccbc1852b4ac` (one per supply; runner klt 0.9.0 [match], ngspice 46, runner PDK `f6eeac7`) | 45/45 points ok, PASS |

Submitted from the host's klt `0.9.2.dev271+gbb7f8c253c87` with
`python3 sim/run_corners.py comparator-preamp-noise --backend batch --supersedes 20260806-233123-56be937`,
through a one-line `klt` wrapper outside the repo that appends
`--wait-for-capacity 600` to `klt sim` (the harness has no such option). The
fleet runner image now carries `analysis_steps` (klayout-tools#3516 closed
2026-11-07 after a live 15-corner check on launch template v10), which is what
the earlier `2026-10-20` submit (ERROR record `20261020-212535-0a6694a`) lacked.

Old-vs-new, `20260806-233123-56be937` (`c6d73a3`) against `20261108-031240-6ba19f6`
(`f6eeac7`): every min / max / mean / spread for all eight measurements, and
every per-axis sensitivity range, is identical to the printed precision (e.g.
`vn_in_uv` 76.6562 .. 143.698, mean 105.148; `white_nv_rthz` 200.779 .. 327.496;
`av_dc` 10.0812 .. 22.4784). No metric moved, so there is no delta table to
file and no follow-up decision record. The older `033b56b` / `90d7e67` records
differ slightly (`vn_in_uv` max 153.223), a difference that predates this
change: `56be937` already sat at the new values under `c6d73a3`.

## Offset benches re-qualified under #593

The November 8 run deferred both offset benches because the fleet's
`monte_carlo` mode launched a new ngspice process for each sample. These
benches seed a single process with `setseed 20260801` and call `reset` for
each draw. Deck transport from #1052 preserves that loop and its per-draw
output. Both ran on the batch fleet on 2026-12-23 from clean trees under
open_pdks `f6eeac7`.

| Experiment | Coverage | New record | Supersedes | Fleet job | Result |
|---|---|---|---|---|---|
| `comparator-offset-gof` | 300 draws per supply at `tt`, 27 °C, three supplies | [20261223-105717-e393bd5](comparator-offset-gof/records/20261223-105717-e393bd5.md) | `20260806-233111-56be937` | `klt-sim-cf77318051b3` | 3/3 points ok, PASS |
| `comparator-offset-mc` | 150 draws per point across 45 PVT points | [20261223-110957-a72fd97](comparator-offset-mc/records/20261223-110957-a72fd97.md) | `20260816-050001-d002e66` | `klt-sim-915383d01638` | 45/45 points ok, PASS |

The new Monte Carlo record now supplies the schematic differential CMRR
result: 99.6 dB systematic and 75.0 dB at 3σ, from 118.2 dB and 85.6 dB on
the superseded record. Both clear the ratified 60 dB target. The
[derived yield record](comparator-offset-mc/records/20260816-050504-66a0e2e.md)
still uses the superseded record's samples. The old-to-new comparisons are
in the [device and comparator inventory](requalification-593-device-comparator.md).

## Tooling and records (this tranche, including #612)

* `klt_sim` manifest block (`sim/harness/testbench.py`, `sim/harness/batch.py`):
  a testbench may state its `analysis_steps` / derived `measurements` so a deck
  the single-analysis export refuses can still ship to the fleet. The local
  runner ignores it; a manifest that omits it behaves as before. Unit tests in
  `sim/tests/test_batch.py` (`KltSimStepsTests`).
* `comparator-preamp-noise/testbench/tb.json` carries that block.
* The new record `20261108-031240-6ba19f6` and its artifact manifest.
* The ERROR record `20261020-212535-0a6694a` stays as evidence of the earlier
  blocked submit (runner klt 0.7.0 predated `analysis_steps`). Its "toolchain
  drift" banner (ngspice `unknown`) is the harness reporting that no point
  completed.

The spec was not touched.
