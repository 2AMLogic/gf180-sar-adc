# Issue #974 -- The four bin-115 raw logs from #943: the original outputs are gone and today's fleet does not reproduce the pinned bytes; the recorded figures reproduce exactly (2026-12-26)

- **Date**: 2026-12-26 (UTC).
- **Relates to**: `20261123-issue-943-resized-deciding-measurements.md` (the record), `20261123-issue-943-data/points.json` (the pinned SHA-256s and job ids), issue #974.
- **Policy**: `sim/` is append-only evidence ([evidence policy](../../../README.md)); this note is new and changes nothing in the #943 record, `points.json` or `points.md`.
- **Outcome**: **issue #974 is not complete.** No object was uploaded and no manifest was written: no re-run produced bytes with the pinned SHA-256, and the issue's rule is to upload only bytes whose SHA-256 equals the pinned value.

## 1. What was checked

1. **Original job outputs.** `klt sim <request> --backend batch --attach <job_id>` for the four t115 job ids in `points.json` returns `batch_unknown_job` ("never submitted, wrong bucket/profile/region, or expired") for all four (checked 2026-12-26 about 02:52 UTC; the 2026-12-25 Builder pass found the same). No copy of the logs exists on this worker.
2. **Requests rebuilt byte-for-byte.** A scratch tree was cut from commit `0abb033c` (`git archive` of `sim/harness`, `sim/adc-enob-fft/testbench` and the `20261123-issue-943-data` directory); `setup_variants.py` then `build_requests.py` reproduce all eight committed `requests/*.json` byte-for-byte (`cmp`, 8/8). With current `main` the harness has drifted and they do not. The four re-run submit records carry the same `request_sha256` as the committed `jobs/t115-*.submit.json` (4/4), so the re-runs are the same requests.
3. **Re-run on the batch fleet.** `klt sim <request> --backend batch --submit-only --wait-for-capacity 600`, one corner unit per job, `timeout_s` 3300, collected with `--attach`. The fleet was over its shared vCPU budget (`batch_no_capacity`) at first; the submits waited with the 600 s capacity wait and all four were accepted between 02:54 and 03:30 UTC. Nothing ran locally.

## 2. Pinned vs observed

Paths are relative to `sim/adc-enob-fft/investigations/20261123-issue-943-data/`.

| logical name | #943 job id (2026-11-23) | pinned SHA-256 (`points.json`) | re-run job id (launched) | observed SHA-256 | match |
|---|---|---|---|---|---|
| `logs/t115/ss_-40c_2.97v.log` | `klt-sim-e36287dd6a49` | `3c1a8ca4ebf6531b3d72eecd009c68283a62ad5319d5637063f96361e3e75aa1` | `klt-sim-b538bdf43e3b` (03:27:28Z) | `4b584dc01dd194f81fe37583aa4bedb2412f716c631b0fe2c1e4164b3dba73c3` | **no** |
| `logs/t115/ss_27c_2.97v.log` | `klt-sim-015f677e6091` | `db39950e5dbe699b7d401a5c91a81b1d1f77c7b8ea26b691f2259843a8d1355a` | `klt-sim-c72ad563ad1d` (03:30:43Z) | `9f7748c44d3f858db9c359feb97efb9f7ba2a96639ff47cec146e9f7c9c952ea` | **no** |
| `logs/t115/ss_125c_2.97v.log` | `klt-sim-9ef78987d5f8` | `4911239b19ce64439877c0858f48938e22680f1e4de9b4690edee92128fcfac4` | `klt-sim-1276f19070f5` (03:09:50Z) | `775cf90db7dfaae75d33dde933112f30d16b07af19de63aac715100c340e4db8` | **no** |
| `logs/t115/ff_125c_2.97v.log` | `klt-sim-ce88dc57614d` | `19264e43b6af73ebcc3867c65f5ebd207e6560d733d1ce99966be6affcb705ff` | `klt-sim-1381783a43b1` (02:54:31Z) | `b0fa13eab207d62b91dfa83c1de226c6503b9cd756a8600ad5a89e57cae25743` | **no** |

0 of 4. Every re-run log is 177233 bytes, 3851 lines, with all 256 `sNNN` samples printed and no gmin-stepping warning.

## 3. Toolchain: the #943 run vs this re-run

| Item | #943 (2026-11-23) | Re-run (2026-12-26) |
|---|---|---|
| runner klt | 0.9.0 | **0.10.0** |
| client klt | `0.9.3.dev3692+g719ab7426e77` | `0.10.11.dev1015+g2b2b58a2ad81` |
| ngspice on the runner | 47 | 47 (banner creation date 2026-12-07; binary SHA-256 `b53a1e335ff21d2f323fcc433dc74e6d3f28f8e1004ed3525c8511c3cf784c9e`) |
| instance | c7i.4xlarge Spot | m6i.4xlarge Spot (Xeon Platinum 8375C) |
| model library `sm141064.ngspice` | `f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24` | the same (`models_lib_comparison: match`) |
| PDK stamp | open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | the same (`pdk_stamp_comparison: match`) |
| netlist identity (runner) | -- | `sha256:e592f992805c67007678cb4d5f6257714b8195d1f90a575aa7c29398b4297562` (all four) |
| klt status | `error` (exit 4) | `error` (exit 4) |
| runtime per corner | 1182-1268 s | 1125-1238 s |

The `error` status is the same known gap on both runs and nothing else: each re-run report carries exactly eight diagnostics, all `measurement` errors for the manifest's `decerr_c000_lsb` ... `decerr_c056_lsb` `expr` measurements, which print no value (record Sec 2, "klt status is `error`").

## 4. Why the bytes differ

The current runner writes `echo klt_expr_begin <name>` / `echo klt_expr_end` control lines around every `expr` measurement (klayout-tools `sim_expr_log.py`, `expr_control_lines`; emitted unconditionally -- no request option turns the markers off). The deck has eight `expr` measurements, so each re-run log carries 16 marker lines (`klt_expr_begin` x 8, `klt_expr_end` x 8, lines 3811-3850). Logs written by the 0.9.0 runner carry none: the #935 `c1/ff_125c_2.97v.log` fetched from the artifact store (`adc-enob-fft-20261121-issue-935.manifest.json`; the record's Sec 4 establishes that pipeline as byte-identical to #943's) has 3835 lines and 0 markers, against 3851 and 16 here.

With the marker lines and the sample lines removed and every number reduced to a placeholder, the two logs are structurally identical: 3579 normalized lines each, empty `diff`. The 256 sample lines themselves differ only because the reference is the bin-125 tone. So a 0.10.0 runner log of this deck differs from a 0.9.0 one by exactly those 16 lines, and the pinned t115 logs -- written by the 0.9.0 runner -- cannot be produced by the fleet as it stands. The runner's klt version is a property of the fleet's worker image; `klt sim` has no client-side runner-version pin.

## 5. What does reproduce

`analyze_fft.py` at N = 256, bin 115 (as `collate.py` reads the leg), applied to the re-run logs, gives the record's figures to full float precision on all four corners:

| corner-id | SFDR dB (record / re-run) | THD dB (record / re-run) | SNDR dB (record / re-run) | dist-only ENOB (record / re-run) |
|---|---|---|---|---|
| `ss_-40c_2.97v` | 60.460525 / 60.460525 | -57.370834 / -57.370834 | 55.377769 / 55.377769 | 8.906606 / 8.906606 |
| `ss_27c_2.97v` | 60.550480 / 60.550480 | -57.567551 / -57.567551 | 55.567099 / 55.567099 | 8.938056 / 8.938056 |
| `ss_125c_2.97v` | 63.237947 / 63.237947 | -59.738677 / -59.738677 | 56.390528 / 56.390528 | 9.074838 / 9.074838 |
| `ff_125c_2.97v` | 63.737951 / 63.737951 | -60.726931 / -60.726931 | 58.123942 / 58.123942 | 9.362781 / 9.362781 |

The comparison is exact (`==` on the parsed floats, not rounded). The measured content of the four points is unchanged across the runner (0.9.0 to 0.10.0), instance (c7i to m6i) and 33-day gap; only the log's framing bytes differ.

## 6. Not done / limits

- **No upload, no manifest.** The acceptance criterion is byte identity with the pinned hashes; none matched. The re-run logs were not stored under these names or any others (the scope: upload only bytes whose SHA-256 equals the pinned value).
- The pinned bytes cannot be compared with the re-run bytes directly -- they are gone. The "16 lines" account in Sec 4 rests on the stored #935 reference log and the structure comparison, not on the t115 logs themselves.
- The re-run logs exist only in the four batch jobs' output (`s3://2am-batch-jobs-221082181346/jobs/<job-id>`, which the fleet expires -- the #943 ones lasted under 33 days) and in this worker's git-ignored scratch. The recipe below regenerates them: the figures reproduce, the bytes will not match the pins (Sec 4).

## Reproducing this note's re-run

```
git archive 0abb033c sim/harness sim/adc-enob-fft/testbench \
    sim/adc-enob-fft/investigations/20261123-issue-943-data | tar -x -C <scratch>
cd <scratch>
python3 sim/adc-enob-fft/investigations/20261123-issue-943-data/setup_variants.py
python3 sim/adc-enob-fft/investigations/20261123-issue-943-data/build_requests.py
for n in t115-ff-125c-2p97v t115-ss--40c-2p97v t115-ss-125c-2p97v t115-ss-27c-2p97v; do
  cmp sim/.work/issue-943/req/t115/$n.json \
      sim/adc-enob-fft/investigations/20261123-issue-943-data/requests/$n.json   # identical, 4/4
  klt sim sim/.work/issue-943/req/t115/$n.json --backend batch --submit-only \
      --wait-for-capacity 600 -o <out>/$n --format json                            # job_id
  klt sim sim/.work/issue-943/req/t115/$n.json --backend batch --attach <job_id> \
      -o <out>/$n --format json
done
```

Give each concurrent submit its own `-o`: requests from one directory share the default `.klt/sim` outdir and a second submit fails with `outdir_locked`.

## Decision for #974 (not made here)

The pinned bytes are unrecoverable and not reproducible on the current fleet; whether that discharges "an outside reader can fetch or check them" is a call for a person, not this note. Options as they stand:

1. Accept the four re-run job ids and the exact figure reproduction above as the provenance trail for the four bin-115 points, and close #974 with the pins in `points.json` annotated as "0.9.0-runner bytes, no longer retrievable" by a further note.
2. Re-scope: store the four re-run logs under new names in a new manifest, with their hashes in that manifest; the `points.json` pins stay as they are (append-only).
3. Hold until the fleet can run a 0.9.0 runner, which would make the pins reproducible.

Agents do not relax the acceptance criterion; this note records what was done and found.
