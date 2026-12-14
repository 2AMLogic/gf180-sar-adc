# `sar_ctrl/verification/`: live runs of the synthesis driver that leave `../netlist/` alone

`design/sar-logic/flow/synth_sar_ctrl.py` run with `--out-dir` pointed here. A run
directory is the driver's own output tree (`netlist/`, `records/`, `reports/`), written
by the driver and not edited afterwards, except that a correction is appended to a record
as an "Errata" section below the driver's text. `../netlist/` stays the golden tree: a run here
is made on whatever `klt` and Yosys the host has, and on a non-pinned Yosys the driver
must not write into `../netlist/` (`docs/environment-setup.md` section 8).

A run directory carries neither of these:

- **The raw `klt` request and response JSON**
  (`reports/<record-id>.<lib>.{synthesize,equiv}_{request,response}.json`). The driver
  writes absolute source and liberty paths into its requests, and `klt` echoes them with
  the `yosys` binary path. `klt env-provenance scan` therefore reports a home-directory
  path in every one of those files (22 findings in the 8 files of the run below), which
  `sim/README.md` "Environment provenance" keeps out of new evidence. A record's "Exact
  request/response" and request links are therefore historical: they name files local to
  the original run and resolve nowhere in this tree, and a rerun does not recreate them,
  because it mints a new record id. A rerun of the command below writes the equivalent
  files under its own id, `reports/<new-record-id>.<lib>.{synthesize,equiv}_{request,response}.json`.
  Each record's "Errata" section says the same. The verdict-bearing response fields are tabulated in each run's section, and the
  commit-safe `.ys` script passes the scan and is committed.
- **`.klt/`**, `klt`'s own scratch tree, which the repository `.gitignore` excludes under
  `design/sar-logic/flow/`.

## `issue-659/`: record `20261214-181248-21698d6b`

The live verification #659's revision asked for. #661 and #663 moved the driver's two
`klt` wrappers (`run_synthesize`, `run_equiv`) onto `flow_env.run_klt_json`. This run
exercises them against the installed `klt`, not a mock.

```
python3 design/sar-logic/flow/synth_sar_ctrl.py --out-dir design/sar-logic/flow/sar_ctrl/verification/issue-659
```

Minted by one local run on a clean tree at commit
`21698d6bdb048b378f9641f23a8a30880e34b57f` (`main`'s tip at the time): 8.8 s wall, exit 0,
both libraries, records on. The driver is the attested one, unchanged: its sha256
`79054ca2ca6c58398dd742a36353e371f85d0d9bab2773716673e18a9a8dd362` is the pin in
`signoff/freshness.json`.

| Tool | Version |
|---|---|
| `klt` | `klt 0.10.5.dev3+gcd7f1d45713b` (the dispatch worker's installed build; git commit `cd7f1d45713b`) |
| Yosys | `0.67+post` (git sha1 `b8e7da6f40ae8f552c116bf6c359b07c6533e159`) |
| gf180mcu PDK | variant `gf180mcuD`, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` |
| Standard-cell corner | `tt_025C_3v30` (DR-0023) |

Driver output, with the two record paths shortened to `<out-dir>`:

```
Synthesizing sar_ctrl_a against gf180mcu_fd_sc_mcu7t5v0 @ tt_025C_3v30 ...
  OK: 187 cell instances, 0 unmapped, area_um2=5452.8768
  Checking equivalence (gf180mcu_fd_sc_mcu7t5v0) via klt equiv (yosys-sequential) ...
  equiv status: equivalent
  Evidence record written to <out-dir>/records/20261214-181248-21698d6b.mcu7t5v0.md
Synthesizing sar_ctrl_a against gf180mcu_fd_sc_mcu9t5v0 @ tt_025C_3v30 ...
  OK: 187 cell instances, 0 unmapped, area_um2=6917.7024
  Checking equivalence (gf180mcu_fd_sc_mcu9t5v0) via klt equiv (yosys-sequential) ...
  equiv status: equivalent
  Evidence record written to <out-dir>/records/20261214-181248-21698d6b.mcu9t5v0.md
All libraries: fully mapped, proven equivalent to the RTL.
```

| Library | `klt synthesize` | `klt equiv` | sha256 of `netlist/` copy |
|---|---|---|---|
| `mcu7t5v0` | exit 0, `status: ok`, schema 2, 187 instances (45 sequential, 142 combinational), `area_um2` 5452.8768, `structural.has_critical` false | exit 0, `status: equivalent`, `induction_depth` 4 | `5387f04d84d2bff07fae8a4dd8e80604a8413763a9a861ab6f0376c2baccfd32` |
| `mcu9t5v0` | exit 0, `status: ok`, schema 2, 187 instances (45 sequential, 142 combinational), `area_um2` 6917.7024, `structural.has_critical` false | exit 0, `status: equivalent`, `induction_depth` 4 | `634446ff3567b0b31876871940d1e5633d17a061f8928ce6e176fb5a435a0203` |

Each response's `netlist_sha256` is the `sha256sum` of the netlist committed beside it,
and `provenance.input.content_hash` (`sha256:3b6f34fe...`) is the `sha256sum` of
`design/sar-logic/rtl/sar_ctrl.v`, the same value as in the 2026-09-10 golden records: the
RTL has not changed since the goldens were written. The artifact check
(`synthesize_artifacts`) passed for both libraries. It found `sar_ctrl_a_synth.v` and
`synth_sar_ctrl_a.ys` under the directory the response's `run_id` names. Both responses
also report `netlist_path` and `script_path` as `scope: "repo"` with a repo-relative
`path`; klayout-tools#4550 reported the same two fields as `{path: null, scope: "external"}`.
The driver does not read them: it derives the location from `run_id`.

### The same parsed JSON as the pre-consolidation wrappers

*Old* below is the wrapper the driver had before commit `683c5b15` (`refactor(flow): route
synth_sar_ctrl klt calls through run_klt_json`), restated exactly: `flow_env.run` with the
inherited environment (no `PDK_ROOT` or `PDK`), argv `klt synthesize <request> --pdk
gf180mcuD --format json` and `klt equiv <request> --format json`, accepted exits `(0,)`
and `(0, 3, 4)`, then `json.loads` of stdout. *New* is the driver as committed. Each verb
ran through both on byte-identical request files, on the host and PDK above, for each
library.

| Verb | Old against new, parsed response | Artifacts |
|---|---|---|
| `klt synthesize` | Both exit 0. With the run id blanked on both sides, one key differs: `provenance.pdk.source`, `search root: ~/.ciel` (old) against `PDK_ROOT environment variable` (new), which is `flow_env.pdk_env` naming the install. Every other key is equal: `provenance.pdk.name`, `version` and `install.sha256` (`gf180mcuD`, `f6eeac7...`, `307fa030...`), the deck `content_hash`, the input `content_hash`, `status`, `instance_count`, `area_um2`, `instance_counts_by_type`, `structural`, `timing`, `netlist_sha256`. | Netlist bytes identical old against new and equal to the committed copy above. The `.ys` scripts are identical once the run id is blanked. |
| `klt equiv` | Both exit 0. Apart from `elapsed_s`, no key differs. `status: equivalent`, `induction_depth` 4, no `error` key on either side. The request bytes are also those of the verification run itself; against that run's response only `elapsed_s` and the three `artifacts.*path` keys differ. | none |

The migration's one observable change is the `provenance.pdk.source` label, and the label
names the same install: the deck hash and the netlist hash are the same on both paths.

### Verdict exit codes as data, hard failures as `SynthError`

Made on this run's own netlists and equiv requests, live, for both libraries.

| Case | Raw `klt` | Through the driver |
|---|---|---|
| Gate netlist with `assign c0 = c0_r;` changed to `assign c0 = 1'b1;` | `klt equiv` exit 3. Stdout is the verdict JSON, `status: "counterexample"`, no `error` key. Stderr empty. | `run_equiv` returned that dict. |
| Gate netlist with `assign c9 = c9_r;` changed to `assign c9 = c8_r;` | exit 4, `status: "inconclusive"`, no `error` key. Stderr empty. | `run_equiv` returned that dict. |
| This run's equiv request with `timeout_s` changed from 120 to 0.001 | exit 4, `status: "inconclusive"`, diagnostic `process_timeout`, no `error` key. | `flow_env.run_klt_json(..., ok_codes=(0, 3, 4), pass_pdk=False)` returned that dict. `run_equiv` itself fixes the 120 s budget. |
| `gate.sources` naming a file that does not exist | exit 1. Stdout empty; the JSON error envelope (`gate source not found: ...`) is on stderr. | `run_equiv` raised `SynthError`. |
| RTL source that does not exist | `klt synthesize` exit 1. Stdout empty; the JSON error envelope (`RTL source not found: ...`) is on stderr. | `run_synthesize` raised `SynthError`. |

An exit-3 or exit-4 verdict carries no `error` envelope on this `klt` build and reaches
the caller as data, and exit 1 raises either way. On exit 1 the envelope is on stderr, not
stdout, so `run_klt_json` raises from its not-JSON branch with both streams in the
message; its `error`-envelope branch is not reached on this build.

### What this run does not establish

- Byte-reproducibility of `../netlist/`. That is pinned to `klt` 0.4.0 and Yosys
  0.69+post, which wrote 181 and 187 cells. This host's Yosys 0.67+post maps the same
  RTL to 187 and 187 cells, which is why `GateNetlistDriftTests` skips here by design.
  `GateNetlistEquivalenceTests` needs any toolchain; it ran on this host and proved both
  goldens equivalent to the RTL through `run_equiv`.
- Nothing derives from `issue-659/netlist/`. It is this run's output on this toolchain,
  proven equivalent to `sar_ctrl.v`; no STA, place-and-route or signoff record reads this
  directory.

### Reproducing

```
python3 design/sar-logic/flow/synth_sar_ctrl.py --out-dir design/sar-logic/flow/sar_ctrl/verification/<new-run-dir>
```

On the toolchain above this regenerates both records under a new record id, and netlists
with the two sha256 values tabulated here. For an edge case, copy an `equiv_request.json`
the run wrote, point `gate.sources[0]` at a copy of the netlist with that one line changed
(or change `timeout_s`), then run `klt equiv <copy> --format json; echo $?`.
