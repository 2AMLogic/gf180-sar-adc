"""Deck composition and ngspice execution for one PVT point."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import time
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import Decimal, DecimalException, InvalidOperation
from pathlib import Path

from .corners import PvtPoint
from .pdk import MIM_DENSITIES, Pdk
from .testbench import Testbench

NGSPICE = "ngspice"
DEFAULT_TIMEOUT_S = 300

# `print` output for a length-1 vector: "m_vout = 6.9043645202e-01"
_MEAS_RE = re.compile(r"^\s*m_(\w+)\s*=\s*([-+]?[0-9.]+(?:[eE][-+]?[0-9]+)?)\s*$")
_ERROR_RE = re.compile(r"^\s*(?:Error|ERROR|Fatal|fatal error|doAnalyses:)", re.MULTILINE)

#: Lines that mark a HARD analysis failure: ngspice gave up on the analysis
#: before it reached the stop time the manifest asked for, so every vector in
#: the run holds truncated data.
#:
#:     doAnalyses: TRAN:  Timestep too small; time = 1.40244e-06, ...
#:     tran simulation(s) aborted
#:
#: This is deliberately a *separate* pattern from :data:`_ERROR_RE`, and not a
#: widening of it. ``_ERROR_RE`` matches any ``Error``/``Fatal`` line, which
#: ngspice also prints for recoverable, per-measurement complaints ("Error:
#: measure tdr_b when(WHEN) : out of interval") that legitimately leave the
#: rest of the run intact. These three markers instead say the *analysis*
#: stopped, which invalidates every number the run printed regardless of how
#: many of them parsed -- see :func:`analysis_aborted`.
_ABORT_RE = re.compile(
    r"^.*(?:doAnalyses:|Timestep too small|simulation\(s\) aborted).*$", re.MULTILINE
)

#: The vector whose ``print`` carries a transient's final timepoint out of the
#: deck: ``h_end_1`` follows the manifest's first ``tran`` line, ``h_end_2`` its
#: second. Deliberately not ``m_``-prefixed -- that is the manifest-measurement
#: prefix :data:`_MEAS_RE` reads -- and *reserved*: on the batch path the probe
#: is read back by name, so a manifest measurement of the same name would be
#: mistaken for its verdict (issue #1291).
STOP_PROBE = "h_end_{}"
_STOP_PROBE_RE = re.compile(r"h_end_\d+")
#: ``print`` output for the probe, one line per execution: "h_end_1 = 8.5000000000e-06"
_STOP_VALUE_RE = re.compile(
    r"^[ \t]*((?:[a-z_]\w*__)?h_end_\d+)\s*=\s*([-+]?[0-9.]+(?:e[-+]?\d+)?)\s*$",
    re.MULTILINE | re.IGNORECASE,
)

#: A number in ngspice's own notation, with its scale suffix as trailing letters.
_SPICE_NUMBER_RE = re.compile(r"^([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)([A-Za-z]*)$")
#: ngspice's scale suffixes. ``meg`` and ``mil`` are looked up before the bare
#: ``m``, which ngspice reads as milli.
_SPICE_SCALE = {
    "": "1", "s": "1", "t": "1e12", "g": "1e9", "meg": "1e6", "k": "1e3",
    "m": "1e-3", "u": "1e-6", "n": "1e-9", "p": "1e-12", "f": "1e-15", "mil": "25.4e-6",
}

#: A single-node voltage reference inside an analysis line: ``v(ok_aerr)``.
#: The node name is anything free of parentheses, whitespace and commas, so a
#: digit-leading node (``v(12)``, as an extracted netlist can name one) is
#: recognised as readily as a named one. Only the single-argument form is
#: recognised -- see :func:`measured_vectors`. This is the one definition of
#: the form: the extracted-deck generator
#: (`layout/adc-top/parasitics/gen_extracted_core_tb.py`) imports it for its
#: ``.save`` sets rather than keeping a second matcher (issue #1027).
NODE_REF_RE = re.compile(r"\bv\s*\(\s*([^()\s,]+)\s*\)", re.IGNORECASE)
#: A differential voltage reference, ``v(a,b)``. Matched only to REFUSE, never
#: to parse -- the save list cannot express it.
DIFF_NODE_REF_RE = re.compile(r"\bv\s*\([^()]*,", re.IGNORECASE)
#: Any other vector-valued reference the save list would have to cover: the
#: differential form above, branch currents ``i(vsrc)``, device parameters
#: ``@m1[id]``. Their presence disables the save list rather than silently
#: dropping a vector a ``meas`` line needs.
_OTHER_REF_RE = re.compile(
    DIFF_NODE_REF_RE.pattern + r"|\bi\s*\(|@\w+\[", re.IGNORECASE
)


class NgspiceMissing(RuntimeError):
    pass


class UnsupportedSaveList(RuntimeError):
    """``save_measured_only`` was asked for on a manifest that references
    something other than plain ``v(node)`` vectors."""


def measured_vectors(tb: Testbench) -> list[str]:
    """The ``v(node)`` vectors this testbench's own manifest reads.

    Scans both halves of the manifest that can name a vector -- the analysis
    lines (``meas tran ... v(ok_drdy) ...``) and the ``measure`` expressions
    (``let m_x = <expr>``) -- so a save list can never omit a node one of
    them needs. Order is first-seen, so the emitted line is stable for a
    given manifest.

    Used to build an ngspice ``save`` list, so the run stores only the nodes
    it actually measures instead of every node voltage and branch current in
    the deck (ngspice's default).

    Raises :class:`UnsupportedSaveList` if either half references a vector
    this function cannot express as a single-node ``v(...)`` -- a
    differential ``v(a,b)``, a branch current ``i(...)``, or a device
    parameter ``@dev[param]``. Refusing is deliberate: a save list that
    silently omitted such a vector would turn a measured value into a
    "vector not found" error at the far end of a long run.
    """
    vectors: list[str] = []
    sources = [(line, "analysis line") for line in tb.analysis_lines]
    sources += [(expr, "measure expression") for expr in tb.measure.values()]
    for text, what in sources:
        if _OTHER_REF_RE.search(text):
            raise UnsupportedSaveList(
                f"{what} references a vector the save list cannot cover: {text!r}"
            )
        for node in NODE_REF_RE.findall(text):
            expr = f"v({node})"
            if expr not in vectors:
                vectors.append(expr)
    return vectors


def ngspice_version() -> str:
    exe = shutil.which(NGSPICE)
    if not exe:
        raise NgspiceMissing(
            "ngspice not found on PATH.\n"
            "  macOS:  brew install ngspice\n"
            "  Debian: apt-get install ngspice\n"
            "See docs/environment-setup.md."
        )
    out = subprocess.run(
        [exe, "--version"], capture_output=True, text=True, check=False
    ).stdout
    for line in out.splitlines():
        if "ngspice-" in line:
            return line.strip().lstrip("* ").strip()
    return out.strip().splitlines()[0] if out.strip() else "unknown"


def ngspice_banner() -> str:
    """Full ``ngspice --version`` output (stdout + stderr), verbatim.

    Kept separate from :func:`ngspice_version`, which the toolchain pin check
    uses. Returns ``""`` when the command fails or prints nothing; nothing
    (compiler, KLU, OpenMP) is inferred beyond what the binary reports.
    """
    exe = shutil.which(NGSPICE)
    if not exe:
        return ""
    try:
        proc = subprocess.run(
            [exe, "--version"], capture_output=True, text=True, check=False, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return (proc.stdout + proc.stderr).strip("\n")


_COMPAT_RE = re.compile(
    r"^(No compatibility mode selected!|Compatibility modes? selected:.*)$", re.MULTILINE
)


def parse_compat_note(text: str) -> str:
    """The front-end compatibility note in a point's output, or ``""`` if absent.

    Absence is not evidence of "no compatibility mode": only the explicit
    ``No compatibility mode selected!`` line counts as that observation.
    """
    match = _COMPAT_RE.search(text)
    return match.group(1).strip() if match else ""


def mim_wrapper_subckts(pdk: Pdk) -> list[str]:
    """Stable ``mim_cap_<density>`` aliases for the resolved variant's stack.

    The PDK names its MIM subckts after the metal pair the capacitor sits
    between (``cap_mim_2f0_m4m5_noshield``), which is a *variant* property,
    not a device property. Testbenches therefore instantiate the stable name
    ``mim_cap_2f0`` and the harness binds it here, once, from
    :attr:`Pdk.mim_stack` -- so a CDAC testbench never hardcodes a
    metal-stack assumption and a variant switch cannot silently leave a
    testbench pointing at the wrong model.

    ``dtemp`` is forwarded (default 0, i.e. the deck's own ``.temp``) because
    the MiM temperature coefficient cannot otherwise be measured *within* one
    PVT point: ``.temp`` is global to a deck, so a single-deck tempco
    extraction needs a per-instance temperature offset. The PDK subckt already
    accepts ``dtemp``; this wrapper just stops hiding it.
    """
    lines = [
        "* ---- CDAC MIM unit-cap aliases (bound to this PDK variant's stack) --",
        f"* variant {pdk.variant} -> MIM between {pdk.mim_stack}",
    ]
    for density in sorted(MIM_DENSITIES):
        subckt = pdk.mim_subckt(density)
        lines += [
            f".subckt mim_cap_{density} 1 2 c_width=10u c_length=10u dtemp=0",
            f"Xmim 1 2 {subckt} c_width=c_width c_length=c_length dtemp=dtemp",
            ".ends",
        ]
    return lines


@dataclass(frozen=True)
class DeckRefs:
    """How a composed deck spells the three files it reads.

    The default (``None``) is what ``ngspice -b`` reads on this host: the
    absolute paths of the resolved PDK and of the testbench fragment. A deck
    that leaves this host cannot carry them, so deck transport
    (:mod:`harness.batch`) spells each one relative to the files staged
    beside the deck; nothing else in the deck changes.
    """

    design_include: str
    model_lib: str
    netlist: str


def compose_deck(tb: Testbench, pdk: Pdk, point: PvtPoint,
                 num_threads: int = 0, save_measured_only: bool = False,
                 refs: DeckRefs | None = None,
                 save_vectors: list[str] | None = None) -> str:
    """Build the complete, self-contained ngspice deck for one PVT point.

    ``num_threads`` (0 = leave ngspice's default alone) emits ``set
    num_threads=N`` at the top of the control block. It is a **scheduling**
    knob, not a circuit one: an OpenMP-built ngspice defaults to one thread
    per processor, which on a busy host makes several concurrent points
    fight over the same cores and burn most of their CPU in OpenMP
    spin-waits. Measured on the extracted-core INL/DNL deck (issue #89,
    ~1300 devices): 239 s wall / 19 min CPU at the default against 71 s
    wall / 71 s CPU at ``num_threads=1`` on the same contended host --
    3.4x faster wall and 16x less CPU, for **bit-identical measurements**
    (``gain_err_lsb = -1.994219684`` either way). Grid throughput comes from
    ``-j``, not from ngspice's internal threads.

    ``save_measured_only`` emits an ngspice ``save`` line naming exactly the
    node voltages this manifest's own ``meas`` lines read (see
    :func:`measured_vectors`). It is a **data-retention** knob, not a circuit
    one: the solver still solves the identical network, but the output plot
    keeps only the measured nodes instead of every node voltage and branch
    current in the deck (ngspice's default). On a large deck that default
    retention, not CPU, is the binding constraint -- measured on
    ``sar-logic-timing-gates`` (five synthesized ~181-cell DUT instances):
    the resident set grows ~4.3 MB per simulated nanosecond, i.e. ~36 GB for
    that manifest's ratified 8.5 us run, on a 15.7 GB host. With the save
    list the same point holds a flat ~167 MB and runs ~1.3x faster (708 s ->
    549 s to an identical 0.25 us truncation), for identical ``meas`` output.

    ``save_vectors`` is that list already derived and validated
    (:func:`measured_vectors`). A caller composing many decks off one
    manifest -- the CLI, under ``--save-measured-vectors`` -- derives it
    once before any point runs and hands every deck the same ordered list
    instead of scanning the manifest again per deck (issue #1451).
    ``None`` (the default) derives it here, so a direct call still gets it
    from the manifest; ``[]`` is a *validated* empty list, distinct from the
    flag being off, and emits no ``save`` line exactly as a derived empty
    one does. It is read only under ``save_measured_only``.

    ``refs`` spells the three file references the deck reads (see
    :class:`DeckRefs`); the circuit, the PVT header and the control block are
    the same either way.

    Every ``tran`` line is followed immediately by a stop-time probe
    (:func:`stop_time_probe_lines`) that prints the transient's final
    timepoint, so :func:`score_output` can verify that the run reached the
    stop time the line declares (issue #1291). It is the harness's own
    vector, ``h_end_<n>``, never a manifest measurement: it adds nothing to
    ``measurements`` and changes nothing about the circuit or the analysis.
    """
    design_include = pdk.design_include if refs is None else refs.design_include
    model_lib = pdk.model_lib if refs is None else refs.model_lib
    netlist = str(tb.netlist) if refs is None else refs.netlist
    lines: list[str] = [
        f"* {tb.name} @ {point.corner_id} -- GENERATED by sim/harness, do not edit",
        f"* corner={point.corner.name} ({point.corner.description})",
        f"* temp={point.temp_c} C  vdd={point.vdd} V  pdk={pdk.variant}@{pdk.version}",
        "",
        "* ---- PVT parameters -------------------------------------------------",
        f".param vdd_nom={tb.nominal_supply_v!r}",
        f".param vdd_val={point.vdd!r}",
        f".param temp_c={point.temp_c!r}",
    ]
    for key, value in tb.params.items():
        lines.append(f".param {key}={value}")

    lines += [
        "",
        "* ---- gf180mcu models ------------------------------------------------",
        f'.include "{design_include}"',
    ]
    for section in point.corner.sections:
        lines.append(f'.lib "{model_lib}" {section}')

    lines += ["", *mim_wrapper_subckts(pdk)]

    lines += [
        "",
        f".temp {point.temp_c!r}",
    ]
    for option in tb.options:
        lines.append(f".options {option}")

    lines += [
        "",
        "* ---- testbench ------------------------------------------------------",
        f'.include "{netlist}"',
        "",
        "* ---- measurement ----------------------------------------------------",
        ".control",
        "set numdgt=10",
        "set noaskquit",
    ]
    if num_threads:
        lines.append(f"set num_threads={num_threads}")
    if save_measured_only:
        vectors = measured_vectors(tb) if save_vectors is None else save_vectors
        if vectors:
            lines.append("  save " + " ".join(vectors))
    probes = 0
    for analysis in tb.analysis_lines:
        lines.append(f"  {analysis}")
        if is_tran(analysis):
            probes += 1
            lines += stop_time_probe_lines(STOP_PROBE.format(probes))
    for name, expr in tb.measure.items():
        lines.append(f"  let m_{name} = {expr}")
    for name in tb.measure:
        lines.append(f"  print m_{name}")
    lines += [".endc", ".end", ""]
    return "\n".join(lines)


@dataclass
class PointResult:
    point: PvtPoint
    status: str                                   # "ok" | "failed" | "error"
    measurements: dict[str, float] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    seconds: float = 0.0
    deck: str = ""
    log: str = ""
    message: str = ""
    # Front-end compatibility note ngspice printed for this point, verbatim
    # ("" = none observed: timeout, batch point without a log, or no note).
    compat_note: str = ""

    def as_dict(self) -> dict:
        record = self.point.as_dict()
        record.update(
            {
                "status": self.status,
                "measurements": self.measurements,
                "seconds": round(self.seconds, 3),
                "deck": self.deck,
                "log": self.log,
            }
        )
        if self.missing:
            record["missing_measurements"] = self.missing
        if self.message:
            record["message"] = self.message
        if self.compat_note:
            record["compat_note"] = self.compat_note
        return record


def parse_measurements(text: str) -> dict[str, float]:
    found: dict[str, float] = {}
    for line in text.splitlines():
        match = _MEAS_RE.match(line)
        if match:
            try:
                found[match.group(1)] = float(match.group(2))
            except ValueError:  # pragma: no cover - regex already constrains this
                continue
    return found


def analysis_aborted(text: str) -> str:
    """The first line of ngspice output marking a hard analysis failure, or ``""``.

    A truncated transient is not self-announcing in the numbers. ngspice still
    prints every ``meas``/``print`` result it can compute from the data it got
    *before* giving up, so a manifest whose measurements all happen to parse
    off truncated data -- the single unbounded-right ``meas ... MAX ...
    FROM=...`` case is the worst offender, because it always yields a number --
    produces output indistinguishable from a completed run if you only look at
    what parsed. Issue #341: ten points of
    ``sim/sar-logic-timing-gates-lt/records/20260920-182006-2422cac.md``
    were scored as completed PASS/FAIL that way, each one a ``MAX`` over
    roughly 1.4 us of a ratified ``tran 5n 8.5u 0 5n``.

    So the abort has to be read off the *output*, not off the measurements.
    Callers must treat a non-empty return as disqualifying: the point did not
    complete, whatever it managed to print.
    """
    match = _ABORT_RE.search(text)
    return match.group(0).strip() if match else ""


def spice_seconds(token: str) -> float | None:
    """``"8.5u"`` -> ``8.5e-06`` in ngspice's scale-suffix vocabulary, or ``None``.

    Unit letters after the scale are ignored, as ngspice ignores them
    (``10pF``). Anything that is not a number -- a ``{param}`` expression, a
    bare word -- is ``None``: this harness does not evaluate ngspice
    expressions, and a caller must treat ``None`` as "unknown", never as 0.
    """
    match = _SPICE_NUMBER_RE.match(token.strip())
    if not match:
        return None
    letters = match.group(2).lower()
    suffix = letters[:3] if letters.startswith(("meg", "mil")) else letters[:1]
    if suffix not in _SPICE_SCALE:
        return None
    # Apply the exponent and scale before rounding to the solver's float.
    # Rounding twice can make 1.0e3n one float larger than 1e-6s.
    try:
        seconds = float(Decimal(match.group(1)) * Decimal(_SPICE_SCALE[suffix]))
    except DecimalException:
        return None
    return seconds if math.isfinite(seconds) else None


@dataclass(frozen=True)
class TransientStop:
    """One ``tran`` line of a manifest: the stop time it declares, and the
    probe that reports where the run actually stopped.

    ``tstop`` is ``None`` when ``token`` is not a number :func:`spice_seconds`
    reads. Such a run can never be verified to have reached its stop time, so
    it is never scored ``ok`` (:func:`transient_shortfall`) -- refused by name
    rather than guessed at.
    """

    line: str
    token: str | None
    tstop: float | None
    probe: str


def is_tran(line: str) -> bool:
    """Is this analysis line a ``tran`` statement? (First word, any case.)"""
    head = line.split(maxsplit=1)
    return bool(head) and head[0].lower() == "tran"


def is_stop_probe(name: str) -> bool:
    """Is ``name`` (or its last dotted component) a stop-time probe's name?"""
    return bool(_STOP_PROBE_RE.fullmatch(name.rsplit(".", 1)[-1].strip().lower()))


def transient_stops(analyses: Iterable[str]) -> tuple[TransientStop, ...]:
    """Every ``tran`` line in ``analyses``, as the stop it declares.

    Only a line whose first word is ``tran`` counts, wherever it sits: a
    transient inside a ``dowhile`` body is probed on every iteration, and
    :func:`transient_shortfall` judges the shortest of them. ``tran tstep
    tstop [tstart [tmax]]`` is positional, so the stop time is the third token.
    """
    stops: list[TransientStop] = []
    for line in analyses:
        if not is_tran(line):
            continue
        tokens = line.split()
        token = tokens[2] if len(tokens) > 2 else None
        stops.append(TransientStop(
            line=line,
            token=token,
            tstop=None if token is None else spice_seconds(token),
            probe=STOP_PROBE.format(len(stops) + 1),
        ))
    return tuple(stops)


def final_time_expr(scale: str = "time") -> str:
    """Read the last sample of the solver's transient time vector."""
    return f"{scale}[length({scale})-1]"


def stop_time_probe_lines(probe: str) -> list[str]:
    """The control-block form of a stop-time probe, for a deck this harness composes.

    Emitted directly after its ``tran`` line, so it reads the solver's own
    plot before any later ``linearize`` or second analysis replaces the
    current one.
    """
    return [f"  let {probe} = {final_time_expr()}", f"  print {probe}"]


def parse_stop_times(text: str) -> dict[str, list[Decimal]]:
    """Every final timepoint each ``h_end_<n>`` probe printed, by probe.

    ``time`` is the scale of every transient plot, so the probe is there even
    under a ``save`` list; its last element is where the solver stopped.
    """
    found: dict[str, list[Decimal]] = {}
    for name, value in _STOP_VALUE_RE.findall(text):
        try:
            # Keep trailing zeroes: they record the precision of this print.
            endpoint = Decimal(value)
        except InvalidOperation:
            continue
        found.setdefault(name.lower(), []).append(endpoint)
    return found


def _reached_stop(endpoint: Decimal | float, tstop: float) -> bool:
    if isinstance(endpoint, Decimal):
        digits = len(endpoint.as_tuple().digits)
        return endpoint >= Decimal(f"{tstop:.{digits}g}")
    return endpoint >= tstop  # a numeric report alone carries no print precision


def transient_shortfall(
    stops: Iterable[TransientStop], end_times: Mapping[str, Iterable[float | Decimal]]
) -> str:
    """Why these transients cannot be scored ``ok``, or ``""`` when each one
    is verified to have reached its declared stop time.

    A transient that stops early is not self-announcing. :func:`analysis_aborted`
    catches the stop ngspice announces; this catches the one it does not --
    ngspice evaluates a right-bounded ``meas ... MAX ... FROM=.. TO=<tstop>``
    happily over whatever data it got, so a run that printed every
    measurement still says nothing about whether it finished (issue #1291).
    The verdict is read off the stop-time probe instead of the measurements.

    ``end_times[stop.probe]`` is every final timepoint reported for that
    probe: :func:`parse_stop_times` of a transcript, or the one-element
    verdict a batch report carries (:mod:`harness.batch`). **No entry is not
    a pass** -- a run whose probe printed nothing is a run whose finish is
    unverified. A manifest with no ``tran`` has nothing to verify and
    returns ``""``.
    """
    for stop in stops:
        if stop.tstop is None:
            return (
                f"transient {stop.line!r} declares no stop time this harness can read "
                f"(tstop {stop.token!r}), so the run cannot be verified to have reached "
                "it; not scoring it ok"
            )
        reported = [
            value for value in end_times.get(stop.probe) or []
            if isinstance(value, (Decimal, int, float)) and not isinstance(value, bool)
            and math.isfinite(value)
        ]
        if not reported:
            return (
                f"transient {stop.line!r} reported no {stop.probe} (its stop-time probe), "
                f"so it is not verified to have reached its declared stop time "
                f"{stop.tstop:.6e}; not scoring it ok"
            )
        shortest = min((float(value) for value in reported if not _reached_stop(value, stop.tstop)),
                       default=None)
        if shortest is not None:
            return (
                f"transient {stop.line!r} stopped at {shortest}, short of its "
                f"declared stop time {stop.tstop}; every measurement printed over "
                "it is over truncated data"
            )
    return ""


def _partial_output(exc: subprocess.TimeoutExpired) -> str:
    """stdout+stderr the killed process had already produced.

    ``subprocess.run(..., capture_output=True)`` carries whatever the process
    printed on the :class:`subprocess.TimeoutExpired` it raises -- the
    partial transcript a timed-out point leaves behind is precisely the
    evidence whose cause a reader most wants to inspect (issue #879), so it
    is retained instead of discarded. ``text=True`` normally hands decoded
    strings, but some Python versions carry raw ``bytes`` anyway -- decode
    defensively rather than assume. ``None`` means nothing was captured, and
    an empty capture yields ``""`` so the log stays exactly the
    ``TIMEOUT after Ns`` status line.
    """
    stdout = exc.stdout or ""
    stderr = exc.stderr or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode(errors="replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode(errors="replace")
    if not (stdout or stderr):
        return ""
    return stdout + "\n" + stderr


def run_point(
    tb: Testbench,
    pdk: Pdk,
    point: PvtPoint,
    workdir: Path,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    log_dir: Path | None = None,
    num_threads: int = 0,
    save_measured_only: bool = False,
    save_vectors: list[str] | None = None,
) -> PointResult:
    """Simulate one PVT point. Never raises for simulation failure.

    ``workdir`` holds the generated deck (scratch, disposable). ``log_dir``
    -- when given -- is where the raw ngspice output lands as
    ``<corner-id>.log``; that is the ``sim/<slug>/corners/<record-id>/``
    directory from ``sim/README.md``. It defaults to ``workdir`` so a
    throwaway run does not touch the evidence tree.

    ``save_vectors`` is the save list :func:`compose_deck` emits under
    ``save_measured_only`` -- the one derived for the whole grid, so a
    caller that holds it does not have every point derive it again.
    """
    workdir.mkdir(parents=True, exist_ok=True)
    log_dir = workdir if log_dir is None else log_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    deck_path = workdir / f"{point.corner_id}.spice"
    log_path = log_dir / f"{point.corner_id}.log"
    deck_path.write_text(compose_deck(
        tb, pdk, point, num_threads=num_threads,
        save_measured_only=save_measured_only, save_vectors=save_vectors,
    ))

    started = time.monotonic()
    try:
        proc = subprocess.run(
            [NGSPICE, "-b", str(deck_path)],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd=workdir,
            check=False,
        )
        output = proc.stdout + "\n" + proc.stderr
        returncode = proc.returncode
    except FileNotFoundError as exc:
        raise NgspiceMissing(str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - started
        return timeout_result(point, timeout_s, elapsed, deck_path.name, log_path.name,
                              log_path, _partial_output(exc))
    elapsed = time.monotonic() - started
    return score_output(tb, point, output, returncode, elapsed,
                        deck_path.name, log_path.name, log_path)


def timeout_result(
    point: PvtPoint,
    timeout_s: int,
    elapsed: float,
    deck: str,
    log: str,
    log_path: Path,
    transcript: str | None,
    *,
    missing_reason: str = "",
) -> PointResult:
    """File one timed-out point as ``log_path`` and return its ``error`` result.

    The timeout counterpart of :func:`score_output`: the one recording rule
    for a timed-out point, shared by the local runner (:func:`run_point`) and
    by both ``klt sim`` paths of :mod:`harness.batch` -- the corner set and
    deck transport -- so the record's log column reads alike wherever the
    point ran. ``TIMEOUT after <n>s`` is the greppable first line, ahead of
    the partial ``transcript``. ``None`` means no transcript came back: the
    log then carries ``NO TRANSCRIPT: <reason>`` instead of a stub that
    reads as a transcript.
    """
    if transcript is None:
        transcript = f"NO TRANSCRIPT: {missing_reason}\n"
        message = f"ngspice timed out after {timeout_s}s; no transcript retained: {missing_reason}"
    else:
        message = f"ngspice timed out after {timeout_s}s"
    log_path.write_text(f"TIMEOUT after {timeout_s}s\n" + transcript)
    return PointResult(
        point=point, status="error", seconds=elapsed, deck=deck, log=log, message=message,
    )


def score_output(
    tb: Testbench,
    point: PvtPoint,
    output: str,
    returncode: int,
    elapsed: float,
    deck: str,
    log: str,
    log_path: Path,
) -> PointResult:
    """Score one point's ngspice output and file it as ``log_path``.

    The one scoring rule for a point, shared by the local runner and by deck
    transport (:mod:`harness.batch`), so a deck scores the same wherever
    ``ngspice -b`` read it. Never raises for simulation failure.
    """
    log_path.write_text(output)
    compat_note = parse_compat_note(output)

    measurements = parse_measurements(output)
    missing = [name for name in tb.measure if name not in measurements]

    if missing:
        errors = "; ".join(_ERROR_RE.findall(output)[:3])
        first_error = next(
            (line.strip() for line in output.splitlines() if _ERROR_RE.match(line)), ""
        )
        return PointResult(
            point=point,
            status="failed",
            measurements=measurements,
            missing=missing,
            seconds=elapsed,
            deck=deck,
            log=log,
            compat_note=compat_note,
            message=first_error or errors or f"ngspice exit {returncode}, no measurements parsed",
        )

    # Everything the manifest named parsed -- which is NOT the same as the run
    # having completed. Check the output for a hard analysis failure before
    # scoring anything `ok`, or a transient that gave up a sixth of the way
    # into its ratified stop time is recorded as a completed PASS/FAIL on the
    # strength of a `MAX` taken over the truncated part (issue #341).
    aborted = analysis_aborted(output)
    if aborted:
        return PointResult(
            point=point,
            status="failed",
            measurements=measurements,
            seconds=elapsed,
            deck=deck,
            log=log,
            compat_note=compat_note,
            message=(
                "ngspice aborted the analysis before its stop time; every "
                f"measurement it printed is over truncated data: {aborted}"
            ),
        )

    # And a run ngspice did NOT announce as aborted still has to be shown to
    # have reached its stop time. Nothing in the measurements shows it: a
    # right-bounded `meas ... MAX ... FROM=.. TO=<tstop>` yields a number over
    # a truncated transient just as readily as a complete one. The deck's
    # stop-time probe is what shows it (issue #1291).
    short = transient_shortfall(transient_stops(tb.analysis_lines), parse_stop_times(output))
    if short:
        return PointResult(
            point=point,
            status="failed",
            measurements=measurements,
            seconds=elapsed,
            deck=deck,
            log=log,
            compat_note=compat_note,
            message=short,
        )

    return PointResult(
        point=point,
        status="ok",
        measurements=measurements,
        seconds=elapsed,
        deck=deck,
        log=log,
        compat_note=compat_note,
    )


def run_grid(
    tb: Testbench,
    pdk: Pdk,
    points: list[PvtPoint],
    workdir: Path,
    jobs: int = 1,
    timeout_s: int = DEFAULT_TIMEOUT_S,
    on_result=None,
    log_dir: Path | None = None,
    num_threads: int = 0,
    save_measured_only: bool = False,
    save_vectors: list[str] | None = None,
) -> list[PointResult]:
    """Run every PVT point; results come back in grid order regardless of jobs.

    ``save_vectors`` is the save list every point's deck is composed with
    under ``save_measured_only`` (:func:`compose_deck`) -- one derivation
    for the grid, not one manifest scan per point.
    """
    results: list[PointResult | None] = [None] * len(points)

    def _one(index_point):
        index, point = index_point
        result = run_point(
            tb, pdk, point, workdir, timeout_s=timeout_s, log_dir=log_dir,
            num_threads=num_threads, save_measured_only=save_measured_only,
            save_vectors=save_vectors,
        )
        results[index] = result
        if on_result is not None:
            on_result(result)
        return result

    if jobs <= 1:
        for item in enumerate(points):
            _one(item)
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            list(pool.map(_one, enumerate(points)))

    return [r for r in results if r is not None]
