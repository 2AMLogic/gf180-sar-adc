"""Read back the four-profile exact-tie solver comparison (#1270).

``python3 read_solver_comparison.py <run-dir>`` prints the per-unit readout
and each unit's simulated-time progress from the transcripts of the request
``prepare_solver_comparison.py`` writes. ``<run-dir>`` is the launcher's run
directory (``report.json`` beside the ``-o`` tree) or what
``klt artifact get <manifest> --all -o DIR`` restores at
``DIR/sim/sar-logic-timing-gates-tie/campaigns/<run-id>/``.

ngspice's front end prints ``Reference value : <t>`` -- the simulated time in
seconds -- at a wall-clock cadence while a control-block ``tran`` runs, so a
killed unit's transcript still shows how far it had come. A unit whose fleet
job was reclaimed before the runner wrote anything has no transcript; its
readout is empty and its progress is unknown.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CARDS = {
    "default": "none",
    "reltol": ".options reltol=1e-4",
    "gear": ".options method=gear",
    "reltol-gear": ".options reltol=1e-4 method=gear",
}
CODES = tuple(f"code_{rise}" for rise in range(2, 9))
MEASURED = (
    *CODES,
    "dev_tie",
    "tie_a",
    "tie_b",
    "m_tie_code_deviation",
    "m_tie_conv_period_ns",
)
OPTION_LINES = {
    "Integration Method": r"^Integration Method = (\S+)",
    "MaxOrder": r"^MaxOrder = (\S+)",
    "reltol": r"^reltol\s+\(current\) = (\S+)",
    "itl4": r"^itl4 \(transient iterations\) = (\S+)",
    "trtol": r"^trtol = (\S+)",
}
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
REFERENCE = re.compile(r"Reference value :\s+(" + NUMBER + ")")
ROWS = re.compile(r"No\. of Data Rows : (\d+)")


def readout(transcript: str) -> dict:
    values = {}
    for name in (*MEASURED, "last_time"):
        pattern = rf"^{name}\s*=\s*({NUMBER})(?:\s+at=\s*({NUMBER}))?\s*$"
        found = re.findall(pattern, transcript, re.MULTILINE)
        if found:
            values[name] = float(found[-1][0])
            if found[-1][1]:
                values[f"{name}_at"] = float(found[-1][1])
    for name, pattern in OPTION_LINES.items():
        found = re.search(pattern, transcript, re.MULTILINE)
        if found is not None:
            values[name] = found.group(1)
    found = ROWS.search(transcript)
    if found is not None:
        values["rows"] = int(found.group(1))
    return values


def load(run_dir: Path) -> tuple[dict, Path]:
    results = run_dir if (run_dir / "default").is_dir() else run_dir / "results"
    report = next(
        path
        for path in (run_dir / "report.json", results / "report.json")
        if path.is_file()
    )
    return json.loads(report.read_text()), results


def transcript_of(results: Path, unit: dict) -> str | None:
    """A unit's transcript, or ``None`` when the unit is recorded as interrupted
    (``batch_job_interrupted``: its fleet job was reclaimed before the runner
    wrote anything) and has no stdout file. Any other unit is expected to have
    a transcript, so a missing file is an error, not an empty readout."""
    path = results / unit["stdout"]
    if path.is_file():
        return path.read_text(errors="replace")
    interrupted = any(
        d.get("code") == "batch_job_interrupted" for d in unit.get("diagnostics") or []
    )
    if interrupted:
        return None
    raise FileNotFoundError(f"{unit['id']}: transcript {path} is missing")


def unit_order(report: dict) -> list[dict]:
    return sorted(report["units"], key=lambda unit: list(CARDS).index(unit["id"]))


def cell(value: float | None, digits: int = 0) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def first_reaching(
    trace: list[float], wall: list[float], target: float
) -> float | None:
    for simulated, seconds in zip(trace, wall):
        if simulated >= target:
            return seconds
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "run_dir", type=Path, help="directory holding report.json and the -o tree"
    )
    args = parser.parse_args(argv)
    report, results = load(args.run_dir)
    remote = report.get("environment", {}).get("remote", {})
    if remote.get("job_id"):
        print(
            f"job {remote.get('job_id')} | {remote.get('instance_type')}"
            f" {remote.get('lifecycle')} | state {remote.get('state')}"
            f" | client klt {remote.get('client_klt_version')}"
            f" | runner klt {remote.get('runner_klt_version')}"
            f" | max_workers {report['environment'].get('max_workers')}"
        )
    else:
        print(
            f"jobs {len(remote.get('shards', []))} | {remote.get('image_profile')}"
            f" profile | max_workers {report['environment'].get('max_workers')}"
        )
        for shard in remote.get("shards", []):
            print(
                f"shard {shard['index']} {shard['job_id']} | {shard['state']}"
                f" | units {', '.join(shard.get('unit_ids', []))}"
            )
    print(
        f"status {report['status']}: {report['passed']} passed,"
        f" {report['errored']} errored, {report['timed_out']} timed_out"
        f" of {report['unit_count']}"
    )

    loaded = {}
    print(
        "\n| unit | extra card | status | duration s | engine | deck sha256"
        " | diagnostic |"
    )
    print("|---|---|---|---:|---|---|---|")
    for unit in unit_order(report):
        transcript = transcript_of(results, unit)
        trace = (
            None
            if transcript is None
            else [float(value) for value in REFERENCE.findall(transcript)]
        )
        values = {} if transcript is None else readout(transcript)
        loaded[unit["id"]] = (unit, values, trace)
        diagnostics = "; ".join(d["code"] for d in unit.get("diagnostics") or [])
        deck = unit.get("deck_sha256")
        deck_cell = f"`{deck[:12]}…`" if deck else "—"
        print(
            f"| `{unit['id']}` | `{CARDS[unit['id']]}` | {unit['status']}"
            f" | {cell(unit.get('duration_s'), 3)}"
            f" | {unit.get('engine_version') or 'not probed'}"
            f" | {deck_cell} | {diagnostics or 'none'} |"
        )

    print("\n| unit | " + " | ".join(MEASURED) + " | last_time | rows |")
    print("|---|" + "---:|" * (len(MEASURED) + 2))
    for name, (_, values, _) in loaded.items():
        cells = [
            cell(values.get(key), 7 if key.startswith("m_") else 6) for key in MEASURED
        ]
        cells += [cell(values.get("last_time"), 10), cell(values.get("rows"))]
        print(f"| `{name}` | " + " | ".join(cells) + " |")

    print("\n| unit | " + " | ".join(OPTION_LINES) + " |")
    print("|---|" + "---|" * len(OPTION_LINES))
    for name, (_, values, trace) in loaded.items():
        if trace is None:
            options = ["—"] * len(OPTION_LINES)
        else:
            options = [str(values.get(key, "not reached")) for key in OPTION_LINES]
        print(f"| `{name}` | " + " | ".join(options) + " |")

    heading = (
        "\n| unit | printed lines | s per line | first printed s | last printed s"
        " | advance over the last half of the budget |\n|---|---:|---:|---:|---:|---:|"
    )
    print(heading)
    walls = {}
    for name, (unit, _, trace) in loaded.items():
        if trace is None:
            walls[name] = None
            print(f"| `{name}` | — | — | — | — | — |")
            continue
        if not trace:
            walls[name] = None
            print(f"| `{name}` | 0 | — | — | — | — |")
            continue
        if len(trace) < 2 or unit.get("duration_s") is None:
            # Wall time cannot be interpolated, but the observed simulated
            # times are still facts: keep them, render only the wall time as —.
            walls[name] = None
            print(
                f"| `{name}` | {len(trace)} | — | {trace[0]:.6e}"
                f" | {trace[-1]:.6e} | — |"
            )
            continue
        step = unit["duration_s"] / (len(trace) - 1)
        walls[name] = [index * step for index in range(len(trace))]
        halfway = trace[(len(trace) - 1) // 2]
        print(
            f"| `{name}` | {len(trace)} | {step:.3f} | {trace[0]:.6e}"
            f" | {trace[-1]:.6e} | {(trace[-1] - halfway) * 1e12:.3f} ps |"
        )

    print("\nSimulated time in ns at each tenth of the printed lines:\n")
    print("| fraction | " + " | ".join(f"`{name}`" for name in loaded) + " |")
    print("|---:|" + "---:|" * len(loaded))
    for tenth in range(11):
        row = []
        for _, _, trace in loaded.values():
            index = round(tenth / 10 * (len(trace) - 1)) if trace else None
            row.append(f"{trace[index] * 1e9:.4f}" if index is not None else "—")
        print(f"| {tenth / 10:.1f} | " + " | ".join(row) + " |")

    print("\nEstimated wall seconds at which each row first printed a simulated")
    print("time at or beyond the column unit's last printed time; `not reached`")
    print("means the row was killed or finished first:\n")
    print("| unit ↓ reaches → | " + " | ".join(f"`{name}`" for name in loaded) + " |")
    print("|---|" + "---:|" * len(loaded))
    for name, (_, _, trace) in loaded.items():
        row = []
        for _, _, other in loaded.values():
            if trace is None or other is None:
                row.append("—")  # no transcript: the comparison is unavailable
                continue
            target = other[-1] if other else None
            if target is None:
                row.append("—")
            elif walls[name] is None:
                # Reaching the target is known from the printed simulated
                # times; only the wall time of the crossing is unavailable.
                row.append("—" if any(t >= target for t in trace) else "not reached")
            else:
                reached = first_reaching(trace, walls[name], target)
                row.append(cell(reached) if reached is not None else "not reached")
        print(f"| `{name}` | " + " | ".join(row) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
