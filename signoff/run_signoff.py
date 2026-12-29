#!/usr/bin/env python3
"""Grade this block's T1 state with `klt signoff --manifest`, and keep the
committed verdict from rotting.

Issue #331. Two entry points, deliberately split by what they need:

  python3 signoff/run_signoff.py --check    # stdlib only. No `klt`, no PDK.
  python3 signoff/run_signoff.py --regen    # needs the pinned `klt`.

WHY THE SPLIT. The verdict of record for "how far is this block from T1" is
`klt signoff --manifest signoff/gf180-sar-adc.manifest.json`'s own output,
committed under `signoff/reports/`. Minting it needs `klt`, which this
repo's CI cannot install on the pull-request path (see
`.github/workflows/ci.yml`'s inventory: `layout/`'s DRC/LVS runners are
excluded for exactly this reason). A verdict CI cannot re-derive is a
verdict that goes stale silently -- which is the failure mode the manifest
exists to end, so shipping one would be self-defeating.

`--check` is the answer: it re-derives, with nothing but CPython, every
input the committed verdict rests on.

  * every cited evidence envelope still says what the report says it said
    (`status`, and the provenance/environment hash fields the envelope
    carries about ITS OWN input);
  * every repo artifact behind a citation still hashes to the value pinned
    in `signoff/freshness.json` -- so editing `layout/adc-top/adc_block.gds`
    without re-running DRC turns CI red on the next pull request, which is
    the whole point;
  * for a citation that names an `input_artifact`, that the envelope's own
    `provenance.input.content_hash` is still the hash of that committed
    file -- the join between the two pins above, so an input that moved and
    was re-pinned (by `--regen` or by hand) without re-running the flow
    fails `--check` instead of passing with only the grader's
    `input: CHANGED` disclosure on a `met` row (issue #867);
  * every file a `klt signoff --attest` envelope hashes in its own
    `attestation.checks[]` still hashes to what that envelope recorded.
    This is a DIFFERENT claim from the pin above: `--regen` rewrites the
    `freshness.json` pins from the tree, but re-mints only the item 1 and 2
    envelopes -- so without this, "edit an inventoried file, `--regen`, skip
    the hand re-attest" left the committed item 9/10 envelopes describing
    bytes that were no longer committed, with every other check green
    (issue #764). `--regen` refuses to mint a report in that state;
  * the committed report agrees with the manifest (same block/kind, and --
    row by row -- the same cited file and the same pinned hash the grader
    actually read) and with the toolchain pin (same `klt` build, same
    checklist-document hash);
  * every rendered row's `status`/`reason` matches the expectation recorded
    beside it -- including the UNMET ones. A row silently flipping to `met`
    is as much a drift signal as one flipping to `unmet`;
  * every citation tagged as naming the CURRENT record, in `signoff/README.md`
    AND in the repo-root `README.md` (`README_CURRENT_RECORD_FILES`), really
    names the record the committed report belongs to, and that record is the
    tip of the `Supersedes` chain -- so a "Current verdict" pointer cannot
    quietly lag a re-grade (issue #397, where `signoff/README.md`'s lagged
    two; issue #399, where the repo-root README named the same drift one
    file over).

What `--check` CANNOT do is re-run the grader, so it cannot catch a change
in `klt`'s own grading RULES. That is what `signoff/toolchain.json`'s
`grading_ruleset_id` and `source_doc_content_hash` pins are for: they name
the rules and the checklist text the committed report was graded under, and
a bump is a reviewed change with a new evidence record, never a silent
re-grade.

`--selftest` is the negative control for all of the above, in the same
spirit as `sim/selftest.sh` stage 4: it proves `--check` actually fails on a
tampered input rather than passing vacuously. It runs in CI beside
`--check`.

PROVENANCE HYGIENE. Nothing this script writes records a hostname, a login,
or an absolute path -- see `design-evidence-tiers.md`'s "Provenance hygiene
in evidence records". Paths in the report and in `signoff/freshness.json`
are repo-root-relative; the grader's identity is pinned by commit, not by
where it happens to be installed.

SHARED HELPERS. The provenance and `klt`-resolution helpers (`ToolingError`,
the exit codes, `git`, `record_id`, `sha256`, `klt_identity`, `resolve_klt`)
are imported from `layout/klt_env.py`, so a signoff record cannot diverge
from a `layout/` record about which commit, which bytes, or which `klt` build
it names. That module is stdlib-only and import-side-effect-free, so
`--check` still needs no `klt`. `signoff/` pins a DIFFERENT, newer `klt` than
`layout/` does (see `signoff/toolchain.json`), but `klt_env.resolve_klt` takes
the pinned fields, toolchain path and hint as parameters, so the two pins stay
free to move independently.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

#: `klt signoff --format text` colours met/unmet rows with ANSI escapes and
#: emits them unconditionally -- deliberately not gated on `isatty()`, and
#: with no `--no-color`/`$NO_COLOR` opt-out (verified against the pinned
#: build; its own source comment calls the colouring a "terminal-first
#: courtesy rendering"). Raw escapes do not belong in a committed evidence
#: artifact that reviewers read as a diff, so the text rendering is stripped
#: on the way in. The JSON report beside it is the artifact of record and is
#: byte-identical to what the grader emitted; filed upstream as
#: klayout-tools#2227 per CLAUDE.md's friction protocol.
_ANSI_RE = re.compile(r"\033\[[0-9;]*m")

SIGNOFF_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SIGNOFF_DIR)

# `signoff/` is a plain directory and this script is run as
# `python3 signoff/run_signoff.py` (sys.path[0] is signoff/), so the shared
# helper module in `layout/` has to be put on the path explicitly -- the same
# two lines the `layout/*` runners use.
LAYOUT_DIR = os.path.join(REPO_ROOT, "layout")
if LAYOUT_DIR not in sys.path:
    sys.path.insert(0, LAYOUT_DIR)

import klt_env  # noqa: E402  (import follows the sys.path setup above)
from klt_env import (  # noqa: E402
    EXIT_MISMATCH,
    EXIT_OK,
    EXIT_TOOLING,
    ToolingError,
    record_id,
)

MANIFEST_REL = "signoff/gf180-sar-adc.manifest.json"
FRESHNESS_REL = "signoff/freshness.json"
TOOLCHAIN_REL = "signoff/toolchain.json"
REPORTS_REL = "signoff/reports"
RECORDS_REL = "signoff/records"
RUN_SIGNOFF_REL = "signoff/run_signoff.py"

#: `attestation.producer` of an envelope minted by `klt signoff --attest`
#: (klayout-tools#2844). Such an envelope records a `content_hash` for every
#: file its inventory named, which is what `_stale_attestation_paths()`
#: re-derives (issue #764).
ATTEST_PRODUCER = "klt signoff --attest"

#: Per-check fields `klt signoff --attest` prints but never writes to an `-o`
#: envelope (klayout-tools `signoff_attest_live`): they are host- and
#: run-dependent, so they must not reach committed evidence.
ATTEST_LIVE_FIELDS = ("output_tail", "duration_s", "hint")

#: The field an envelope carries about the input IT consumed -- the hash
#: the manifest's `content_hash` is compared against for every anchored
#: citation (see `mint_attestations`), and the one `klt signoff` re-hashes
#: for the kinds whose input field it knows. A freshness citation may name
#: the repo file that hash was computed over as `input_artifact`; `check()`
#: then asserts the two still agree (issue #867).
INPUT_HASH_FIELD = "provenance.input.content_hash"

#: The layout item 7.analog's PEX read; `--selftest` requires that citation's
#: stale-input failure by name.
PEX_LAYOUT_REL = "layout/adc-top/adc_block.gds"

#: T1 items 1 and 2 accept only an artifact-anchored `generic` envelope
#: (klayout-tools#2718; item 1 only from `klt signoff --attest`, #2844), so
#: `--regen` mints them before it grades the manifest (issue #560). Keyed by
#: the manifest citation key, because the manifest keys every citation per
#: partition.
#:
#: `ITEM1_ATTESTATIONS[key] = (inventory, envelope)`: the envelope is the
#: output of `klt signoff --attest 1 --inventory <inventory>`.
ITEM1_ATTESTATIONS = {
    "1.analog": (
        "signoff/design-source/inventory.analog.json",
        "signoff/design-source/design-source.analog.json",
    ),
    "1.digital": (
        "signoff/design-source/inventory.digital.json",
        "signoff/design-source/design-source.digital.json",
    ),
}

#: `ITEM2_LAYOUT[key]` describes one item-2 envelope. `drc_key` names the
#: item-3 citation of the same partition: the GDS pinned here must be the
#: very stream that DRC report read (`provenance.input.content_hash`), which
#: is what makes the two rows about the same silicon. `regen` is the
#: generator command `--regen` runs to prove the committed GDS reproduces
#: (`None`: no regeneration claim is made, and the envelope says why).
ITEM2_LAYOUT = {
    "2.analog": {
        "envelope": "signoff/layout/layout.analog.json",
        "gds": "layout/adc-top/adc_block.gds",
        "drc_key": "3.analog",
        "partition": "analog",
        "generator": "layout/adc-top/gen_adc_top.py",
        "regen_output": "adc_block.gds",
    },
    "2.digital": {
        "envelope": "signoff/layout/layout.digital.json",
        "gds": "layout/adc-top/sar_ctrl/sar_ctrl.gds",
        "drc_key": "3.digital",
        "partition": "digital",
        "generator": "design/sar-logic/flow/pnr_sar_ctrl.py",
        "regen_output": None,
    },
}

#: Every file whose "Current verdict" pointer `--check` step 6 machine-checks
#: against `signoff/freshness.json`'s `report.record_id`. Started as just
#: `signoff/README.md` (issue #397); the repo-root `README.md` cites the same
#: record one file over and drifted the same way, unnoticed for the same
#: reason (issue #399) -- so this is a tuple, not a single constant, and step
#: 6 below loops over it rather than re-deriving a second bespoke check.
README_CURRENT_RECORD_FILES = ("signoff/README.md", "README.md")

#: Tags a citation, in any file listed in `README_CURRENT_RECORD_FILES`, that
#: must name the CURRENT record -- the one the committed report belongs to.
#: `--check` asserts every tagged citation against `signoff/freshness.json`'s
#: `report.record_id`, so each "Current verdict" pointer is machine-checked
#: instead of hand-maintained (issue #397: `signoff/README.md`'s had lagged
#: two re-grades, and stayed accidentally true only because neither re-grade
#: moved a row; issue #399: the repo-root README named the same stale record
#: one file over). An HTML comment renders as
#: nothing, so it costs a reader nothing; put it at the END of the line
#: BEFORE the citation -- a comment on a line of its own would interrupt the
#: paragraph it sits in.
#:
#: Only an occurrence that ENDS a line counts (`_README_MARKER_RE`): the
#: README has to document the marker in prose as well as use it, and a
#: sentence that names it mid-line is documentation, not a tagged citation.
README_CURRENT_MARKER = "<!-- signoff:current-record -->"
_README_MARKER_RE = re.compile(re.escape(README_CURRENT_MARKER) + r"[ \t]*\n")

#: How many such markers each of `README_CURRENT_RECORD_FILES` must carry.
#: Without a floor the check goes vacuous the moment a marker is dropped.
#: `signoff/README.md` carries two: the "Current verdict" block at the top
#: and the per-row-reasoning paragraph that names the same record again.
#: `README.md` carries two: the "Status" summary's citation (issue #415) and
#: the "Evidence tier" section's citation.
#: A per-file floor, not one global count, because the two files' citation
#: counts are independent facts about each file's own prose -- one file
#: dropping a paragraph must not silently lower the other's bar. Changing
#: either number is a reviewed change, exactly like removing one of the
#: `--selftest` controls below.
README_CURRENT_MARKER_MIN = {
    "signoff/README.md": 2,
    "README.md": 2,
}

#: A record id: `<YYYYmmdd-HHMMSS>-<short sha>`, as minted by `record_id()`.
_RECORD_ID_RE = re.compile(r"\d{8}-\d{6}-[0-9a-f]{7,40}")

#: A `records/<record-id>.md` link target, as `signoff/README.md` writes it.
_RECORD_CITATION_RE = re.compile(r"records/(\d{8}-\d{6}-[0-9a-f]{7,40})\.md")

#: A record's `**Supersedes:**` header paragraph: that line and those wrapped
#: under it, up to a blank line or the next `**` header. A merge record names
#: both parents there, so reading only the first link leaves the second one
#: looking current. Anchored at line start so the prose `**Supersedes**.`
#: every record closes with (no colon) is not mistaken for a claim.
_SUPERSEDES_RE = re.compile(
    r"^\*\*Supersedes:\*\*.*(?:\n(?!\*\*|\s*$).*)*", re.MULTILINE
)

#: A link to a sibling record inside that paragraph.
_SUPERSEDED_LINK_RE = re.compile(r"\[`(\d{8}-\d{6}-[0-9a-f]{7,40})`\]\(\1\.md\)")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def sha256(path: str) -> str:
    """`klt_env.sha256` with the `sha256:` prefix this repo's signoff files use."""
    return "sha256:" + klt_env.sha256(path)


def record_successors(root: str) -> dict:
    """`{superseded record id: [ids of the records that supersede it]}`.

    Read from the `**Supersedes:**` header paragraph of every
    `signoff/records/<record-id>.md`. A record absent from this mapping is a
    TIP of the chain: nothing on file claims to replace it. `records/` is
    append-only, so this is the only place the ordering is written down --
    filenames sort by mint time, which is not the same thing (records minted
    on parallel branches fork the chain, and two of this repo's early
    records are still leaves of such a fork).
    """
    records_dir = os.path.join(root, RECORDS_REL)
    out: dict = {}
    for name in sorted(os.listdir(records_dir)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(records_dir, name), encoding="utf-8") as fh:
            text = fh.read()
        superseded = {
            rid
            for header in _SUPERSEDES_RE.findall(text)
            for rid in _SUPERSEDED_LINK_RE.findall(header)
        }
        for rid in superseded:
            out.setdefault(rid, []).append(name[: -len(".md")])
    return out


def load_json(root: str, rel: str) -> dict:
    with open(os.path.join(root, rel), encoding="utf-8") as fh:
        return json.load(fh)


def dotted(doc, path: str):
    """Resolve `a.b.c` in a decoded JSON document; `KeyError` if absent.

    Deliberately strict: a missing field is a failed assertion, never a
    silently-None one. An envelope that stopped carrying the field a pin is
    written against has changed shape, and that is exactly what a freshness
    check is for.
    """
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError(path)
        cur = cur[part]
    return cur


#: Where the ratified spec table lives, for `_check_spec_projection()`.
SPEC_TABLE_README = "README.md"
SPEC_TABLE_HEADING = "## Target specification"

#: The two documents of item 6's `not_applicable` manifest form, in the order
#: `manifest_citations()` returns them and the report renders them.
NOT_APPLICABLE_PARTS = frozenset({"spec", "statement"})


def manifest_citations(manifest: dict) -> dict:
    """`{item key: citation}` from a block manifest, where `citation` is
    `(file, content_hash or None)` for an ordinary item, or a *list* of that
    same per-part shape for a **compound** item -- today, only T1 item 11's
    per-partition entries, which `klt signoff --manifest` accepts as a JSON
    array of ordinary evidence entries rather than a single one
    (`_normalize_evidence_parts`, klayout-tools issue #2025): the `klt erc`
    supply run, the LVS report item 4 also cites, and (for an RTL-flow
    digital partition) the `klt place-and-route` response.

    Only the file-backed entry shapes `klt signoff` documents are handled --
    a bare path string, or `{"file": ..., "content_hash": ...}`, either bare
    or as an element of a compound item's list. This repo cites no
    command-backed entries (they would re-run a tool `--check` has no way to
    re-run), and an unrecognised shape is an error rather than something to
    skip past.
    """
    out = {}
    for key, entry in (manifest.get("evidence") or {}).items():
        if isinstance(entry, dict) and "not_applicable" in entry:
            # Item 6's `not_applicable` form (klayout-tools#2865): two
            # hash-bound documents, the ratified spec projection and the
            # statement classifying each of its rows. Normalized as a
            # two-part compound citation, spec first, because both must
            # stay pinned for the claim to stand.
            form = entry["not_applicable"]
            if not isinstance(form, dict) or set(form) != NOT_APPLICABLE_PARTS:
                raise ToolingError(
                    f"manifest evidence entry {key!r}: 'not_applicable' needs "
                    f"exactly {sorted(NOT_APPLICABLE_PARTS)}"
                )
            out[key] = [
                _manifest_citation_part(key, form[part])
                for part in ("spec", "statement")
            ]
        elif isinstance(entry, list):
            if not entry:
                raise ToolingError(
                    f"manifest evidence entry {key!r} is an empty list -- a "
                    "compound citation (item 11) must name at least one part"
                )
            out[key] = [_manifest_citation_part(key, part) for part in entry]
        else:
            out[key] = _manifest_citation_part(key, entry)
    return out


def _manifest_citation_part(key: str, entry) -> tuple:
    """One element of `manifest_citations()`'s output -- `(file, content_hash
    or None)` for a single file-backed manifest entry. Split out so a
    compound item's list can normalize each part through exactly the same
    rule an ordinary item's bare entry goes through.
    """
    if isinstance(entry, str):
        return (entry, None)
    if isinstance(entry, dict) and "file" in entry:
        return (entry["file"], entry.get("content_hash"))
    raise ToolingError(
        f"manifest evidence entry {key!r} is not a file-backed entry; "
        "signoff/run_signoff.py only understands the shapes this repo "
        "actually uses (see manifest_citations())"
    )


def _iter_citation_specs(citations: dict):
    """`(key, label, part_spec)` for every leaf citation in a freshness-style
    `{key: spec}` mapping, in sorted key order.

    A compound item yields once per entry of its `parts` list, labelled
    `item <key> part <idx> (<role>)`; an ordinary item yields once, labelled
    `item <key>`, with the spec itself as the leaf. Every loop over the
    citations -- `check()`'s steps 1-3, `preflight_attestations`, `_overlay`
    and `_edit_and_repin` -- goes through here, so there is one place that
    knows what a compound citation looks like (issue #1149). The `part_spec`
    yielded is the dict in `citations` itself, so a caller may update it.
    """
    for key in sorted(citations):
        spec = citations[key]
        parts_spec = spec.get("parts")
        if isinstance(parts_spec, list):
            for idx, part_spec in enumerate(parts_spec):
                yield key, f"item {key} part {idx} ({part_spec.get('role', '?')})", part_spec
        else:
            yield key, f"item {key}", spec


def _citation_shape_mismatch(key: str, spec: dict, entry) -> str | None:
    """`None` when freshness's `spec` and the manifest's `entry` (one value of
    `manifest_citations()`) have the same shape; otherwise one line saying how
    they disagree.

    Symmetric on purpose (issue #1149). `check()` used to look only at the
    manifest side and `regen()` only at the freshness side, so a compound
    citation hand-edited to an ordinary one crashed `check()` with
    `KeyError: 'file'`, and an ordinary one hand-edited to a list crashed
    `regen()` with a `TypeError`/`ValueError`.
    """
    parts_spec = spec.get("parts")
    want_n = len(parts_spec) if isinstance(parts_spec, list) else None
    got_n = len(entry) if isinstance(entry, list) else None
    if want_n == got_n:
        return None
    manifest_side = (
        f"manifest cites {got_n} compound parts"
        if got_n is not None
        else "manifest cites a single entry"
    )
    freshness_side = (
        f"freshness declares {want_n} parts"
        if want_n is not None
        else "freshness declares no parts"
    )
    return f"item {key}: {manifest_side}, {freshness_side}"


def _check_citation_agreement(
    label: str, path: str, pin: str | None, spec: dict, fail, ok
) -> None:
    """Step 1 of `check()` for one `(file, content_hash)` citation against
    the freshness entry declared for it -- shared between an ordinary item's
    single citation and one part of a compound item's list, so the two paths
    can never drift apart on what "agrees" means.
    """
    if spec["file"] != path:
        fail(f"{label}: manifest cites {path}, freshness declares {spec['file']}")
        return
    if spec.get("manifest_pins") != pin:
        fail(
            f"{label}: manifest pins content_hash {pin!r}, "
            f"freshness declares {spec.get('manifest_pins')!r}"
        )
    if spec.get("manifest_pins") is None and not spec.get("manifest_pin_note"):
        fail(
            f"{label}: citation carries no content_hash and no "
            "manifest_pin_note saying why -- an unpinned citation is only "
            "acceptable with a recorded reason"
        )
    # The symmetric guard to the one above: `artifacts` is the rot
    # detector, and `_check_envelope_and_artifacts` iterates whatever is
    # there -- so a citation added with `"artifacts": {}` would get zero
    # hash coverage while still printing `[ok]`. Make the absence declared,
    # never silent.
    if not spec.get("artifacts") and not spec.get("artifacts_note"):
        fail(
            f"{label}: citation pins no artifacts and carries no "
            "artifacts_note saying why -- a citation whose evidence rests "
            "on no repo bytes is only acceptable with a recorded reason"
        )
    ok(f"{label}: manifest and freshness agree on {path}")


def _is_attestation(envelope: dict) -> bool:
    """True for an envelope minted by `klt signoff --attest` -- the only
    shape that carries `attestation.checks[]` with a per-file
    `content_hash`. Keyed on the producer rather than on a list of item
    numbers so a future attested item is covered the day it is cited."""
    attestation = envelope.get("attestation")
    return (
        isinstance(attestation, dict)
        and attestation.get("producer") == ATTEST_PRODUCER
    )


def _attested_hashes(envelope: dict) -> list:
    """Every `(path, content_hash)` an attestation envelope records.

    Skips `README_CURRENT_RECORD_FILES`. The item-10 envelope attests the
    repo-root `README.md`, which carries the `signoff:current-record`
    pointer that `--regen` re-points after every re-grade -- so its recorded
    hash is stale on `main` BY DESIGN, and `signoff/freshness.json` does not
    pin it under `artifacts` for exactly that reason (see the `10.analog`
    note there). Re-hashing it would make the check below fail on an
    untouched tree. Step 6 of `check()` is what keeps that file honest.
    Since issue #652 the inventory lists that file presence-only
    (klayout-tools#5615), so a freshly attested envelope records no hash
    for it at all; the skip stays as the guard for any envelope that does.
    """
    out = []
    for entry in envelope["attestation"].get("checks") or []:
        if not isinstance(entry, dict):
            continue
        path, recorded = entry.get("path"), entry.get("content_hash")
        if not path or not recorded or path in README_CURRENT_RECORD_FILES:
            continue
        out.append((path, recorded))
    return out


def _stale_attestation_paths(root: str, envelope: dict) -> list:
    """`(path, recorded, actual)` for every file an attestation envelope
    attests whose committed bytes no longer hash to what it recorded.
    `actual` is `None` when the path is gone.

    Issue #764. `--regen` re-mints only the item 1 and 2 envelopes
    (`mint_attestations()`); the item 9/10 inventories are attested by hand.
    It DOES rewrite `freshness.json`'s `artifacts` pins from the tree, so
    "edit an inventoried file, `--regen`, skip the hand re-attest" left both
    of `_check_envelope_and_artifacts`'s other comparisons green while the
    committed envelope described bytes that were no longer committed. The
    envelopes hash raw bytes with sha256 (`attestation.hash_algorithm:
    sha256-raw-bytes`) in the same `sha256:<hex>` form `sha256()` emits, so
    the two are directly comparable.
    """
    stale = []
    for path, recorded in _attested_hashes(envelope):
        target = os.path.join(root, path)
        actual = sha256(target) if os.path.exists(target) else None
        if actual != recorded:
            stale.append((path, recorded, actual))
    return stale


def _reattest_command(envelope_rel: str, envelope: dict) -> str:
    """The `klt signoff --attest` invocation that re-mints `envelope_rel`
    from the inventory it names as its own input."""
    return (
        f"klt signoff --attest {envelope.get('t1_item')} "
        f"--inventory {envelope.get('source')} "
        f"--format json -o {envelope_rel}"
    )


def _stale_attestation_messages(
    root: str, label: str, envelope_rel: str, envelope: dict
) -> list:
    """One operator-facing line per stale attested path, naming the citation,
    the envelope and the path, and ending in the two commands that fix it."""
    cmd = _reattest_command(envelope_rel, envelope)
    messages = []
    for path, recorded, actual in _stale_attestation_paths(root, envelope):
        seen = actual if actual is not None else "<the file is missing>"
        messages.append(
            f"{label}: {envelope_rel} attests {path} as {recorded}, but the "
            f"committed bytes hash to {seen} -- that envelope is stale, and "
            "`--regen` does not re-mint it. Re-attest, then `--regen`: "
            f"`{cmd}` && `python3 {RUN_SIGNOFF_REL} --regen`"
        )
    return messages


def _check_envelope_and_artifacts(root: str, label: str, spec: dict, fail, ok) -> None:
    """Steps 2-4 of `check()` for one citation spec: the cited envelope still
    says what it said, every repo artifact behind it still hashes the same,
    and -- for a `klt signoff --attest` envelope -- the hashes the envelope
    ITSELF records still describe the committed tree. Shared between an
    ordinary item's single spec and one part of a compound item's list, for
    the same reason `_check_citation_agreement` is.
    """
    envelope_path = os.path.join(root, spec["file"])
    if not os.path.exists(envelope_path):
        fail(f"{label}: cited envelope is missing: {spec['file']}")
        return
    try:
        with open(envelope_path, encoding="utf-8") as fh:
            envelope = json.load(fh)
    except (OSError, ValueError) as exc:
        fail(f"{label}: cited envelope is unreadable: {spec['file']} ({exc})")
        return
    for field, expected in (spec.get("envelope_asserts") or {}).items():
        try:
            actual = dotted(envelope, field)
        except KeyError:
            fail(f"{label}: {spec['file']} no longer carries `{field}`")
            continue
        if actual != expected:
            fail(
                f"{label}: {spec['file']} `{field}` is {actual!r}, "
                f"pinned as {expected!r}"
            )
    ok(f"{label}: envelope fields match ({len(spec.get('envelope_asserts') or {})} pinned)")

    digests = {}  # of the artifacts that exist; step 3b reuses them
    for artifact, expected_hash in (spec.get("artifacts") or {}).items():
        artifact_path = os.path.join(root, artifact)
        if not os.path.exists(artifact_path):
            fail(f"{label}: pinned artifact is missing: {artifact}")
            continue
        actual_hash = digests[artifact] = sha256(artifact_path)
        if actual_hash != expected_hash:
            fail(
                f"{label}: {artifact} has changed since this evidence "
                f"was recorded ({actual_hash} != pinned {expected_hash}) -- "
                "re-run the flow that produced "
                f"{spec['file']}, then `signoff/run_signoff.py --regen`"
            )
        else:
            ok(f"{label}: {artifact} unchanged")

    # 3b. ...and the envelope's own statement about the input it consumed
    #     still describes a pinned artifact. Steps 2 and 3 pin two things
    #     side by side -- what the envelope SAYS it read and what the tree
    #     IS -- and `--regen` refreshes both, so an input that moved and was
    #     re-pinned without re-running the flow stayed green, with only the
    #     grader's `input: CHANGED` disclosure on a `met` row (issue #867:
    #     7.analog, GDS `e34ae69a` -> `4dbbb574`). `input_artifact` names
    #     the repo file the hash was computed over; the file itself stays
    #     under `artifacts`, so the same bytes get both checks.
    input_artifact = spec.get("input_artifact")
    if input_artifact is not None:
        if input_artifact not in (spec.get("artifacts") or {}):
            fail(
                f"{label}: input_artifact {input_artifact} is not pinned "
                "under artifacts -- it must be, so the same bytes get both "
                "checks"
            )
        elif input_artifact in digests:  # else already reported as missing
            try:
                recorded = dotted(envelope, INPUT_HASH_FIELD)
            except KeyError:
                fail(f"{label}: {spec['file']} no longer carries `{INPUT_HASH_FIELD}`")
            else:
                current = digests[input_artifact]
                if recorded != current:
                    fail(
                        f"{label}: {spec['file']} says it read {input_artifact} "
                        f"at {recorded}, but the committed file hashes to "
                        f"{current} -- the envelope is stale: its input moved "
                        "and was re-pinned without re-running the flow that "
                        f"produced {spec['file']}. Re-run that flow, then "
                        "`signoff/run_signoff.py --regen`"
                    )
                else:
                    ok(f"{label}: envelope input hash matches {input_artifact}")

    # 4. ...and, for an attested envelope, the hashes it records ITSELF.
    #    `artifacts` above is a pin `--regen` rewrites from the tree; these
    #    are the bytes the attestation actually read, which only a re-attest
    #    moves. Without this the two can disagree silently (issue #764).
    if _is_attestation(envelope):
        messages = _stale_attestation_messages(root, label, spec["file"], envelope)
        for message in messages:
            fail(message)
        if not messages:
            ok(
                f"{label}: {len(_attested_hashes(envelope))} attested file "
                "hashes match the tree"
            )


def _check_report_citation_part(
    label: str, cit: dict, want_file: str, want_pin: str | None, fail
) -> bool:
    """Step 4b of `check()` for one leaf citation: does the report's own
    `citation` (`cit`) say the grader read `want_file` pinned at `want_pin`?
    Returns `False` after recording a failure.

    Shared between a compound item's parts and an ordinary item's single
    citation -- the two used to carry the same two failure blocks word for
    word (issue #1149). It records rather than returns messages, and the
    caller prints the `[ok]`, because a compound row is summarised once for
    all its parts rather than once per part.
    """
    if cit.get("file") != want_file:
        fail(
            f"{label}: report was graded on {cit.get('file')}, manifest now "
            f"cites {want_file} -- a citation was re-pointed without "
            "`--regen`, so the committed verdict describes a different file"
        )
        return False
    if cit.get("content_hash") != want_pin:
        fail(
            f"{label}: report's citation pins "
            f"{cit.get('content_hash')!r}, manifest pins {want_pin!r} for "
            "the same file"
        )
        return False
    return True


def _check_spec_projection(root: str, manifest: dict, fail, ok) -> None:
    """Step 5b: the spec a `not_applicable` entry cites is a projection of the
    ratified table in the repo-root `README.md`, and must stay one.

    The grader hash-binds the projection file, but cannot know it is a
    faithful copy of the ratified markdown table -- an author could edit the
    projection to drop an inconvenient row and re-mint the hash. So every
    string it quotes (`parameter`, `target`, `stretch`, `binding`) must be a
    verbatim substring of the table row whose first cell is `parameter`.
    This is one-directional on purpose: the projection may omit a row or
    clause the partition does not own (evidence/README.md says which and
    why), but it may not say anything the table does not.
    """
    for key, entry in sorted((manifest.get("evidence") or {}).items()):
        if not (isinstance(entry, dict) and "not_applicable" in entry):
            continue
        # The grader re-hashes both documents, but CI cannot run it: do the
        # same comparison here, so an edit to either file without `--regen`
        # (which re-mints the pin) fails the pull request.
        for part in ("spec", "statement"):
            rel, pin = entry["not_applicable"][part]["file"], entry["not_applicable"][part].get("content_hash")
            path = os.path.join(root, rel)
            if not os.path.exists(path):
                fail(f"item {key}: not_applicable {part} is missing: {rel}")
            elif sha256(path) != pin:
                fail(f"item {key}: not_applicable {part} {rel} no longer hashes to "
                     f"the manifest's {pin} -- the claim is bound by content hash; "
                     "re-pin it in the manifest and re-run `--regen`")
            else:
                ok(f"item {key}: not_applicable {part} {rel} matches its manifest hash")
        spec_rel = entry["not_applicable"]["spec"]["file"]
        spec = load_json(root, spec_rel)
        readme_path = os.path.join(root, SPEC_TABLE_README)
        if not os.path.exists(readme_path):
            fail(f"item {key}: {SPEC_TABLE_README} is missing, so {spec_rel} cannot be checked")
            continue
        with open(readme_path, encoding="utf-8") as fh:
            readme = fh.read()
        section = readme.split(SPEC_TABLE_HEADING, 1)
        if len(section) != 2:
            fail(f"item {key}: {SPEC_TABLE_README} has no {SPEC_TABLE_HEADING!r} section")
            continue
        rows = {
            line.split("|")[1].strip(): line
            for line in section[1].split("\n## ", 1)[0].splitlines()
            if line.startswith("| ") and line.count("|") >= 5
        }
        bad = 0
        for row in spec.get("rows", []):
            line = rows.get(row.get("parameter", ""))
            if line is None:
                fail(f"item {key}: {spec_rel} row {row.get('id')!r} names parameter "
                     f"{row.get('parameter')!r}, which is not a row of the ratified table")
                bad += 1
                continue
            for field in ("target", "stretch", "binding"):
                if field in row and row[field] not in line:
                    fail(f"item {key}: {spec_rel} row {row['id']!r} `{field}` is not "
                         "verbatim in the ratified table row -- the projection may "
                         "omit, never reword")
                    bad += 1
        if not bad:
            ok(f"item {key}: {len(spec.get('rows', []))} projected spec rows are "
               f"verbatim from {SPEC_TABLE_README}")


def _find_citation_span(readme: str, pos: int):
    """The `(start, end)` span of the citation immediately after a
    current-record marker at `readme[pos]`, or `None` if there is none.

    Two shapes are accepted: `signoff/README.md` links the record
    (`` [`<id>`](records/<id>.md) ``); the repo-root `README.md` names it as a
    bare `` `<id>` `` with no link (issue #399). Whichever pattern's match
    starts first, from `pos` onward, is the citation -- so a bare id that
    happens to precede a later link on the same line is not skipped past.
    """
    cite = _RECORD_CITATION_RE.search(readme, pos)
    bare = _RECORD_ID_RE.search(readme, pos)
    if cite and (not bare or cite.start() <= bare.start()):
        return (cite.start(), cite.end())
    if bare:
        return (bare.start(), bare.end())
    return None


def _check_readme_current_record(root: str, freshness: dict, fail, ok) -> None:
    """Step 6 of `check()`: every file in `README_CURRENT_RECORD_FILES`
    points a human at the record that is actually current.

    Steps 1-5 re-derive the committed report; none of them reads the files a
    human reads first. Issue #397 is what that costs: `signoff/README.md`'s
    "Current verdict" pointer named a record TWO re-grades old, and nothing
    failed -- it stayed accidentally true only because neither intervening
    re-grade moved a row. Issue #399 found the same defect one file over, in
    the repo-root `README.md`, for the same reason: a directory whose whole
    argument is "provenance travels with every number" cannot have either of
    its front doors hand-maintained.

    Two assertions, because either alone can be satisfied by a wrong answer:

      * every citation tagged `README_CURRENT_MARKER`, in every file listed
        in `README_CURRENT_RECORD_FILES`, names `freshness.json`'s
        `report.record_id` -- the record the committed report (the one steps
        1-5 just re-derived) belongs to; and
      * that record is a TIP of the `Supersedes` chain, i.e. no other record
        claims to supersede it. This catches the inverse mistake: a `--regen`
        whose record was written but whose `freshness.json` was not refreshed
        would otherwise agree with a README that names the same stale record.

    The second assertion is a fact about the committed report, not about any
    one file, so it is checked once rather than once per file.
    """
    current = (freshness.get("report") or {}).get("record_id")
    if not current:
        fail(
            "signoff/freshness.json's `report` block records no `record_id`, "
            "so there is nothing to check the current-record pointer(s) "
            "against -- re-run `--regen`"
        )
        return

    record_rel = f"{RECORDS_REL}/{current}.md"
    if not os.path.exists(os.path.join(root, record_rel)):
        fail(
            f"the committed report is record {current}, but {record_rel} does "
            "not exist -- a `--regen` without a record is half a change (see "
            "signoff/README.md's \"Changing the verdict\")"
        )
        return

    superseded_by = record_successors(root).get(current) or []
    if superseded_by:
        fail(
            f"signoff/freshness.json's committed report is record {current}, "
            f"which {', '.join(sorted(superseded_by))} already supersedes -- "
            "the committed verdict is behind the records on file; re-run "
            "`--regen` (and write its record) rather than editing either"
        )
    else:
        ok(f"record {current}: tip of the Supersedes chain (nothing supersedes it)")

    for readme_rel in README_CURRENT_RECORD_FILES:
        readme_path = os.path.join(root, readme_rel)
        if not os.path.exists(readme_path):
            fail(f"{readme_rel} is missing -- it is the verdict's front door")
            continue
        with open(readme_path, encoding="utf-8") as fh:
            readme = fh.read()

        marker_min = README_CURRENT_MARKER_MIN[readme_rel]
        marks = [m.end() for m in _README_MARKER_RE.finditer(readme)]
        if len(marks) < marker_min:
            fail(
                f"{readme_rel} carries {len(marks)} line-ending "
                f"`{README_CURRENT_MARKER}` marker(s), fewer than the "
                f"{marker_min} it must "
                "have -- a dropped marker silently un-checks the citation it "
                "tagged. If a citation was deliberately removed, lower "
                f"README_CURRENT_MARKER_MIN[{readme_rel!r}] in the same change"
            )
        for pos in marks:
            span = _find_citation_span(readme, pos)
            if not span:
                line = readme.count("\n", 0, pos) + 1
                fail(
                    f"{readme_rel}:{line}: a `{README_CURRENT_MARKER}` marker "
                    "is followed by no `records/<record-id>.md` link and no "
                    "bare `<record-id>` citation -- the marker must sit on "
                    "the line before the citation it tags"
                )
                continue
            start, end = span
            line = readme.count("\n", 0, start) + 1
            # Everything between the marker and the end of the citation: the
            # display text `[`<id>`]` as well as the link target (or, for a
            # bare citation, just the id itself), so a citation whose visible
            # id and link disagree fails too.
            named = sorted(set(_RECORD_ID_RE.findall(readme[pos:end])))
            wrong = [rid for rid in named if rid != current]
            if wrong:
                fail(
                    f"{readme_rel}:{line} names record(s) {', '.join(wrong)} "
                    f"as current, but the committed report is {current} -- "
                    "re-point the citation (this is the drift issue #397 "
                    "recorded, and issue #399 for the repo-root README)"
                )
            else:
                ok(f"{readme_rel}:{line}: current-record citation names {current}")


# --------------------------------------------------------------------------
# --check
# --------------------------------------------------------------------------


def check(root: str, verbose: bool = True) -> list:
    """Re-derive everything the committed verdict rests on. Returns failures."""
    failures: list = []

    def fail(msg: str) -> None:
        failures.append(msg)

    def ok(msg: str) -> None:
        if verbose:
            print(f"  [ok] {msg}")

    manifest = load_json(root, MANIFEST_REL)
    freshness = load_json(root, FRESHNESS_REL)
    toolchain = load_json(root, TOOLCHAIN_REL)
    cites = manifest_citations(manifest)

    # 1. manifest <-> freshness agreement -------------------------------
    declared = freshness["citations"]
    if set(declared) != set(cites):
        fail(
            "signoff/freshness.json declares citations "
            f"{sorted(declared)} but the manifest cites {sorted(cites)}"
        )
    for key in sorted(set(declared) & set(cites)):
        entry = cites[key]
        mismatch = _citation_shape_mismatch(key, declared[key], entry)
        if mismatch:
            fail(mismatch)
            continue
        # The shapes agree, so leaf i of the manifest is leaf i of freshness.
        leaves = entry if isinstance(entry, list) else [entry]
        for (_key, label, part_spec), (path, pin) in zip(
            _iter_citation_specs({key: declared[key]}), leaves
        ):
            _check_citation_agreement(label, path, pin, part_spec, fail, ok)

    # 2. every cited envelope still says what it said, and (3.) the repo
    #    artifacts behind it still hash the same ---------------------------
    for _key, label, part_spec in _iter_citation_specs(declared):
        _check_envelope_and_artifacts(root, label, part_spec, fail, ok)
        # The pins above name chosen fields. The grader reads the whole
        # envelope (e.g. item 1's `provenance.input.paths[]`), so `--regen`
        # records a digest of the bytes it graded.
        path = os.path.join(root, part_spec["file"])
        graded = part_spec.get("envelope_sha256")
        if os.path.exists(path) and sha256(path) != graded:
            fail(
                f"{label}: {part_spec['file']} is not the envelope the committed "
                f"report was graded from (recorded {graded!r}) -- re-run `--regen`"
            )

    # 4. the committed report agrees with manifest + toolchain -----------
    report_spec = freshness["report"]
    # Step 6 checks `record_id`; the two paths read below must be that
    # record's own, or a current-looking id can front another record's report.
    for field, name in (("json", "signoff.json"), ("text", "signoff.txt")):
        want = f"{REPORTS_REL}/{report_spec.get('record_id')}/{name}"
        if report_spec[field] != want:
            fail(
                f"{FRESHNESS_REL}: report.{field} is {report_spec[field]!r}, "
                f"not record_id's own report {want!r}"
            )
    report_path = os.path.join(root, report_spec["json"])
    if not os.path.exists(report_path):
        fail(f"committed report is missing: {report_spec['json']}")
        return failures
    if sha256(report_path) != report_spec["sha256"]:
        fail(
            f"{report_spec['json']} has been edited since it was minted "
            "(sha256 mismatch) -- a tier report is `--regen` output, never "
            "hand-edited"
        )
    report = load_json(root, report_spec["json"])

    # The text rendering beside it is committed for humans to read as a diff,
    # so it is pinned for the same reason the JSON is: an edited `signoff.txt`
    # is a hand-written verdict wearing the grader's voice.
    text_path = os.path.join(root, report_spec["text"])
    if not os.path.exists(text_path):
        fail(f"committed text rendering is missing: {report_spec['text']}")
    elif sha256(text_path) != report_spec["text_sha256"]:
        fail(
            f"{report_spec['text']} has been edited since it was minted "
            "(sha256 mismatch) -- it is the `--regen` rendering of "
            f"{report_spec['json']}, never hand-edited"
        )

    for field, expected in (
        ("block", manifest["block"]),
        ("kind", manifest["kind"]),
    ):
        if report.get(field) != expected:
            fail(f"report {field} is {report.get(field)!r}, manifest says {expected!r}")

    if report.get("build", {}).get("git_commit") != toolchain["klt_git_commit"]:
        fail(
            "report was graded by klt "
            f"{report.get('build', {}).get('git_commit')!r}, "
            f"signoff/toolchain.json pins {toolchain['klt_git_commit']!r}"
        )
    if report.get("build", {}).get("grading_ruleset_id") != toolchain["grading_ruleset_id"]:
        fail(
            "report's grading_ruleset_id "
            f"{report.get('build', {}).get('grading_ruleset_id')!r} is not the "
            f"pinned {toolchain['grading_ruleset_id']!r}"
        )
    if report.get("source_doc_content_hash") != toolchain["source_doc_content_hash"]:
        fail(
            "report graded a checklist document hashing "
            f"{report.get('source_doc_content_hash')!r}; "
            f"signoff/toolchain.json pins {toolchain['source_doc_content_hash']!r} "
            "-- upstream's T1 checklist has moved, so this block's verdict is "
            "due a re-read"
        )
    # `t1_not_applicable_count` is absent from a report with no
    # `not_applicable` row (klayout-tools#2865), so absence means zero.
    for field in ("t1_item_count", "t1_met_count", "tier", "t1_not_applicable_count"):
        got = report.get(field, 0 if field == "t1_not_applicable_count" else None)
        want = report_spec.get(field, 0 if field == "t1_not_applicable_count" else None)
        if got != want:
            fail(f"report {field} is {got!r}, freshness records {want!r}")
    # Top-level manifest keys (`spec_rows`, `require_coverage_disclosure`, ...)
    # change how rows are graded but leave no trace in the citations step 4b
    # compares, so `--regen` records a digest of the manifest it graded.
    graded_manifest = report_spec.get("manifest_sha256")
    if sha256(os.path.join(root, MANIFEST_REL)) != graded_manifest:
        fail(
            f"{MANIFEST_REL} is not the manifest the committed report was "
            f"graded from (recorded {graded_manifest!r}) -- re-run `--regen`"
        )
    ok(
        f"report: {report_spec['t1_met_count']}/{report_spec['t1_item_count']} "
        f"T1 rows met ({report_spec.get('t1_not_applicable_count', 0)} not "
        f"applicable), tier={report_spec['tier']!r}, graded by "
        f"{toolchain['klt_version']}"
    )

    # 4b. the report was graded on the citations the manifest names NOW --
    #
    # Steps 1-3 assert the manifest against the repo-side pins, and step 4
    # asserts the report against the manifest's block/kind and the toolchain
    # pin. None of them asks the question a reader assumes is asked: is the
    # committed verdict about the SAME FILES this manifest cites today?
    #
    # Without this, the one hand-edit the manifest's `_comment` warns
    # against -- re-point a citation, update freshness.json to match, skip
    # `--regen` -- passes `--check` while the committed report still shows
    # that row graded on the file that was replaced. On a per-partition
    # manifest that is worse than a stale number: it lets the DIGITAL
    # partition's DRC envelope stand as the ANALOG partition's evidence,
    # the exact conflation the per-partition keying exists to prevent.
    #
    # Nothing new has to be recorded to close it. Every graded row in the
    # report already carries the `citation.file` and `citation.content_hash`
    # the grader read at grading time; this compares them.
    graded = set()
    for item in report.get("items", []):
        cit = item.get("citation")
        na = item.get("not_applicable")
        if na:
            # A `not_applicable` row renders no `citation`; the two documents
            # it was graded on sit under `not_applicable` instead. Present
            # them in the compound shape the comparison below already reads.
            cit = {
                "file": na["spec"]["file"],
                "parts": [na["spec"], na["statement"]],
            }
        row = row_key(item)
        key = row.split("#", 1)[1] if "#" in row else row
        if not cit:
            # A failed row renders `citation: null` but names the envelope it
            # read under `detail.cited_evidence`.
            cit = (item.get("detail") or {}).get("cited_evidence")
            if cit and isinstance(cites.get(key), list):
                # One failing member of several: it must still be one the
                # manifest names, but it cannot speak for the others, so the
                # row stays uncomparable (declared below).
                if (cit.get("file"), cit.get("content_hash")) not in cites[key]:
                    fail(
                        f"row {row}: report failed on {cit.get('file')}, which "
                        "the manifest no longer cites at that pin -- a citation "
                        "was re-pointed without `--regen`"
                    )
                continue
        if not cit or not cit.get("file"):
            continue
        graded.add(key)
        if key not in cites:
            fail(
                f"row {row}: report was graded on {cit['file']}, which the "
                "manifest no longer cites at all"
            )
            continue
        want = cites[key]
        if isinstance(want, list):
            # A compound item's `citation` leads with its first part (see
            # klayout-tools' `_grade_power_delivery`) and carries every part
            # under `citation["parts"]`, in the same `(erc, lvs,
            # place-and-route)` order the manifest's list must follow for
            # this comparison to be meaningful part-by-part. Item 5's
            # multi-citation row (issue #642) has no `parts`: the grader
            # lists every cited file under the item's own `citations`.
            cit_parts = cit.get("parts") or item.get("citations")
            if not isinstance(cit_parts, list) or len(cit_parts) != len(want):
                fail(
                    f"row {row}: report's citation carries "
                    f"{len(cit_parts) if isinstance(cit_parts, list) else 'no'} "
                    f"compound parts, manifest names {len(want)} for {key}"
                )
                continue
            # A list, not a generator under `all()`: every mismatched part
            # is reported, not only the first.
            agreed = [
                _check_report_citation_part(
                    f"row {row} part {idx}", part_cit, want_file, want_pin, fail
                )
                for idx, (part_cit, (want_file, want_pin))
                in enumerate(zip(cit_parts, want))
            ]
            if all(agreed):
                ok(f"row {row}: report and manifest cite the same {len(want)} compound parts")
            continue
        want_file, want_pin = want
        if _check_report_citation_part(f"row {row}", cit, want_file, want_pin, fail):
            ok(f"row {row}: report and manifest cite the same {want_file}")

    # A manifest citation whose row names no file it read (no `citation`, no
    # `detail.cited_evidence`), or only one member of a multi-part citation,
    # cannot be compared this way: re-pointing it is invisible here. The hole is real, so it is declared rather than skipped in
    # silence -- same discipline as `manifest_pin_note` above.
    for key in sorted(set(cites) - graded):
        if not (declared.get(key) or {}).get("report_citation_note"):
            fail(
                f"item {key}: the manifest cites it, but the committed report "
                "renders no citation for that row, so the two cannot be "
                "compared -- freshness.json must carry a report_citation_note "
                "saying why"
            )
        else:
            ok(
                f"item {key}: report renders no citation for this row "
                "(uncomparable, declared)"
            )

    # 5. every rendered row matches its recorded expectation -------------
    expected_rows = freshness["expected_rows"]
    seen = set()
    for item in report.get("items", []):
        row = row_key(item)
        seen.add(row)
        if row not in expected_rows:
            fail(f"report row {row} has no recorded expectation in freshness.json")
            continue
        want = expected_rows[row]
        got = {"status": item.get("status"), "reason": item.get("reason")}
        if got != want:
            fail(
                f"row {row}: report says {got}, freshness expects {want} -- if "
                "this is a real change, re-run `--regen` and say what moved in "
                "a new signoff/records/ entry"
            )
    for row in sorted(set(expected_rows) - seen):
        fail(f"freshness.json expects row {row}, which the report does not render")
    ok(f"rows: {len(seen)} rendered rows match their recorded status/reason")

    # 5b. a `not_applicable` spec projection still matches the ratified table
    _check_spec_projection(root, manifest, fail, ok)

    # 6. the README points a human at the record that is actually current ---
    _check_readme_current_record(root, freshness, fail, ok)

    return failures


def row_key(item: dict) -> str:
    """`T1#3.analog` / `T2` -- the stable name of one rendered report row."""
    tier = item.get("tier")
    if item.get("id") is None:
        return str(tier)
    partition = item.get("partition")
    base = f"{tier}#{item['id']}"
    return f"{base}.{partition}" if partition else base


# --------------------------------------------------------------------------
# --regen
# --------------------------------------------------------------------------


def resolve_klt(root: str, klt: str | None) -> str:
    """Locate a `klt` and refuse one that is not the pinned build."""
    toolchain = load_json(root, TOOLCHAIN_REL)
    found, _identity = klt_env.resolve_klt(
        toolchain,
        klt,
        fields=(
            ("git_commit", toolchain["klt_git_commit"]),
            ("version", toolchain["klt_version"]),
            ("grading_ruleset_id", toolchain["grading_ruleset_id"]),
        ),
        toolchain_path="signoff/toolchain.json",
        hint=(
            "See that file's _comment: the pin is checked against the grading "
            "ruleset and the checklist hash as well as the version."
        ),
    )
    return found


def _klt_python(klt_bin: str) -> str:
    """The interpreter `klt` runs under (read from its entry-point shebang) --
    the one environment on a worker that already carries the `klayout` Python
    module the layout generator imports. Never installs anything."""
    with open(os.path.realpath(klt_bin), "rb") as fh:
        first = fh.readline().decode("utf-8", "replace").strip()
    if not first.startswith("#!"):
        raise ToolingError(
            f"cannot find the Python behind {klt_bin}: no shebang line"
        )
    return first[2:].split()[0]


def _write_json(root: str, rel: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
    with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")


def _attest_item1(root: str, klt_bin: str, key: str) -> list:
    """Run `klt signoff --attest 1` for one partition and write its envelope.

    A failed declared check still writes the (status `fail`) envelope, so the
    row grades `unmet` with the failing check named in the envelope -- the
    check is never dropped from the inventory to make the row pass. Returns
    the failing check descriptions."""
    inventory, envelope = ITEM1_ATTESTATIONS[key]
    base = [klt_bin, "signoff", "--attest", "1", "--inventory", inventory]
    proc = subprocess.run(
        base + ["--format", "json", "-o", envelope],
        cwd=root,
        capture_output=True,
        text=True,
        env={**os.environ, "NO_COLOR": "1"},
    )
    if proc.returncode == 3:
        # Nothing is written on a failed attestation; keep its record, minus
        # what klt adds to stdout only (timings, captured output, the
        # suggested manifest entry).
        doc = json.loads(proc.stdout)
        doc.pop("manifest_entry", None)
        for check in doc["attestation"]["checks"]:
            for field in ATTEST_LIVE_FIELDS:
                check.pop(field, None)
        _write_json(root, envelope, doc)
        return [
            check.get("target") or check.get("path")
            for check in doc["attestation"]["checks"]
            if not check.get("passed")
        ]
    if proc.returncode != 0:
        raise ToolingError(
            f"`klt signoff --attest 1` ({key}) exited {proc.returncode}: "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )
    # The committed envelope must re-attest from the inventory: this is the
    # tool's own drift check, run against the file just written.
    again = subprocess.run(
        base + ["--check", envelope, "--format", "json"],
        cwd=root,
        capture_output=True,
        text=True,
        env={**os.environ, "NO_COLOR": "1"},
    )
    if again.returncode != 0:
        raise ToolingError(
            f"`klt signoff --attest 1 --check` ({key}) exited "
            f"{again.returncode} on the envelope just written"
        )
    return []


def _mint_item2(root: str, klt_bin: str, key: str) -> list:
    """Write one item-2 envelope pinning the committed GDS. Returns the
    failing-claim descriptions (status is `fail` if any)."""
    spec = ITEM2_LAYOUT[key]
    gds_hash = sha256(os.path.join(root, spec["gds"]))
    failures = []

    drc_path, _pin = manifest_citations(load_json(root, MANIFEST_REL))[spec["drc_key"]]
    drc_hash = dotted(load_json(root, drc_path), "provenance.input.content_hash")
    if drc_hash != gds_hash:
        failures.append(
            f"{spec['gds']} hashes to {gds_hash}, but the {spec['drc_key']} "
            f"DRC report ({drc_path}) read {drc_hash}"
        )

    provenance: dict = {
        "input": {"path": {"path": spec["gds"], "scope": "repo"}, "content_hash": gds_hash}
    }
    if spec["regen_output"]:
        generator = (
            f"python3 {spec['generator']} --outdir <empty dir>  "
            f"# writes <dir>/{spec['regen_output']}"
        )
        with tempfile.TemporaryDirectory(prefix="signoff-regen-gds-") as out:
            proc = subprocess.run(
                [_klt_python(klt_bin), spec["generator"], "--outdir", out],
                cwd=root,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise ToolingError(
                    f"{spec['generator']} exited {proc.returncode}: "
                    f"{proc.stderr.strip()}"
                )
            regenerated = sha256(os.path.join(out, spec["regen_output"]))
        provenance["regeneration"] = {
            "generator": generator,
            "regenerated_hash": regenerated,
        }
        if regenerated != gds_hash:
            failures.append(
                f"re-running {spec['generator']} gives {regenerated}, not "
                f"the committed {gds_hash}"
            )
        how = (
            f"Re-running `{spec['generator']}` reproduced the committed stream "
            f"byte for byte (sha256 in provenance.regeneration)."
            if regenerated == gds_hash
            else "Re-running the generator did NOT reproduce the committed stream."
        )
    else:
        how = (
            f"Generator named but NOT re-run by this envelope: `{spec['generator']}` "
            "is the committed P&R flow that wrote this stream, and its output "
            "depends on the pinned Yosys/OpenROAD/PDK build, so no regeneration "
            "claim is made (the row is graded on the pinned hash and the "
            "documented flow, not on a reproduction)."
        )
    doc = {
        "schema_version": 1,
        "kind": "generic",
        "status": "fail" if failures else "pass",
        "t1_item": 2,
        "summary": (
            f"T1 item 2 (Layout), {spec['partition']} partition: {spec['gds']} "
            f"pinned by sha256; it is the stream the {spec['drc_key']} DRC "
            f"report read. {how}"
        ),
        "source": "python3 signoff/run_signoff.py --regen (issue #560)",
        "assertion": {
            "partition": spec["partition"],
            "artifact": spec["gds"],
            "generator": spec["generator"],
            "same_stream_as": spec["drc_key"],
            "failed_claims": failures,
            "not_asserted": [
                "That the layout is DRC- or LVS-clean: items 3 and 4 grade that, on their own citations.",
                "That the layout meets spec: item 5.",
            ],
        },
        "provenance": provenance,
    }
    _write_json(root, spec["envelope"], doc)
    return failures


def mint_attestations(root: str, klt_bin: str) -> None:
    """Mint the item 1 and item 2 envelopes, then re-pin the manifest's
    citations of them. Run before the manifest is graded so the grader reads fresh files."""
    problems = {}
    for key in ITEM1_ATTESTATIONS:
        problems[key] = _attest_item1(root, klt_bin, key)
    for key in ITEM2_LAYOUT:
        problems[key] = _mint_item2(root, klt_bin, key)

    manifest = load_json(root, MANIFEST_REL)
    envelopes = {k: v[1] for k, v in ITEM1_ATTESTATIONS.items()}
    envelopes.update({k: v["envelope"] for k, v in ITEM2_LAYOUT.items()})
    for key, rel in envelopes.items():
        # An anchored citation pins the hash of the ARTIFACT the envelope is
        # bound to (the inventory, or the GDS) -- the grader compares it with
        # the envelope's own `provenance.input.content_hash` -- not the hash
        # of the envelope file.
        bound = dotted(load_json(root, rel), "provenance.input.content_hash")
        manifest["evidence"][key] = {"file": rel, "content_hash": bound}
    _write_json(root, MANIFEST_REL, manifest)
    for key, failed in problems.items():
        print(f"{key}: {'FAILED -- ' + '; '.join(failed) if failed else 'attested'}")


def _preflight_citation_structure(root: str) -> None:
    """Refuse to `--regen` while the manifest and `signoff/freshness.json`
    disagree on which citations exist, or on whether each is ordinary or
    compound (issue #1149).

    `regen()`'s refresh walks `freshness.json`'s citations and reads the
    manifest's entry of the same key, so a key present on one side only, or
    a `parts` list on one side and a single entry on the other, is a shape
    it cannot refresh. Before this check that died with `KeyError`,
    `TypeError` or `ValueError` after the report directory had already been
    written, or silently dropped an added key. Raised before anything is
    written, like `preflight_attestations`, so no `signoff/reports/
    <record-id>/` is left behind; every disagreement is named in the one
    refusal.
    """
    declared = load_json(root, FRESHNESS_REL)["citations"]
    cites = manifest_citations(load_json(root, MANIFEST_REL))
    problems = []
    if set(declared) != set(cites):
        problems.append(
            f"signoff/freshness.json declares citations {sorted(declared)} "
            f"but the manifest cites {sorted(cites)}"
        )
    for key in sorted(set(declared) & set(cites)):
        mismatch = _citation_shape_mismatch(key, declared[key], cites[key])
        if mismatch:
            problems.append(mismatch)
    if problems:
        raise ToolingError(
            "--regen refuses to mint a report: the manifest and "
            "signoff/freshness.json disagree on the citation structure -- "
            "they must agree (by hand) before --regen can refresh their "
            "hashes\n  " + "\n  ".join(problems)
        )


def preflight_attestations(root: str) -> None:
    """Refuse to mint a report while a cited attestation envelope `--regen`
    does NOT re-mint disagrees with the committed tree (issue #764).

    `mint_attestations()` re-mints the item 1 and 2 envelopes, so those are
    skipped -- they are about to be rewritten from the tree anyway. What is
    left is the item 9/10 inventories, attested by hand. Grading the
    manifest against one of those while it is stale mints a report, a
    `freshness.json` and ultimately a record that all cite an envelope
    describing bytes that are no longer committed; the refusal makes the
    hand re-attest an explicit, un-skippable step instead of one documented
    only in `signoff/README.md`. Raises before anything is written, so no
    `signoff/reports/<record-id>/` is left behind.
    """
    freshness = load_json(root, FRESHNESS_REL)
    # One envelope can back several citations (`10.analog` and `10.digital`
    # cite the same file), so report per envelope and name every key.
    keys_by_envelope: dict = {}
    for key, _label, part in _iter_citation_specs(freshness["citations"]):
        if key in ITEM1_ATTESTATIONS:
            continue
        rel = part.get("file")
        if rel and os.path.exists(os.path.join(root, rel)):
            keys_by_envelope.setdefault(rel, []).append(key)

    problems = []
    for rel, keys in sorted(keys_by_envelope.items()):
        envelope = load_json(root, rel)
        if not _is_attestation(envelope):
            continue
        problems.extend(
            _stale_attestation_messages(
                root, f"item {'/'.join(keys)}", rel, envelope
            )
        )
    if problems:
        raise ToolingError(
            "--regen refuses to mint a report: "
            f"{len(problems)} attested file hash(es) no longer describe the "
            "committed tree, and `--regen` does not re-mint the envelope(s) "
            "that record them.\n  " + "\n  ".join(problems)
        )


def regen(root: str, klt: str | None) -> int:
    # Before `resolve_klt`: an author who owes a hand re-attest, or whose
    # manifest and freshness.json have drifted apart, should be told so
    # whether or not the pinned `klt` is installed.
    _preflight_citation_structure(root)
    preflight_attestations(root)
    klt_bin = resolve_klt(root, klt)
    rec_id = record_id(root)
    report_dir_rel = os.path.join(REPORTS_REL, rec_id)
    report_dir = os.path.join(root, report_dir_rel)
    if os.path.exists(report_dir):
        raise ToolingError(
            f"{report_dir_rel} already exists -- signoff/reports/ is "
            "append-only, like sim/ and layout/*/reports/"
        )

    # Items 1 and 2 accept only envelopes minted from the repo's own files, so
    # they are (re)minted first and the manifest re-pinned to them (#560).
    mint_attestations(root, klt_bin)

    # Run from the repo root: a manifest's file-backed evidence paths resolve
    # against the INVOKING process's working directory, with no
    # manifest-relative anchoring (klayout-tools' examples/signoff/README.md
    # says so explicitly). Anywhere else and every citation misses.
    def run(fmt: str) -> str:
        proc = subprocess.run(
            [klt_bin, "signoff", "--manifest", MANIFEST_REL, "--format", fmt],
            cwd=root,
            capture_output=True,
            text=True,
            env={**os.environ, "NO_COLOR": "1", "KLT_TIERS_DOC": ""},
        )
        # exit 3 == "rendered fine, block is not at a tier yet", which is this
        # block's expected state; only 0 and 3 are reports.
        if proc.returncode not in (0, 3):
            raise ToolingError(
                f"`klt signoff --format {fmt}` exited {proc.returncode}: "
                f"{proc.stderr.strip()}"
            )
        return proc.stdout

    # Taken after the attestation re-pin and before grading: the bytes graded.
    manifest_sha256 = sha256(os.path.join(root, MANIFEST_REL))
    envelope_sha256 = {}
    for entry in manifest_citations(load_json(root, MANIFEST_REL)).values():
        for path, _pin in entry if isinstance(entry, list) else [entry]:
            envelope_sha256[path] = sha256(os.path.join(root, path))
    report_json_text = run("json")
    report_text = _ANSI_RE.sub("", run("text"))
    report = json.loads(report_json_text)

    os.makedirs(report_dir)
    json_rel = os.path.join(report_dir_rel, "signoff.json")
    text_rel = os.path.join(report_dir_rel, "signoff.txt")
    with open(os.path.join(root, json_rel), "w", encoding="utf-8") as fh:
        fh.write(report_json_text if report_json_text.endswith("\n") else report_json_text + "\n")
    with open(os.path.join(root, text_rel), "w", encoding="utf-8") as fh:
        fh.write(report_text if report_text.endswith("\n") else report_text + "\n")

    # Re-derive freshness.json's values in place, preserving every hand-written
    # `_comment`/`note` -- same shape as layout/lvs/run_lvs.py --regen-manifest.
    # `mint_attestations()` rewrote the manifest since the preflight at the
    # top of `regen()`, so the structure is checked again against the very
    # document the refresh is about to walk.
    _preflight_citation_structure(root)
    freshness = load_json(root, FRESHNESS_REL)
    cites = manifest_citations(load_json(root, MANIFEST_REL))
    for key, spec in freshness["citations"].items():
        # A compound spec refreshes once per part, against the manifest's
        # list of the same length; an ordinary spec is its own single leaf.
        entry = cites[key]
        pairs = zip(spec["parts"], entry) if isinstance(spec.get("parts"), list) else ((spec, entry),)
        for part_spec, (path, pin) in pairs:
            part_spec["file"] = path
            part_spec["manifest_pins"] = pin
            part_spec["envelope_sha256"] = envelope_sha256[path]
            envelope = load_json(root, path)
            part_spec["envelope_asserts"] = {
                field: dotted(envelope, field)
                for field in part_spec.get("envelope_asserts", {})
            }
            part_spec["artifacts"] = {
                artifact: sha256(os.path.join(root, artifact))
                for artifact in part_spec.get("artifacts", {})
            }
    freshness["expected_rows"] = {
        row_key(item): {"status": item.get("status"), "reason": item.get("reason")}
        for item in report["items"]
    }
    freshness["report"] = {
        "record_id": rec_id,
        "json": json_rel,
        "text": text_rel,
        "sha256": sha256(os.path.join(root, json_rel)),
        "text_sha256": sha256(os.path.join(root, text_rel)),
        "tier": report.get("tier"),
        "t1_item_count": report.get("t1_item_count"),
        "t1_met_count": report.get("t1_met_count"),
        "t1_not_applicable_count": report.get("t1_not_applicable_count", 0),
        "graded_by": report.get("build", {}).get("version"),
        "manifest_sha256": manifest_sha256,
    }
    _write_json(root, FRESHNESS_REL, freshness)

    print(f"wrote {json_rel}")
    print(f"wrote {text_rel}")
    print(f"updated {FRESHNESS_REL}")
    print(
        f"T1: {report.get('t1_met_count')}/{report.get('t1_item_count')} rows met "
        f"(+{report.get('t1_not_applicable_count', 0)} not applicable), "
        f"tier={report.get('tier')!r}"
    )
    print(
        f"\nNow write the evidence record: {RECORDS_REL}/{rec_id}.md "
        "(see signoff/README.md for what a record must state)."
    )
    return EXIT_OK


# --------------------------------------------------------------------------
# --selftest (the negative control)
# --------------------------------------------------------------------------


def _overlay(root: str, dest: str) -> None:
    """Copy exactly the files `--check` reads into a scratch repo root."""
    manifest = load_json(root, MANIFEST_REL)
    freshness = load_json(root, FRESHNESS_REL)
    wanted = [
        MANIFEST_REL,
        FRESHNESS_REL,
        TOOLCHAIN_REL,
        # `check()`'s step 6 reads each README's current-record pointer and
        # every record's `Supersedes:` line, so the overlay must carry them
        # or the untampered control below would fail for the wrong reason.
        *README_CURRENT_RECORD_FILES,
        freshness["report"]["json"],
        freshness["report"]["text"],
    ]
    wanted.extend(
        f"{RECORDS_REL}/{name}"
        for name in os.listdir(os.path.join(root, RECORDS_REL))
        if name.endswith(".md")
    )
    for _key, _label, part in _iter_citation_specs(freshness["citations"]):
        wanted.append(part["file"])
        wanted.extend(part.get("artifacts", {}))
    for entry in manifest_citations(manifest).values():
        if isinstance(entry, list):
            wanted.extend(path for path, _ in entry)
        else:
            wanted.append(entry[0])
    for rel in sorted(set(wanted)):
        target = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(os.path.join(root, rel), target)


def _rewrite_readme(root: str, readme_rel: str, transform) -> None:
    """Rewrite a scratch overlay's `readme_rel` (one of
    `README_CURRENT_RECORD_FILES`) through `transform`."""
    path = os.path.join(root, readme_rel)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(transform(text))


def _mutate_json(path: str, mutate) -> None:
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    mutate(doc)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)


def _append_bytes(path: str, data: bytes) -> None:
    with open(path, "ab") as fh:
        fh.write(data)


def _append_text(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(text)


def _edit_and_repin(root: str, rel: str) -> None:
    """Edit an inventoried file in a scratch overlay, then refresh EVERY
    `artifacts` pin that names it -- which is exactly what `regen()`'s
    freshness refresh does, and exactly what a hand re-attest does not.

    Every attestation envelope is left as committed, so the overlay is the
    state issue #764 reported: the pins agree with the tree and only the
    envelope still remembers the pre-edit bytes. One path can be pinned by
    more than one citation (`10.analog` and `10.digital` pin the same
    files), so all of them are repinned -- a half-refreshed overlay would be
    caught by the `artifacts` check and prove nothing about this one.
    """
    with open(os.path.join(root, rel), "a", encoding="utf-8") as fh:
        fh.write("\n# tampered by --selftest\n")
    fresh = sha256(os.path.join(root, rel))

    def repin(doc) -> None:
        for _key, _label, part in _iter_citation_specs(doc["citations"]):
            if rel in (part.get("artifacts") or {}):
                part["artifacts"][rel] = fresh

    _mutate_json(os.path.join(root, FRESHNESS_REL), repin)


def _tamper_part_hash(entry, index: int) -> None:
    """Corrupt part `index`'s `content_hash` in a compound manifest entry:
    a list (item 11), or item 6's `not_applicable` form, whose parts are its
    `spec` then `statement` documents."""
    zeros = "sha256:" + "0" * 64
    if isinstance(entry, dict):
        entry["not_applicable"][("spec", "statement")[index]]["content_hash"] = zeros
    else:
        entry[index] = {**entry[index], "content_hash": zeros}


def selftest(root: str) -> int:
    """Prove `--check` fails on a tampered input instead of passing vacuously.

    `sim/selftest.sh` stage 4 makes the same argument for the corner sweeps:
    a check nobody has ever seen fail is not evidence that it can.
    """
    freshness = load_json(root, FRESHNESS_REL)
    # Skip a compound (list-shaped, "11.analog"-style) citation here -- it
    # carries no top-level `artifacts`/`file` of its own (see `parts`
    # below), and it can sort before an ordinary key ("11.analog" < "3.analog"
    # as a string). The compound shape gets its own dedicated tamper case
    # further down.
    first_key = next(
        k for k in sorted(freshness["citations"]) if "artifacts" in freshness["citations"][k]
    )
    first = freshness["citations"][first_key]
    first_artifact = sorted(first.get("artifacts", {}))[0]

    cases = []

    def case(name, apply, expect=()):
        """`expect`: message prefixes `--check` must ALL report. Without
        them any failure counts as a catch."""
        cases.append((name, apply, expect))

    case(
        "a cited artifact's bytes changed (the DRC/LVS-rot case)",
        lambda d: _append_bytes(os.path.join(d, first_artifact), b"\x00"),
    )
    case(
        "a cited envelope's own status changed",
        lambda d: _mutate_json(
            os.path.join(d, first["file"]), lambda doc: doc.update({"status": "tampered"})
        ),
    )
    case(
        "the committed report's row verdict changed",
        lambda d: _mutate_json(
            os.path.join(d, freshness["report"]["json"]),
            lambda doc: doc["items"][0].update({"status": "met", "reason": None}),
        ),
    )
    case(
        "the committed text rendering was hand-edited (signoff.txt)",
        lambda d: _append_text(
            os.path.join(d, freshness["report"]["text"]), "T1: 22/22 items met\n"
        ),
    )
    case(
        "the manifest grew a citation freshness.json does not declare",
        lambda d: _mutate_json(
            os.path.join(d, MANIFEST_REL),
            lambda doc: doc["evidence"].update({"9": "signoff/toolchain.json"}),
        ),
    )

    # The case the #331 review found `--check` could not catch: re-point an
    # EXISTING citation at the other partition's envelope and update
    # freshness.json consistently, exactly as the manifest's `_comment`
    # warns against. Every repo-side pin then agrees with itself, so steps
    # 1-3 see nothing wrong; only the committed report still remembers what
    # the row was actually graded on. Deliberately distinct from the case
    # above, which is a citation-SET mismatch rather than a same-item swap.
    #
    # The pairs are chosen, not hard-coded: `--check` catches the swap through
    # what the REPORT says the source row read -- `citation` on a `met` row,
    # `detail.cited_evidence` on a failed one (3.analog, issue #652).
    items = load_json(root, freshness["report"]["json"]).get("items", [])
    rendered = {
        row_key(item) for item in items if (item.get("citation") or {}).get("file")
    }
    failed_rows = {
        row_key(item)
        for item in items
        if not item.get("citation")
        and ((item.get("detail") or {}).get("cited_evidence") or {}).get("file")
    }

    def _swappable(number: str) -> bool:
        keys = (f"{number}.analog", f"{number}.digital")
        return all(
            f"T1#{key}" in rendered and "artifacts" in freshness["citations"][key]
            for key in keys
        )

    swap_item = next((n for n in ("3", "4", "1", "2", "5") if _swappable(n)), None)
    if swap_item is None:
        raise ToolingError(
            "no T1 item has both partitions rendering a citation in the "
            "committed report -- this selftest's cross-partition swap control "
            "has no swappable pair. If that was deliberate, remove the "
            "control in the same change rather than leaving it vacuous."
        )
    copied = ("file", "manifest_pins", "envelope_asserts", "artifacts", "input_artifact")

    def _repoint_case(number: str, note: str) -> None:
        swap_from, swap_to = f"{number}.analog", f"{number}.digital"

        def apply(d):
            _mutate_json(
                os.path.join(d, MANIFEST_REL),
                lambda doc: doc["evidence"].update(
                    {swap_from: dict(doc["evidence"][swap_to])}
                ),
            )

            def _swap_declaration(doc):
                source = doc["citations"][swap_to]
                target = doc["citations"][swap_from]
                for k in copied:
                    # Absent on the source means absent on the target too: a
                    # left-over `input_artifact` would fail for its own reason.
                    target.pop(k, None)
                    if k in source:
                        target[k] = source[k]

            _mutate_json(os.path.join(d, FRESHNESS_REL), _swap_declaration)

        case(
            f"an existing citation ({swap_from}{note}) re-pointed at the other "
            f"partition's envelope ({swap_to}), with freshness.json updated to "
            "match",
            apply,
            # Required by name: only the report's own citation remembers what
            # the row was graded on, so no other failure counts.
            [f"row T1#{swap_from}: report was graded on "],
        )

    _repoint_case(swap_item, "")
    failed_item = next(
        (
            n for n in ("3", "4", "1", "2", "5")
            if f"T1#{n}.analog" in failed_rows
            and all(
                "artifacts" in freshness["citations"][f"{n}.{part}"]
                for part in ("analog", "digital")
            )
        ),
        None,
    )
    # No failed row is a legitimate state of the block, not a lost control.
    if failed_item is not None:
        _repoint_case(failed_item, ", a failed row")
    # Issue #560: the item-1 attestation pins every file its inventory lists.
    # An edit to an inventoried source, or to the inventory itself (dropping a
    # declared freshness check to make a row pass), must turn --check red.
    case(
        "an inventoried design source changed (item 1, digital RTL)",
        lambda d: _append_bytes(
            os.path.join(d, "design/sar-logic/rtl/sar_ctrl.v"), b"\n// tampered\n"
        ),
    )
    case(
        "an item-1 inventory was edited (a declared check dropped)",
        lambda d: _mutate_json(
            os.path.join(d, ITEM1_ATTESTATIONS["1.analog"][0]),
            lambda doc: doc["derived"].pop(),
        ),
    )
    case(
        "the not_applicable spec projection reworded a ratified row (6.digital)",
        lambda d: _mutate_json(
            os.path.join(d, "signoff/evidence/digital-partition-spec.json"),
            lambda doc: doc["rows"][0].update({"target": "8 bit"}),
        ),
    )
    case(
        "the not_applicable statement was edited after its hash was pinned",
        lambda d: _append_text(
            os.path.join(d, "signoff/evidence/digital-partition-na-statement.json"), " "
        ),
    )
    case(
        "upstream's T1 checklist text moved (source_doc_content_hash)",
        lambda d: _mutate_json(
            os.path.join(d, TOOLCHAIN_REL),
            lambda doc: doc.update({"source_doc_content_hash": "sha256:moved"}),
        ),
    )

    # Item 8's generic envelope is the one citation `klt signoff` CANNOT
    # freshness-check for itself (issue #339). For every native kind the
    # grader knows which field names the input it consumed, so it re-hashes
    # the artifact and reports `input_verified: true|false`. A `generic`
    # envelope's author picks their own field names -- so the grader reports
    # `input_verified: null` and the manifest's pinned hash is only ever
    # compared against the envelope's OWN claim about the document.
    #
    # That makes "edit sim/characterization-summary.md, leave the envelope
    # and the manifest alone" the one rot path where the grader would go on
    # rendering `met` indefinitely. `--check`'s `artifacts` re-hash is what
    # closes it, and signoff/evidence/README.md plus the wrapped document
    # both state outright that editing it without `--regen` turns CI red.
    # THAT IS A CLAIM, so it gets a control: no claim without a testbench
    # (CLAUDE.md). Deliberately distinct from the first case above, which
    # tampers with whatever citation sorts first (a DRC/LVS-rot case with a
    # native envelope behind it); this one is keyed on the generic citation
    # specifically and fails loudly if item 8 ever stops pinning a document.
    generic_keys = sorted(
        k
        for k, spec in freshness["citations"].items()
        if (spec.get("envelope_asserts") or {}).get("kind") == "generic"
    )
    if not generic_keys:
        raise ToolingError(
            "no `generic`-kind citation found in signoff/freshness.json -- "
            "this selftest's item-8 control has nothing to tamper with. If "
            "item 8's citation was deliberately removed, remove this control "
            "in the same change rather than leaving it silently vacuous."
        )
    for gkey in generic_keys:
        gdoc = sorted((freshness["citations"][gkey].get("artifacts") or {}))
        if not gdoc:
            raise ToolingError(
                f"generic citation {gkey!r} pins no artifacts -- the record it "
                "wraps is exactly what `--check` has to re-hash, since the "
                "grader cannot"
            )
        case(
            f"the record behind generic citation {gkey} ({gdoc[0]}) was "
            "edited without `--regen`",
            lambda d, _p=gdoc[0]: _append_text(
                os.path.join(d, _p), "\n<!-- tampered by --selftest -->\n"
            ),
        )

    # Items 9 and 10 (issue #561) are attested by inventories, not by one
    # wrapped document: the generic loop above edits whichever artifact sorts
    # first, which for these citations is not necessarily a bench. This pins
    # the claim the issue makes -- "edit an inventoried file and `--check`
    # fails" -- on a real testbench named by each item-9 inventory, and on
    # the inventory itself (whose bytes the manifest's `content_hash` is).
    inventoried_keys = sorted(k for k in generic_keys if k.split(".")[0] in ("9", "10"))
    if not inventoried_keys:
        raise ToolingError(
            "no item 9/10 attestation citation found in signoff/freshness.json "
            "-- this selftest's inventory control has nothing to tamper with. "
            "If they were deliberately removed, remove this control in the "
            "same change rather than leaving it silently vacuous."
        )
    for ikey in inventoried_keys:
        arts = sorted(freshness["citations"][ikey].get("artifacts") or {})
        inventory = next((a for a in arts if a.endswith(".json") and "inventory" in a), None)
        bench = next((a for a in arts if a != inventory and "inventory" not in a), None)
        for target, what in ((inventory, "the attestation inventory"), (bench, "an inventoried file")):
            if target is None:
                raise ToolingError(
                    f"citation {ikey!r} pins no {what} -- the inventory "
                    "control has nothing to tamper with"
                )
            case(
                f"{what} behind attestation citation {ikey} ({target}) was edited "
                "without re-attesting",
                lambda d, _p=target: _append_text(
                    os.path.join(d, _p), "\n# tampered by --selftest\n"
                ),
            )
        # The case above is caught by the `artifacts` pin, which is NOT the
        # hole issue #764 reported: `--regen` rewrites those pins from the
        # tree, so the real sequence -- edit an inventoried file, `--regen`,
        # skip the hand re-attest -- leaves the pin fresh and only the
        # ENVELOPE stale. This reproduces that sequence (the repin is
        # literally what `regen()` does) and is the control for the
        # attested-hash comparison; without that comparison it passes.
        case(
            f"an inventoried file behind attestation citation {ikey} "
            f"({bench}) was edited and `--regen`'d, leaving its envelope "
            "attesting the pre-edit bytes",
            lambda d, _p=bench: _edit_and_repin(d, _p),
        )

    # The same sequence on a citation's INPUT (issue #867): the artifact a
    # klt envelope says it read moves, `--regen` refreshes the `artifacts`
    # pins from the tree, and the envelope still describes the pre-edit
    # bytes. Every pin agreed with itself, so `--check` stayed green while
    # the grader printed `input: CHANGED` on a `met` row (7.analog, GDS
    # `e34ae69a` -> `4dbbb574`). `input_artifact` is the join, and this is
    # its control: the repin is literally what `regen()` does, and only the
    # input-hash comparison can catch it. Attested citations are skipped --
    # the case above already covers those, through a different comparison.
    #
    # One file is often the input of several citations, and other checks fail
    # on the same edit, so "some failure" proves nothing about any one join:
    # each declaring citation's own message is required.
    def _stale_input(label, envelope_rel, target):
        return f"{label}: {envelope_rel} says it read {target} at "

    by_input_artifact: dict = {}
    for _key, label, part in _iter_citation_specs(freshness["citations"]):
        target = part.get("input_artifact")
        if target and os.path.exists(os.path.join(root, part["file"])):
            if not _is_attestation(load_json(root, part["file"])):
                by_input_artifact.setdefault(target, []).append((label, part["file"]))
    if not by_input_artifact:
        raise ToolingError(
            "no citation in signoff/freshness.json declares an "
            "`input_artifact` -- this selftest's stale-input control has "
            "nothing to tamper with. If that was deliberate, remove the "
            "control in the same change rather than leaving it vacuous."
        )
    for target, citing in sorted(by_input_artifact.items()):
        case(
            f"the input behind {'/'.join(label for label, _ in citing)} "
            f"({target}) was edited and `--regen`'d, leaving the envelope "
            "describing the pre-edit bytes",
            lambda d, _p=target: _edit_and_repin(d, _p),
            [_stale_input(label, rel, target) for label, rel in citing],
        )
    # Named here, not derived from the declarations: deleting 7.analog's
    # `input_artifact` would delete a derived control along with the join.
    pex_rel = freshness["citations"]["7.analog"]["file"]
    case(
        f"item 7.analog's PEX envelope describes a stale {PEX_LAYOUT_REL} "
        "whose pin was `--regen`'d",
        lambda d: _edit_and_repin(d, PEX_LAYOUT_REL),
        [_stale_input("item 7.analog", pex_rel, PEX_LAYOUT_REL)],
    )
    # A missing input must be a reported failure, not a traceback.
    case(
        f"a citation's input file was deleted ({PEX_LAYOUT_REL})",
        lambda d: os.remove(os.path.join(d, PEX_LAYOUT_REL)),
        [f"item 7.analog: pinned artifact is missing: {PEX_LAYOUT_REL}"],
    )

    # Item 11's compound (list-shaped) citation control (issue #347). Every
    # tamper case above corrupts a single-artifact citation; none of them
    # exercises the list-decoding path `manifest_citations()`/`check()` gained
    # for a compound item, so a bug specific to that path -- e.g. comparing
    # only the first part's pin, or silently dropping a part -- could pass
    # every case above. This corrupts one part's `content_hash` IN THE
    # MANIFEST while leaving `signoff/freshness.json`'s own declared pin for
    # that same part untouched, which only the per-part comparison added in
    # `check()`'s step 1 can catch (mirrors the generic-envelope control
    # above: keyed on the compound shape specifically, not on whatever
    # citation happens to sort first).
    compound_keys = sorted(
        k for k, spec in freshness["citations"].items() if isinstance(spec.get("parts"), list)
    )
    if not compound_keys:
        raise ToolingError(
            "no compound (list-shaped) citation found in signoff/freshness.json "
            "-- this selftest's item-11 control has nothing to tamper with. If "
            "item 11's compound citation was deliberately removed, remove this "
            "control in the same change rather than leaving it silently vacuous."
        )
    for ckey in compound_keys:
        parts_spec = freshness["citations"][ckey]["parts"]
        pinned_idx = next(
            (i for i, p in enumerate(parts_spec) if p.get("manifest_pins")), None
        )
        if pinned_idx is None:
            raise ToolingError(
                f"compound citation {ckey!r} pins no content_hash on any part "
                "-- this selftest's compound-tamper control needs at least "
                "one pinned part to corrupt"
            )
        role = parts_spec[pinned_idx].get("role", f"part {pinned_idx}")
        case(
            f"compound citation {ckey} part {pinned_idx} ({role}): "
            "content_hash tampered in the manifest, freshness.json left as "
            "committed",
            lambda d, _k=ckey, _i=pinned_idx: _mutate_json(
                os.path.join(d, MANIFEST_REL),
                lambda doc: _tamper_part_hash(doc["evidence"][_k], _i),
            ),
        )

    # The stale "Current verdict" pointer (issue #397), and its repeat one
    # file over in the repo-root `README.md` (issue #399). Every case above
    # tampers with a machine-written input; these tamper with the files a
    # human reads FIRST, which is how the defect actually occurred both
    # times: a re-grade landed, minted a record and refreshed
    # `freshness.json`, and nobody re-pointed the README. Neither re-grade
    # moved a row, so the stale pointer stayed accidentally true and no
    # check -- not one of the ten above -- had anything to say about it.
    current_record = freshness["report"]["record_id"]
    successors = record_successors(root)
    stale_records = sorted(
        rid for rid, by in successors.items() if current_record in by
    )
    if not stale_records:
        raise ToolingError(
            f"the committed report's record {current_record} supersedes "
            "nothing, so this selftest's stale-pointer control has no stale "
            "record to point at. That is only true of the FIRST record ever "
            "minted; if the chain was deliberately restarted, rewrite this "
            "control rather than leaving it silently vacuous."
        )
    stale_record = stale_records[0]
    for readme_rel in README_CURRENT_RECORD_FILES:
        case(
            f"{readme_rel}'s current-record pointer left on the superseded "
            f"{stale_record} after a re-grade minted {current_record}",
            lambda d, _r=readme_rel, _s=stale_record, _c=current_record: _rewrite_readme(
                d, _r, lambda text: text.replace(_c, _s)
            ),
        )
        case(
            f"{readme_rel}'s current-record marker deleted, leaving a "
            "citation nothing checks",
            lambda d, _r=readme_rel: _rewrite_readme(
                d, _r, lambda text: text.replace(README_CURRENT_MARKER, "", 1)
            ),
        )
    # The inverse of the two cases above, and the control for the second of
    # step 6's two assertions: a README is re-pointed but `freshness.json`
    # still claims a superseded record as the committed report. Without the
    # chain-tip assertion that half of step 6 would be vacuous -- the two
    # files would simply disagree, and only the one being blamed would move.
    # A fact about `freshness.json` alone, not about either README, so one
    # case covers both files' worth of step 6.
    case(
        f"signoff/freshness.json's report.record_id left on the superseded "
        f"{stale_record}",
        lambda d, _s=stale_record: _mutate_json(
            os.path.join(d, FRESHNESS_REL),
            lambda doc: doc["report"].update({"record_id": _s}),
        ),
    )

    # A record id that does not own the report being verified. The READMEs
    # move with it, so only the path binding can see the mismatch.
    def _rename_record(d):
        _mutate_json(
            os.path.join(d, FRESHNESS_REL),
            lambda doc: doc["report"].update({"record_id": stale_record}),
        )
        for rel in README_CURRENT_RECORD_FILES:
            _rewrite_readme(
                d, rel, lambda text: text.replace(current_record, stale_record)
            )

    case(
        f"record_id and README pointers moved to {stale_record}, report paths "
        f"left under {current_record}",
        _rename_record,
        expect=tuple(
            f"{FRESHNESS_REL}: report.{field} is " for field in ("json", "text")
        ),
    )

    # Grading options change the verdict without moving a citation.
    case(
        "a grading option added to the manifest after the report was graded",
        lambda d: _mutate_json(
            os.path.join(d, MANIFEST_REL),
            lambda doc: doc.update(
                {
                    "require_coverage_disclosure": not doc.get(
                        "require_coverage_disclosure", False
                    )
                }
            ),
        ),
        expect=(f"{MANIFEST_REL} is not the manifest",),
    )

    failures = []
    # Each overlay gets its own temporary directory, released as soon as its
    # verdict is recorded: the checks run one after another and nothing looks
    # at an earlier overlay again, so one copy alive at a time is all the
    # self-test needs (issue #1121 -- 39 live copies came to 517 MB).
    with tempfile.TemporaryDirectory(prefix="signoff-selftest-control-") as clean:
        _overlay(root, clean)
        if check(clean, verbose=False):
            failures.append("control: an untampered overlay must PASS --check, and did not")
        else:
            print("  [ok] control: untampered overlay passes --check")
    for name, apply, expect in cases:
        with tempfile.TemporaryDirectory(prefix="signoff-selftest-case-") as sandbox:
            _overlay(root, sandbox)
            apply(sandbox)
            found = check(sandbox, verbose=False)
            unreported = [e for e in expect if not any(f.startswith(e) for f in found)]
            if not found or unreported:
                failures.append(f"NOT CAUGHT: {name}")
                failures.extend(f"  missing: {e}..." for e in unreported)
            else:
                print(f"  [ok] caught: {name}")

    if failures:
        for line in failures:
            print(f"  [FAIL] {line}")
        print("\nsignoff --selftest FAILED: --check does not catch what it claims to")
        return EXIT_MISMATCH
    print(f"\nsignoff --selftest OK: {len(cases)} tampered inputs, all caught")
    return EXIT_OK


# --------------------------------------------------------------------------


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Grade this block against the T1 evidence checklist and keep the "
            "committed verdict honest. See signoff/README.md."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="re-derive the committed verdict's inputs (stdlib only; what CI runs)",
    )
    mode.add_argument(
        "--regen",
        action="store_true",
        help="re-run the pinned `klt signoff` and mint a new committed report",
    )
    mode.add_argument(
        "--selftest",
        action="store_true",
        help="prove --check fails on tampered inputs (negative control)",
    )
    parser.add_argument("--klt", help="path to the pinned `klt` (default: $PATH)")
    args = parser.parse_args(argv)

    try:
        if args.regen:
            return regen(REPO_ROOT, args.klt)
        if args.selftest:
            return selftest(REPO_ROOT)
        print("signoff --check: re-deriving the committed T1 verdict's inputs")
        failures = check(REPO_ROOT)
        if failures:
            print("")
            for line in failures:
                print(f"  [FAIL] {line}")
            print(f"\nsignoff --check FAILED ({len(failures)} problems)")
            return EXIT_MISMATCH
        print("\nsignoff --check OK")
        return EXIT_OK
    except ToolingError as exc:
        print(f"tooling error: {exc}", file=sys.stderr)
        return EXIT_TOOLING


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
