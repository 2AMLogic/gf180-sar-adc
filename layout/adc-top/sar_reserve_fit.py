#!/usr/bin/env python3
"""Reproducible SAR-reserve fit calculation for `adc_block` (issue #1349).

Question (issue #1349, parent #644): the post-fold accounting
(`layout/adc-top/economy/records/20261123-072010-3703e3a.md`) names the
`sar_ctrl` reserve as the next width constraint against the ratified
`< 0.1 mm^2` Area row and estimates that the reserve must shrink to about
110 um wide. Does any reserve width x height -- a reserve-only re-floorplan,
i.e. a `sar_ctrl` re-P&R plus a `gen_adc_top.py` reserve change, nothing in
the analog core -- reach the row, and is such a P&R run worth commissioning?

This script answers it from the committed artifacts rather than by argument:

* **Part A** reproduces the shipped block from the stream: the `ADC_BLOCK`
  bounding box in `layout/adc-top/adc_block.gds` against `area.json`, the
  generator's own in-memory build against the same file, and the routed
  macro's die from `layout/adc-top/sar_ctrl/sar_ctrl.def`.
* **Part B** builds the digital lower bound from the routed DEF and the PDK
  Liberty: the as-built logical cell area, the `filltie` tap cells at the
  15 um pitch the route placed them, the `endcap` cells, the legal row
  geometry, and the utilization the shipped route actually achieved. Fillers
  are whitespace and are not counted. The census is cross-checked against the
  committed P&R response (`utilization_pct`, placed counts).
* **Part C** reads the analog landmarks off `gen_adc_top.py`'s own in-memory
  build and states the generator's two reserve rules: the reserve-width floor
  `max(SAR_RESERVED_W, full_ring.width() // SAR_RESERVED_W_RING_DIVISOR)` and
  the notch-floor clearance check (`floor_clear >= ANALOG_DIGITAL_GAP`).
* **Part D** sweeps candidate reserves. Every reported candidate is rebuilt
  in-memory by the generator itself (module constants overridden and restored,
  the way `area_feasibility.py` overrides `ARRAY_COLS`), so the generator's
  own clearance and strap checks run at each candidate and the assembled
  bounding box -- comparator, analog ring and all -- is measured, not
  inferred. An analytic restatement of the same arithmetic is checked against
  every accepted rebuild and the verdict says whether it matched.

Geometric fit and routability are reported separately. A candidate "fits
hard" only when the script has built a joint assignment of every as-built
logical cell to contiguous free sites between the legal tap and endcap
positions, without overlap, and checked it (`MacroModel.place`, widest cell
first into the smallest span that holds it; `check_placement`). A candidate
is "rejected" only when a necessary condition fails (area, or the packing
bounds of `MacroModel.packing`), which no placement can get round under this
tap pattern. When the bounds pass but the search finds no assignment the
result is "inconclusive", neither a fit nor a rejection. An assignment is a
site-legal witness with no regard to connectivity or wiring. The utilization the shipped route reached on the
shipped 199.985 x 40 um outline is reported as a comparison point only: no
other outline has been routed, so routability is unverified for every other
candidate. No P&R is run here.

Run with the same interpreter `klt` uses (it carries the `klayout.db` module):

    KP="$(dirname "$(readlink -f "$(command -v klt)")")/python"
    "$KP" layout/adc-top/sar_reserve_fit.py
    "$KP" layout/adc-top/sar_reserve_fit.py --json <report.json>

Exit status: 0 when Part A reproduced the committed figures (whatever the
verdict), 2 when it did not -- a measurement that cannot reproduce its own
baseline is not evidence -- and 3 when KLayout or the PDK is not available.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = Path(HERE).resolve().parents[1]
sys.path.insert(0, HERE)  # `gen_adc_top` and `lib` live beside this file
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "layout"))  # `klt_env`, the shared file hasher
sys.path.insert(0, str(REPO_ROOT / "design" / "sar-logic" / "flow"))

from flow_env import CELL_LIBRARY, TAPCELL_PITCH_UM  # noqa: E402
from klt_env import sha256  # noqa: E402  (shared file hasher; import follows the sys.path setup)

BUDGET_UM2 = 100_000.0  # DR-0006 ratified `< 0.1 mm^2` area row
LIB_PREFIX = f"{CELL_LIBRARY}__"
LIBERTY_CORNER = "tt_025C_3v30"
DEF_PATH = REPO_ROOT / "layout" / "adc-top" / "sar_ctrl" / "sar_ctrl.def"
GDS_PATH = REPO_ROOT / "layout" / "adc-top" / "adc_block.gds"
AREA_JSON = REPO_ROOT / "layout" / "adc-top" / "area.json"
PNR_RESPONSE = (
    REPO_ROOT / "design" / "sar-logic" / "flow" / "sar_ctrl" / "reports"
    / "20261208-210523-7c1e260f.mcu7t5v0.pnr_response.json"
)


# --------------------------------------------------------------------------- #
# Part B -- the digital side, pure Python (no KLayout, no PDK import)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class DefCensus:
    """What the routed DEF says about the macro's rows and placed cells."""

    die_w_um: float
    die_h_um: float
    site_name: str
    site_w_um: float
    row_h_um: float
    n_rows: int
    sites_per_row: int
    dbu_per_um: int
    masters: Counter
    tap_rows: dict
    endcap_rows: dict
    n_components: int

    @property
    def row_area_um2(self) -> float:
        return self.n_rows * self.sites_per_row * self.site_w_um * self.row_h_um

    @property
    def n_taps(self) -> int:
        return sum(len(v) for v in self.tap_rows.values())

    @property
    def n_endcaps(self) -> int:
        return sum(len(v) for v in self.endcap_rows.values())


def parse_def(
    text: str,
    *,
    tapcell_master: str = f"{LIB_PREFIX}filltie",
    endcap_master: str = f"{LIB_PREFIX}endcap",
) -> DefCensus:
    """Census a DEF 5.8 file: die, rows, and every COMPONENT by master.

    Statements are split on `;` so a component that carries extra `+`
    properties across lines is one statement. Row height is the ROW-to-ROW
    pitch (the DEF carries no site height), so at least two rows are needed.
    """
    units = re.search(r"UNITS DISTANCE MICRONS (\d+)\s*;", text)
    dbu = int(units.group(1)) if units else 1000
    die = re.search(
        r"DIEAREA\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*;", text
    )
    if not die:
        raise ValueError("DEF has no DIEAREA")
    x0, y0, x1, y1 = (int(v) for v in die.groups())
    rows = [
        (int(m.group(4)), m.group(2), int(m.group(5)), int(m.group(7)))
        for m in re.finditer(
            r"ROW\s+(\S+)\s+(\S+)\s+(-?\d+)\s+(-?\d+)\s+\w+\s+DO\s+(\d+)\s+BY\s+(\d+)\s+STEP\s+(-?\d+)\s+(-?\d+)",
            text,
        )
    ]
    if len(rows) < 2:
        raise ValueError("need at least two ROW records to derive the row height")
    ys = sorted({y for y, *_ in rows})
    names = {name for _, name, _, _ in rows}
    sites = {n for _, _, n, _ in rows}
    steps = {s for _, _, _, s in rows}
    if len(names) != 1 or len(sites) != 1 or len(steps) != 1:
        raise ValueError("rows disagree on site, count or step")
    masters: Counter = Counter()
    taps: dict[float, list[float]] = {}
    ends: dict[float, list[float]] = {}
    total = 0
    if "COMPONENTS" in text:
        body = text[text.index("COMPONENTS") : text.index("END COMPONENTS")]
        for stmt in body.split(";")[1:]:
            m = re.match(
                r"-\s+(\S+)\s+(\S+)\s+\+\s+(?:SOURCE\s+\S+\s+\+\s+)?(?:PLACED|FIXED)\s+"
                r"\(\s*(-?\d+)\s+(-?\d+)\s*\)",
                stmt.replace("\n", " ").strip(),
            )
            if not m:
                continue
            total += 1
            master, x, y = m.group(2), int(m.group(3)) / dbu, int(m.group(4)) / dbu
            masters[master] += 1
            if master == tapcell_master:
                taps.setdefault(y, []).append(x)
            elif master == endcap_master:
                ends.setdefault(y, []).append(x)
    return DefCensus(
        die_w_um=(x1 - x0) / dbu,
        die_h_um=(y1 - y0) / dbu,
        site_name=names.pop(),
        site_w_um=steps.pop() / dbu,
        row_h_um=(ys[1] - ys[0]) / dbu,
        n_rows=len(rows),
        sites_per_row=sites.pop(),
        dbu_per_um=dbu,
        masters=masters,
        tap_rows={y: sorted(xs) for y, xs in sorted(taps.items())},
        endcap_rows={y: sorted(xs) for y, xs in sorted(ends.items())},
        n_components=total,
    )


def parse_liberty_areas(text: str, prefix: str = LIB_PREFIX) -> dict[str, float]:
    """`area` of every `cell` in a Liberty file, keyed by name without `prefix`.

    A cell is bracketed by brace depth, so a `cell (...)` token inside a
    timing group cannot start a cell, and its `area` is read inside its own
    braces only.
    """
    areas: dict[str, float] = {}
    for m in re.finditer(r"(?m)^\s*cell\s*\(\s*\"?([\w]+)\"?\s*\)\s*\{", text):
        depth, j, n = 1, m.end(), len(text)
        while depth and j < n:
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        a = re.search(r"(?m)^\s*area\s*:\s*([\d.]+)\s*;", text[m.end() : j])
        if a:
            name = m.group(1)
            areas[name[len(prefix) :] if name.startswith(prefix) else name] = float(a.group(1))
    return areas


@dataclass(frozen=True)
class Fit:
    """The macro's fit in one ring-exclusive core box."""

    w_um: float
    h_um: float
    n_rows: int
    n_sites: int
    row_area_um2: float
    tap_count: int
    endcap_count: int
    required_um2: float
    utilization: float
    fits_hard: bool
    at_shipped_utilization: bool
    widest_slots: int
    widest_needed: int
    packs: bool
    status: str  # "placed", "rejected" (proved) or "inconclusive" (search failed)


@dataclass(frozen=True)
class MacroModel:
    """The `sar_ctrl` macro's placed-cell lower bound on a site grid.

    `logical_um2` is the as-built logical cell area read from the routed DEF
    against the Liberty; `tap_um2` and `endcap_um2` are one cell each.
    `shipped_utilization` is what the shipped route achieved on the shipped
    199.985 x 40 um outline. It is a comparison point only: no other outline
    has been routed, so a candidate at or under it is not thereby shown
    routable.

    `logical_widths` is the as-built logical cells' width in sites as
    `(sites, count)` pairs. Legal tap and endcap positions cut each row into
    free spans. `fits_hard` needs a checked assignment of every logical cell
    to those spans (`place`); the area and `packing` bounds are necessary
    conditions only, used to prove a rejection.
    """

    site_w_um: float
    row_h_um: float
    logical_um2: float
    tap_um2: float
    endcap_um2: float
    tap_pitch_sites: int
    shipped_utilization: float
    logical_instances: int
    logical_widths: tuple = ()
    tap_sites: int = 2
    endcap_sites: int = 2

    @property
    def site_um2(self) -> float:
        return self.site_w_um * self.row_h_um

    @classmethod
    def from_census(
        cls, census: DefCensus, areas: dict[str, float], *, tap_pitch_um: float = TAPCELL_PITCH_UM
    ) -> MacroModel:
        """Build the model from a DEF census and Liberty areas.

        The tap pitch is `tapcell -distance` floored onto the site grid, the
        way OpenROAD snaps it: 15 um on a 0.56 um site is 26 sites. The model
        is checked against the census it was built from -- its tap count, row
        count and site count must reproduce the DEF's own -- so a pattern that
        does not describe the shipped route cannot be carried into a sweep.
        """

        def short(master: str) -> str:
            return master[len(LIB_PREFIX) :] if master.startswith(LIB_PREFIX) else master

        missing = sorted(short(m) for m in census.masters if short(m) not in areas)
        if missing:
            raise KeyError(f"Liberty lacks area for {missing}")
        logical = n_logical = 0
        widths: Counter = Counter()
        for master, n in census.masters.items():
            if not (short(master) == "filltie" or short(master) == "endcap" or short(master).startswith("fill_")):
                logical += n * areas[short(master)]
                n_logical += n
                w_sites = areas[short(master)] / (census.site_w_um * census.row_h_um)
                if abs(w_sites - round(w_sites)) > 1e-6:
                    raise ValueError(f"{short(master)} area is not a whole number of sites")
                widths[round(w_sites)] += n
        n_taps, n_ends = census.n_taps, census.n_endcaps
        if n_taps == 0 or n_ends == 0:
            raise ValueError("the DEF places no tap or endcap cells")
        tap_um2 = sum(n * areas["filltie"] for m, n in census.masters.items() if short(m) == "filltie") / n_taps
        end_um2 = sum(n * areas["endcap"] for m, n in census.masters.items() if short(m) == "endcap") / n_ends
        for name, per_cell in (("tap", tap_um2), ("endcap", end_um2)):
            sites = per_cell / (census.site_w_um * census.row_h_um)
            if abs(sites - round(sites)) > 1e-6:
                raise ValueError(f"{name} cell area {per_cell} is not a whole number of sites")
        model = cls(
            site_w_um=census.site_w_um,
            row_h_um=census.row_h_um,
            logical_um2=logical,
            tap_um2=tap_um2,
            endcap_um2=end_um2,
            tap_pitch_sites=max(1, math.floor(tap_pitch_um / census.site_w_um)),
            shipped_utilization=(logical + n_taps * tap_um2 + n_ends * end_um2) / census.row_area_um2,
            logical_instances=n_logical,
            logical_widths=tuple(sorted(widths.items())),
            tap_sites=round(tap_um2 / (census.site_w_um * census.row_h_um)),
            endcap_sites=round(end_um2 / (census.site_w_um * census.row_h_um)),
        )
        shipped = model.evaluate(census.die_w_um, census.die_h_um)
        if (shipped.tap_count, shipped.n_rows, shipped.n_sites) != (n_taps, census.n_rows, census.sites_per_row):
            raise ValueError(
                f"model reads {shipped.tap_count} taps on {shipped.n_rows} rows x {shipped.n_sites} sites; "
                f"the DEF placed {n_taps} on {census.n_rows} x {census.sites_per_row}"
            )
        placed = [
            [round(x / census.site_w_um) for x in census.tap_rows.get(y, [])] for y in sorted(census.tap_rows)
        ]
        if placed != model.tap_starts(census.sites_per_row, census.n_rows):
            raise ValueError("the model's tap positions are not the DEF's")
        return model

    def tap_starts(self, n_sites: int, n_rows: int) -> list[list[int]]:
        """Start site of every tap `tapcell -distance` places, per row.

        The pattern the shipped route placed, which is OpenROAD's default tap
        rule: the first and last row carry a tap every `p` sites from site
        `p`; every interior row carries one every `2p`, adjacent rows offset
        by `p` so that a pair of rows still covers every `p`. `p` is the
        15 um reach floored to the site grid. A tap that would overlap an
        endcap or leave the row is not placed. `from_census` reproduces the
        shipped die's positions exactly; at other sizes the pattern is
        extrapolated, not re-measured.
        """
        p = self.tap_pitch_sites
        lo, hi = self.endcap_sites, n_sites - self.endcap_sites - self.tap_sites
        rows = []
        for i in range(n_rows):
            if i in (0, n_rows - 1):
                first, step = p, p
            elif i % 2 == 1:
                first, step = 2 * p, 2 * p
            else:
                first, step = p, 2 * p
            rows.append([s for s in range(first, n_sites, step) if lo <= s <= hi])
        return rows

    def tap_count(self, n_sites: int, n_rows: int) -> int:
        return sum(len(r) for r in self.tap_starts(n_sites, n_rows))

    def free_spans(self, n_sites: int, n_rows: int) -> list[list[int]]:
        """Contiguous free sites between the fixed cells of each row."""
        out = []
        for taps in self.tap_starts(n_sites, n_rows):
            spans, cursor = [], self.endcap_sites
            for s in taps:
                spans.append(s - cursor)
                cursor = s + self.tap_sites
            spans.append(n_sites - self.endcap_sites - cursor)
            out.append([w for w in spans if w > 0])
        return out

    def packing(self, n_sites: int, n_rows: int) -> tuple[bool, int, int]:
        """`(packs, slots, needed)`: the necessary packing bounds.

        For every distinct cell width `w`, the cells at least `w` sites wide
        can only use spans at least `w` wide: their count must not exceed
        `sum(floor(span / w))`, and their total width must not exceed the
        total of those spans. `packs` is whether both hold for every `w`;
        passing them does not show that the cells can be placed together.
        `slots` and `needed` are the counts for the widest class (the
        flip-flops here), the usual binding one.
        """
        spans = [s for row in self.free_spans(n_sites, n_rows) for s in row]
        if not self.logical_widths:
            return True, 0, 0
        packs = True
        for w, _ in self.logical_widths:
            wide = [(ww, n) for ww, n in self.logical_widths if ww >= w]
            if sum(n for _, n in wide) > sum(s // w for s in spans):
                packs = False
            if sum(ww * n for ww, n in wide) > sum(s for s in spans if s >= w):
                packs = False
        wmax = max(w for w, _ in self.logical_widths)
        slots = sum(s // wmax for s in spans)
        needed = sum(n for ww, n in self.logical_widths if ww == wmax)
        return packs, slots, needed

    def place(self, n_sites: int, n_rows: int) -> list[tuple[int, int, int]] | None:
        """A joint assignment `[(row, start_site, width), ...]`, or `None`.

        Widest cell first, each into the smallest remaining span that holds
        it (lowest row and site on a tie), so the result is deterministic. It
        is a heuristic: `None` means only that this search found nothing, not
        that no assignment exists.
        """
        free = []  # [remaining sites, row, next free site]
        for row, taps in enumerate(self.tap_starts(n_sites, n_rows)):
            cursor = self.endcap_sites
            for s in [*taps, n_sites - self.endcap_sites]:
                if s > cursor:
                    free.append([s - cursor, row, cursor])
                cursor = s + self.tap_sites
        placed = []
        for width, count in sorted(self.logical_widths, reverse=True):
            for _ in range(count):
                span = min((f for f in free if f[0] >= width), default=None)
                if span is None:
                    return None
                placed.append((span[1], span[2], width))
                span[0] -= width
                span[2] += width
        return placed

    def check_placement(self, n_sites: int, n_rows: int, placed: list) -> None:
        """Raise unless `placed` holds every logical cell, legally and once.

        Independent of `place`'s bookkeeping: each row's cells, taps and
        endcaps are laid out as intervals, which must stay inside the row and
        not overlap.
        """
        want = Counter({w: n for w, n in self.logical_widths if n})
        if Counter(w for _, _, w in placed) != want:
            raise ValueError("the placement does not hold the model's cells")
        if any(not 0 <= row < n_rows for row, _, _ in placed):
            raise ValueError("a cell is placed outside the rows")
        for row, taps in enumerate(self.tap_starts(n_sites, n_rows)):
            fixed = [(0, self.endcap_sites), (n_sites - self.endcap_sites, self.endcap_sites)]
            fixed += [(s, self.tap_sites) for s in taps]
            end = 0
            for start, width in sorted(fixed + [(s, w) for r, s, w in placed if r == row]):
                if start < end or start + width > n_sites:
                    raise ValueError(f"overlap or overrun in row {row} at site {start}")
                end = start + width

    def inconclusive_below(self, fit: Fit, utilization_cap: float) -> list[int]:
        """Site counts narrower than `fit`, on its rows and at or under the
        cap, that are neither placed nor proved not to fit."""
        out = []
        for n in range(1, fit.n_sites):
            f = self.evaluate(n * self.site_w_um, fit.n_rows * self.row_h_um)
            if f.status == "inconclusive" and self.within(f.utilization, utilization_cap):
                out.append(n)
        return out

    def within(self, utilization: float, cap: float) -> bool:
        """One tolerance for every "at or under the cap" test, so a die that
        sits exactly on a cap (`min_width`'s result, the shipped die at its
        own shipped utilization) is never pushed one site further by
        float noise."""
        return utilization <= cap + 1e-12

    def evaluate(self, w_um: float, h_um: float) -> Fit:
        """The fit in a `w_um x h_um` ring-exclusive core box."""
        n_rows = math.floor(h_um / self.row_h_um + 1e-9)
        n_sites = math.floor(w_um / self.site_w_um + 1e-9)
        row_area = n_rows * n_sites * self.site_um2
        taps = self.tap_count(n_sites, n_rows)
        ends = 2 * n_rows
        required = self.logical_um2 + taps * self.tap_um2 + ends * self.endcap_um2
        util = required / row_area if row_area > 0 else math.inf
        packs, slots, needed = self.packing(n_sites, n_rows)
        placed = None
        if self.within(util, 1.0) and packs:
            placed = self.place(n_sites, n_rows)
            if placed is None:
                status = "inconclusive"
            else:
                self.check_placement(n_sites, n_rows, placed)
                status = "placed"
        else:
            status = "rejected"
        return Fit(
            w_um=w_um,
            h_um=h_um,
            n_rows=n_rows,
            n_sites=n_sites,
            row_area_um2=row_area,
            tap_count=taps,
            endcap_count=ends,
            required_um2=required,
            utilization=util,
            fits_hard=status == "placed",
            at_shipped_utilization=status == "placed" and self.within(util, self.shipped_utilization),
            widest_slots=slots,
            widest_needed=needed,
            packs=packs,
            status=status,
        )

    def min_width(self, n_rows: int, utilization_cap: float) -> Fit:
        """The narrowest whole-site core on `n_rows` rows at or under the cap
        with a checked placement. Narrower widths are either rejected or
        inconclusive; `inconclusive_below` lists the latter."""
        h = n_rows * self.row_h_um
        fit = self.evaluate(self.site_w_um, h)
        n = 1
        while not (self.within(fit.utilization, utilization_cap) and fit.fits_hard):
            n += 1
            if n > 100_000:
                raise ValueError("no width satisfies the cap")
            fit = self.evaluate(n * self.site_w_um, h)
        return fit


# --------------------------------------------------------------------------- #
# Parts C and D -- the analog side
# --------------------------------------------------------------------------- #


@dataclass
class AnalogLandmarks:
    """The reserve's fixed surroundings, in um, read off the generator's build.

    Every field is measured on the shipped build (`Generator.landmarks`); the
    rules below restate the generator's own arithmetic so a candidate can be
    screened before it is rebuilt. `Generator.build` is the measurement; a
    mismatch between the two is a bug in this model, not in the generator.
    """

    core_top: float
    core_right: float
    notch_left: float
    notch_bottom: float
    notch_w: float
    digital_left: float
    block_left: float
    block_bottom: float
    block_top: float
    analog_right: float
    ring_w: float
    clearance: float
    gap: float
    right_margin: float
    floor_w: float
    floor_rule: str
    shipped_w: float
    shipped_h: float
    shipped_block_w: float
    shipped_block_h: float
    shipped_block_area_um2: float
    shipped_sar_logic_reserved_um2: float
    full_ring_w: float

    @property
    def clamp_w(self) -> float:
        """The narrowest reserve that still sets the block's right edge."""
        return round(self.analog_right - self.right_margin - self.ring_w - self.digital_left, 9)

    @property
    def max_h(self) -> float:
        """The tallest reserve the notch-floor clearance check admits."""
        return round(self.core_top - self.notch_bottom - self.ring_w - self.gap, 9)

    @property
    def wall_clear(self) -> float:
        """Isolation between the analog ring's notch wall and the reserve box."""
        return round(self.digital_left - self.notch_left - self.ring_w, 9)

    @property
    def analog_block_w(self) -> float:
        """The block's width once the reserve no longer overhangs the ring."""
        return round(self.analog_right - self.block_left, 9)

    def floor_clear(self, h_um: float) -> float:
        """The generator's `floor_clear` for a reserve `h_um` tall."""
        return round(self.core_top - h_um - (self.notch_bottom + self.ring_w), 9)

    def below_floor(self, w_um: float) -> bool:
        return w_um < self.floor_w - 1e-9

    def block_bbox(self, w_um: float) -> tuple[float, float, float, float]:
        """`(left, bottom, right, top)` of the assembled block for a reserve.

        The reserve sits in the notch flush with the analog ring's top, so it
        never changes the block's height; it widens the block only while its
        own ring overhangs the analog ring's right edge.
        """
        right = max(round(self.digital_left + w_um + self.ring_w + self.right_margin, 9), self.analog_right)
        return (self.block_left, self.block_bottom, right, self.block_top)

    def block_area_um2(self, w_um: float) -> float:
        left, bottom, right, top = self.block_bbox(w_um)
        return (right - left) * (top - bottom)


def _load_generator():
    """Import the LAYOUT `gen_adc_top.py` by path under a distinct name.

    Two files in this repo are called `gen_adc_top.py` -- this one and the
    design-side netlist generator under `design/adc-top/`, which some tests
    load as `sys.modules["gen_adc_top"]`. Loading by path under a private
    name (the way `test_layout_centroid_tiling.py` does) keeps a shared
    process from handing this script the wrong one. The module is registered
    in `sys.modules` before it executes, and its argv parsing is kept inert
    (`area_feasibility.py`).
    """
    import importlib.util  # noqa: PLC0415

    name = "_sar_reserve_fit_gen_adc_top"
    saved, sys.argv = sys.argv, [sys.argv[0]]
    try:
        spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "gen_adc_top.py"))
        g = importlib.util.module_from_spec(spec)
        sys.modules[name] = g
        spec.loader.exec_module(g)
        import lib.geometry as geo  # noqa: E401, PLC0415
        import lib.netlist as nl  # noqa: E401, PLC0415
    finally:
        sys.argv = saved
    return g, geo, nl


def _install_spies(geo) -> None:
    """Wrap the two ring-drawing calls so the generator's own `core`, `notch`
    and `digital_box` are captured as it computes them. The capture dict lives
    on the geometry module so every `Generator` can point it at its own dict;
    installed once per process."""
    if getattr(geo, "_sar_reserve_fit_spies", False):
        return
    orig_notched, orig_plain = geo.draw_notched_guard_ring, geo.draw_guard_ring
    kdb = geo.kdb

    def spy_notched(cell, layers, box, notch, width=1200, label_net=None):
        cap = geo._sar_reserve_fit_captured
        cap["core"] = kdb.Box(box)
        cap["notch"] = kdb.Box(notch)
        cap["analog_ring"] = kdb.Box(orig_notched(cell, layers, box, notch, width, label_net))
        return cap["analog_ring"]

    def spy_plain(cell, layers, box, width=1200, label_net=None):
        outer = orig_plain(cell, layers, box, width, label_net)
        cap = geo._sar_reserve_fit_captured
        if "digital_box" not in cap:
            cap["digital_box"] = kdb.Box(box)
            cap["digital_ring"] = kdb.Box(outer)
        return outer

    geo.draw_notched_guard_ring = spy_notched
    geo.draw_guard_ring = spy_plain
    geo._sar_reserve_fit_captured = {}
    geo._sar_reserve_fit_spies = True


class Generator:
    """`gen_adc_top.build` driven in-memory at the shipped or a candidate reserve.

    Module constants are overridden per candidate and restored after every
    build, the way `area_feasibility.py` overrides `ARRAY_COLS`.
    """

    def __init__(self) -> None:
        self.g, self.geo, self.nl = _load_generator()
        _install_spies(self.geo)
        self.um = self.geo.DBU_UM
        self.ring_w = self.g.GUARD_RING_W * self.um
        self.gap = self.g.ANALOG_DIGITAL_GAP * self.um
        design = self.nl.design_dir(self.g.HERE)
        self.subckts = self.nl.parse(os.path.join(design, "adc-top", "adc_top.spice"))
        self.g.block_subckt(self.subckts)
        self.comparator = self.nl.parse(os.path.join(design, "comparator", "comparator.spice"))
        self.saved = (
            self.g.SAR_RESERVED_W,
            self.g.SAR_RESERVED_H,
            self.g.SAR_RESERVED_W_RING_DIVISOR,
        )
        self.captured: dict = {}
        self.geo._sar_reserve_fit_captured = self.captured

    def _restore(self) -> None:
        self.g.SAR_RESERVED_W, self.g.SAR_RESERVED_H, self.g.SAR_RESERVED_W_RING_DIVISOR = self.saved

    def build(self, w_um: float | None = None, h_um: float | None = None) -> dict:
        """Build `ADC_BLOCK`; `w_um=None` keeps the shipped reserve constants.

        With a candidate width the reserve-width floor is lowered -- the ring
        divisor is made huge so only `SAR_RESERVED_W` binds -- which is a
        no-op for any candidate at or above the shipped floor. Returns the
        block bbox, the generator's tally and the captured landmarks; a
        candidate the generator refuses raises its own exception.
        """
        g = self.g
        try:
            if w_um is None:
                self._restore()
            else:
                g.SAR_RESERVED_W_RING_DIVISOR = 10**9
                g.SAR_RESERVED_W = int(round(w_um / self.um))
                g.SAR_RESERVED_H = int(round(
                    ((h_um if h_um is not None else self.saved[1] * self.um)) / self.um
                ))
            self.captured.clear()
            layout, info = g.build(self.subckts, self.comparator, cell_name=g.BLOCK_CELL_NAME)
        finally:
            self._restore()
        box = layout.cell(g.BLOCK_CELL_NAME).bbox()
        c = self.captured
        um = self.um
        return {
            "block_bbox_um": [v * um for v in (box.left, box.bottom, box.right, box.top)],
            "block_area_um2": info["areas"]["block_total"],
            "sar_logic_reserved_um2": info["areas"]["sar_logic_reserved"],
            "digital_box_um": [v * um for v in (c["digital_box"].left, c["digital_box"].bottom,
                                                c["digital_box"].right, c["digital_box"].top)],
            "digital_ring_right_um": c["digital_ring"].right * um,
            "floor_clear_um": (c["digital_box"].bottom - (c["notch"].bottom + g.GUARD_RING_W)) * um,
        }

    def landmarks(self) -> AnalogLandmarks:
        """Shipped-build landmarks plus the generator's reserve-width floor."""
        g = self.g
        um = self.um
        result = self.build()
        c = self.captured
        core, notch, digital, ring = c["core"], c["notch"], c["digital_box"], c["digital_ring"]
        bl, bb, br, bt = result["block_bbox_um"]
        full_ring_w = (core.width() + 2 * g.GUARD_RING_W) * um
        floor_w = g.geo.snap(
            max(g.SAR_RESERVED_W, (core.width() + 2 * g.GUARD_RING_W) // g.SAR_RESERVED_W_RING_DIVISOR)
        ) * um
        right_margin = br - ring.right * um
        return AnalogLandmarks(
            core_top=core.top * um,
            core_right=core.right * um,
            notch_left=notch.left * um,
            notch_bottom=notch.bottom * um,
            notch_w=notch.width() * um,
            digital_left=digital.left * um,
            block_left=bl,
            block_bottom=bb,
            block_top=bt,
            analog_right=round(c["analog_ring"].right * um + right_margin, 9),
            ring_w=self.ring_w,
            clearance=g.GUARD_CLEARANCE * um,
            gap=self.gap,
            right_margin=round(right_margin, 9),
            floor_w=floor_w,
            floor_rule=f"max(SAR_RESERVED_W={g.SAR_RESERVED_W * um:.3f}, full_ring {full_ring_w:.3f} "
                       f"// {g.SAR_RESERVED_W_RING_DIVISOR}) snapped to {g.geo.GRID_NM} nm",
            shipped_w=digital.width() * um,
            shipped_h=digital.height() * um,
            shipped_block_w=br - bl,
            shipped_block_h=bt - bb,
            shipped_block_area_um2=result["block_area_um2"],
            shipped_sar_logic_reserved_um2=result["sar_logic_reserved_um2"],
            full_ring_w=full_ring_w,
        )


def measure_stream_bbox(gds_path: Path, top: str) -> tuple[float, float, float, float]:
    """`(left, bottom, right, top)` in um of `top` in a GDS, via klayout.db."""
    import klayout.db as kdb  # noqa: PLC0415

    layout = kdb.Layout()
    layout.read(str(gds_path))
    cell = layout.cell(top)
    if cell is None:
        raise ValueError(f"{gds_path} has no cell {top}")
    b = cell.bbox()
    return tuple(v * layout.dbu for v in (b.left, b.bottom, b.right, b.top))


def toolchain_provenance(repo_root: Path) -> dict:
    """`klt --version` when `klt` is on `$PATH` (this script runs under its
    interpreter) and the git HEAD the inputs were read at."""
    prov: dict = {"git_head": None, "klt": None}
    try:
        head = subprocess.run(["git", "-C", str(repo_root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=30, check=True)
        prov["git_head"] = head.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    klt = shutil.which("klt")
    if klt:
        try:
            ver = subprocess.run([klt, "--version"], capture_output=True, text=True, timeout=60, check=True)
            prov["klt"] = (ver.stdout or ver.stderr).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return prov


def resolve_liberty(explicit: Path | None) -> tuple[Path, dict]:
    """The `mcu7t5v0` TT Liberty: `explicit`, else the PDK's via the sim harness."""
    if explicit is not None:
        return explicit, {"source": "explicit"}
    from sim.harness.pdk import find_pdk  # noqa: PLC0415

    pdk = find_pdk()
    lib = Path(pdk.path) / "libs.ref" / CELL_LIBRARY / "lib" / f"{CELL_LIBRARY}__{LIBERTY_CORNER}.lib"
    return lib, {"path": str(pdk.path), "source": pdk.source}


def _jsonable(obj):
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _jsonable(v) for k, v in vars(obj).items()}
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    return obj


def _candidate(gen: Generator, lm: AnalogLandmarks, model: MacroModel, fit: Fit, note: str) -> dict:
    """Rebuild the block at `fit`'s reserve and compare with the analytic model."""
    try:
        built = gen.build(fit.w_um, fit.h_um)
        accepted, error = True, None
    except Exception as exc:  # noqa: BLE001 - the generator's refusal is a result
        built, accepted, error = None, False, f"{type(exc).__name__}: {exc}"
    left, bottom, right, top = lm.block_bbox(fit.w_um)
    analytic = (right - left) * (top - bottom)
    measured = built["block_area_um2"] if built else None
    return {
        "note": note,
        "fit": _jsonable(fit),
        "below_floor": lm.below_floor(fit.w_um),
        "floor_clear_um": lm.floor_clear(fit.h_um),
        "fits_notch": lm.floor_clear(fit.h_um) >= lm.gap - 1e-9,
        "generator_accepted": accepted,
        "generator_error": error,
        "generator": built,
        "block_w_um": (right - left) if built else None,
        "block_h_um": (top - bottom) if built else None,
        "block_area_um2": measured,
        "pct_of_row": (100 * measured / BUDGET_UM2) if built else None,
        "analytic_block_area_um2": analytic,
        "analytic_matches_rebuild": built is not None and abs(analytic - measured) < 1e-6,
        "measured_floor_clear_um": built["floor_clear_um"] if built else None,
    }


def _row_text(row: dict, cap: str = "") -> str:
    f = row["fit"]
    flag = (
        "fits, <= shipped" if f["at_shipped_utilization"]
        else "fits, > shipped" if f["fits_hard"]
        else "inconclusive" if f["status"] == "inconclusive"
        else "no fit: packing" if f["required_um2"] <= f["row_area_um2"]
        else "no fit: area"
    )
    if row["generator_accepted"]:
        blk = (f"{row['block_w_um']:8.3f} x {row['block_h_um']:6.3f} | {row['block_area_um2']:10.3f} | "
               f"{row['pct_of_row']:5.1f} %")
    else:
        blk = f"{'refused':>8}          | {'-':>10} | {'-':>5}  "
    return (f"  {f['w_um']:8.3f} x {f['h_um']:6.3f} | {f['n_rows']:2d} x {f['n_sites']:3d} | "
            f"{f['row_area_um2']:8.1f} | {f['tap_count']:3d} | {f['required_um2']:8.1f} | "
            f"{f['widest_slots']:3d}/{f['widest_needed']:<3d} | "
            f"{100 * f['utilization']:6.2f} % | {flag:17s} | {blk} | {'yes' if row['below_floor'] else 'no':>3s}  {cap}")


HEADER = (
    f"  {'reserve W x H':>15} | {'rowsxsites':>10} | {'row um2':>8} | {'tap':>3} | {'cells':>8} | "
    f"{'ff slots':>7} | {'util':>7} | {'digital fit':17s} | {'block W x H (um)':>17} | {'area um2':>10} | % row | floor"
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--def", dest="def_path", type=Path, default=DEF_PATH)
    parser.add_argument("--gds", dest="gds_path", type=Path, default=GDS_PATH)
    parser.add_argument("--area-json", type=Path, default=AREA_JSON)
    parser.add_argument("--pnr-response", type=Path, default=PNR_RESPONSE)
    parser.add_argument("--liberty", type=Path, default=None,
                        help=f"Liberty for cell areas (default: the PDK's {LIBERTY_CORNER})")
    parser.add_argument("--synth-logical-area-um2", type=float, default=None,
                        help="also state the best candidate's utilization at this logical cell area "
                             "(e.g. the synthesis record's pre-route figure)")
    parser.add_argument("--json", type=Path, default=None, help="write the full report here")
    args = parser.parse_args()

    try:
        import klayout  # noqa: F401, PLC0415
        import klayout.db  # noqa: F401, PLC0415
    except ImportError:
        print("needs the klayout.db module: run with klt's interpreter (module docstring)",
              file=sys.stderr)
        return 3
    try:
        liberty, pdk_source = resolve_liberty(args.liberty)
    except Exception as exc:  # noqa: BLE001 - reported, the PDK is not installed everywhere
        print(f"no PDK found for the Liberty ({type(exc).__name__}: {exc}); pass --liberty",
              file=sys.stderr)
        return 3

    def rel(p: Path) -> str:
        try:
            return str(p.resolve().relative_to(REPO_ROOT))
        except ValueError:
            return str(p)

    report: dict = {
        "schema": "gf180-sar-adc.sar_reserve_fit/1",
        "issue": 1349,
        "budget_um2": BUDGET_UM2,
        "toolchain": {
            "python": platform.python_version(),
            "klayout": getattr(klayout, "__version__", "unknown"),
            "platform": platform.platform(),
            **toolchain_provenance(REPO_ROOT),
        },
        "inputs": {
            "def": {"path": rel(args.def_path), "sha256": sha256(args.def_path)},
            "gds": {"path": rel(args.gds_path), "sha256": sha256(args.gds_path)},
            "area_json": {"path": rel(args.area_json), "sha256": sha256(args.area_json)},
            "liberty": {"path": rel(liberty), "sha256": sha256(liberty)},
            "pnr_response": {"path": rel(args.pnr_response), "sha256": sha256(args.pnr_response)},
            "pdk": pdk_source,
        },
    }

    # -- Part A -------------------------------------------------------------- #
    print("Part A -- the shipped block, reproduced from the committed stream")
    area = json.loads(args.area_json.read_text())
    response = json.loads(args.pnr_response.read_text())
    sl, sb, sr, st = measure_stream_bbox(args.gds_path, "ADC_BLOCK")
    stream_w, stream_h = sr - sl, st - sb
    area_w, area_h = area["dimensions_um"]["block"]
    area_total = area["areas_um2"]["block_total"]
    stream_ok = (
        abs(stream_w - area_w) < 1e-6 and abs(stream_h - area_h) < 1e-6
        and abs(stream_w * stream_h - area_total) < 1e-6
    )
    print(f"  ADC_BLOCK in {rel(args.gds_path)}: {stream_w:.3f} x {stream_h:.3f} um = "
          f"{stream_w * stream_h:.3f} um^2; area.json {area_w:.3f} x {area_h:.3f} = {area_total:.3f} "
          f"{'-- reproduced' if stream_ok else '-- MISMATCH'}")
    gen = Generator()
    shipped = gen.build()
    gw = shipped["block_bbox_um"][2] - shipped["block_bbox_um"][0]
    gh = shipped["block_bbox_um"][3] - shipped["block_bbox_um"][1]
    gen_ok = (
        abs(shipped["block_area_um2"] - area_total) < 1e-6
        and abs(shipped["sar_logic_reserved_um2"] - area["areas_um2"]["sar_logic_reserved"]) < 1e-6
    )
    print(f"  gen_adc_top in-memory build: {gw:.3f} x {gh:.3f} um, sar_logic_reserved "
          f"{shipped['sar_logic_reserved_um2']:.3f} um^2 "
          f"{'-- matches area.json' if gen_ok else '-- MISMATCH'}")
    dw, dh = shipped["digital_box_um"][2] - shipped["digital_box_um"][0], shipped["digital_box_um"][3] - shipped["digital_box_um"][1]
    print(f"  reserve core box: {dw:.3f} x {dh:.3f} um (ring-exclusive; the P&R die)")
    report["part_a"] = {
        "stream_bbox_um": [sl, sb, sr, st],
        "stream_w_um": stream_w,
        "stream_h_um": stream_h,
        "stream_area_um2": stream_w * stream_h,
        "area_json_block": [area_w, area_h, area_total],
        "reproduced": stream_ok and gen_ok,
        "generator_build": shipped,
    }
    if not (stream_ok and gen_ok):
        print("Part A did not reproduce the committed figures; not continuing.", file=sys.stderr)
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2, default=str) + "\n")
        return 2

    # -- Part B -------------------------------------------------------------- #
    print("\nPart B -- the routed macro's placed cells (DEF + Liberty): the digital lower bound")
    census = parse_def(
        args.def_path.read_text(),
        tapcell_master=response["power"]["tapcell_master"],
        endcap_master=response["power"]["endcap_master"],
    )
    areas = parse_liberty_areas(liberty.read_text())
    tap_pitch = response["power"]["tapcell_distance_um"]
    model = MacroModel.from_census(census, areas, tap_pitch_um=tap_pitch)
    shipped_fit = model.evaluate(census.die_w_um, census.die_h_um)
    placed = response["power"]["placed"]
    cross = {
        "utilization_pct": [round(100 * shipped_fit.utilization, 4), response["utilization_pct"]],
        "core_area_um2": [round(census.row_area_um2, 2), response["core_area_um2"]],
        "components": [census.n_components, placed["components"]],
        "tapcells": [census.n_taps, placed["tapcells"]],
        "endcaps": [census.n_endcaps, placed["endcaps"]],
    }
    cross_ok = all(a == b for a, b in cross.values())
    edge = min(census.tap_rows)
    interior = sorted({len(v) for y, v in census.tap_rows.items() if y not in (edge, max(census.tap_rows))})
    print(f"  die {census.die_w_um:.3f} x {census.die_h_um:.3f} um; site {census.site_w_um:.2f} x "
          f"{census.row_h_um:.2f} um ({census.site_name}); {census.n_rows} rows x {census.sites_per_row} sites "
          f"= {census.row_area_um2:.2f} um^2 of rows")
    print(f"  {census.n_components} components: {model.logical_instances} logical = {model.logical_um2:.4f} um^2; "
          f"{census.n_taps} filltie x {model.tap_um2:.4f} = {census.n_taps * model.tap_um2:.4f}; "
          f"{census.n_endcaps} endcap x {model.endcap_um2:.4f} = {census.n_endcaps * model.endcap_um2:.4f}; "
          f"{census.n_components - model.logical_instances - census.n_taps - census.n_endcaps} fillers (whitespace, not counted)")
    print(f"  required {shipped_fit.required_um2:.4f} um^2 = {shipped_fit.required_um2 / model.site_um2:.0f} sites; "
          f"tap pitch {tap_pitch:g} um -> {model.tap_pitch_sites} sites = "
          f"{model.tap_pitch_sites * census.site_w_um:.2f} um: edge rows {len(census.tap_rows[edge])} taps, "
          f"interior rows {'/'.join(str(v) for v in interior)}")
    print(f"  shipped-outline utilization (comparison point) {100 * model.shipped_utilization:.4f} % (P&R response "
          f"{response['utilization_pct']}) {'-- census matches the response' if cross_ok else '-- CENSUS MISMATCH'}")
    report["part_b"] = {
        "census": {
            "die_um": [census.die_w_um, census.die_h_um],
            "site_w_um": census.site_w_um,
            "row_h_um": census.row_h_um,
            "n_rows": census.n_rows,
            "sites_per_row": census.sites_per_row,
            "row_area_um2": census.row_area_um2,
            "n_components": census.n_components,
            "masters": dict(sorted(census.masters.items())),
            "taps_per_row": {str(y): len(v) for y, v in census.tap_rows.items()},
            "tap_x_um": {str(y): v for y, v in census.tap_rows.items()},
        },
        "model": _jsonable(model),
        "shipped_fit": _jsonable(shipped_fit),
        "pnr_response_cross_check": cross,
        "cross_check_ok": cross_ok,
    }

    # -- Part C -------------------------------------------------------------- #
    print("\nPart C -- the analog landmarks (the generator's own build) and its two reserve rules")
    lm = gen.landmarks()
    max_rows = math.floor(lm.max_h / model.row_h_um + 1e-9)
    print(f"  reserve at x = {lm.digital_left:.3f}..{lm.digital_left + lm.shipped_w:.3f}, flush with the "
          f"ring top y = {lm.core_top:.3f}; notch x {lm.notch_left:.3f}..{lm.core_right:.3f} "
          f"({lm.notch_w:.3f} um), floor y = {lm.notch_bottom:.3f}, {lm.core_top - lm.notch_bottom:.3f} um tall")
    print(f"  reserve-width floor: {lm.floor_rule} = {lm.floor_w:.3f} um")
    print(f"  notch-floor clearance check: reserve height <= {lm.max_h:.3f} um (floor_clear >= {lm.gap:.1f}); "
          f"shipped floor_clear {lm.floor_clear(lm.shipped_h):.3f} um; notch-wall isolation {lm.wall_clear:.3f} um, "
          f"independent of the reserve size")
    print(f"  block left x = {lm.block_left:.3f}, bottom y = {lm.block_bottom:.3f}, top y = {lm.block_top:.3f} "
          f"(height {lm.shipped_block_h:.3f} um, fixed); analog ring right x = {lm.analog_right:.3f}")
    print(f"  the reserve sets the block's right edge only while it is wider than {lm.clamp_w:.3f} um; "
          f"below that the block is {lm.analog_block_w:.3f} x {lm.shipped_block_h:.3f} = "
          f"{lm.analog_block_w * lm.shipped_block_h:.3f} um^2 whatever the reserve")
    print(f"  legal rows in the notch: {max_rows} ({max_rows} x {model.row_h_um:.2f} = "
          f"{max_rows * model.row_h_um:.2f} um <= {lm.max_h:.2f} um)")
    report["part_c"] = {"landmarks": _jsonable(lm), "max_legal_rows": max_rows}

    # -- Part D -------------------------------------------------------------- #
    print("\nPart D -- candidate reserves, each rebuilt in-memory by gen_adc_top.build")
    print("  (block W x H and area are measured from the rebuild; 'floor' = below the reserve-width floor)")
    print(HEADER)
    width_needed = BUDGET_UM2 / lm.shipped_block_h - (lm.digital_left + lm.ring_w + lm.right_margin - lm.block_left)
    ladder = sorted({
        lm.shipped_w, 180.0, 160.0, 150.0, 140.0, 130.0, round(lm.clamp_w, 3), 120.0, 110.0,
        round(width_needed, 3),
    }, reverse=True)
    rows_out = []
    for w in ladder:
        row = _candidate(gen, lm, model, model.evaluate(w, lm.shipped_h), "shipped height")
        rows_out.append(row)
        print(_row_text(row))
    print(f"  -- height at the clamp width {lm.clamp_w:.3f} um (the block's height does not move)")
    for n in range(shipped_fit.n_rows, max_rows + 1):
        row = _candidate(gen, lm, model, model.evaluate(lm.clamp_w, n * model.row_h_um), f"{n} rows")
        rows_out.append(row)
        print(_row_text(row))
    row = _candidate(gen, lm, model, model.evaluate(lm.clamp_w, lm.max_h), "max height")
    rows_out.append(row)
    print(_row_text(row))
    row = _candidate(gen, lm, model, model.evaluate(lm.clamp_w, lm.max_h + 0.005), "over max height")
    rows_out.append(row)
    print(_row_text(row))
    print("  -- narrowest reserve per legal row count")
    minima = []
    for n in range(shipped_fit.n_rows, max_rows + 1):
        for cap, label in ((1.0, "100 %"), (model.shipped_utilization, "demo")):
            fit = model.min_width(n, cap)
            row = _candidate(gen, lm, model, fit, f"{n} rows, cap {label}")
            row["inconclusive_narrower_sites"] = model.inconclusive_below(fit, cap)
            minima.append(row)
            print(_row_text(row, cap=f"[{label}]"))
    undecided = [r for r in minima if r["inconclusive_narrower_sites"]]
    print("  narrower reserves than these minima: "
          + ("every one is proved not to fit (area or packing bound, or over the cap)" if not undecided else
             "; ".join(f"{r['note']}: inconclusive at {r['inconclusive_narrower_sites']} sites "
                       f"(narrowest verified placement: {r['fit']['n_sites']} sites)" for r in undecided)))

    analytic_ok = all(r["analytic_matches_rebuild"] for r in rows_out + minima if r["generator_accepted"])

    def rank(r: dict) -> tuple:
        # Least block area; then most row area for the router; then the
        # shortest reserve that still holds those rows, which keeps the most
        # notch-floor clearance.
        f = r["fit"]
        return (round(r["block_area_um2"], 6), -f["n_rows"] * f["n_sites"], f["h_um"])

    best = min(
        (r for r in rows_out + minima if r["generator_accepted"] and r["fit"]["fits_hard"]),
        key=rank,
    )
    best_fit = Fit(**best["fit"])
    min_area = lm.analog_block_w * lm.shipped_block_h
    row_w_needed = BUDGET_UM2 / lm.shipped_block_h
    row_h_needed = BUDGET_UM2 / lm.analog_block_w
    fits_row = min_area <= BUDGET_UM2
    report["part_d"] = {
        "ladder": rows_out,
        "minima": minima,
        "analytic_matches_every_rebuild": analytic_ok,
        "best_feasible": best,
        "best_feasible_placement_row_site_width": model.place(best_fit.n_sites, best_fit.n_rows),
        "min_block_area_um2": min_area,
        "fits_row": fits_row,
        "block_width_needed_um": row_w_needed,
        "analog_right_inset_needed_um": lm.analog_right - (lm.block_left + row_w_needed),
        "block_height_needed_um": row_h_needed,
        "block_height_reduction_needed_um": lm.shipped_block_h - row_h_needed,
    }

    # -- Verdict ------------------------------------------------------------- #
    cmp_right = lm.core_right - lm.clearance
    print("\nVerdict")
    print("  best feasible candidate (the generator accepts it; a checked assignment places every as-built cell in its legal free spans):")
    print(f"    reserve {best_fit.w_um:.3f} x {best_fit.h_um:.3f} um = {best_fit.n_rows} rows x "
          f"{best_fit.n_sites} sites; {best_fit.required_um2:.1f} um^2 of cells at "
          f"{100 * best_fit.utilization:.2f} % utilization -- "
          + (f"at or under the shipped outline's {100 * model.shipped_utilization:.2f} % (comparison only; "
             f"routability not shown for this outline)" if best_fit.at_shipped_utilization
             else f"above the shipped outline's {100 * model.shipped_utilization:.2f} %: a geometric "
                  f"fit only, routability not shown"))
    print(f"    clearances: notch-floor {best['measured_floor_clear_um']:.3f} um (rule >= {lm.gap:.1f}); "
          f"notch-wall isolation {lm.wall_clear:.3f} um; reserve "
          f"{'below' if best['below_floor'] else 'at or above'} the generator's reserve-width floor "
          f"({lm.floor_w:.3f} um)")
    print(f"    block {best['block_w_um']:.3f} x {best['block_h_um']:.3f} um = {best['block_area_um2']:.3f} um^2 "
          f"= {best['pct_of_row']:.2f} % of the {BUDGET_UM2:,.0f} um^2 row")
    print(f"  smallest block any reserve can give: {min_area:.3f} um^2 ({min_area - BUDGET_UM2:+,.3f} um^2 "
          f"against the row), for every reserve <= {lm.clamp_w:.3f} um wide. The analytic model "
          f"{'matches' if analytic_ok else 'DOES NOT match'} every accepted rebuild.")
    print(f"  limiting geometry: the analog guard ring's right edge x = {lm.analog_right:.3f} um, set by the "
          f"comparator's right edge x = {cmp_right:.3f} + {lm.clearance:.1f} clearance + {lm.ring_w:.1f} ring "
          f"+ {lm.right_margin:.2f} Pplus, against the CDAC-array-set height {lm.shipped_block_h:.3f} um; "
          f"{lm.analog_block_w:.3f} x {lm.shipped_block_h:.3f} = {min_area:.3f} um^2 with no reserve at all")
    print(f"  the row needs block width <= {row_w_needed:.3f} um at this height (analog right edge in by "
          f"{lm.analog_right - (lm.block_left + row_w_needed):.3f} um), or height <= {row_h_needed:.3f} um at the "
          f"{lm.analog_block_w:.3f} um analog width ({lm.shipped_block_h - row_h_needed:.3f} um less). "
          f"Neither is a reserve change.")
    print(f"  geometric fit: the row is {'REACHABLE' if fits_row else 'NOT reachable'} by a reserve-only "
          f"re-floorplan; routability: a P&R run is {'' if fits_row else 'not '}merited on area grounds.")
    if args.synth_logical_area_um2 is not None:
        synth = MacroModel(**{**vars(model), "logical_um2": args.synth_logical_area_um2})
        sf = synth.evaluate(best_fit.w_um, best_fit.h_um)
        # A scalar area carries no cell widths, so it can bound utilization
        # and nothing more: no fit or width claim for the synthesized netlist.
        print(f"  sensitivity: at the synthesis record's {args.synth_logical_area_um2:.4f} um^2 of logical "
              f"cells the best candidate's utilization is {100 * sf.utilization:.2f} % "
              f"(area arithmetic only: no cell widths, so no fit is claimed)")
        report["part_d"]["synth_area_sensitivity"] = {
            "logical_um2": args.synth_logical_area_um2,
            "best_candidate_utilization": sf.utilization,
        }
    report["verdict"] = {
        "best_feasible_reserve_um": [best_fit.w_um, best_fit.h_um],
        "best_feasible_block_um": [best["block_w_um"], best["block_h_um"]],
        "best_feasible_block_area_um2": best["block_area_um2"],
        "best_feasible_utilization": best_fit.utilization,
        "best_feasible_at_shipped_utilization": best_fit.at_shipped_utilization,
        "best_feasible_below_generator_floor": best["below_floor"],
        "best_feasible_clearances_um": {"notch_floor": best["measured_floor_clear_um"], "notch_wall": lm.wall_clear},
        "min_block_area_um2": min_area,
        "clamp_w_um": lm.clamp_w,
        "max_h_um": lm.max_h,
        "fits_row": fits_row,
        "pnr_merited_on_area": fits_row,
        "limiting_geometry": (
            "the analog guard ring's right edge (comparator right edge + clearance + ring + Pplus margin) "
            "at the CDAC-array-set block height; the reserve stops setting the block width below the clamp width"
        ),
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, default=_jsonable) + "\n")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
