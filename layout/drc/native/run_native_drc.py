#!/usr/bin/env python3
"""Run the PDK's own gf180mcu.drc on adc_block and record what it finds (#1396).

The curated `klt drc --deck gf180mcu` flow (`../run_drc.py`) models a subset of
the DRM. This runner drives the foundry deck through
`klt drc --engine klayout` and keeps its evidence apart, under
`layout/drc/native/{reports,records}/`. It does not touch signoff item 3.

Run it in the pinned klt's own environment (it needs `klayout.db`), with a
standalone `klayout` application on PATH:

    uvx --from klayout-tools==0.10.0 python3 layout/drc/native/run_native_drc.py [--check]

Without `--check` it mints a new append-only report directory and record.
`--check` re-runs everything and compares with the newest committed summary.

Each run:
  * asserts the deck declares exactly the categories in
    expected_rule_categories.txt: the 763 names
    `klt drc --list-rule-categories` reads from the deck against an empty
    layout, plus the 8 density names that rule_decks/density.rb declares only
    when they fire. A partly loaded deck fails.
  * plants one CO.6a violation (a rule the curated deck does not model) in a
    copy of the GDS and requires exactly that one extra marker.
  * compares the SB.10 markers with the curated report's
    poly2.enclosing.sab.1 markers, box for box.
  * fails if a rule fires that CLASSIFICATION does not cover.
  * when the newest committed summary was made from a different GDS, records
    the before/after against it: rule-count, per-cell and location deltas
    per rule (`against_previous` in `summary.json`).
"""

from __future__ import annotations

import argparse
import collections
import glob
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "layout"))

import klt_env  # noqa: E402

GDS = "layout/adc-top/adc_block.gds"
TOP = "ADC_BLOCK"
CURATED_REPORTS = REPO / "layout/drc/reports"
EXPECTED = HERE / "expected_rule_categories.txt"
REPORTS = HERE / "reports"
RECORDS = HERE / "records"
DECK_OPTIONS = {
    "variant": "gf180mcuD", "metal_top": "11K", "metal_level": "5LM",
    "mim_option": "B", "decks": "all", "run_mode": "deep", "threads": "2",
    "topcell": TOP,
}
PLANT_RULE = "CO.6a"
DEFECT, DENSITY = "real defect", "whole-die density"

#: rule -> (class, reason, follow-up). Hand-adjudicated; a rule missing here
#: fails the run rather than being recorded unclassified.
_END_CAP = ("#1402", "draw_mosfet ends the gate stripe flush with the active's top edge")
_HEAD = ("#1402", "draw_mosfet's gate head (field poly) abuts the active's bottom edge, "
         "two places per device")
_FILL = ("-", "judged over the extent of the layout handed to the deck; this block "
         "carries no dummy fill and is not a die")
CLASSIFICATION = {
    "PL.4_LV": (DEFECT, f"no Poly2 end cap (0 um, needs 0.22): {_END_CAP[1]}", _END_CAP[0]),
    "DF.6_LV": (DEFECT, "COMP does not extend past the Poly2 edge; the same flush edge "
                "as PL.4_LV", _END_CAP[0]),
    "PL.5a_LV": (DEFECT, f"field Poly2 to COMP 0 um (needs 0.1): {_HEAD[1]}", _HEAD[0]),
    "PL.5b_LV": (DEFECT, "same edges as PL.5a_LV, related-COMP form of the rule", _HEAD[0]),
    "MIMTM.8a": (DEFECT, "every FuseTop plate is 4.0 x 4.0 um = 16 um2; minimum is 25 um2. "
                 "Set by DR-0019, so needs a spec decision", "#1403"),
    "MIMTM.7": (DEFECT, "the 100 dummy plates per CDAC array are drawn without CAP_MK", "#1404"),
    "SB.10": (DEFECT, "comparator load resistors: SAB coincides with the Poly2 body", "#838"),
    **{rule: (DENSITY, f"{what} coverage below the die-level minimum; {_FILL[1]}", _FILL[0])
       for rule, what in (("DCF.1b", "COMP"), ("PL.8", "Poly2"), ("M1.4", "Metal1"),
                          ("M2.4", "Metal2"), ("M3.4", "Metal3"), ("M4.4", "Metal4"),
                          ("M5.4", "Metal5"), ("MT.3", "MetalTop"))},
}


class Failure(Exception):
    pass


def require(cond: bool, message: str) -> None:
    if not cond:
        raise Failure(message)


def deck_files(root: Path) -> dict[str, str]:
    """sha256 of every file of the deck directory (klt's own tree hash does
    not reach rule_decks/)."""
    return {str(p.relative_to(root)): klt_env.sha256(p)
            for p in sorted(root.rglob("*"))
            if p.is_file() and "testing" not in p.relative_to(root).parts}


def drc(klt: str, args: list[str]) -> dict:
    proc = subprocess.run([klt, "drc", *args, "--format", "json"], cwd=REPO,
                          capture_output=True, text=True)
    require(proc.returncode in (0, 3),
            f"klt drc exit {proc.returncode}:\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    return json.loads(proc.stdout)


def native(klt: str, deck: Path, gds: str) -> dict:
    args = ["--engine", "klayout", "--deck-file", str(deck), "--top", TOP,
            "--expect-rule-categories-file", str(EXPECTED),
            "--min-klayout-version", "0.30.12"]
    for name, value in DECK_OPTIONS.items():
        args += ["--deck-var", f"{name}={value}"]
    return drc(klt, [*args, gds])


def plant(src: Path, dst: str) -> None:
    """Add one CO.6a violation to the right of the block: a 0.30 um Metal1
    line end over a 0.22 um contact with 0.04 um overlap (needs 0.06). The
    side overlap is 0.04 too, so CO.6 and CO.6b stay quiet."""
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(src))
    top = layout.cell(TOP)
    x, y = top.bbox().right + 5000, 0
    contact = db.Box(x, y, x + 220, y + 220)
    top.shapes(layout.layer(33, 0)).insert(contact)
    top.shapes(layout.layer(30, 0)).insert(contact.enlarged(70, 70))
    top.shapes(layout.layer(34, 0)).insert(db.Box(x - 40, y - 1000, x + 260, y + 260))
    layout.write(dst)


def origins(gds: Path) -> dict[str, tuple[int, int]]:
    """Block-level origin of each child cell. Native markers are cell-local,
    which is only unambiguous while every child is placed once, unrotated."""
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(gds))
    out = {TOP: (0, 0)}
    for inst in layout.cell(TOP).each_inst():
        t = inst.cplx_trans
        require(not inst.is_regular_array() and inst.cell.name not in out
                and t.angle == 0 and not t.is_mirror() and t.mag == 1
                and inst.cell.child_instances() == 0,
                f"unexpected hierarchy at {inst.cell.name}")
        out[inst.cell.name] = (int(t.disp.x), int(t.disp.y))
    return out


def block_box(marker: dict, origin: dict) -> tuple[int, int, int, int]:
    x, y = origin[marker["cell"]]
    b = marker["bbox"]
    return (b["left"] + x, b["bottom"] + y, b["right"] + x, b["top"] + y)


def per_rule(report: dict, origin: dict) -> dict:
    by_rule = collections.defaultdict(list)
    for marker in report["violations"]:
        by_rule[marker["rule"]].append(marker)
    missing = sorted(set(by_rule) - set(CLASSIFICATION))
    require(not missing, f"unclassified rule(s) fired: {missing}")
    out = {}
    for rule, markers in sorted(by_rule.items()):
        boxes = [block_box(m, origin) for m in markers]
        kind, reason, follow_up = CLASSIFICATION[rule]
        out[rule] = {
            "count": len(markers),
            "class": kind,
            "reason": reason,
            "follow_up": follow_up,
            "cells": dict(sorted(collections.Counter(m["cell"] for m in markers).items())),
            "first_marker_um": [v / 1000 for v in min(boxes)],
            "extent_um": [min(b[0] for b in boxes) / 1000, min(b[1] for b in boxes) / 1000,
                          max(b[2] for b in boxes) / 1000, max(b[3] for b in boxes) / 1000],
        }
    return out


def curated_report(gds_sha256: str, root: Path = CURATED_REPORTS) -> Path:
    """The newest curated adc_block report made from the GDS with this hash."""
    for path in sorted(root.glob("*/adc_block.drc.json"), reverse=True):
        made_from = json.loads(path.read_text()).get("provenance", {}).get("input", {})
        if made_from.get("content_hash") == f"sha256:{gds_sha256}":
            return path
    raise Failure("no curated report was made from this GDS; run layout/drc/run_drc.py first")


def run(klt: str, deck: Path, work: str) -> tuple[dict, dict]:
    gds = REPO / GDS
    report = native(klt, deck, GDS)
    origin = origins(gds)
    rules = per_rule(report, origin)

    curated_path = curated_report(klt_env.sha256(gds))
    curated = json.loads(curated_path.read_text())
    ours = sorted(block_box(m, origin) for m in report["violations"] if m["rule"] == "SB.10")
    theirs = sorted(tuple(m["bbox"][k] for k in ("left", "bottom", "right", "top"))
                    for m in curated["violations"] if m["rule"] == "poly2.enclosing.sab.1")

    planted = os.path.join(work, "planted.gds")
    plant(gds, planted)
    control = native(klt, deck, planted)
    delta = {r: control["rule_counts"].get(r, 0) - report["rule_counts"].get(r, 0)
             for r in set(control["rule_counts"]) | set(report["rule_counts"])}
    delta = {r: n for r, n in delta.items() if n}
    require(delta == {PLANT_RULE: 1}, f"negative control: expected +1 {PLANT_RULE}, got {delta}")
    curated_control = drc(klt, ["--deck", "gf180mcu", planted])
    require(PLANT_RULE in curated_control["coverage"]["unmodeled_rules"]
            and curated_control["rule_counts"] == curated["rule_counts"],
            "negative control: the curated deck's result moved on the planted layout")

    summary = {
        "gds": GDS,
        "gds_sha256": klt_env.sha256(gds),
        "open_pdks": klt_env.resolve_pdk(klt)["version"],
        "klt": report["provenance"]["klt_version"],
        "klt_git_commit": report["provenance"]["klt_git_commit"],
        "klayout": report["provenance"]["klayout_version"],
        "deck_file_hash": report["provenance"]["deck"]["content_hash"],
        "deck_files_sha256": deck_files(deck.parent),
        "deck_options": DECK_OPTIONS,
        "rule_categories": len(report["coverage"]["rule_categories"]),
        "violation_count": report["violation_count"],
        "rules": rules,
        "curated_comparison": {
            "curated_report": str(curated_path.relative_to(REPO)),
            "curated_markers": len(theirs),
            "native_sb10_markers": len(ours),
            "identical_boxes": ours == theirs,
        },
        "negative_control": {
            "planted_rule": PLANT_RULE,
            "native_delta": delta,
            "curated_rule_counts": curated_control["rule_counts"],
        },
    }
    return report, summary


def publishable(report: dict) -> bytes:
    """The klt envelope minus the deck's progress log with host paths
    removed. Gzip with mtime=0 so equal input gives equal bytes."""
    report = dict(report)
    report.pop("deck_output", None)
    text = json.dumps(report, indent=1) + "\n"
    text = text.replace(os.path.expanduser("~"), "$HOME")
    return gzip.compress(text.encode(), 9, mtime=0)


def sb10_verdict(cmp_: dict) -> str:
    if not cmp_["identical_boxes"]:
        return "and the boxes differ."
    if not cmp_["native_sb10_markers"]:
        return "so neither deck reports the comparator resistor finding (#838) on this GDS."
    return ("with identical boxes. The comparator resistor markers (#838) are confirmed, "
            "but they are **not** the only finding.")


def previous_summary() -> dict | None:
    """The newest committed summary before this run, if any."""
    found = sorted(glob.glob(str(REPORTS / "*" / "summary.json")))
    return json.loads(Path(found[-1]).read_text()) if found else None


def against_previous(old: dict | None, s: dict) -> dict | None:
    """Rule-count and location deltas against the previous summary, when it
    was made from a different GDS. A re-run of the same stream compares with
    `--check` instead; this is the before/after a layout change records."""
    if old is None or old["gds_sha256"] == s["gds_sha256"]:
        return None
    out = {"previous_report": old["gds_sha256"][:12], "gds_changed": True, "rules": {}}
    for rule in sorted(set(old["rules"]) | set(s["rules"])):
        a, b = old["rules"].get(rule), s["rules"].get(rule)
        if a == b:
            continue
        out["rules"][rule] = {
            "count": [a["count"] if a else 0, b["count"] if b else 0],
            "cells": [a["cells"] if a else {}, b["cells"] if b else {}],
            "first_marker_um": [a["first_marker_um"] if a else None,
                                b["first_marker_um"] if b else None],
            "extent_um": [a["extent_um"] if a else None, b["extent_um"] if b else None],
        }
    out["violation_count"] = [old["violation_count"], s["violation_count"]]
    out["rule_categories"] = [old["rule_categories"], s["rule_categories"]]
    out["identical_rule_sets"] = set(old["rules"]) == set(s["rules"])
    return out


def comparison_lines(cmp_: dict | None) -> list[str]:
    if cmp_ is None:
        return ["", "## Against the previous record", "",
                "No earlier summary from a different GDS; nothing to compare."]
    lines = [
        "", "## Against the previous record", "",
        f"The previous summary was made from `{cmp_['previous_report']}…`, a different "
        f"GDS. Marker total {cmp_['violation_count'][0]} -> {cmp_['violation_count'][1]}; "
        f"rule categories {cmp_['rule_categories'][0]} -> {cmp_['rule_categories'][1]}; "
        + ("the same rule set fired."
           if cmp_["identical_rule_sets"] else
           "the SET of firing rules changed."),
        "",
    ]
    moved = {r: d for r, d in cmp_["rules"].items()
             if d["count"][0] != d["count"][1] or d["cells"][0] != d["cells"][1]}
    if moved:
        lines += ["| Rule | Count | Cells |", "|---|---|---|"]
        for rule, d in moved.items():
            lines.append(f"| `{rule}` | {d['count'][0]} -> {d['count'][1]} | "
                         f"{d['cells'][0]} -> {d['cells'][1]} |")
        lines.append("")
    else:
        lines += ["Every rule's count and per-cell split are unchanged.", ""]
    shifted = [r for r, d in cmp_["rules"].items()
               if d["first_marker_um"][0] != d["first_marker_um"][1]
               or d["extent_um"][0] != d["extent_um"][1]]
    if shifted:
        lines += ["Rules whose first marker or extent moved with the geometry: "
                  + ", ".join(f"`{r}`" for r in shifted) + ". Per-rule boxes are in "
                  "`summary.json` under `against_previous`.", ""]
    return lines


def record_lines(rec_id: str, s: dict, issue: str | None,
                 previous: dict | None = None) -> list[str]:
    options = " ".join(f"{k}={v}" for k, v in s["deck_options"].items())
    cmp_ = s["curated_comparison"]
    lines = [
        f"# Native-deck DRC record {rec_id}",
        "",
        "Append-only evidence: the PDK's own `gf180mcu.drc` on `adc_block`. "
        "Generated by `layout/drc/native/run_native_drc.py`.",
        "",
        f"- **Overall** — ADJUDICATED: {s['violation_count']} markers in "
        f"{len(s['rules'])} rules, every one classified below. **Not a DRC pass.** "
        "Signoff item 3 is not changed by this record.",
        f"- **Input** — `{s['gds']}`, sha256 `{s['gds_sha256']}`",
        f"- **PDK** — {s['open_pdks']}",
        f"- **klt** — {s['klt']} (`{s['klt_git_commit']}`); **KLayout application** — "
        f"{s['klayout']}",
        f"- **Deck** — `libs.tech/klayout/tech/drc/gf180mcu.drc`, file `{s['deck_file_hash']}`, "
        f"per-file sha256 of the whole deck directory (without `testing/`) in `summary.json`",
        f"- **Deck options** — `{options}`",
        f"- **Coverage assertion** — exactly the {s['rule_categories']} categories in "
        "`expected_rule_categories.txt`",
        f"- **Full report** — `reports/{rec_id}/adc_block.native.drc.json.gz`; "
        f"`summary.json` beside it",
        "",
        "## Firing rules",
        "",
        "Locations are block coordinates in um. Marker counts are physical: each child "
        "cell is placed once.",
        "",
        "| Rule | Count | Class | Cells | First marker (x0, y0, x1, y1) | Extent | Reason | Follow-up |",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for rule, r in s["rules"].items():
        cells = ", ".join(f"{k} {v}" for k, v in r["cells"].items())
        lines.append(
            f"| `{rule}` | {r['count']} | {r['class']} | {cells} | "
            f"{tuple(r['first_marker_um'])} | {tuple(r['extent_um'])} | {r['reason']} | "
            f"{r['follow_up']} |")
    lines += [
        "",
        "No firing rule was classified as a deck artifact.",
        "",
        "## Against the curated deck",
        "",
        f"The curated report (`{cmp_['curated_report']}`) has {cmp_['curated_markers']} "
        f"`poly2.enclosing.sab.1` markers. The native deck reports "
        f"{cmp_['native_sb10_markers']} `SB.10` markers, " + sb10_verdict(cmp_),
        "",
        "## Layout follow-ups",
        "",
        "- #1402 (MOSFET gate end cap and head): moves `comparator.gds` and `adc_block.gds`.",
        "- #1404 (dummy `CAP_MK`): moves `adc_block.gds`.",
        "- #1403 (unit cap area): needs a spec decision first. Do not wait for it.",
        *comparison_lines(previous),
        "",
        "## Negative control",
        "",
        f"One `{PLANT_RULE}` violation (unmodeled by the curated deck) planted in a copy of "
        f"the GDS: native `rule_counts` changed by exactly `{s['negative_control']['native_delta']}`; "
        "the curated deck's counts did not change.",
        "",
        "## Limits",
        "",
        "- Only `adc_block` was run. Other committed GDS files were not.",
        "- A rule reporting 0 means the deck found nothing with these options; antenna and "
        "density results are for the block alone, not a die with seal ring, pads and fill.",
        "",
        "## Reproduce",
        "",
        "```bash",
        "uvx --from klayout-tools==0.10.0 python3 layout/drc/native/run_native_drc.py --check",
        "```",
        "",
        klt_env.timestamp_line(),
        klt_env.author_line(issue),
    ]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="re-run and compare with the newest summary; write nothing")
    klt_env.add_issue_argument(parser)
    args = parser.parse_args()
    klt = shutil.which("klt")
    try:
        require(klt is not None, "no klt on PATH; see this file's docstring")
        pdk = klt_env.resolve_pdk(klt)
        deck = Path(pdk["assets"]["klayout"]) / "tech" / "drc" / "gf180mcu.drc"
        require(deck.is_file(), f"no native deck at {deck}")
        with tempfile.TemporaryDirectory() as work:
            old = None if args.check else previous_summary()
            report, summary = run(klt, deck, work)
        if args.check:
            found = sorted(glob.glob(str(REPORTS / "*" / "summary.json")))
            require(bool(found), "no committed summary to check against")
            old = json.loads(Path(found[-1]).read_text())
            keys = ("gds_sha256", "open_pdks", "deck_files_sha256", "deck_options",
                    "rule_categories", "violation_count", "rules", "curated_comparison")
            drift = [k for k in keys if old[k] != summary[k]]
            require(not drift, f"differs from {found[-1]}: {drift}")
            print(f"OK: matches {found[-1]}")
            return 0
        summary["against_previous"] = against_previous(old, summary)
        rec_id = klt_env.record_id(str(REPO))
        report_dir = Path(klt_env.reserve_record_slot(rec_id, str(REPORTS), str(RECORDS)))
        (report_dir / "adc_block.native.drc.json.gz").write_bytes(publishable(report))
        (report_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        klt_env.write_record_text(str(RECORDS / f"{rec_id}.md"),
                                  record_lines(rec_id, summary, args.issue,
                                               summary["against_previous"]))
        print(f"wrote record {rec_id}: {summary['violation_count']} markers")
        return 0
    except (Failure, klt_env.ToolingError) as exc:
        print(f"run_native_drc: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
