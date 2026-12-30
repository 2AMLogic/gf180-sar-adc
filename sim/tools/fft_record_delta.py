#!/usr/bin/env python3
"""Before/after table of composed ENOB and SFDR between two `adc-enob-fft` records.

`sim/tools/schematic_vs_extracted.py` builds a delta table from the scalar
columns of two records' Result tables. The ENOB and SFDR rows are not scalar
columns: they are computed from each record's own raw per-corner logs by
`sim/adc-enob-fft/testbench/analyze_fft.py` (the record's PASS/FAIL covers the
capture's validity only). This tool does for those spectral figures what the
other does for the scalars -- derive every cell from the committed evidence so
an outside reader can re-derive the published before/after table:

    python3 sim/tools/fft_record_delta.py --baseline 20261123-074332-78a2985 \
        --retake 20261228-031121-03464cb

What it insists on, and refuses otherwise:

* both record ids name records under `sim/adc-enob-fft/records/`, and the
  baseline is on the re-take's `Supersedes` chain (`--allow-unlinked` waives
  this for a pair that is not a supersession);
* every log it reads is an entry of the record's own artifact manifest under
  `manifests/artifacts/` and re-hashes to the manifest's sha256, and every
  `.log` entry of that manifest is present -- so a short or tampered restore
  cannot produce a table. Restore a record's logs first with
  `klt artifact get --all <manifest> -o <repo root>` (or anywhere, then pass
  `--baseline-logs` / `--retake-logs`);
* every log is readable by `analyze_fft.extract_codes` (all N samples present).

Two compositions of ENOB are reported, in separate tables, because the
repository quotes both:

* `--sigma-extra-lsb` (default 0.0488, the figure `sim/extracted-delta-summary.md`
  composes at every corner) -- one noise figure everywhere;
* the per-corner composition of `compose_enob_by_corner.py` (same-corner
  comparator noise plus same-temperature kT/C, the issue #430 method the
  characterization summary's ENOB row quotes) -- computed by that script's own
  `compose_log` over the same verified logs, never reimplemented here, and
  compared at the three decimals that script publishes.

SFDR does not depend on either and appears once.

Fail rule (the ratified rows, stated so the counts mean one thing): ENOB
`> 9.0` fails when a corner is **at or below** 9.0 bits; SFDR `>= 62 dB` fails
when a corner is **below** 62 dB. Deltas are re-take minus baseline, so a
positive delta is an improvement for both quantities.

**This tool does not adjudicate the spec rows.** It counts corners against
the thresholds above and reports worst corners and fail counts for each side;
the row's verdict is the characterization summary's, and nothing here changes
a record, a limit or a verdict. Stdlib-only; no PDK, ngspice, klt or network.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_characterization_summary import (  # noqa: E402
    RECORD_NAME_RE,
    SUPERSEDES_FIELD_RE,
    parse_supersedes_value,
)

EXPERIMENT = "adc-enob-fft"
TESTBENCH = Path("sim") / EXPERIMENT / "testbench"
MANIFEST_DIR = Path("manifests") / "artifacts"


class DeltaError(Exception):
    """A refusal: the table cannot be derived from what is on disk."""


def _load_testbench(repo_root: Path, stem: str):
    """Load ``<stem>.py`` of the testbench by path under a private module name.

    Not ``import <stem>``: the test suite registers these names for its own
    purposes, and a tools script must not depend on (or disturb) that.
    """
    path = repo_root / TESTBENCH / f"{stem}.py"
    if not path.is_file():
        raise DeltaError(f"missing {path.relative_to(repo_root)}")
    name = f"_fft_record_delta_{stem}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - file is committed
        raise DeltaError(f"cannot load {path.relative_to(repo_root)}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_composer(repo_root: Path, af):
    """Load ``compose_enob_by_corner.py`` bound to the analyzer ``af``.

    The composer does ``import analyze_fft`` after putting its own directory on
    ``sys.path``; both are undone afterwards, so it analyses with ``repo_root``'s
    module and whatever the caller had registered is left alone.
    """
    saved_path = list(sys.path)
    saved_module = sys.modules.get("analyze_fft")
    sys.modules["analyze_fft"] = af
    try:
        return _load_testbench(repo_root, "compose_enob_by_corner")
    finally:
        sys.path[:] = saved_path
        if saved_module is None:
            sys.modules.pop("analyze_fft", None)
        else:
            sys.modules["analyze_fft"] = saved_module


def record_path(repo_root: Path, experiment: str, record_id: str) -> Path:
    """The record file for ``record_id``: the exact stem, or the one record
    whose stem starts with it (a Supersedes value may omit the hash)."""
    rdir = repo_root / "sim" / experiment / "records"
    exact = rdir / f"{record_id}.md"
    if RECORD_NAME_RE.match(f"{record_id}.md") and exact.is_file():
        return exact
    hits = sorted(p for p in rdir.glob(f"{record_id}*.md") if RECORD_NAME_RE.match(p.name)) \
        if rdir.is_dir() else []
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise DeltaError(f"{record_id!r} matches several records under sim/{experiment}/records/")
    raise DeltaError(f"no record {record_id} under sim/{experiment}/records/")


def supersedes_chain(repo_root: Path, experiment: str, record_id: str) -> list[str]:
    """Record ids reachable from ``record_id`` through its Supersedes edges
    (``(none...)`` ends a chain), parsed by the same grammar the
    characterization-summary checker uses."""
    chain: list[str] = []
    seen: set[str] = set()
    current = record_id
    while True:
        if current in seen:
            raise DeltaError(f"Supersedes cycle through {current}")
        seen.add(current)
        text = record_path(repo_root, experiment, current).read_text(encoding="utf-8")
        values = [m.group("value") for m in map(SUPERSEDES_FIELD_RE.match, text.splitlines()) if m]
        if len(values) > 1:
            raise DeltaError(f"{current}: more than one Supersedes field")
        if not values:
            return chain
        ids = parse_supersedes_value(values[0])
        if ids is None:
            raise DeltaError(f"{current}: unparseable Supersedes value {values[0][:80]!r}")
        if not ids:
            return chain
        if len(ids) != 1:
            raise DeltaError(f"{current}: expected one Supersedes id, got {ids}")
        chain.append(ids[0])
        current = ids[0]


def verified_logs(
    repo_root: Path, experiment: str, record_id: str, logs_dir: Path
) -> dict[str, Path]:
    """``{corner-id: log}`` for every ``.log`` entry of the record's manifest.

    Each file must re-hash to the manifest's sha256, every manifest ``.log``
    entry must be present, and nothing else may sit in the directory.
    """
    manifest_path = repo_root / MANIFEST_DIR / f"{experiment}-{record_id}.manifest.json"
    if not manifest_path.is_file():
        raise DeltaError(f"no artifact manifest {manifest_path.relative_to(repo_root)}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    prefix = f"sim/{experiment}/corners/{record_id}/"
    expected: dict[str, str] = {}
    for entry in manifest.get("entries", []):
        name = entry.get("name", "")
        if name.startswith(prefix) and name.endswith(".log"):
            expected[name[len(prefix):][:-len(".log")]] = entry["sha256"]
    if not expected:
        raise DeltaError(f"{manifest_path.name} lists no logs under {prefix}")
    if not logs_dir.is_dir():
        raise DeltaError(f"logs directory missing: {logs_dir} (restore the manifest first)")
    present = {p.stem: p for p in logs_dir.glob("*.log")}
    missing = sorted(set(expected) - set(present))
    if missing:
        raise DeltaError(
            f"{record_id}: {len(missing)} manifest log(s) not restored under {logs_dir} "
            f"(first: {missing[0]})"
        )
    extra = sorted(set(present) - set(expected))
    if extra:
        raise DeltaError(f"{record_id}: log(s) not in the manifest under {logs_dir}: {extra}")
    for stem, path in sorted(present.items()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected[stem]:
            raise DeltaError(
                f"{record_id}: {path.name} sha256 {digest} != manifest {expected[stem]}"
            )
    return present


def spectra(af, logs: dict[str, Path], sigma_extra_lsb: float) -> dict[str, dict]:
    """``analyze_fft.analyze`` over every log; an unreadable log is a refusal."""
    out: dict[str, dict] = {}
    unreadable: list[str] = []
    for stem, path in sorted(logs.items()):
        try:
            out[stem] = af.analyze(
                af.extract_codes(path.read_text(encoding="utf-8"), af.DEFAULT_N),
                af.DEFAULT_BIN,
                sigma_extra_lsb=sigma_extra_lsb,
            )
        except ValueError as exc:
            unreadable.append(f"{stem}: {exc}")
    if unreadable:
        raise DeltaError("unreadable log(s): " + "; ".join(unreadable))
    return out


def per_corner_composition(composer, logs: dict[str, Path]) -> dict[str, float | None]:
    """``{corner-id: composed ENOB}`` from the composer over the verified logs,
    at the three decimals its table publishes (fail counts, worst-corner ties
    and deltas are taken on those figures); ``None`` where the corner has no
    noise term."""
    try:
        noise = composer.read_noise_rows(composer.DEFAULT_NOISE)
        composed: dict[str, float | None] = {}
        for stem, path in sorted(logs.items()):
            c = composer.compose_log(path, noise)
            composed[stem] = (
                None if c.sigma_lsb is None
                else float(f"{c.analysis['enob_composed_bits']:.3f}")
            )
    except (OSError, ValueError) as exc:
        raise DeltaError(f"per-corner composition: {exc}") from exc
    return composed


def _fmt(value: float | None, digits: int) -> str:
    return "noise-unavailable" if value is None else f"{value:.{digits}f}"


def _delta(before: float | None, after: float | None, digits: int) -> str:
    if before is None or after is None:
        return "n/a"
    d = after - before
    sign = "+" if d >= 0 else "\u2212"
    return f"{sign}{abs(d):.{digits}f}"


def _worst(rows: dict[str, float]) -> tuple[str, float]:
    return min(rows.items(), key=lambda kv: (kv[1], kv[0]))


def _fails(rows: dict[str, float], floor: float, at_or_below: bool) -> list[str]:
    test = (lambda v: v <= floor) if at_or_below else (lambda v: v < floor)
    return sorted(c for c, v in rows.items() if test(v))


def _enob_table(
    title: str,
    corners: list[str],
    before_enob: dict[str, float | None],
    after_enob: dict[str, float | None],
    before_sfdr: dict[str, float],
    after_sfdr: dict[str, float],
    with_sfdr: bool,
    enob_floor: float,
    sfdr_floor: float,
) -> list[str]:
    out = [f"## {title}", ""]
    if with_sfdr:
        out += [
            "| corner-id | baseline ENOB composed | re-take ENOB composed | delta ENOB "
            "| baseline SFDR dB | re-take SFDR dB | delta SFDR dB |",
            "|---|---|---|---|---|---|---|",
        ]
    else:
        out += [
            "| corner-id | baseline ENOB composed | re-take ENOB composed | delta ENOB |",
            "|---|---|---|---|",
        ]
    for c in corners:
        cells = [f"`{c}`", _fmt(before_enob.get(c), 3), _fmt(after_enob.get(c), 3),
                 _delta(before_enob.get(c), after_enob.get(c), 3)]
        if with_sfdr:
            b, a = before_sfdr.get(c), after_sfdr.get(c)
            cells += [_fmt(b, 2), _fmt(a, 2), _delta(b, a, 2)]
        out.append("| " + " | ".join(cells) + " |")
    out.append("")
    n = len(corners)
    both = [c for c in corners if before_enob.get(c) is not None and after_enob.get(c) is not None]
    bw = _worst({c: before_enob[c] for c in both})
    aw = _worst({c: after_enob[c] for c in both})
    bf, af_ = _fails({c: before_enob[c] for c in both}, enob_floor, True), _fails(
        {c: after_enob[c] for c in both}, enob_floor, True)
    out.append(
        f"- ENOB worst: baseline {_fmt(bw[1], 3)} bits (`{bw[0]}`) -> re-take "
        f"{_fmt(aw[1], 3)} bits (`{aw[0]}`); at or below {enob_floor:.1f}: baseline "
        f"{len(bf)} of {n}, re-take {len(af_)} of {n}"
    )
    if both:
        move = max(both, key=lambda c: abs(after_enob[c] - before_enob[c]))
        out.append(
            f"- largest per-corner ENOB move: {_delta(before_enob[move], after_enob[move], 3)} "
            f"bits (`{move}`); corners moving at all (|delta| >= 0.0005): "
            f"{sum(1 for c in both if abs(after_enob[c] - before_enob[c]) >= 0.0005)} of {len(both)}"
        )
    flipped = sorted(set(bf) ^ set(af_))
    out.append(
        "- corners whose ENOB fail state changed: "
        + ("none" if not flipped else ", ".join(f"`{c}`" for c in flipped))
    )
    if with_sfdr:
        bs = _worst({c: before_sfdr[c] for c in corners})
        as_ = _worst({c: after_sfdr[c] for c in corners})
        bsf = _fails({c: before_sfdr[c] for c in corners}, sfdr_floor, False)
        asf = _fails({c: after_sfdr[c] for c in corners}, sfdr_floor, False)
        out.append(
            f"- SFDR worst: baseline {_fmt(bs[1], 2)} dB (`{bs[0]}`) -> re-take "
            f"{_fmt(as_[1], 2)} dB (`{as_[0]}`); below {sfdr_floor:g}: baseline "
            f"{len(bsf)} of {n}, re-take {len(asf)} of {n}"
        )
        moves = sorted(corners, key=lambda c: abs(after_sfdr[c] - before_sfdr[c]), reverse=True)
        out.append(
            f"- largest per-corner SFDR move: {_delta(before_sfdr[moves[0]], after_sfdr[moves[0]], 2)} "
            f"dB (`{moves[0]}`); corners moving at all (|delta| >= 0.005): "
            f"{sum(1 for c in corners if abs(after_sfdr[c] - before_sfdr[c]) >= 0.005)} of {n}"
        )
        flipped = sorted(set(bsf) ^ set(asf))
        out.append(
            "- corners whose SFDR fail state changed: "
            + ("none" if not flipped else ", ".join(f"`{c}`" for c in flipped))
        )
    out.append("")
    return out


def build_report(
    repo_root: Path,
    experiment: str,
    baseline: str,
    retake: str,
    baseline_logs: Path | None,
    retake_logs: Path | None,
    sigma_extra_lsb: float,
    enob_floor: float,
    sfdr_floor: float,
    allow_unlinked: bool,
    per_corner: bool,
) -> str:
    # Records and chain first: a refusal here must not depend on the testbench.
    chain = supersedes_chain(repo_root, experiment, retake)
    record_path(repo_root, experiment, baseline)
    if not allow_unlinked and baseline not in chain:
        raise DeltaError(
            f"{retake} does not supersede {baseline} (its Supersedes chain: "
            f"{chain or 'none'}); pass --allow-unlinked for a pair that is not a "
            "supersession"
        )
    corners_root = repo_root / "sim" / experiment / "corners"
    b_dir = baseline_logs or corners_root / baseline
    r_dir = retake_logs or corners_root / retake
    b_logs = verified_logs(repo_root, experiment, baseline, b_dir)
    r_logs = verified_logs(repo_root, experiment, retake, r_dir)
    af = _load_testbench(repo_root, "analyze_fft")
    b_spec = spectra(af, b_logs, sigma_extra_lsb)
    r_spec = spectra(af, r_logs, sigma_extra_lsb)
    b_enob = {c: s["enob_composed_bits"] for c, s in b_spec.items()}
    r_enob = {c: s["enob_composed_bits"] for c, s in r_spec.items()}
    b_sfdr = {c: s["sfdr_db"] for c, s in b_spec.items()}
    r_sfdr = {c: s["sfdr_db"] for c, s in r_spec.items()}
    shared = sorted(set(b_spec) & set(r_spec))
    only_b = sorted(set(b_spec) - set(r_spec))
    only_r = sorted(set(r_spec) - set(b_spec))
    if not shared:
        raise DeltaError("the two records share no corner")

    out = [f"# {experiment}: baseline vs re-take (both computed from stored logs)", ""]
    for label, rid, logs in (("baseline record", baseline, b_logs), ("re-take record", retake, r_logs)):
        out.append(
            f"- {label}: `{rid}` -- {len(logs)} log(s), every sha256 verified against "
            f"`{MANIFEST_DIR / (experiment + '-' + rid + '.manifest.json')}`"
        )
    if chain:
        out.append(f"- re-take Supersedes chain: {' -> '.join(chain)}")
    out.append(f"- shared corners ({len(shared)}): " + ", ".join(f"`{c}`" for c in shared))
    for label, ids in (("baseline only", only_b), ("re-take only", only_r)):
        if ids:
            out.append(f"- corners {label} ({len(ids)}, not compared): " + ", ".join(f"`{c}`" for c in ids))
    out += [
        f"- composition (table 1): `analyze_fft.py` with `--sigma-extra-lsb {sigma_extra_lsb:g}` "
        "at every corner",
        f"- fail rule: ENOB at or below {enob_floor:.1f} bits fails `> {enob_floor:.1f}`; SFDR below "
        f"{sfdr_floor:g} dB fails `>= {sfdr_floor:g}`; delta = re-take minus baseline",
        "",
    ]
    out += _enob_table(
        "1. Composed ENOB (one noise figure) and SFDR, per corner",
        shared, b_enob, r_enob, b_sfdr, r_sfdr, True, enob_floor, sfdr_floor,
    )
    if per_corner:
        composer = _load_composer(repo_root, af)
        b_pc = per_corner_composition(composer, b_logs)
        r_pc = per_corner_composition(composer, r_logs)
        out += _enob_table(
            "2. Composed ENOB (per-corner composition, `compose_enob_by_corner.py`: "
            "same-corner comparator noise + same-T kT/C), per corner",
            shared, b_pc, r_pc, b_sfdr, r_sfdr, False, enob_floor, sfdr_floor,
        )
    return "\n".join(out)


def main(argv: list[str] | None = None, repo_root: Path = REPO_ROOT) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--experiment", default=EXPERIMENT)
    p.add_argument("--baseline", required=True, help="superseded record id")
    p.add_argument("--retake", required=True, help="the record that supersedes it")
    p.add_argument("--baseline-logs", type=Path, default=None,
                   help="dir of the baseline's logs when not restored at sim/<experiment>/corners/<id>")
    p.add_argument("--retake-logs", type=Path, default=None, help="same, for the re-take")
    p.add_argument("--sigma-extra-lsb", type=float, default=0.0488,
                   help="noise composed into every corner (default 0.0488)")
    p.add_argument("--enob-floor", type=float, default=9.0,
                   help="a corner at or below this fails (default 9.0)")
    p.add_argument("--sfdr-floor", type=float, default=62.0,
                   help="a corner below this fails (default 62)")
    p.add_argument("--allow-unlinked", action="store_true",
                   help="do not require the baseline on the re-take's Supersedes chain")
    p.add_argument("--no-per-corner", action="store_true",
                   help="omit table 2 (the compose_enob_by_corner.py composition)")
    args = p.parse_args(argv)
    try:
        if args.sigma_extra_lsb <= 0:
            raise DeltaError("--sigma-extra-lsb must be positive")
        text = build_report(
            repo_root, args.experiment, args.baseline, args.retake,
            args.baseline_logs, args.retake_logs, args.sigma_extra_lsb,
            args.enob_floor, args.sfdr_floor, args.allow_unlinked,
            not args.no_per_corner,
        )
    except DeltaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(text, file=sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
