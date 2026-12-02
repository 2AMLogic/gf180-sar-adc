#!/usr/bin/env python3
"""Generate `uncovered_layer_probe.gds` -- the MiM-stack and upper-metal DRC coverage probe.

WHAT THIS IS
------------
A deliberately, grossly illegal layout drawn **entirely on gf180mcu layers
the `klt drc` gf180mcu deck had no rules for at the issue #15 bring-up**:
the MiM capacitor stack (Metal4 bottom plate, FuseTop top plate, Via4,
Metal5 strap) and two intermediate routing metals (Metal2, Metal3). By the
DRM's own account it breaks:

  * MIMTM.1 (bottom-plate spacing to bottom-plate metal, 1.2 um): drawn at
    0.3 um.
  * MIMTM.2 (bottom-plate overlap of Via(n-1), 0.4 um): the via straddles
    the bottom-plate edge.
  * MIMTM.3 (bottom-plate overlap of top plate): the top plate hangs 1.0 um
    clear off the bottom plate.
  * Metal2/Metal3 width (0.23 um class minimum): drawn at 0.05 um.

Each defect is annotated where it is drawn, in `build()`.

WHY A CLEAN REPORT MATTERED AT BRING-UP
---------------------------------------
The deck then was a curated starter subset (Comp, Poly2, Contact, Metal1),
so `klt drc --deck gf180mcu` reported `"status": "clean"` and
`"violation_count": 0` here -- and that "clean" was the finding, not a pass:
a stream drawn only on layers outside the subset is indistinguishable, in
the report, from one that genuinely has no errors. The cell made that
coverage gap *evidence* rather than an assertion (CLAUDE.md: "no claim
without a testbench"), built to go red the day upstream added MiM/upper-metal
coverage. It did: the issue #70 pin bump brought rules for every layer drawn
here, the issue #116 bump caught still more of its defects, and the cell now
reports violations by rule id. The gap was filed generically on the public
tracker -- see ../../README.md for the links.

ACTIVE EXPECTATIONS
-------------------
Not declared here. `cells.json` beside this script is the sole source of
what `run_drc.py` asserts for this cell -- its `expect` / `expect_status`
for `uncovered_layer_probe`, and its `role` for the re-baselining history.

Run:

    python3 gen_uncovered_layer_probe.py [-o uncovered_layer_probe.gds]

Needs the pip `klayout` package (`pip install klayout`); `run_drc.py`
resolves an interpreter that has it automatically.
"""

from __future__ import annotations

import os
import sys

import klayout.db as kdb

# `layout/` is a plain directory, not an installed package, and this script
# is run as `python3 gen_uncovered_layer_probe.py` (sys.path[0] is this
# cell's own directory), so the shared `klt_env` module -- two directories
# up -- has to be put on the path explicitly, same pattern
# `run_lvs.py`/`run_drc.py` use.
_LAYOUT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
)
if _LAYOUT_DIR not in sys.path:
    sys.path.insert(0, _LAYOUT_DIR)

from klt_env import write_cell_gds_main  # noqa: E402  (import follows the sys.path setup above)

DBU_UM = 0.001  # 1 nm; every coordinate below is in nanometres.

CELL_NAME = "UNCOVERED_LAYER_PROBE"

# gf180mcu drawn layers -- all of them outside the curated `klt drc` deck at
# the issue #15 bring-up, and all covered by it since the issue #70/#116 pin
# bumps. Numbers cross-checked against the PDK's own KLayout layer
# properties file (libs.tech/klayout/tech/gf180mcu.lyp).
L_VIA4 = (41, 0)
L_METAL4 = (46, 0)
L_FUSETOP = (75, 0)
L_METAL5 = (81, 0)
L_METAL2 = (36, 0)
L_METAL3 = (42, 0)

LAYER_NAMES = {
    L_VIA4: "Via4",
    L_METAL4: "Metal4",
    L_FUSETOP: "FuseTop",
    L_METAL5: "Metal5",
    L_METAL2: "Metal2",
    L_METAL3: "Metal3",
}


def build() -> kdb.Layout:
    layout = kdb.Layout()
    layout.dbu = DBU_UM
    top = layout.create_cell(CELL_NAME)

    def layer(spec: tuple[int, int]) -> int:
        idx = layout.layer(*spec)
        layout.set_info(idx, kdb.LayerInfo(spec[0], spec[1], LAYER_NAMES[spec]))
        return idx

    via4 = layer(L_VIA4)
    metal4 = layer(L_METAL4)
    fusetop = layer(L_FUSETOP)
    metal5 = layer(L_METAL5)
    metal2 = layer(L_METAL2)
    metal3 = layer(L_METAL3)

    # --- MiM stack, drawn wrong on every axis that matters ------------------
    # Bottom plate.
    top.shapes(metal4).insert(kdb.Box(0, 0, 5000, 5000))
    # Neighbouring bottom-plate metal only 0.3 um away (MIMTM.1 wants 1.2 um).
    top.shapes(metal4).insert(kdb.Box(5300, 0, 7300, 5000))
    # Top plate hanging 1.0 um clear off the bottom plate (MIMTM.3 wants the
    # top plate enclosed by the virtual bottom plate).
    top.shapes(fusetop).insert(kdb.Box(4800, 200, 6000, 4800))
    # Via straddling the bottom-plate edge (MIMTM.2 wants 0.4 um overlap).
    top.shapes(via4).insert(kdb.Box(-100, 500, 100, 700))
    # Top-plate strap.
    top.shapes(metal5).insert(kdb.Box(4900, 2000, 7000, 3000))

    # --- intermediate routing metals, drawn at 0.05 um ----------------------
    # An order of magnitude under any real Metaln width rule.
    top.shapes(metal2).insert(kdb.Box(0, 6000, 4000, 6050))
    top.shapes(metal3).insert(kdb.Box(0, 6200, 4000, 6250))

    return layout


def main() -> None:
    write_cell_gds_main(build, CELL_NAME, __file__, __doc__, DBU_UM)


if __name__ == "__main__":
    main()
