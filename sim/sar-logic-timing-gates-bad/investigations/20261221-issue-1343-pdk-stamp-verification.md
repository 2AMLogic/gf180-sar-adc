# Verification 20261221-issue-1343: the klt client now stamps the PDK the harness selected

Not a `sim/run_corners.py` evidence record. **No simulation was run to produce
this document** -- local or batch, paid or unpaid: zero paid submits, zero
Stage D launches. Every statement below is read from files already committed
under `sim/`, from the harness's own code, or from the installed klt's own
comparison functions run offline; §7 re-derives each one. Nothing here is a
PVT result and nothing here is citable as a spec claim.

Parent: #303, Stage D Receipt 1 of
[the pilot plan, §6.2](20261020-issue-584-bad-loop-abort-diagnosis-and-pilot-plan.md).
The archived report this document compares against is **not edited**: it
keeps sha256 `3d4f25ce6afa9bd7440c22e53b03ab7861371ef5d6ed5b296b4bad7f6909ab20`
before and after the harness change, and the comparison below is recorded
here, apart from it. This document does **not** satisfy Receipt 1 (§6).

Operator ruling (2026-12-21, attended `/fleet:decide` round `20261220-r46`,
`r46-n10`): fix the harness and park #303 on #1343, rather than waive
Receipt 1 and spend. The toolchain pin, the spec and #303's launch gates stay
in force; nothing below relaxes any of them.

## 1. Conclusion

1. **Committed result: `mismatch`.** Feeding the archived report's
   `environment.remote.worker_environment.pdk` and the client stamp of the
   harness-selected install into the installed klt's comparison returns
   `{"status": "mismatch", "warning": ...}` (§4). The archived job's worker
   ran open_pdks `c6d73a35f524070e85faff4a6a9eef49553ebc2b`; the install the
   harness selects is at the pinned
   `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. The archived report itself
   says `not_comparable / client_stamp_unavailable`: the client klt of
   2026-10-20 (`0.7.1.dev2222+gae4a88b4c3eb`) had no client stamp to compare.
2. **The harness now supplies that stamp's input.** Both `klt sim` process
   boundaries -- the `klt sim --batch-set` launch of the corner path and the
   single `klt sim` of deck transport (also each per-request launch of the
   `remote` backend) -- are started with `PDK_ROOT` naming a root under which
   `<variant>` is the install the harness captured and pin-checked, overlaid
   on the inherited environment for that child only (§2). The serialized
   requests are unchanged and carry no install root.
3. **Both stamps were available; nothing is missing.** The worker stamp is in
   the archived report; the client stamp is read from the selected install's
   `SOURCES` and was recomputed independently (§4.2). No input had to be
   recorded as unavailable.
4. **Live receipt verification stays pending.** A `mismatch` against an
   October worker is the expected reading of historical data, not a receipt.
   Receipt 1 still needs a qualifying fleet report from the rolled-out runner
   image whose `pdk_stamp_comparison.status` is `match` (§6).

## 2. What the harness does now, and why this way

| where | what |
|---|---|
| [`harness/batch.py`](../../harness/batch.py), `klt_child_env` | the environment of a `klt sim` child: a **copy** of the inherited environment with `PDK_ROOT` set to the install root. A conflicting inherited `PDK_ROOT` is replaced for that child alone; every other variable reaches it unchanged; the parent's environment is not touched. Without a root the environment is inherited as before. |
| `klt_pdk_root` | which root that is: a directory in which `<variant>` **is** the captured variant directory for as long as the submit runs. When the captured directory is named for the variant (a store install, `.../versions/<rev>/gf180mcuD`) it is that directory's parent. When it is named for anything else (`gf180mcuD -> gf180mcuD-<rev>`) it is a run-private directory (mode 0700, `klt-pdk-root-*` under the system temporary directory) holding one link, `<variant>` -> the captured directory, removed when the submit returns -- the link and the directory only, never anything through the link. A root that cannot be prepared is a `BatchError`: nothing is submitted with an unbound root. |
| `submit_set` | the `--batch-set` launch gets that environment; on `remote`, each per-member `submit` does |
| `submit_decks`, `submit`, `_run_klt_sim` | the same environment; the capacity wait (`--wait-for-capacity 600`) and the failure handling are unchanged |
| [`harness/cli.py`](../../harness/cli.py), `run` | holds `klt_pdk_root` of the captured install -- the tree `find_pdk()` selected, `capture_installer()` resolved once, and the pin check then verifies against `sim/toolchain.json` -- open around both submission paths, and passes them its root |
| [`tests/test_batch.py`](../../tests/test_batch.py) | through `cli.run` with the fixture-based CLI patches (`find_pdk`, `load_pins` and the other stand-ins of `_start_cli_patches`) and the klt process launch stubbed -- real discovery is covered by the dry runs in §5, not by these tests -- a conflicting inherited `PDK_ROOT` present: each launch's environment equals the inherited one with `PDK_ROOT` alone replaced, the parent's `PDK_ROOT` is intact afterwards, the argv has no `--pdk-root`, and every request the run wrote names the variant and no install root. For a variant link to a revision-named directory, at the batch-set, deck and per-request `remote` launches: `$PDK_ROOT/<variant>` reaches the captured directory and its `SOURCES` -- with the captured directory's parent holding no `<variant>` at all, and with the link repointed after capture -- and the private root is gone when the run returns |

Why an environment variable and not a request field: batch forwards
`models.pdk_root` verbatim to the runner, where the submitter's path does not
exist, and klt refuses a `models.pdk_root` that is a directory on the
submitting host before any upload (`models_pdk_root_host_path`). `$PDK_ROOT`
is the client-side pin batch accepts: klt reads
`$PDK_ROOT/<variant>/SOURCES` for the client stamp, resolves `models.lib`
from that install for the client-side `models_lib_sha256`, and never forwards
the variable ([klt #5449](https://github.com/2AMLogic/klayout-tools/issues/5449)).
The request stays portable: `{pdk, lib}` on the corner path, `{pdk}` on the
deck path, as before.

Why the root of the **captured** install, not the one as the resolver
spelled it: `capture_installer` resolves the variant link once, before the pin
check, and every harness read is bound to that tree. klt reads
`$PDK_ROOT/<variant>/SOURCES` itself, when the child runs. A root that still
goes through the variant link would be followed again at that point, so a link
moved after the pin check could make klt stamp -- and report a `match`
against -- a different revision from the one the harness verified and
prepared the request from. `CliPdkRootTests` move the link after capture and
read `SOURCES` through the child's `PDK_ROOT`: the batch-set, deck and
per-request `remote` launches all still read the captured revision (a reviewer
reproduced the old behavior offline: after the switch the client stamp read
`d5ac5295...` and compared `match` against the archived worker, with the
harness pin still `f6eeac7d`).

Why not simply the captured directory's parent: klt opens
`$PDK_ROOT/<variant>` by the **variant's** name, and the captured directory
need not carry it. The harness's resolver accepts a variant-named link to a
directory of any name, and `capture_installer` keeps the logical variant while
resolving the path. For `active/gf180mcuD -> active/gf180mcuD-<rev>` the
captured directory's parent still holds `gf180mcuD` -- the movable link itself
-- so klt follows it to wherever it points by then; for
`active/gf180mcuD -> store/gf180mcuD-<rev>` that parent holds no `gf180mcuD`
at all, klt finds no `SOURCES`, and the comparison reads `not_comparable`
even though the host's own `PDK_ROOT` could have reached the install. A
reviewer reproduced both against the change as it stood at `68b7c164`; §5.1
re-derives them and shows what the harness passes now.

**The guarantee, as implemented:** for the whole submit, `$PDK_ROOT/<variant>`
in every `klt sim` child is the directory `capture_installer` resolved before
the pin check -- that directory itself when it is named for the variant,
otherwise a link made for this run that points straight at it. Nothing between
`$PDK_ROOT` and that directory is an install's own link, so repointing the
active variant link after capture changes neither the tree klt stamps nor the
`models.lib` it hashes. What it does not cover: the captured directory being
replaced or rewritten in place during the run, which no choice of root can
detect.

Known cost, accepted: on a store layout (`<root>/<variant>` ->
`<root>/<family>/versions/<rev>/<variant>`) klt compares `$PDK_ROOT` with its
own search roots as spelled, so the resolved root makes it count the one
install twice -- `klt: warning: 2 installs provide PDK variant 'gf180mcuD'` on
stderr, and `ambiguous_roots` in `klt pdk find` (§5). The stamp, the resolved
`models.lib`, the validated units and the staging plan are unchanged. That is
a klt-side de-duplication gap, filed as
[klt #10153](https://github.com/2AMLogic/klayout-tools/issues/10153).
A run-private root draws the same warning for the same reason (observed in a
dry run with klt's own search reaching only that one install: `valid`, 2
units, the install counted twice; no warning with `PDK_ROOT` unset or spelled
as the search root), and wherever klt spells the root it read -- that warning,
`models_lib` in a dry run -- it spells the private directory, not an install
path. The harness's own record identifies the install by variant, open_pdks
revision, pin status and installer, none of which depends on that spelling.

## 3. Inputs and identities

| input | identity |
|---|---|
| harness | `main` at `c8b9b986` plus the #1343 change; pin `sim/toolchain.json` `open_pdks = f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (unchanged) |
| klt used for every klt statement below | `klt --version` = `0.10.10.dev226+g08cecc673f3b` (the verifying host's installed client; a host build, as every klt here has been). The host's install moved from `0.10.10.dev225+gf1da892c4396` to this build during the verification; every check in §4 and §5 was run under both and gave identical output. |
| harness-selected install | `gf180mcuD`, `SOURCES` = `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, found through a search root; `run_corners.py --check-env`: `pins : OK` |
| archived request | [`klt-request.vdd2-3p63v.json`](../corners/20261020-011850-edf81f4/klt-request.vdd2-3p63v.json), sha256 `44cc180ebf065c12266b5d88f240f2e29b530b8977af382b7462bf9f6e014a6b`; `models = {"lib": "libs.tech/ngspice/sm141064.ngspice", "pdk": "gf180mcuD"}`, no `pdk_root` |
| archived report | [`klt-report.vdd2-3p63v.json`](../corners/20261020-011850-edf81f4/klt-report.vdd2-3p63v.json), sha256 `3d4f25ce6afa9bd7440c22e53b03ab7861371ef5d6ed5b296b4bad7f6909ab20`; job `klt-sim-6d74dafd4103`, client klt `0.7.1.dev2222+gae4a88b4c3eb`, runner klt `0.7.0`, `client_submitted_at 2026-10-20T01:18:50Z`, `status: error` |
| archived worker stamp | the report's `environment.remote.worker_environment.pdk`: `variant gf180mcuD`, `stamp_scheme sources-sha256`, `stamp_sha256 d5ac52956829da3fee35d0b307d4e6cb83ae0e6535b56dba2eefed61cdffaf9b`, `stamp_text open_pdks c6d73a35f524070e85faff4a6a9eef49553ebc2b`, `models_staged false` |
| archived comparison | the same block's `pdk_stamp_comparison`: `{"status": "not_comparable", "reason": "client_stamp_unavailable"}` |

## 4. The comparison

klt's own functions, offline, on the two archived files:

```python
from klayout_tools.sim_batch_pdk import _client_pdk_stamp, _compare_pdk_stamps
_compare_pdk_stamps(worker, _client_pdk_stamp(request))
```

`_client_pdk_stamp(request)` is exactly what the klt client evaluates at
collection time: with no `models.pdk_root`, it reads `$PDK_ROOT/<variant>/SOURCES`.
The full script is §7.2; its output, with each `mismatch` row's warning text
elided to `...`:

```text
worker stamp        : gf180mcuD sources-sha256 d5ac52956829da3fee35d0b307d4e6cb83ae0e6535b56dba2eefed61cdffaf9b
                      open_pdks c6d73a35f524070e85faff4a6a9eef49553ebc2b
selected SOURCES stamp, plain sha256 of the normalised text: 4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67
PDK_ROOT = unset:
    client     : {"variant": "gf180mcuD", "stamp_scheme": "sources-sha256", "stamp_sha256": "4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67"}
    comparison : {"status": "mismatch", "warning": ...}
PDK_ROOT = the install root as the resolver spelled it (no longer passed):
    client     : {"variant": "gf180mcuD", "stamp_scheme": "sources-sha256", "stamp_sha256": "4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67"}
    comparison : {"status": "mismatch", "warning": ...}
PDK_ROOT = the captured install's root, symlink-resolved (what it now passes):
    client     : {"variant": "gf180mcuD", "stamp_scheme": "sources-sha256", "stamp_sha256": "4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67"}
    comparison : {"status": "mismatch", "warning": ...}
PDK_ROOT = a root holding no such variant (a conflicting inherited root):
    client     : null
    comparison : {"status": "not_comparable", "reason": "client_stamp_unavailable"}
control: PDK_ROOT = a scratch tree whose SOURCES is the worker's stamp_text:
    client     : {"variant": "gf180mcuD", "stamp_scheme": "sources-sha256", "stamp_sha256": "d5ac52956829da3fee35d0b307d4e6cb83ae0e6535b56dba2eefed61cdffaf9b"}
    comparison : {"status": "match"}
batch validators accept the archived request: models.pdk_root absent, models.lib PDK-relative
```

### 4.1 Reading

| case | client stamp | comparison | what it shows |
|---|---|---|---|
| `PDK_ROOT` = the harness's install root | `4ca10280...ce67` | **`mismatch`** | the committed result: client `f6eeac7d...` vs worker `c6d73a35...` |
| `PDK_ROOT` unset | `4ca10280...ce67` | `mismatch` | this klt (`0.10.10.dev226`) falls back to its own search order when `$PDK_ROOT` is unset ([klt #5483](https://github.com/2AMLogic/klayout-tools/pull/5483)) and happens to find the same install here. That is a property of this klt version on this host, not something the harness can rely on: an older client returns no stamp at all, and klt's search order is not the harness's (`GF180_PDK_PATH`, `sim/pdk.local.json` roots and a pin-matching search hit are harness-only). |
| `PDK_ROOT` = a conflicting inherited root | none | `not_comparable / client_stamp_unavailable` | the failure mode the change removes: a dispatch host's stale `PDK_ROOT` reaching the klt child |
| control: a scratch `SOURCES` carrying the worker's `stamp_text` | `d5ac5295...af9b` | `match` | the comparison returns `match` for equal stamps, and the worker stamp is the hash of exactly that `SOURCES` text |

### 4.2 The client stamp is the selected install's `SOURCES`

Recomputed without klt -- sha256 over the `SOURCES` text, CRLF-normalised,
each line right-stripped, leading and trailing blank lines removed, as klt's
`sources_pdk_stamp` defines it -- the selected install gives
`4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67`, equal to
klt's client stamp under the harness's root. The same arithmetic over the
worker's `stamp_text` gives `d5ac52956829da3fee35d0b307d4e6cb83ae0e6535b56dba2eefed61cdffaf9b`,
the worker's `stamp_sha256`.

### 4.3 Version note

The Champion's offline check on #1343 used klt `0.9.2.dev111+g978f7464fae1`
and read `not_comparable / client_stamp_unavailable` with `PDK_ROOT` removed,
and `mismatch` with it set to the harness's install root. The verifying host
now carries `0.10.10.dev226+g08cecc673f3b` (earlier the same day
`0.10.10.dev225+gf1da892c4396`), which has the search-resolved fallback
(hence `mismatch`, not `client_stamp_unavailable`, in the unset row of §4).
With `PDK_ROOT` set to the harness's install root all three versions
return `mismatch`; only the two newer ones were run here.

## 5. Request validation and the live harness path (zero spend)

All dry runs: `klt sim --dry-run` runs no ngspice and touches no SSH/S3/EC2.

| check | result |
|---|---|
| batch validators on the archived request, with no `PDK_ROOT` selection | accepted: `_validate_batch_pdk_root` (no `models.pdk_root`), `_validate_batch_models_lib` (`models.lib` is PDK-relative) |
| `klt sim --dry-run --backend batch` on the archived request with a stand-in netlist body, under the as-spelled root | exit 0, `status: valid`, 15 units, `models_lib` resolved under the selected install, no stderr warning |
| the same with the captured install's symlink-resolved root (what the harness now passes) | exit 0, `status: valid`, 15 units, and `klt: warning: 2 installs provide PDK variant 'gf180mcuD'` -- the one install counted twice (§2) |
| the real `cli.run` on the corner path (real `find_pdk`, real pin check, real klt), process launch intercepted to inject `--dry-run` | one `klt sim --batch-set` launch; child `PDK_ROOT` = the install root as the resolver spelled it (run before the root changed to the captured one; the as-captured spelling gives the same units plus the duplicate-install warning, row above); no `--pdk-root` in the argv; klt's dry run of that request: exit 0, `valid`, 2 units, `models_lib` under the selected install, nothing staged; identical with a conflicting inherited `PDK_ROOT` |
| the same on the deck path | one `klt sim <decks.json> --backend batch` launch; child `PDK_ROOT` = the install root as the resolver spelled it (run before the root changed to the captured one; the as-captured spelling gives the same units plus the duplicate-install warning, row above); no `--pdk-root`; dry run: exit 0, `valid`, 2 units (staging check passes) |
| expansion under the as-spelled vs the captured (resolved) root, same request | identical except the spelling of `models_lib` (one file); the resolved spelling alone draws the ambiguity warning |

The archived request's own committed body
(`netlist-snapshots/20261020-011850-edf81f4.batch-body.vdd2-3p63v.spice`,
sha256 `8c08c6d1...e04`, the report's `netlist_sha256`) names its
`design.ngspice` include under the submitting host's `~/.volare` store, so
its closure does not resolve on a host without that store and the dry run of
that exact body is not reproducible here. That is a property of the October
snapshot, independent of `PDK_ROOT`: the stand-in body isolates the request.

### 5.1 A captured directory that is not named for the variant

klt's own `_compare_pdk_stamps(worker, _client_pdk_stamp(request))` on the
archived request and worker stamp, evaluated in the environment
`klt_child_env` builds, for three layouts the harness's resolver accepts.
Each layout is a scratch tree carrying the selected install's `SOURCES`,
found through `GF180_PDK_PATH` and bound by `capture_installer` as `cli.run`
does; "after" is the same reading once the active link has been repointed at
a tree carrying the archived worker's `stamp_text`. The script is §7.5.

| layout (`active/gf180mcuD` ->) | root in `PDK_ROOT` | before the link moves | after it moves |
|---|---|---|---|
| `versions/<pin>/gf180mcuD` | the captured directory's parent (passed at `68b7c164`) | `4ca10280 / mismatch` | `4ca10280 / mismatch` |
| | `klt_pdk_root` (passed now): that same parent | `4ca10280 / mismatch` | `4ca10280 / mismatch` |
| `active/gf180mcuD-<pin>` | the captured directory's parent (passed at `68b7c164`) | `4ca10280 / mismatch` | **`d5ac5295 / match`** -- a tree the harness never checked |
| | `klt_pdk_root` (passed now): a run-private root | `4ca10280 / mismatch` | `4ca10280 / mismatch` |
| `store/gf180mcuD-<pin>` | the captured directory's parent (passed at `68b7c164`) | **none / `not_comparable` (`client_stamp_unavailable`)** | the same |
| | `klt_pdk_root` (passed now): a run-private root | `4ca10280 / mismatch` | `4ca10280 / mismatch` |

`mismatch` is the correct reading in every row that has one: the client is
the pinned `f6eeac7d...`, the archived worker `c6d73a35...` (§4).

The same three layouts through the real `cli.run` (real `find_pdk` through
`GF180_PDK_PATH`, real pin check, real klt; scratch copies of the selected
install's `SOURCES` and `libs.tech/ngspice`; `PDK_ROOT=active` inherited; the
`klt sim` launch intercepted, so nothing was submitted), on the corner path,
the deck path and a three-supply `remote` run -- 15 launches:

| harness | result |
|---|---|
| with `klt_pdk_root` | every launch: `$PDK_ROOT/gf180mcuD` reaches the captured directory; `4ca10280 / mismatch` before and after the link moves; no `--pdk-root` in the argv; the requests name no root; `--wait-for-capacity 600` intact. `klt sim --dry-run --backend batch` of each generated corner and deck request in the child's environment: exit 0, `status: valid`, 2 units. No private root is left behind after any run. |
| at `68b7c164` | the store layout as above; `active/gf180mcuD-<pin>`: `d5ac5295 / match` after the link moves, on all five launches; `store/gf180mcuD-<pin>`: `not_comparable / client_stamp_unavailable` on all five |

Each corner-path dry run on these scratch layouts under a root that holds the
variant also printed klt's `2 installs provide PDK variant` warning (the
deck-path dry runs printed none). There it is literal -- the verifying host's
own install is a second one -- and says nothing about the
one-install-counted-twice case of §2.

## 6. What this does and does not establish

Established, offline and at zero spend:

- the harness-selected install's stamp reaches klt's comparison as the client
  stamp, through the environment both `klt sim` children now get -- also when
  the captured directory is not named for the variant, and when the active
  link moves after capture (§5.1);
- against the archived worker, that comparison is `mismatch` -- the October
  runner image simulated open_pdks `c6d73a35...`, not the pinned
  `f6eeac7d...`;
- of the klt reports committed as of `c8b9b986` (§7.4), 60 are `klt-report*.json`, 53 carry a
  worker-environment `pdk_stamp_comparison`, and all 53 are `not_comparable`
  -- 47 `client_stamp_unavailable`, 6 with no reason (older klt). None is
  `match` or `mismatch`: no committed report has ever compared the two stamps.

Not established:

- **Stage D Receipt 1 is still open.** It requires
  `sim/toolchain.json` pin = client-resolved open_pdks = the runner's
  `worker_environment.pdk.stamp_text`, with
  `pdk_stamp_comparison.status == "match"`, read from a fleet report of the
  **rolled-out** runner image. A future qualifying report must show a worker
  stamp of `4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67`
  (`open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`) to compare `match`
  against this client. No such report exists in the repository, and none was
  bought here.
- a `match` would not prove identical model bytes (klt's own caveat); it is
  the receipt the plan asks for, not more.
- nothing about the 45 points of record `20261020-011850-edf81f4` changes.

## 7. Re-derive everything

All commands from the repository root. None submits anything.

### 7.1 Identities

```bash
git rev-parse --short HEAD; git rev-parse --short origin/main
klt --version
python3 sim/run_corners.py --check-env        # selected install and: pins : OK
D=sim/sar-logic-timing-gates-bad/corners/20261020-011850-edf81f4
sha256sum $D/klt-request.vdd2-3p63v.json $D/klt-report.vdd2-3p63v.json \
  sim/sar-logic-timing-gates-bad/netlist-snapshots/20261020-011850-edf81f4.batch-body.vdd2-3p63v.spice
python3 -c "import json; r=json.load(open('$D/klt-report.vdd2-3p63v.json'))['environment']['remote']; \
  print(r['job_id'], r['runner_klt_version'], r['client_submitted_at']); \
  print(json.dumps(r['worker_environment']['pdk'])); print(json.dumps(r['worker_environment']['pdk_stamp_comparison']))"
```

### 7.2 The comparison, with klt's own interpreter

```bash
KLT_PY="$(head -1 "$(command -v klt)")"; case "$KLT_PY" in \#!*) KLT_PY="${KLT_PY#\#!}" ;; *) KLT_PY=python3 ;; esac
"$KLT_PY" - <<'EOF'
import hashlib, json, os, sys, tempfile
from klayout_tools import __version__ as klt_version
from klayout_tools.sim_batch import _validate_batch_models_lib, _validate_batch_pdk_root
from klayout_tools.sim_batch_pdk import _client_pdk_stamp, _compare_pdk_stamps

sys.path.insert(0, "sim")
from harness.pdk import find_pdk

D = "sim/sar-logic-timing-gates-bad/corners/20261020-011850-edf81f4"
request = json.load(open(f"{D}/klt-request.vdd2-3p63v.json"))
worker = json.load(open(f"{D}/klt-report.vdd2-3p63v.json"))["environment"]["remote"]["worker_environment"]["pdk"]
found = find_pdk()
print("klt version:", klt_version)
print("worker stamp:", worker["variant"], worker["stamp_scheme"], worker["stamp_sha256"])
print("             ", worker["stamp_text"])
print("selected install:", found.variant, found.version, "| via", found.discovery)

def sources_stamp(variant_dir):
    text = open(os.path.join(variant_dir, "SOURCES"), "rb").read().decode("utf-8", "replace")
    lines = text.replace("\r\n", "\n").strip().split("\n")
    return hashlib.sha256("\n".join(line.rstrip() for line in lines).encode("utf-8")).hexdigest()

print("selected SOURCES stamp, plain sha256:", sources_stamp(found.path))
for label, root in (("unset", None),
                    ("the install root as the resolver spelled it (no longer passed)", str(found.path.parent)),
                    ("the captured install's root, symlink-resolved (what it now passes)", str(found.path.resolve().parent)),
                    ("a root holding no such variant", os.sep + "no-such-root")):
    os.environ.pop("PDK_ROOT", None)
    if root is not None:
        os.environ["PDK_ROOT"] = root
    client = _client_pdk_stamp(request)
    print(f"PDK_ROOT = {label}:")
    print("    client     :", json.dumps(client))
    print("    comparison :", json.dumps(_compare_pdk_stamps(worker, client)))
with tempfile.TemporaryDirectory() as tmp:          # control: equal stamps must give `match`
    os.makedirs(os.path.join(tmp, "worker-twin", worker["variant"]))
    with open(os.path.join(tmp, "worker-twin", worker["variant"], "SOURCES"), "w") as handle:
        handle.write(worker["stamp_text"] + "\n")
    os.environ["PDK_ROOT"] = os.path.join(tmp, "worker-twin")
    print("control, a scratch SOURCES carrying the worker's stamp_text:")
    print("    client     :", json.dumps(_client_pdk_stamp(request)))
    print("    comparison :", json.dumps(_compare_pdk_stamps(worker, _client_pdk_stamp(request))))
os.environ.pop("PDK_ROOT", None)
_validate_batch_pdk_root(request)
_validate_batch_models_lib(request)
print("batch validators accept the archived request")
EOF
```

### 7.3 Request validation and the harness's launches

```bash
D=sim/sar-logic-timing-gates-bad/corners/20261020-011850-edf81f4
T=$(mktemp -d); cp $D/klt-request.vdd2-3p63v.json "$T/"
printf '* stand-in body: only the request is under test\n' > "$T/vdd2-3p63v.spice"
ROOT="$(python3 sim/run_corners.py --print-env | sed -n 's/^export PDK_ROOT="\(.*\)"$/\1/p')"
(cd "$T" && PDK_ROOT="$ROOT" klt sim --dry-run --backend batch klt-request.vdd2-3p63v.json --format json)  # status: valid, 15 units
python3 -m unittest sim.tests.test_batch   # includes CliPdkRootTests: both launches, through cli.run
```

### 7.4 The committed-report tally

```bash
python3 - <<'EOF'
import collections, json, subprocess
files = subprocess.run(["git", "ls-files", "sim/**/klt-report*.json"], capture_output=True, text=True).stdout.split()
tally = collections.Counter()
for path in files:
    remote = (json.load(open(path)).get("environment") or {}).get("remote")
    for job in (remote if isinstance(remote, list) else [remote]):
        comparison = ((job or {}).get("worker_environment") or {}).get("pdk_stamp_comparison")
        if comparison:
            tally[(comparison.get("status"), comparison.get("reason"))] += 1
print(len(files), "reports;", sum(tally.values()), "comparisons:", dict(tally))
EOF
```

Result as of `c8b9b986`: `60 reports; 53 comparisons: {('not_comparable', 'client_stamp_unavailable'): 47, ('not_comparable', None): 6}`.

### 7.5 A captured directory that is not named for the variant

The first table of §5.1. Everything is built in, and removed with, a temporary
directory; the selected install is only read.

```bash
KLT_PY="$(head -1 "$(command -v klt)")"; case "$KLT_PY" in \#!*) KLT_PY="${KLT_PY#\#!}" ;; *) KLT_PY=python3 ;; esac
"$KLT_PY" - <<'EOF'
import contextlib, json, os, sys, tempfile
from pathlib import Path
from unittest import mock
from klayout_tools.sim_batch_pdk import _client_pdk_stamp, _compare_pdk_stamps

sys.path.insert(0, "sim")
from harness import batch
from harness.pdk import find_pdk

D = "sim/sar-logic-timing-gates-bad/corners/20261020-011850-edf81f4"
request = json.load(open(f"{D}/klt-request.vdd2-3p63v.json"))
worker = json.load(open(f"{D}/klt-report.vdd2-3p63v.json"))["environment"]["remote"]["worker_environment"]["pdk"]
for var in ("GF180_PDK_PATH", "PDK_ROOT"):
    os.environ.pop(var, None)
pinned_sources = (find_pdk().path / "SOURCES").read_text()   # the harness-selected install's
pin, worker_rev = pinned_sources.split()[1][:8], worker["stamp_text"].split()[1][:8]

def tree(path, sources):            # a variant directory the harness's resolver accepts
    (path / "libs.tech" / "ngspice").mkdir(parents=True)
    (path / "libs.tech" / "ngspice" / "sm141064.ngspice").write_text("* stand-in: only SOURCES is under test\n")
    (path / "SOURCES").write_text(sources)
    return path

def repoint(link, target):
    link.unlink(missing_ok=True)
    link.symlink_to(target)

def reading(root):                  # klt's comparison, in the environment the child is given
    with mock.patch.dict(os.environ, batch.klt_child_env(root), clear=True):
        client = _client_pdk_stamp(request)
        verdict = _compare_pdk_stamps(worker, client)
    reason = f" ({verdict['reason']})" if verdict.get("reason") else ""
    return f"{(client or {}).get('stamp_sha256', 'none')[:8]} / {verdict['status']}{reason}"

LAYOUTS = ("versions/{rev}/gf180mcuD",      # the store layout: the target is named for the variant
           "active/gf180mcuD-{rev}",        # revision-named target beside the link
           "store/gf180mcuD-{rev}")         # revision-named target in another directory
with tempfile.TemporaryDirectory() as tmp:
    for number, target in enumerate(LAYOUTS):
        base = Path(tmp) / str(number)
        captured = tree(base / target.format(rev=pin), pinned_sources)
        twin = tree(base / target.format(rev=worker_rev), worker["stamp_text"] + "\n")
        link = base / "active" / "gf180mcuD"
        link.parent.mkdir(exist_ok=True)
        repoint(link, captured)
        with mock.patch.dict(os.environ, {"GF180_PDK_PATH": str(link), "PDK_ROOT": str(link.parent)}):
            pdk = find_pdk().capture_installer()          # as cli.run does, before the pin check
        assert (pdk.path, pdk.variant, pdk.pin_status) == (captured.resolve(), "gf180mcuD", "match")
        print(f"active/gf180mcuD -> {target.format(rev='<pin>')}")
        for label, root in (("the captured directory's parent (passed at 68b7c164)",
                             contextlib.nullcontext(pdk.path.parent)),
                            ("batch.klt_pdk_root (passed now)",
                             batch.klt_pdk_root(pdk.path, pdk.variant))):
            repoint(link, captured)
            with root as pdk_root:
                private = pdk_root not in (pdk.path.parent, link.parent)
                before = reading(pdk_root)
                repoint(link, twin)                       # the active link moves after capture
                after = reading(pdk_root)
            kind = "a run-private root" if private else "an install directory"
            gone = ", removed afterwards" if private and not os.path.lexists(pdk_root) else ""
            print(f"    {label}: {kind}{gone}")
            print(f"        before the link moves: {before}")
            print(f"        after it moves       : {after}")
EOF
```

Output:

```text
active/gf180mcuD -> versions/<pin>/gf180mcuD
    the captured directory's parent (passed at 68b7c164): an install directory
        before the link moves: 4ca10280 / mismatch
        after it moves       : 4ca10280 / mismatch
    batch.klt_pdk_root (passed now): an install directory
        before the link moves: 4ca10280 / mismatch
        after it moves       : 4ca10280 / mismatch
active/gf180mcuD -> active/gf180mcuD-<pin>
    the captured directory's parent (passed at 68b7c164): an install directory
        before the link moves: 4ca10280 / mismatch
        after it moves       : d5ac5295 / match
    batch.klt_pdk_root (passed now): a run-private root, removed afterwards
        before the link moves: 4ca10280 / mismatch
        after it moves       : 4ca10280 / mismatch
active/gf180mcuD -> store/gf180mcuD-<pin>
    the captured directory's parent (passed at 68b7c164): an install directory
        before the link moves: none / not_comparable (client_stamp_unavailable)
        after it moves       : none / not_comparable (client_stamp_unavailable)
    batch.klt_pdk_root (passed now): a run-private root, removed afterwards
        before the link moves: 4ca10280 / mismatch
        after it moves       : 4ca10280 / mismatch
```
