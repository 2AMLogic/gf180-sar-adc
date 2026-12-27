#!/usr/bin/env python3
"""LEF abstract of `ADC_BLOCK`, derived from the as-drawn `adc_block.gds`.

Issue #1381. An integrator places this block as a hard macro, so beside the
GDS it needs the block's outline as a cell, an abstract, and its pins. This
script commits the two files that describe the block as drawn and checks
that they describe it:

* `adc_block.socket.json` -- a `klt.socket/1` descriptor: the block's
  outline (its GDS bounding box) and one pin entry per offered port label,
  carrying the LEF `DIRECTION`/`USE` this script assigns from the port's
  role in `design/`.
* `adc_block.lef` -- `klt lef-abstract`'s output for that descriptor:
  `CLASS BLOCK`, one `PIN` per port with one `PORT` per pin entry on drawn
  `Metal1`, and an obstruction over every drawn shape on the tech LEF's
  routing layers.

Nothing here writes the GDS: `adc_block.gds` is read, hashed before and
after, and never opened for writing.

Pin entries come from the labels `adc_block.gds` already carries on
`Metal1.label` (34/10), most of them inside subcells, and, since issue
#1382, on `Metal2.label` (36/10) for the nine pins the block draws as pads
on its boundary; both are read here in the top cell's frame, and a pin
entry's declared layer is its label's. `klt lef-abstract` does not read
labels: it takes each pin's declared point and emits the bounding box of
every drawn polygon containing it as that pin's `PORT`, and cuts those
boxes out of `OBS`. A label is therefore offered as a pin entry only when
the metal under it fills its bounding box, and withheld otherwise, with the
reason printed by every run and recorded in `README.md`:

* `topp`, `topn`, `XCMP.pon`, `XCMP.pop` are ports of the flat LVS
  reference that an integrator must not wire at chip level
  (`NOT_CHIP_LEVEL`).
* a label whose metal fills less than `MIN_PORT_FILL` of its bounding box
  has no faithful `PORT`: the box advertises metal that is not there, and
  cutting it out of `OBS` leaves that whole area routable
  (2AMLogic/klayout-tools#10897).

Checked on every generation and again by `--check`:

* byte-reproducibility -- `--check` regenerates both files in a temporary
  directory and compares them with the committed bytes;
* the `PIN` names are the reference subcircuit's ports less
  `NOT_CHIP_LEVEL`, every `geometry_source` is `drawn`, and the tool's own
  structural self-check and supply-pin verdict pass;
* the descriptor validates against the GDS (`klt socket-check`);
* `SIZE` is the GDS bounding box's extent;
* every `OBS` layer is a routing layer, and each layer's shape count equals
  one made here from the GDS and the PDK's own layer map;
* every pin's labels lie on one conductor-connected island, and no island
  carries two pin names (`label_islands`);
* how much of each `PORT` keeps open sky above it (`open_sky_um`).

Run it with the pinned `klt` build (`layout/toolchain.json`); any other
build is refused:

    uvx --from klayout-tools==0.10.0 --with klayout==0.30.13 python \\
        layout/adc-top/gen_adc_block_lef.py [--check] [--markdown] [--klt PATH]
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
from dataclasses import dataclass

import klayout.db as kdb

HERE = os.path.dirname(os.path.abspath(__file__))
LAYOUT_DIR = os.path.dirname(HERE)
for _path in (LAYOUT_DIR, HERE):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import toolchain_pin  # noqa: E402
from klt_env import (  # noqa: E402
    PDK_VARIANT,
    ToolingError,
    klt_identity,
    resolve_pdk,
    sha256,
)
from lib import geometry as geo  # noqa: E402
from lib import netlist as nl  # noqa: E402
from lib import place  # noqa: E402

TOP = "ADC_BLOCK"
GDS_NAME = "adc_block.gds"
REF_NAME = "adc_block.ref.spice"
SOCKET_NAME = "adc_block.socket.json"
LEF_NAME = "adc_block.lef"
LEF_COMMAND = "lef-abstract"
SOCKET_CHECK_COMMAND = "socket-check"
OBS_MODE = "detailed"
FLOW_ENV = os.path.join("design", "sar-logic", "flow", "flow_env.py")
LAYER_MAP = os.path.join("tech", "gf180mcu.map")

NOT_CHIP_LEVEL = {
    "topp": "the p-side CDAC's common top plate: the top-plate switch's"
    " output and the comparator's input",
    "topn": "the n-side CDAC's common top plate: the top-plate switch's"
    " output and the comparator's input",
    "XCMP.pon": "the comparator preamplifier's p-side output (the latch"
    " input and a poly-resistor load); internal to the comparator",
    "XCMP.pop": "the comparator preamplifier's n-side output (the latch"
    " input and a poly-resistor load); internal to the comparator",
}

MIN_PORT_FILL = 0.5

#: The GDS label purposes pin entries are read from: `Metal1.label`, and
#: `Metal2.label` for the boundary pads issue #1382 draws.
PIN_LABEL_LAYERS = (geo.L_METAL1_LABEL, geo.L_METAL2_LABEL)

SKY_CLEARANCE_NM = 300

VIA_CUT_MARGIN_NM = 20

EXIT_OK = 0
EXIT_TOOLING = 1
EXIT_MISMATCH = 2


class AbstractError(Exception):
    """The generated abstract does not describe the layout."""


@dataclass(frozen=True)
class Label:
    """One text label, positioned in the top cell's frame (micrometres), on
    the GDS `(layer, datatype)` it is drawn on."""

    name: str
    x: float
    y: float
    cell: str
    layer: tuple[int, int]


@dataclass(frozen=True)
class Entry:
    """A label offered as one socket pin entry."""

    label: Label
    direction: str
    use: str


@dataclass(frozen=True)
class Withheld:
    """A label not offered, and why."""

    label: Label
    reason: str
    detail: str


def to_dbu(layout: kdb.Layout, value: float) -> int:
    return round(value / layout.dbu)


def read_bytes(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def collect_labels(
    layout: kdb.Layout, top: kdb.Cell, layer: int, spec: tuple[int, int]
) -> list[Label]:
    """Every text on `spec` in `top`'s tree, in `top`'s own frame."""
    dbu = layout.dbu
    labels: list[Label] = []
    iterator = kdb.RecursiveShapeIterator(layout, top, layer)
    while not iterator.at_end():
        trans = iterator.trans()
        if trans.is_mag():
            raise ToolingError(
                f"an instance under {top.name} is magnified ({trans.mag}x);"
                " label positions are only read for unit-magnification cells"
            )
        text = iterator.shape().text.transformed(trans)
        labels.append(
            Label(
                text.string,
                round(text.x * dbu, 3),
                round(text.y * dbu, 3),
                iterator.cell().name,
                spec,
            )
        )
        iterator.next()
    return sorted(labels, key=lambda label: (label.name, label.layer, label.y, label.x))


def lef_layers(layer_map: dict[str, list[tuple[int, int]]]) -> dict[tuple[int, int], str]:
    """`{GDS (layer, datatype): LEF layer}` from the PDK layer map."""
    return {pair: name for name, pairs in layer_map.items() for pair in pairs}


def reference_ports(path: str) -> list[str]:
    """The ports of `.SUBCKT ADC_BLOCK` in the flat LVS reference."""
    subckts = nl.parse(path)
    if TOP not in subckts:
        raise ToolingError(f"{path} defines no .SUBCKT {TOP}")
    return subckts[TOP].ports


def parse_layer_map(path: str) -> dict[str, list[tuple[int, int]]]:
    """`{LEF layer: [(gds layer, datatype), ...]}` from an open_pdks KLayout
    `.map` file -- the file `klt lef-abstract` resolves GDS layers through.
    """
    mapping: dict[str, list[tuple[int, int]]] = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.split("#", 1)[0].split()
            if len(parts) < 4 or parts[0] in ("NAME", "DIEAREA"):
                continue
            try:
                mapping.setdefault(parts[0], []).append((int(parts[-2]), int(parts[-1])))
            except ValueError:
                continue
    return mapping


def port_metal(
    layout: kdb.Layout, top: kdb.Cell, search_layers: list[int], label: Label
) -> kdb.Region:
    """The union of every drawn polygon containing `label`'s point on one of
    `search_layers` -- the geometry `klt lef-abstract` turns into a `PORT`.
    """
    point = kdb.Point(to_dbu(layout, label.x), to_dbu(layout, label.y))
    region = kdb.Region()
    for index in search_layers:
        iterator = top.begin_shapes_rec(index)
        while not iterator.at_end():
            polygon = iterator.shape().polygon
            if polygon is not None:
                placed = polygon.transformed(iterator.trans())
                if placed.inside(point):
                    region.insert(placed)
            iterator.next()
    return region.merged()


def classify(port: str) -> tuple[str, str]:
    """`(DIRECTION, USE)` of one external port, from its role in `design/`."""
    explicit = {
        "vdd": ("INOUT", "POWER"),
        "vss": ("INOUT", "GROUND"),
        "cmpclk": ("INPUT", "CLOCK"),
        "dout": ("OUTPUT", "SIGNAL"),
        "doutb": ("OUTPUT", "SIGNAL"),
        "ibias": ("INPUT", "ANALOG"),
        "pinp": ("INPUT", "ANALOG"),
        "pinn": ("INPUT", "ANALOG"),
        "vcm": ("INPUT", "ANALOG"),
        "vref": ("INPUT", "ANALOG"),
    }
    if port in explicit:
        return explicit[port]
    if re.fullmatch(r"(hi|lo|rel)_(256|128|64|32|16|8|4|2|1)_[np]", port) or port in (
        "sel_in",
        "tp_gn",
    ):
        return ("INPUT", "SIGNAL")
    raise ToolingError(f"no DIRECTION/USE declared for port {port!r}")


def build_entries(
    layout: kdb.Layout,
    top: kdb.Cell,
    labels: list[Label],
    ports: list[str],
    layer_map: dict[str, list[tuple[int, int]]],
) -> tuple[list[Entry], list[Withheld]]:
    """Offer or withhold every label, and refuse a layout and reference that
    do not name the same nets."""
    labelled = {label.name for label in labels}
    if labelled != set(ports):
        raise ToolingError(
            "the pin labels and the ports of the reference"
            f" disagree: only labelled {sorted(labelled - set(ports))},"
            f" only ports {sorted(set(ports) - labelled)}"
        )
    stale = sorted(set(NOT_CHIP_LEVEL) - set(ports))
    if stale:
        raise ToolingError(f"NOT_CHIP_LEVEL names ports the reference lacks: {stale}")

    lef_of = lef_layers(layer_map)
    for spec in PIN_LABEL_LAYERS:
        if spec not in lef_of:
            raise ToolingError(f"the PDK layer map does not resolve label layer {spec}")

    entries: list[Entry] = []
    withheld: list[Withheld] = []
    for label in labels:
        if label.name in NOT_CHIP_LEVEL:
            withheld.append(Withheld(label, "not_chip_level", NOT_CHIP_LEVEL[label.name]))
            continue
        search_layers = []
        for layer, datatype in layer_map[lef_of[label.layer]]:
            index = layout.find_layer(layer, datatype)
            if index is not None:
                search_layers.append(index)
        metal = port_metal(layout, top, search_layers, label)
        if metal.is_empty():
            raise ToolingError(
                f"label {label.name!r} at ({label.x}, {label.y}) has no drawn"
                " metal under it: klt lef-abstract would synthesize its PORT"
            )
        box = metal.bbox()
        fill = metal.area() / box.area()
        if fill < MIN_PORT_FILL:
            withheld.append(
                Withheld(
                    label,
                    "port_box_unfaithful",
                    f"its metal fills {fill:.3f} of the"
                    f" {box.width() * layout.dbu:.2f} x"
                    f" {box.height() * layout.dbu:.2f} um box klt lef-abstract"
                    " would emit",
                )
            )
            continue
        direction, use = classify(label.name)
        entries.append(Entry(label, direction, use))
    offered = {entry.label.name for entry in entries}
    missing = sorted(set(ports) - set(NOT_CHIP_LEVEL) - offered)
    if missing:
        raise ToolingError(f"ports left with no pin entry: {missing}")
    return entries, withheld


def socket_document(layout: kdb.Layout, top: kdb.Cell, entries: list[Entry]) -> dict:
    """The `klt.socket/1` descriptor, in the GDS's own coordinate frame."""
    dbu = layout.dbu
    box = top.bbox()
    return {
        "schema": "klt.socket/1",
        "name": top.name,
        "outline": {
            "x0": round(box.left * dbu, 3),
            "y0": round(box.bottom * dbu, 3),
            "x1": round(box.right * dbu, 3),
            "y1": round(box.top * dbu, 3),
        },
        "pins": [
            {
                "name": entry.label.name,
                "layer": list(entry.label.layer),
                "x": entry.label.x,
                "y": entry.label.y,
                "direction": entry.direction,
                "use": entry.use,
            }
            for entry in entries
        ],
    }


def resolve_pinned_klt(override: str | None) -> str:
    """A `klt` that is the build `layout/toolchain.json` pins and has the
    commands this script runs; refused otherwise.

    Looked for beside the running interpreter first, so a throwaway
    environment (`uvx --from <pin> python this-script`) is found before
    whatever `klt` is on $PATH. An explicit `override` is the only candidate.
    """
    pin = toolchain_pin.load_toolchain_pin()
    release = pin["klt_install"].split("==")[-1]
    if override:
        candidates = [override]
    else:
        candidates = []
        beside = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "klt")
        if os.path.isfile(beside) and os.access(beside, os.X_OK):
            candidates.append(beside)
        on_path = shutil.which("klt")
        if on_path:
            candidates.append(on_path)
    tried: list[str] = []
    for candidate in dict.fromkeys(os.path.realpath(c) for c in candidates):
        try:
            identity = klt_identity(candidate)
        except ToolingError as exc:
            tried.append(f"  {candidate}: {exc}")
            continue
        pinned = identity.get("git_commit") == pin["klt_last_verified_commit"]
        if pinned or identity.get("version") == release:
            problem = toolchain_pin.klt_capability_error(
                candidate,
                {**pin, "klt_required_commands": [LEF_COMMAND, SOCKET_CHECK_COMMAND]},
            )
            if problem:
                raise ToolingError(problem)
            return candidate
        tried.append(
            f"  {candidate}: {identity.get('version')}"
            f" (commit {identity.get('git_commit')}), not {release}"
        )
    raise ToolingError(
        "no `klt` of the build layout/toolchain.json pins was found. Tried:\n"
        + "\n".join(tried)
        + "\nRun this script inside a throwaway environment of the pinned build:\n"
        f"    uvx --from {pin['klt_install']} --with klayout=={pin['klayout_package']}"
        " python layout/adc-top/gen_adc_block_lef.py\n"
        "or install it:\n"
        f"    uv tool install {pin['klt_install']} --with klayout=={pin['klayout_package']}"
    )


def flow_cell_library() -> str:
    """The standard-cell library `design/sar-logic/flow/flow_env.py` names:
    the one whose tech LEF supplies the routing-layer set of the abstract.
    """
    path = os.path.join(nl.repo_root(HERE), FLOW_ENV)
    with open(path, encoding="utf-8") as handle:
        match = re.search(r'^CELL_LIBRARY\s*=\s*"([^"]+)"', handle.read(), re.M)
    if match is None:
        raise ToolingError(f"no CELL_LIBRARY assignment in {path}")
    return match.group(1)


def run_klt_json(klt: str, repo_root: str, args: list[str]) -> dict:
    """`klt <args> --format json`, run from the repo root: the parsed
    response. Exit 3 is a verdict this script reads from the response; any
    other failure is a tooling error."""
    proc = subprocess.run(
        [klt, *args, "--format", "json"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        response = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ToolingError(
            f"`klt {args[0]}` did not print JSON (exit {proc.returncode}):"
            f" {exc}\nstderr: {proc.stderr.strip()}"
        ) from exc
    if "error" in response or proc.returncode not in (0, 3):
        raise ToolingError(
            f"`klt {args[0]}` failed (exit {proc.returncode}):"
            f" {response.get('error', {}).get('message', '')}"
            f"\nstderr: {proc.stderr.strip()}"
        )
    return response


def label_islands(
    layout: kdb.Layout,
    flat: kdb.Cell,
    labels: list[Label],
    layer_map: dict[str, list[tuple[int, int]]],
) -> tuple[dict[str, set[int]], int]:
    """For each label name, the conductor islands its labels lie on, and the
    number of conductor islands in the block.

    The wire model is the one `lib/geometry.py` draws: `Metal1` to `Metal5`
    joined by `Via1` to `Via3`; `Poly2` and `Comp` joined to `Metal1` by
    `Contact`; and the MiM stack, whose top plate `FuseTop` is brought up to
    `Metal5` by `Via4`. Devices are not wires, so the two salicide-blocked
    poly resistors, the MOS channels (`Comp` under `Poly2`) and the MiM
    dielectric itself (`Metal4` to `FuseTop`) carry no connectivity. Since
    issue #838 the resistors' Poly2 extends `place._RES_HALO` past their SAB
    (DRM SB.10), so the wire subtracts the body sized OUT by that halo as
    well: the unmarked band left by `poly2 - sab` alone joins both of a
    resistor's terminals (and, through the `vdd` rail, `XCMP.pop`,
    `XCMP.pon` and `vdd` into one island -- the same connectivity the ERC
    and power solvers walk, klayout-tools#11508). What remains is each
    terminal lead, which is what the extraction deck keeps of the band
    (klayout-tools#6395). A `Via4`
    lands on `FuseTop` wherever one is under it, and on `Metal4` only where
    none is; the `Metal4` under such a via is cut back by `VIA_CUT_MARGIN_NM`
    so that the via's edge does not join the bottom plate.

    One island per name is what lets several labels share one LEF `PIN`: a
    router that connects one `PORT` of a PIN has then connected all of them.
    Each label is probed on its own metal: a `Metal2` pad sits over the
    guard ring's `Metal1`, and probing it there would find `vss`.
    """

    def drawn(layer: tuple[int, int]) -> kdb.Region:
        return kdb.Region(flat.begin_shapes_rec(layout.find_layer(*layer))).merged()

    poly2, comp, sab = drawn(geo.L_POLY2), drawn(geo.L_COMP), drawn(geo.L_SAB)
    via4, fusetop, metal4 = drawn(geo.L_VIA4), drawn(geo.L_FUSETOP), drawn(geo.L_METAL4)
    on_fusetop = via4.interacting(fusetop)
    derived = [
        ("Poly2_wire", poly2 - sab.sized(place._RES_HALO)),
        ("Comp_wire", comp - poly2),
        ("Metal4_wire", metal4 - on_fusetop.sized(VIA_CUT_MARGIN_NM)),
        ("Via4_fusetop", on_fusetop),
        ("Via4_metal4", via4 - on_fusetop),
    ]
    stack: list[tuple[str, int]] = []
    for offset, (name, region) in enumerate(derived):
        index = layout.layer(2000 + offset, 0, name)
        flat.shapes(index).insert(region)
        stack.append((name, index))
    stack += [
        (geo.LAYER_NAMES[layer], layout.find_layer(*layer))
        for layer in (
            geo.L_CONTACT,
            geo.L_METAL1,
            geo.L_VIA1,
            geo.L_METAL2,
            geo.L_VIA2,
            geo.L_METAL3,
            geo.L_VIA3,
            geo.L_FUSETOP,
            geo.L_METAL5,
        )
    ]
    extractor = kdb.LayoutToNetlist(
        kdb.RecursiveShapeIterator(layout, flat, [index for _, index in stack])
    )
    wires = {name: extractor.make_layer(index, name) for name, index in stack}
    metal = {geo.LAYER_NAMES[layer] for layer in (
        geo.L_METAL1, geo.L_METAL2, geo.L_METAL3, geo.L_FUSETOP, geo.L_METAL5
    )}
    for name in sorted(metal | {"Poly2_wire", "Comp_wire", "Metal4_wire"}):
        extractor.connect(wires[name])
    contact, metal1, metal5 = (
        geo.LAYER_NAMES[geo.L_CONTACT],
        geo.LAYER_NAMES[geo.L_METAL1],
        geo.LAYER_NAMES[geo.L_METAL5],
    )
    up_stack = [geo.LAYER_NAMES[layer] for layer in (
        geo.L_METAL1, geo.L_VIA1, geo.L_METAL2, geo.L_VIA2, geo.L_METAL3,
        geo.L_VIA3,
    )] + ["Metal4_wire"]
    for lower, upper in (
        [("Poly2_wire", contact), ("Comp_wire", contact), (contact, metal1)]
        + list(zip(up_stack, up_stack[1:]))
        + [
            (geo.LAYER_NAMES[geo.L_FUSETOP], "Via4_fusetop"),
            ("Via4_fusetop", metal5),
            ("Metal4_wire", "Via4_metal4"),
            ("Via4_metal4", metal5),
        ]
    ):
        extractor.connect(wires[lower], wires[upper])
    extractor.extract_netlist()

    lef_of = lef_layers(layer_map)
    islands: dict[str, set[int]] = {}
    for label in labels:
        wire = wires.get(lef_of[label.layer])
        if wire is None:
            raise ToolingError(
                f"label {label.name!r} on {label.layer} is not on a conductor"
                " this wire model carries"
            )
        net = extractor.probe_net(
            wire, kdb.Point(to_dbu(layout, label.x), to_dbu(layout, label.y))
        )
        if net is None:
            raise ToolingError(f"label {label.name!r} at ({label.x}, {label.y}) is on no wire")
        islands.setdefault(label.name, set()).add(net.cluster_id)
    return islands, len(list(extractor.netlist().top_circuit().each_net()))


def check_islands(islands: dict[str, set[int]], pin_names: set[str]) -> None:
    """Refuse a pin whose labels are on more than one conductor island, or
    any two labels that share one."""
    problems = [
        f"pin {name!r} has labels on {len(islands[name])} separate conductor"
        " islands: connecting one PORT of its PIN would leave the others floating"
        for name in sorted(pin_names)
        if len(islands.get(name, ())) != 1
    ]
    carriers: dict[int, set[str]] = {}
    for name, cluster_ids in islands.items():
        for cluster_id in cluster_ids:
            carriers.setdefault(cluster_id, set()).add(name)
    problems += [
        f"labels {sorted(names)} lie on one conductor island"
        for names in carriers.values()
        if len(names) > 1
    ]
    if problems:
        raise AbstractError("; ".join(problems))


def open_sky_um(
    layout: kdb.Layout,
    rect_um: list[float],
    origin_um: tuple[float, float],
    upper: kdb.Region,
    outline: kdb.Box,
) -> float:
    """Length of one `PORT` (given in the LEF's frame) over which the block
    draws nothing on the metals above it, within `SKY_CLEARANCE_NM` -- where
    a router can drop a via stack straight down. An estimate of access, not
    a route: a `PORT` with none may still be reached by a lateral `Metal1`
    jog to open sky, which this does not evaluate.
    """
    origin = (to_dbu(layout, origin_um[0]), to_dbu(layout, origin_um[1]))
    port = kdb.Box(
        origin[0] + to_dbu(layout, rect_um[0]),
        origin[1] + to_dbu(layout, rect_um[1]),
        origin[0] + to_dbu(layout, rect_um[2]),
        origin[1] + to_dbu(layout, rect_um[3]),
    )
    open_area = (kdb.Region(port) & (kdb.Region(outline) - upper.sized(SKY_CLEARANCE_NM))).area()
    return round(open_area / min(port.width(), port.height()) * layout.dbu, 3)


def independent_obs_counts(
    layout: kdb.Layout,
    top: kdb.Cell,
    layer_map: dict[str, list[tuple[int, int]]],
    routing_layers: set[str],
    pin_boxes_um: dict[str, list[list[float]]],
    origin_um: tuple[float, float],
    width_um: float,
    height_um: float,
) -> dict[str, int]:
    """`{LEF layer: obstructed shape count}` recomputed from the GDS the way
    the abstract defines `OBS`: every drawn shape on a routing layer, merged,
    clipped to the outline, less the `PORT` boxes of that layer's pins.
    """
    origin = (to_dbu(layout, origin_um[0]), to_dbu(layout, origin_um[1]))
    local_outline = kdb.Region(
        kdb.Box(0, 0, to_dbu(layout, width_um), to_dbu(layout, height_um))
    )
    counts: dict[str, int] = {}
    for name in sorted(routing_layers):
        region = kdb.Region()
        for layer, datatype in layer_map.get(name, ()):
            index = layout.find_layer(layer, datatype)
            if index is not None:
                region += kdb.Region(top.begin_shapes_rec(index))
        if region.is_empty():
            continue
        for rect in pin_boxes_um.get(name, ()):
            region -= kdb.Region(
                kdb.Box(
                    origin[0] + to_dbu(layout, rect[0]),
                    origin[1] + to_dbu(layout, rect[1]),
                    origin[0] + to_dbu(layout, rect[2]),
                    origin[1] + to_dbu(layout, rect[3]),
                )
            )
        region = region.merged().transformed(kdb.Trans(-origin[0], -origin[1]))
        counts[name] = (region & local_outline).merged().count()
    return counts


def verify_abstract(
    report: dict,
    lef_text: str,
    layout: kdb.Layout,
    top: kdb.Cell,
    ports: list[str],
    entries: list[Entry],
    layer_map: dict[str, list[tuple[int, int]]],
) -> dict:
    """Every gate on the tool's output; returns the figures the run prints."""
    problems: list[str] = []
    expected = sorted(set(ports) - set(NOT_CHIP_LEVEL))
    pin_names = {pin["name"] for pin in report["pins"]}
    if sorted(pin_names) != expected:
        problems.append(
            f"LEF pins differ from the reference's ports: {sorted(pin_names ^ set(expected))}"
        )
    if report["class"] != "BLOCK":
        problems.append(f"class is {report['class']!r}, not BLOCK")
    if report["self_check"]["status"] != "pass":
        problems.append(f"self_check: {report['self_check']['findings']}")
    if report["power_pins"]["status"] != "pass":
        problems.append(f"power_pins: {report['power_pins']['findings']}")
    not_drawn = sorted(
        pin["name"] for pin in report["pins"] if pin["geometry_source"] != "drawn"
    )
    if not_drawn or report["unroutable_pins"]:
        problems.append(
            f"pins not on drawn geometry: {not_drawn or report['unroutable_pins']}"
        )
    routing_layers = {entry["layer"] for entry in report["routing_resource"]}
    obs_layers = {entry["layer"] for entry in report["obs"]}
    if not obs_layers <= routing_layers:
        problems.append(f"OBS on non-routing layers: {sorted(obs_layers - routing_layers)}")

    dbu = layout.dbu
    box = top.bbox()
    origin_um = (box.left * dbu, box.bottom * dbu)
    width_um, height_um = box.width() * dbu, box.height() * dbu
    if (report["size_um"]["width"], report["size_um"]["height"]) != (
        round(width_um, 6),
        round(height_um, 6),
    ):
        problems.append(f"SIZE {report['size_um']} is not the GDS bounding box's extent")
    head = re.search(
        r"MACRO ADC_BLOCK\n  CLASS BLOCK ;\n  FOREIGN ADC_BLOCK (?P<foreign>[^;]+) ;\n"
        r"  ORIGIN 0 0 ;\n  SIZE [\d.]+ BY [\d.]+ ;",
        lef_text,
    )
    if head is None:
        problems.append("LEF header is not `CLASS BLOCK`, `ORIGIN 0 0`, `SIZE`")

    ports_per_pin: dict[str, int] = {}
    entries_per_pin: dict[str, int] = {}
    declared = {}
    for pin in report["pins"]:
        ports_per_pin[pin["name"]] = ports_per_pin.get(pin["name"], 0) + 1
    for entry in entries:
        entries_per_pin[entry.label.name] = entries_per_pin.get(entry.label.name, 0) + 1
        declared[entry.label.name] = (entry.direction, entry.use)
    if ports_per_pin != entries_per_pin:
        problems.append("the PORT count per PIN differs from the socket's entries")
    problems += [
        f"pin {pin['name']}: DIRECTION/USE is not the socket's"
        for pin in report["pins"]
        if (pin["direction"], pin["use"]) != declared.get(pin["name"])
    ]

    pin_boxes: dict[str, list[list[float]]] = {}
    for pin in report["pins"]:
        pin_boxes.setdefault(pin["layer"], []).extend(pin["rects_um"])
    reported = {entry["layer"]: entry["shape_count"] for entry in report["obs"]}
    counted = independent_obs_counts(
        layout, top, layer_map, routing_layers, pin_boxes, origin_um, width_um, height_um
    )
    if reported != counted:
        problems.append(f"OBS shape counts {reported} differ from the GDS's {counted}")
    if problems:
        raise AbstractError("\n".join(problems))

    return {
        "width_um": width_um,
        "height_um": height_um,
        "origin_um": origin_um,
        "foreign": head.group("foreign").split(),
        "routing_layers": sorted(routing_layers),
        "obs": reported,
    }


def sky_per_port(
    report: dict, layout: kdb.Layout, top: kdb.Cell, above: dict[str, kdb.Region]
) -> list:
    """`[(pin name, PORT rect, open-sky length in um)]` for every PORT, each
    against the metals drawn above its own (`above[...]`)."""
    box = top.bbox()
    origin_um = (box.left * layout.dbu, box.bottom * layout.dbu)
    return [
        (
            pin["name"],
            rect,
            open_sky_um(layout, rect, origin_um, above[pin["layer"]], box),
        )
        for pin in report["pins"]
        for rect in pin["rects_um"]
    ]


def print_summary(
    identity: dict,
    pdk: dict,
    cell_library: str,
    labels: list[Label],
    withheld: list[Withheld],
    islands: dict[str, set[int]],
    net_count: int,
    report: dict,
    figures: dict,
    sky: list,
    gds_hash: str,
) -> None:
    """The run's record: what was offered, what was not, and the checks."""
    print(
        f"klt {identity.get('version')} (commit {identity.get('git_commit')}),"
        f" PDK {pdk.get('variant')} {pdk.get('version')},"
        f" tech LEF of {cell_library}"
    )
    print(f"adc_block.gds sha256 {gds_hash}")
    per_layer = {
        spec: sum(1 for label in labels if label.layer == spec)
        for spec in PIN_LABEL_LAYERS
    }
    print(
        f"labels {len(labels)} ({', '.join(f'{a}/{b}: {n}' for (a, b), n in per_layer.items())});"
        f" {report['pin_count']} PORTs on"
        f" {len({pin['name'] for pin in report['pins']})} PINs; withheld {len(withheld)}"
    )
    for item in withheld:
        print(
            f"  withheld {item.label.name!r} at ({item.label.x}, {item.label.y})"
            f" in {item.label.cell}: {item.reason} -- {item.detail}"
        )
    split = sorted((name, len(ids)) for name, ids in islands.items() if len(ids) > 1)
    print(
        f"conductor islands: {net_count} in the block, every pin's labels on one;"
        f" labels on more than one: {split if split else 'none'}"
    )
    print(
        f"outline {figures['width_um']} x {figures['height_um']} um; GDS frame: the"
        f" LEF's (0, 0) is GDS ({figures['origin_um'][0]}, {figures['origin_um'][1]});"
        f" FOREIGN ADC_BLOCK {' '.join(figures['foreign'])}"
    )
    print(f"OBS shapes per routing layer: {figures['obs']}")
    closed = sorted((name, rect) for name, rect, length in sky if length <= 0)
    shortest = sorted(sky, key=lambda item: item[2])[:3]
    print(
        f"open sky over PORT rects ({SKY_CLEARANCE_NM / 1000:g} um clearance):"
        f" {len(closed)} of {len(sky)} with none" + (f" {closed}" if closed else "")
        + f"; shortest {[(name, length) for name, _, length in shortest]} um"
    )


def markdown_table(report: dict, figures: dict) -> str:
    """The pin table `README.md` carries: every `PIN` with its `PORT`
    rectangles in the LEF's frame and the outline edge each is nearest to.
    A `PIN` with `PORT`s on more than one metal (`vcm`, `vdd`, `vss`: a bar
    in a subcell and a pad on the boundary) marks each group with its metal.
    """
    lines = [
        "| PIN | DIRECTION | USE | `PORT` rects, LEF frame (µm) | nearest edge |",
        "|---|---|---|---|---|",
    ]
    by_name: dict[str, list[dict]] = {}
    for pin in report["pins"]:
        by_name.setdefault(pin["name"], []).append(pin)
    for name in sorted(by_name):
        pins = by_name[name]
        metals = sorted({pin["layer"] for pin in pins})
        segments, edges = [], []
        for metal in metals:
            stacked = sorted(
                {
                    tuple(rect)
                    for pin in pins
                    if pin["layer"] == metal
                    for rect in pin["rects_um"]
                }
            )
            rects = []
            for x0, y0, x1, y1 in stacked:
                inside = any(
                    other != (x0, y0, x1, y1)
                    and other[0] <= x0 and other[1] <= y0
                    and other[2] >= x1 and other[3] >= y1
                    for other in stacked
                )
                if inside:
                    continue
                rects.append(f"{x0:g}–{x1:g} × {y0:g}–{y1:g}")
                distance = {
                    "W": x0,
                    "S": y0,
                    "E": figures["width_um"] - x1,
                    "N": figures["height_um"] - y1,
                }
                edges.append(min(distance, key=distance.get))
            segments.append(", ".join(rects) if len(metals) == 1 else f"{metal}: " + ", ".join(rects))
        lines.append(
            f"| `{name}` | {pins[0]['direction']} | {pins[0]['use']} |"
            f" {'; '.join(segments)} | {'/'.join(edges)} |"
        )
    return "\n".join(lines)


def run(*, check: bool, markdown: bool, klt_override: str | None) -> int:
    repo_root = nl.repo_root(HERE)
    gds_path = os.path.join(HERE, GDS_NAME)
    socket_path = os.path.join(HERE, SOCKET_NAME)
    lef_path = os.path.join(HERE, LEF_NAME)
    gds_hash = sha256(gds_path)

    klt = resolve_pinned_klt(klt_override)
    identity = klt_identity(klt)
    pdk = resolve_pdk(klt)
    cell_library = flow_cell_library()
    layer_map = parse_layer_map(os.path.join(pdk["assets"]["klayout"], LAYER_MAP))

    layout = kdb.Layout()
    layout.read(gds_path)
    top = layout.cell(TOP)
    if top is None:
        raise ToolingError(f"{GDS_NAME} has no cell {TOP}")
    labels: list[Label] = []
    for spec in PIN_LABEL_LAYERS:
        label_layer = layout.find_layer(*spec)
        if label_layer is not None:
            labels += collect_labels(layout, top, label_layer, spec)
    if not labels:
        raise ToolingError(f"{GDS_NAME} carries no pin label text")
    ports = reference_ports(os.path.join(HERE, REF_NAME))
    entries, withheld = build_entries(layout, top, labels, ports, layer_map)
    socket = socket_document(layout, top, entries)

    flat = top.flatten(-1)
    islands, net_count = label_islands(layout, flat, labels, layer_map)
    check_islands(islands, {entry.label.name for entry in entries})
    drawn = {
        geo.LAYER_NAMES[layer]: kdb.Region(
            flat.begin_shapes_rec(layout.find_layer(*layer))
        ).merged()
        for layer in (geo.L_METAL2, geo.L_METAL3, geo.L_METAL4, geo.L_METAL5)
    }
    stack = [geo.LAYER_NAMES[layer] for layer in (
        geo.L_METAL1, geo.L_METAL2, geo.L_METAL3, geo.L_METAL4, geo.L_METAL5,
    )]
    above = {}
    for index, name in enumerate(stack[:-1]):
        region = kdb.Region()
        for higher in stack[index + 1:]:
            region += drawn[higher]
        above[name] = region.merged()

    with tempfile.TemporaryDirectory() as scratch:
        scratch_socket = os.path.join(scratch, SOCKET_NAME)
        with open(scratch_socket, "w", encoding="utf-8") as handle:
            json.dump(socket, handle, indent=2)
            handle.write("\n")
        scratch_lef = os.path.join(scratch, LEF_NAME)
        gds_arg = os.path.relpath(gds_path, repo_root)
        report = run_klt_json(
            klt,
            repo_root,
            [
                LEF_COMMAND,
                gds_arg,
                "--socket",
                os.path.relpath(scratch_socket, repo_root),
                "--macro-name",
                TOP,
                "--cell-library",
                cell_library,
                "--top",
                TOP,
                "--pdk",
                PDK_VARIANT,
                "--obs-mode",
                OBS_MODE,
                "--require-power-pins",
                "-o",
                os.path.relpath(scratch_lef, repo_root),
            ],
        )
        lef_text = read_bytes(scratch_lef).decode("utf-8")
        figures = verify_abstract(
            report, lef_text, layout, top, ports, entries, layer_map
        )
        socket_check = run_klt_json(
            klt,
            repo_root,
            [
                SOCKET_CHECK_COMMAND,
                gds_arg,
                "--socket",
                os.path.relpath(scratch_socket, repo_root),
                "--top",
                TOP,
            ],
        )
        failed = [
            check["name"] for check in socket_check["checks"] if check["status"] == "fail"
        ]
        if socket_check["status"] != "pass" or failed:
            raise AbstractError(f"klt socket-check failed: {failed or socket_check}")

        sky = sky_per_port(report, layout, top, above)
        print_summary(
            identity, pdk, cell_library, labels, withheld, islands, net_count, report,
            figures, sky, gds_hash,
        )
        if markdown:
            print()
            print(markdown_table(report, figures))

        committed = {socket_path: scratch_socket, lef_path: scratch_lef}
        drift = [
            path
            for path, fresh in committed.items()
            if not os.path.isfile(path) or read_bytes(path) != read_bytes(fresh)
        ]
        if check:
            if drift:
                print(f"--check: differs from the committed bytes: {drift}", file=sys.stderr)
                return EXIT_MISMATCH
            print(f"--check: {SOCKET_NAME} and {LEF_NAME} are byte-identical")
            return EXIT_OK
        for path, fresh in committed.items():
            shutil.copyfile(fresh, path)
    print(
        f"wrote {SOCKET_NAME} and {LEF_NAME}; {GDS_NAME} untouched (sha256"
        f" {gds_hash[:12]} before, {sha256(gds_path)[:12]} after)"
    )
    return EXIT_OK


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="regenerate in a temporary directory and compare with the committed bytes",
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        help="also print the pin table README.md carries",
    )
    parser.add_argument("--klt", help="path to the pinned klt build (default: searched for)")
    args = parser.parse_args()
    try:
        return run(check=args.check, markdown=args.markdown, klt_override=args.klt)
    except (ToolingError, AbstractError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_TOOLING if isinstance(exc, ToolingError) else EXIT_MISMATCH


if __name__ == "__main__":
    sys.exit(main())
