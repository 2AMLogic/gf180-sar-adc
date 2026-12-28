#!/usr/bin/env python3
"""Unit tests for the PVT harness. No PDK and no ngspice required.

    python3 -m unittest discover -s sim/tests -v
"""

from __future__ import annotations

import contextlib
import datetime
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

SIM_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM_DIR))

from harness import batch, cli, corners, evidence, report, runner, testbench, toolchain  # noqa: E402
from harness import pdk as pdk_mod  # noqa: E402
from harness.pdk import MIM_STACK_BY_VARIANT, Pdk, UnknownVariant  # noqa: E402


def fake_pdk(root: Path, variant: str | None = None) -> Pdk:
    (root / "libs.tech" / "ngspice").mkdir(parents=True, exist_ok=True)
    (root / "libs.tech" / "ngspice" / "sm141064.ngspice").write_text("* fake\n")
    (root / "libs.tech" / "ngspice" / "design.ngspice").write_text("* fake\n")
    (root / "SOURCES").write_text("open_pdks deadbeef\n")
    return Pdk(path=root, variant=variant or root.name, source="test")


DEFAULT_NETLIST = "v1 out 0 dc {vdd_val}\n"
VOUT_CHECKS = {"vout": {"min": 0.0, "max": 10.0}}


def write_testbench(
    tb_dir: Path,
    manifest: dict | None = None,
    *,
    netlist: str = DEFAULT_NETLIST,
) -> Path:
    """Write a minimal x.spice + tb.json testbench into `tb_dir` and return it."""
    tb_dir.mkdir(parents=True, exist_ok=True)
    (tb_dir / "x.spice").write_text(netlist)
    base: dict = {"name": "x", "netlist": "x.spice", "measure": {"vout": "v(out)"}}
    if manifest is not None:
        base.update(manifest)
    (tb_dir / "tb.json").write_text(json.dumps(base))
    return tb_dir


class CornerTests(unittest.TestCase):
    def test_pvt_axes_match_the_mandated_grid(self):
        self.assertEqual(corners.DEFAULT_TEMPERATURES_C, (-40.0, 27.0, 125.0))
        self.assertAlmostEqual(corners.DEFAULT_SUPPLY_TOLERANCE, 0.10)

    def test_supply_points_are_nominal_plus_minus_ten_percent(self):
        self.assertEqual(corners.supply_points(3.3, 0.10), [2.97, 3.3, 3.63])

    def test_zero_tolerance_collapses_the_voltage_axis(self):
        self.assertEqual(corners.supply_points(3.3, 0.0), [3.3])

    def test_every_corner_names_one_section_per_device_family(self):
        for name, corner in corners.CORNERS.items():
            with self.subTest(corner=name):
                self.assertEqual(len(corner.sections), len(corners.FAMILIES), corner.sections)
                self.assertEqual(len(set(corner.sections)), len(corners.FAMILIES), corner.sections)

    def test_corner_sets_expand_and_deduplicate(self):
        resolved = corners.resolve_corners(["mos", "tt"])
        self.assertEqual([c.name for c in resolved], ["tt", "ff", "ss", "fs", "sf"])

    def test_unknown_corner_is_rejected(self):
        with self.assertRaises(KeyError):
            corners.resolve_corners(["nope"])

    def test_grid_is_full_factorial_and_ordered(self):
        grid = corners.build_grid(
            corners.resolve_corners(["mos"]), (-40, 27, 125), [2.97, 3.3, 3.63]
        )
        self.assertEqual(len(grid), 5 * 3 * 3)
        self.assertEqual(len({p.corner_id for p in grid}), 45)

    def test_corner_id_matches_the_ratified_naming(self):
        """sim/README.md: <corner-id> is <process>_<temp>c_<supply>v."""
        grid = corners.build_grid(
            corners.resolve_corners(["tt", "ss", "ff"]), (-40, 27, 125), [2.97, 3.3, 3.63]
        )
        ids = {p.corner_id for p in grid}
        self.assertIn("tt_27c_3.30v", ids)
        self.assertIn("ss_-40c_2.97v", ids)
        self.assertIn("ff_125c_3.63v", ids)

    # -- ADC-specific corner adaptation -------------------------------- #

    def test_capacitor_corners_exist_for_the_cdac(self):
        """A SAR ADC's accuracy rides on the CDAC, so the cap families must skew."""
        for name in ("cap_ff", "cap_ss", "mim_ff", "mim_ss", "moscap_ff", "moscap_ss"):
            self.assertIn(name, corners.CORNERS)
        mim_index = corners.FAMILIES.index("mimcap")
        moscap_index = corners.FAMILIES.index("moscap")
        self.assertEqual(corners.CORNERS["mim_ss"].sections[mim_index], "mimcap_ss")
        self.assertEqual(corners.CORNERS["moscap_ff"].sections[moscap_index], "moscap_ff")
        self.assertEqual(corners.CORNERS["cap_ss"].sections[mim_index], "mimcap_ss")
        self.assertEqual(corners.CORNERS["cap_ss"].sections[moscap_index], "moscap_ss")

    def test_mos_corners_leave_the_capacitors_typical(self):
        """Why the cdac corner set is necessary: MOS sweeps never move the caps."""
        mim_index = corners.FAMILIES.index("mimcap")
        for name in ("tt", "fs", "sf"):
            self.assertEqual(corners.CORNERS[name].sections[mim_index], "mimcap_typical")

    def test_cdac_corner_set_covers_both_capacitor_families(self):
        resolved = corners.resolve_corners(["cdac"])
        mim_index = corners.FAMILIES.index("mimcap")
        moscap_index = corners.FAMILIES.index("moscap")
        self.assertGreaterEqual(len({c.sections[mim_index] for c in resolved}), 3)
        self.assertGreaterEqual(len({c.sections[moscap_index] for c in resolved}), 3)

    def test_full_corner_set_covers_every_defined_corner(self):
        self.assertEqual(set(corners.CORNER_SETS["full"]), set(corners.CORNERS))

    def test_sabotage_keeps_the_names_and_flattens_the_sections(self):
        """The negative control must be indistinguishable by name, not by model."""
        original = corners.resolve_corners(["full"])
        sabotaged = corners.sabotage(original)
        self.assertEqual([c.name for c in sabotaged], [c.name for c in original])
        self.assertEqual(len({c.sections for c in sabotaged}), 1)
        self.assertEqual(sabotaged[0].sections, corners.CORNERS["tt"].sections)


class PdkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_mim_subckt_follows_the_variant_metal_stack(self):
        pdk = fake_pdk(self.root / "gf180mcuD")
        self.assertEqual(pdk.mim_stack, "m4m5")
        self.assertEqual(pdk.mim_subckt("2f0"), "cap_mim_2f0_m4m5_noshield")
        self.assertEqual(pdk.mim_subckt("1f0"), "cap_mim_1f0_m4m5_noshield")

    def test_every_known_variant_maps_to_a_stack(self):
        for variant in MIM_STACK_BY_VARIANT:
            with self.subTest(variant=variant):
                pdk = fake_pdk(self.root / variant)
                self.assertRegex(pdk.mim_subckt("1f5"), r"^cap_mim_1f5_m\dm\d_noshield$")

    def test_unknown_variant_is_a_loud_error_not_a_guess(self):
        pdk = fake_pdk(self.root / "gf180mcuZ")
        with self.assertRaises(UnknownVariant):
            pdk.mim_stack
        # ...and provenance degrades gracefully rather than exploding.
        self.assertEqual(pdk.provenance()["mim_stack"], "unknown")

    def test_unknown_density_is_rejected(self):
        pdk = fake_pdk(self.root / "gf180mcuD")
        with self.assertRaises(KeyError):
            pdk.mim_subckt("9f9")

    def test_provenance_identifies_the_install_never_its_location(self):
        """A record's PDK block is public and permanent (#1252): variant,
        revision, pin status and installer -- no path back to the account."""
        root = self.root / "synthetic-pdk-root-9c1d"
        pdk = Pdk(path=fake_pdk(root / "gf180mcuD").path, variant="gf180mcuD",
                  source=f"search_root:{root}")
        provenance = pdk.provenance()
        self.assertEqual(provenance["discovered_via"], "search_root")
        for key in ("variant", "open_pdks_version", "pin_status", "installer", "mim_stack"):
            self.assertIn(key, provenance)
        self.assertNotIn("path", provenance)
        self.assertNotIn(str(root), json.dumps(provenance))

    def test_discovery_is_the_mechanism_without_the_root_it_was_found_under(self):
        pdk = fake_pdk(self.root / "gf180mcuD")
        for source, discovery in (
            ("GF180_PDK_PATH", "GF180_PDK_PATH"),
            ("PDK_ROOT", "PDK_ROOT"),
            ("search_root:~/.ciel", "search_root"),
            ("search_root:/home/someone/pdks", "search_root"),
            ("search root: /opt/pdk", "search root"),
            ("PDK_ROOT environment variable", "PDK_ROOT environment variable"),
            ("/home/someone/pdks", "unknown"),
        ):
            with self.subTest(source=source):
                located = Pdk(path=pdk.path, variant=pdk.variant, source=source)
                self.assertEqual(located.discovery, discovery)


class PdkSearchPinTests(unittest.TestCase):
    """Search order and pin awareness (``~/.ciel`` before ``~/.volare``)."""

    OLD = "0123456789abcdef0123456789abcdef01234567"  # a stale, non-pinned revision

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.pin = toolchain.load_pins(SIM_DIR)["open_pdks"]

    def _tree(self, store: str, sources: str | None):
        root = self.home / store / "gf180mcuD"
        fake_pdk(root)
        if sources is None:
            (root / "SOURCES").unlink()
        else:
            (root / "SOURCES").write_text(sources)

    def _find(self):
        roots = (str(self.home / ".ciel"), str(self.home / ".volare"))
        with mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(pdk_mod, "BUILTIN_SEARCH_ROOTS", roots), \
                mock.patch.object(pdk_mod, "_load_config", return_value={}):
            return pdk_mod.find_pdk("gf180mcuD")

    def test_builtin_roots_search_ciel_before_volare(self):
        roots = pdk_mod.BUILTIN_SEARCH_ROOTS
        self.assertLess(roots.index("~/.ciel"), roots.index("~/.volare"))

    def test_stray_volare_tree_does_not_shadow_the_pinned_ciel_tree(self):
        self._tree(".volare", f"open_pdks {self.OLD}\n")
        self._tree(".ciel", f"open_pdks {self.pin}\n")
        found = self._find()
        self.assertIn(".ciel", str(found.path))
        self.assertEqual(found.pin_status, "match")

    def test_pinned_volare_tree_beats_a_stale_ciel_tree(self):
        self._tree(".ciel", f"open_pdks {self.OLD}\n")
        self._tree(".volare", f"open_pdks {self.pin}\n")
        self.assertEqual(self._find().pin_status, "match")

    def test_a_lone_old_tree_is_reported_as_mismatch(self):
        self._tree(".volare", f"open_pdks {self.OLD}\n")
        found = self._find()
        self.assertEqual(found.pin_status, "mismatch")
        self.assertEqual(found.provenance()["pin_status"], "mismatch")
        drifts = toolchain.check(found.version, "ngspice-46", "3.12.1",
                                 pins=toolchain.load_pins(SIM_DIR))
        self.assertEqual([d.tool for d in drifts], ["open_pdks"])

    def test_missing_sources_is_unknown_not_a_pass(self):
        self._tree(".ciel", None)
        found = self._find()
        self.assertEqual(found.version, "unknown")
        self.assertEqual(found.pin_status, "unknown")


    def test_klt_env_pdk_pin_check_rejects_stale_and_unknown_trees(self):
        sys.path.insert(0, str(SIM_DIR.parent / "layout"))
        try:
            import klt_env
        finally:
            sys.path.pop(0)
        self.assertIsNone(klt_env.pdk_pin_error({"version": f"open_pdks {self.pin}"}))
        for version in (f"open_pdks {self.OLD}", "unknown", None):
            with self.subTest(version=version):
                self.assertIn("pins", klt_env.pdk_pin_error({"version": version, "root": "r"}))


class PdkInstallerTests(unittest.TestCase):
    """Who placed the PDK tree, as the tree itself records it (not guessed)."""

    PIN = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
    BUNDLE = "307fa030469edc6d1f7b3b8fa42d10dc41d19525bad49cb26a8572bf45fa4918"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def _marker(self, **overrides):
        marker = {
            "key": f"pdk/gf180mcu/{self.PIN}/{self.BUNDLE}",
            "name": "gf180mcu",
            "sha256": self.BUNDLE,
            "synced": "2026-11-23T06:48:48Z",
            "version": self.PIN,
            "via": "artifact-broker",
        }
        marker.update(overrides)
        return json.dumps(marker, indent=2, sort_keys=True) + "\n"

    def _store_tree(self):
        """A ciel-layout store: ``~/.ciel/<variant>`` links into the version dir."""
        version_dir = self.home / ".ciel" / "ciel" / "gf180mcu" / "versions" / self.PIN
        pdk = fake_pdk(version_dir / "gf180mcuD")
        (pdk.path / "SOURCES").write_text(f"open_pdks {self.PIN}\n")
        link = self.home / ".ciel" / "gf180mcuD"
        link.symlink_to(Path("ciel/gf180mcu/versions") / self.PIN / "gf180mcuD")
        return Pdk(path=link, variant="gf180mcuD", source="search_root:~/.ciel")

    def test_store_marker_in_the_version_directory_identifies_the_installer(self):
        pdk = self._store_tree()
        (pdk.path.resolve().parent / ".pdk-store.json").write_text(self._marker())
        installer = pdk.installer
        self.assertEqual(installer["kind"], "pdk-store")
        self.assertEqual(installer["via"], "artifact-broker")
        self.assertEqual(installer["bundle_sha256"], self.BUNDLE)
        self.assertEqual(installer["synced"], "2026-11-23T06:48:48Z")
        self.assertEqual(installer["marker"], pdk_mod.MARKER_IN_PARENT_DIR)
        # The block reaches public records (#1252): the marker is named by
        # where it sits, never by a path.
        self.assertNotIn(str(self.home), json.dumps(installer))

    def test_store_marker_inside_a_flat_tree_is_read_too(self):
        pdk = fake_pdk(self.home / "share" / "pdk" / "gf180mcuD")
        (pdk.path / "SOURCES").write_text(f"open_pdks {self.PIN}\n")
        (pdk.path / ".pdk-store.json").write_text(self._marker())
        self.assertEqual(pdk.installer["kind"], "pdk-store")
        self.assertEqual(pdk.installer["marker"], pdk_mod.MARKER_IN_VARIANT_DIR)

    def test_marker_naming_another_family_is_not_adopted(self):
        pdk = self._store_tree()
        (pdk.path.resolve().parent / ".pdk-store.json").write_text(
            self._marker(name="sky130", key=f"pdk/sky130/{self.PIN}/{self.BUNDLE}")
        )
        installer = pdk.installer
        self.assertEqual(installer["kind"], "unrecorded")
        self.assertIn("sky130", installer["reason"])

    def test_marker_family_must_be_exactly_the_trees_family(self):
        pdk = self._store_tree()
        for family in ("gf180", "gf180mcuD", "gf180mcux"):
            (pdk.path.resolve().parent / ".pdk-store.json").write_text(self._marker(name=family))
            with self.subTest(family=family):
                installer = pdk.installer
                self.assertEqual(installer["kind"], "unrecorded")
                self.assertIn(family, installer["reason"])

    def test_marker_digest_must_be_a_64_hex_sha256(self):
        pdk = self._store_tree()
        for digest in ("broken", "", self.BUNDLE.upper(), self.BUNDLE[:-1], None):
            (pdk.path.resolve().parent / ".pdk-store.json").write_text(
                self._marker(sha256=digest))
            with self.subTest(digest=digest):
                installer = pdk.installer
                self.assertEqual(installer["kind"], "unrecorded")
                self.assertIn("sha256", installer["reason"])

    def test_captured_installer_survives_the_symlink_being_repointed(self):
        pdk = self._store_tree()
        (pdk.path.resolve().parent / ".pdk-store.json").write_text(self._marker())
        captured = pdk.capture_installer()
        (pdk.path.resolve().parent / ".pdk-store.json").unlink()
        self.assertEqual(pdk.installer["kind"], "unrecorded")
        self.assertEqual(captured.installer["bundle_sha256"], self.BUNDLE)

    def test_marker_naming_another_revision_is_not_adopted(self):
        pdk = self._store_tree()
        (pdk.path.resolve().parent / ".pdk-store.json").write_text(
            self._marker(version="0123456789abcdef0123456789abcdef01234567")
        )
        installer = pdk.installer
        self.assertEqual(installer["kind"], "unrecorded")
        self.assertIn("0123456789abcdef0123456789abcdef01234567", installer["reason"])

    def test_marker_in_a_higher_ancestor_does_not_describe_this_tree(self):
        pdk = self._store_tree()
        (self.home / ".ciel" / ".pdk-store.json").write_text(self._marker())
        self.assertEqual(pdk.installer["kind"], "unrecorded")

    def test_an_unreadable_marker_is_unrecorded_and_says_so(self):
        pdk = self._store_tree()
        (pdk.path.resolve().parent / ".pdk-store.json").write_text("{not json")
        installer = pdk.installer
        self.assertEqual(installer["kind"], "unrecorded")
        self.assertIn(".pdk-store.json", installer["reason"])

    def test_an_unmarked_tree_is_unrecorded_not_guessed(self):
        """`ciel enable`, volare and a hand copy all leave no per-install record."""
        installer = self._store_tree().installer
        self.assertEqual(installer["kind"], "unrecorded")
        self.assertIn("no PDK-store marker", installer["reason"])

    def test_no_installer_reason_carries_the_markers_path(self):
        """Every rejection used to quote the marker's absolute path, which the
        record then rendered verbatim (#1252). Each still names the marker by
        its place and says why it was not adopted."""
        broken = {
            "another family": self._marker(name="sky130"),
            "another revision": self._marker(
                version="0123456789abcdef0123456789abcdef01234567"),
            "broken digest": self._marker(sha256="broken"),
            "unreadable": "{not json",
        }
        pdk = self._store_tree()
        marker_path = pdk.path.resolve().parent / ".pdk-store.json"
        for label, text in broken.items():
            with self.subTest(marker=label):
                marker_path.write_text(text)
                installer = pdk.installer
                self.assertEqual(installer["kind"], "unrecorded")
                self.assertIn(".pdk-store.json", installer["reason"])
                self.assertIn("in the directory holding the variant directory",
                              installer["reason"])
                self.assertNotIn(str(self.home), installer["reason"])

    def test_provenance_carries_the_installer(self):
        pdk = self._store_tree()
        (pdk.path.resolve().parent / ".pdk-store.json").write_text(self._marker())
        self.assertEqual(pdk.provenance()["installer"]["kind"], "pdk-store")

    def _tools(self, which, run):
        return pdk_mod.installer_tools(which=which, run=run)

    def test_installer_tools_reports_the_version_of_what_is_on_path(self):
        run = mock.Mock(return_value=mock.Mock(returncode=0, stdout="\n2.6.1\n"))
        tools = self._tools(which=lambda name: f"/venv/bin/{name}", run=run)
        self.assertEqual(tools, {"ciel": "2.6.1"})
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["/venv/bin/ciel", "--version"])

    def test_installer_tool_missing_from_path_is_absent(self):
        run = mock.Mock()
        self.assertEqual(self._tools(which=lambda name: None, run=run), {})
        run.assert_not_called()

    def test_failed_version_probe_is_unavailable_never_an_exception(self):
        def boom(*_args, **_kwargs):
            raise OSError("exec format error")

        def empty(*_args, **_kwargs):
            return mock.Mock(returncode=0, stdout="")

        self.assertEqual(self._tools(lambda n: "/bin/n", boom), {"ciel": "unavailable"})
        self.assertEqual(self._tools(lambda n: "/bin/n", empty), {"ciel": "unavailable"})


class TestbenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def _write(self, netlist: str, manifest: dict | None = None) -> Path:
        """Lay out sim/<slug>/testbench/ the way sim/README.md specifies."""
        return write_testbench(
            self.dir / "an-experiment" / "testbench", manifest, netlist=netlist
        )

    def test_loads_a_valid_manifest(self):
        tb = testbench.load(self._write("v1 out 0 dc {vdd_val}\n"))
        self.assertEqual(tb.name, "x")
        self.assertEqual(tb.measure, {"vout": "v(out)"})
        self.assertEqual(tb.temperatures_c, (-40.0, 27.0, 125.0))

    def test_experiment_slug_comes_from_the_directory_layout(self):
        tb_dir = self._write("v1 out 0 dc {vdd_val}\n")
        for target in (tb_dir, tb_dir.parent):
            with self.subTest(target=target.name):
                tb = testbench.load(target)
                self.assertEqual(tb.experiment, "an-experiment")
                self.assertEqual(tb.experiment_dir.name, "an-experiment")

    def test_discover_finds_experiments_not_bare_manifest_dirs(self):
        self._write("v1 out 0 dc {vdd_val}\n")
        found = testbench.discover(self.dir)
        self.assertEqual([p.name for p in found], ["an-experiment"])

    def test_netlist_provenance_defaults_to_schematic(self):
        tb = testbench.load(self._write("v1 out 0 dc {vdd_val}\n"))
        self.assertEqual(tb.netlist_provenance, "schematic")
        self.assertEqual(tb.provenance()["netlist_provenance"], "schematic")

    def test_netlist_provenance_accepts_extracted_with_detail(self):
        tb = testbench.load(
            self._write(
                "v1 out 0 dc {vdd_val}\n",
                {"netlist_provenance": "extracted (layout/foo.gds -> extracted netlist)"},
            )
        )
        self.assertEqual(
            tb.netlist_provenance, "extracted (layout/foo.gds -> extracted netlist)"
        )

    def test_netlist_provenance_accepts_schematic_with_detail(self):
        """A parametric variant of the schematic deck is neither the ratified
        schematic netlist nor an extracted one. `sim/dr0019-cu-sweep/` re-runs
        the adc-enob-fft machinery against the same generator at a swept C_u;
        without this form the only way to record it is to mislabel it
        'extracted', which is the failure the check exists to prevent."""
        tb = testbench.load(
            self._write(
                "v1 out 0 dc {vdd_val}\n",
                {"netlist_provenance": "schematic (DR-0019 C_u sweep: C_u = 22.0000 fF)"},
            )
        )
        self.assertEqual(
            tb.netlist_provenance, "schematic (DR-0019 C_u sweep: C_u = 22.0000 fF)"
        )

    def test_netlist_provenance_rejects_unknown_values(self):
        """sim/README.md: 'schematic'/'schematic (<detail>)' or 'extracted',
        not free text -- a typo here would otherwise silently mislabel every
        record's provenance. In particular a BARE detail suffix without the
        opening parenthesis ('schematic-ish') is still rejected, so the
        variant form cannot be reached by accident."""
        for bad in ("layout", "schematic-ish", "Schematic (x)", "schematic(x)"):
            with self.subTest(value=bad):
                with self.assertRaises(ValueError) as ctx:
                    testbench.load(
                        self._write(
                            "v1 out 0 dc {vdd_val}\n", {"netlist_provenance": bad}
                        )
                    )
                self.assertIn("netlist_provenance", str(ctx.exception))

    def test_rejects_netlists_that_pin_the_temperature(self):
        with self.assertRaises(ValueError) as ctx:
            testbench.load(self._write("v1 out 0 dc 3.3\n.temp 27\n"))
        self.assertIn(".temp", str(ctx.exception))

    def test_rejects_netlists_that_include_models_themselves(self):
        with self.assertRaises(ValueError):
            testbench.load(self._write('.lib "models" typical\nv1 out 0 dc 3.3\n'))

    def test_rejects_a_manifest_without_measurements(self):
        with self.assertRaises(ValueError):
            testbench.load(self._write("v1 out 0 dc 3.3\n", {"measure": {}}))

    def test_rejects_an_upper_case_measurement_name(self):
        """ngspice folds vector names, so `let m_hold_L0 = ...` prints back as
        `m_hold_l0` and the runner's exact-name match never finds it: every
        point fails with 'no measurements parsed' AFTER the whole grid has been
        simulated. Refuse at load time instead of hours in."""
        with self.assertRaises(ValueError) as ctx:
            testbench.load(
                self._write("v1 out 0 dc 3.3\n", {"measure": {"hold_L0": "v(out)"}})
            )
        self.assertIn("lower case", str(ctx.exception))
        self.assertIn("hold_l0", str(ctx.exception))

    def test_rejects_a_check_on_an_unknown_measurement(self):
        with self.assertRaises(ValueError):
            testbench.load(
                self._write("v1 out 0 dc 3.3\n", {"checks": {"typo": {"min": 1}}})
            )

    def test_rejects_a_misspelled_check_key(self):
        """A silently-ignored min_spread_pct is the exact failure to avoid."""
        with self.assertRaises(ValueError) as ctx:
            testbench.load(
                self._write("v1 out 0 dc 3.3\n", {"checks": {"vout": {"min_spread": 5}}})
            )
        self.assertIn("min_spread", str(ctx.exception))

    def test_rejects_an_unknown_sensitivity_axis(self):
        with self.assertRaises(ValueError) as ctx:
            testbench.load(
                self._write(
                    "v1 out 0 dc 3.3\n",
                    {"checks": {"vout": {"min_spread_pct_by_axis": {"pressure": 1.0}}}},
                )
            )
        self.assertIn("pressure", str(ctx.exception))

    def test_the_repo_testbenches_are_valid(self):
        found = {p.name for p in testbench.discover(SIM_DIR)}
        self.assertIn("smoke-sar-bias", found)
        self.assertIn("device-cdac-cap", found)
        for slug in sorted(found):
            with self.subTest(experiment=slug):
                tb = testbench.load(SIM_DIR / slug)
                self.assertEqual(tb.nominal_supply_v, 3.3)
                self.assertEqual(tb.experiment, slug)
                self.assertTrue(tb.measure)

    def test_the_acceptance_testbench_pins_every_pvt_axis(self):
        """The whole point of smoke-sar-bias: all three axes are asserted."""
        tb = testbench.load(SIM_DIR / "smoke-sar-bias")
        asserted = set()
        for spec in tb.checks.values():
            asserted |= set(spec.get("min_spread_pct_by_axis") or {})
        self.assertEqual(asserted, set(testbench.AXES))

    def test_the_cdac_testbench_asserts_capacitor_process_sensitivity(self):
        tb = testbench.load(SIM_DIR / "device-cdac-cap")
        self.assertIn("cdac", tb.corners)
        floors = [
            (spec.get("min_spread_pct_by_axis") or {}).get("process")
            for name, spec in tb.checks.items()
            if name.startswith("cmim")
        ]
        self.assertTrue(any(f for f in floors), "no MiM process-sensitivity floor")


class DeckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        tb_dir = write_testbench(
            root / "tb",
            {
                "measure": {"vout": "v(out)", "iq": "-i(v1)"},
                "params": {"cload": "1p"},
                "options": ["reltol=1e-5"],
            },
        )
        self.tb = testbench.load(tb_dir)
        self.pdk = fake_pdk(root / "gf180mcuD")
        self.point = corners.build_grid(corners.resolve_corners(["ss"]), (125,), [3.63])[0]
        self.deck = runner.compose_deck(self.tb, self.pdk, self.point)

    def test_deck_sets_the_pvt_point(self):
        self.assertIn(".param vdd_val=3.63", self.deck)
        self.assertIn(".param vdd_nom=3.3", self.deck)
        self.assertIn(".temp 125", self.deck)

    def test_deck_includes_design_switches_before_model_sections(self):
        design_at = self.deck.index("design.ngspice")
        lib_at = self.deck.index("sm141064.ngspice")
        self.assertLess(design_at, lib_at)

    def test_deck_selects_every_section_of_the_corner(self):
        for section in self.point.corner.sections:
            self.assertIn(f'sm141064.ngspice" {section}', self.deck)

    def test_deck_carries_manifest_params_and_options(self):
        self.assertIn(".param cload=1p", self.deck)
        self.assertIn(".options reltol=1e-5", self.deck)

    def test_deck_emits_one_measurement_vector_per_measure_entry(self):
        self.assertIn("let m_vout = v(out)", self.deck)
        self.assertIn("let m_iq = -i(v1)", self.deck)
        self.assertIn("print m_vout", self.deck)
        self.assertTrue(self.deck.rstrip().endswith(".end"))

    def test_deck_binds_the_mim_aliases_to_the_variant_stack(self):
        self.assertIn(".subckt mim_cap_2f0 1 2", self.deck)
        self.assertIn("cap_mim_2f0_m4m5_noshield", self.deck)
        self.assertIn(".subckt mim_cap_1f0 1 2", self.deck)

    def test_a_sabotaged_deck_differs_from_the_real_one(self):
        """The negative control must change the models, not just a label."""
        sabotaged_corner = corners.sabotage([self.point.corner])[0]
        sabotaged_point = corners.PvtPoint(
            corner=sabotaged_corner, temp_c=self.point.temp_c, vdd=self.point.vdd
        )
        sabotaged = runner.compose_deck(self.tb, self.pdk, sabotaged_point)
        self.assertEqual(sabotaged_point.corner_id, self.point.corner_id)
        self.assertNotEqual(sabotaged, self.deck)
        self.assertIn('sm141064.ngspice" typical', sabotaged)
        self.assertNotIn('sm141064.ngspice" ss\n', sabotaged)

    def test_ngspice_threads_is_off_by_default(self):
        """Default must leave ngspice's own OpenMP default alone, so adding the
        knob cannot silently change how any existing record was produced."""
        self.assertNotIn("set num_threads", self.deck)

    def test_ngspice_threads_emits_the_scheduling_directive_only(self):
        """`--ngspice-threads N` is a SCHEDULING knob: it must appear in the
        control block and change nothing else about the deck, or a run capped
        for host contention would not be comparable to an uncapped one."""
        capped = runner.compose_deck(self.tb, self.pdk, self.point, num_threads=1)
        self.assertIn("set num_threads=1", capped)
        self.assertEqual(
            [ln for ln in capped.splitlines() if "num_threads" not in ln],
            self.deck.splitlines(),
        )


class SaveListTests(unittest.TestCase):
    """`--save-measured-vectors` caps ngspice's output retention.

    It is a DATA-RETENTION knob: the emitted save list must cover every node
    the manifest reads and nothing about the circuit or the analysis may
    move, or a run taken with it would not be comparable to one without.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _tb(self, analyses, measure):
        name = f"tb{len(list(self.root.iterdir()))}"
        tb_dir = write_testbench(self.root / name, {"analyses": analyses, "measure": measure})
        return testbench.load(tb_dir)

    def test_collects_every_node_both_halves_of_the_manifest_read(self):
        tb = self._tb(
            ["tran 1n 1u", "meas tran a MAX v(drdy) FROM=0.1u"],
            {"a_ns": "a*1e9", "settled": "v(out)"},
        )
        self.assertEqual(runner.measured_vectors(tb), ["v(drdy)", "v(out)"])

    def test_deduplicates_and_keeps_first_seen_order(self):
        tb = self._tb(
            [
                "tran 1n 1u",
                "meas tran a WHEN v(clk)=1.4 RISE=2",
                "meas tran b WHEN v(clk)=1.4 RISE=7",
                "meas tran c MAX v(aerr) FROM=0.1u",
            ],
            {"period": "(b-a)*1e9", "err": "c"},
        )
        self.assertEqual(runner.measured_vectors(tb), ["v(clk)", "v(aerr)"])

    def test_refuses_a_manifest_whose_vectors_it_cannot_express(self):
        """Silently dropping i(...)/v(a,b)/@dev[param] would surface as a
        'vector not found' hours into a long run -- refuse up front instead."""
        for analyses, measure in (
            (["tran 1n 1u", "meas tran a MAX i(v1)"], {"a": "a"}),
            (["tran 1n 1u", "meas tran a MAX v(p,n)"], {"a": "a"}),
            (["tran 1n 1u", "meas tran a MAX v(12,ref)"], {"a": "a"}),
            (["tran 1n 1u"], {"iq": "-i(v1)"}),
            (["tran 1n 1u"], {"id": "@m1[id]"}),
        ):
            with self.subTest(analyses=analyses, measure=measure):
                tb = self._tb(analyses, measure)
                with self.assertRaises(runner.UnsupportedSaveList):
                    runner.measured_vectors(tb)

    def test_digit_leading_node_names_are_saved(self):
        """An extracted netlist can name a node `12`. `runner.NODE_REF_RE` is
        the one definition of a node-voltage reference, shared with the
        extracted-deck generator (issue #1027), so it must not require a
        leading letter: a save list that dropped `v(12)` would fail at run
        time on "no such vector"."""
        tb = self._tb(
            [
                "tran 1n 1u",
                "meas tran peak MAX v(out)",
                "meas tran extra MAX v(12)",
            ],
            {"delta": "extra-peak"},
        )
        self.assertEqual(runner.measured_vectors(tb), ["v(out)", "v(12)"])
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        deck = runner.compose_deck(tb, pdk, point, save_measured_only=True)
        self.assertIn("  save v(out) v(12)", deck.splitlines())

    def test_save_list_is_off_by_default(self):
        """Default must compose byte-identically to before the knob existed,
        so no existing record's deck changes under it."""
        tb = self._tb(["tran 1n 1u", "meas tran a MAX v(out)"], {"a": "a"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        self.assertNotIn("\n  save ", runner.compose_deck(tb, pdk, point))

    def test_save_line_precedes_the_analysis_it_restricts(self):
        """ngspice only honours `save` issued BEFORE the analysis runs."""
        tb = self._tb(["tran 1n 1u", "meas tran a MAX v(out)"], {"a": "a"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        deck = runner.compose_deck(tb, pdk, point, save_measured_only=True)
        lines = deck.splitlines()
        self.assertIn("  save v(out)", lines)
        self.assertLess(lines.index("  save v(out)"), lines.index("  tran 1n 1u"))

    def test_save_list_changes_nothing_else_about_the_deck(self):
        tb = self._tb(["tran 1n 1u", "meas tran a MAX v(out)"], {"a": "a"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        plain = runner.compose_deck(tb, pdk, point)
        saved = runner.compose_deck(tb, pdk, point, save_measured_only=True)
        self.assertEqual(
            [ln for ln in saved.splitlines() if not ln.startswith("  save ")],
            plain.splitlines(),
        )

    def test_a_handed_list_is_emitted_verbatim_and_not_derived_again(self):
        """Issue #1451: a caller that holds the validated list hands it to
        `save_vectors`; the deck is the one the derivation gives, byte for
        byte, and the manifest is not scanned for it."""
        tb = self._tb(["tran 1n 1u", "meas tran a MAX v(out) FROM=0.1u",
                       "meas tran b MAX v(o2)"], {"a": "a", "b": "b"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        derived = runner.compose_deck(tb, pdk, point, save_measured_only=True)
        self.assertIn("  save v(out) v(o2)", derived.splitlines())
        with mock.patch.object(runner, "measured_vectors",
                               side_effect=AssertionError("derived again")):
            handed = runner.compose_deck(tb, pdk, point, save_measured_only=True,
                                         save_vectors=["v(out)", "v(o2)"])
        self.assertEqual(handed, derived)

    def test_a_validated_empty_list_emits_no_save_line_and_is_not_derived_again(self):
        """`[]` is the flag on a manifest that reads no `v(node)`: distinct
        from the flag being off (`None`, which derives), and still no scan."""
        tb = self._tb(["tran 1n 1u"], {"n": "1"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        self.assertEqual(runner.measured_vectors(tb), [])
        with mock.patch.object(runner, "measured_vectors",
                               side_effect=AssertionError("derived again")):
            deck = runner.compose_deck(tb, pdk, point, save_measured_only=True, save_vectors=[])
        self.assertEqual(deck, runner.compose_deck(tb, pdk, point))

    def test_a_list_handed_in_without_the_flag_is_not_read(self):
        """The flag stays opt-in: `save_vectors` alone changes no deck."""
        tb = self._tb(["tran 1n 1u", "meas tran a MAX v(out)"], {"a": "a"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3])[0]
        self.assertEqual(runner.compose_deck(tb, pdk, point, save_vectors=["v(out)"]),
                         runner.compose_deck(tb, pdk, point))

    def test_a_grid_composed_from_the_handed_list_scans_the_manifest_zero_times(self):
        """Issue #1451: `run_grid` hands its one list to every point. Left to
        derive (`None`), each deck scans the manifest once, as before."""
        tb = self._tb(["tran 1n 1u", "meas tran a MAX v(out)"], {"a": "a"})
        pdk = fake_pdk(self.root / "gf180mcuD")
        points = corners.build_grid(corners.resolve_corners(["tt", "ss"]), (27,), [3.3])
        completed = subprocess.CompletedProcess(args=["ngspice"], returncode=0,
                                                stdout="m_a = 1.0\nh_end_1 = 1.0000000000e-06\n",
                                                stderr="")

        def decks():
            return [(self.root / "work" / f"{p.corner_id}.spice").read_text() for p in points]

        with mock.patch.object(runner, "measured_vectors", wraps=runner.measured_vectors) as scan, \
                mock.patch.object(runner.subprocess, "run", return_value=completed):
            results = runner.run_grid(tb, pdk, points, self.root / "work",
                                      save_measured_only=True, save_vectors=["v(out)"])
            self.assertEqual([r.status for r in results], ["ok", "ok"])
            self.assertEqual(scan.call_count, 0)
            self.assertTrue(all("  save v(out)" in d.splitlines() for d in decks()))
            runner.run_grid(tb, pdk, points, self.root / "work", save_measured_only=True)
        self.assertEqual(scan.call_count, len(points), "the keyword default derives per deck")
        self.assertTrue(all("  save v(out)" in d.splitlines() for d in decks()))


class ParseTests(unittest.TestCase):
    def test_parses_print_output(self):
        text = "\n".join(
            [
                "Circuit: * x",
                "m_vout = 1.2003456789e+00",
                "m_iq = -4.5e-05",
                "v(other) = 9.9",
                "m_bad = not_a_number",
            ]
        )
        self.assertEqual(
            runner.parse_measurements(text), {"vout": 1.2003456789, "iq": -4.5e-05}
        )


#: Verbatim shape of the tail of
#: `sim/sar-logic-timing-gates-lt/corners/20260920-182006-2422cac/tt_27c_3.63v.log`
#: (lines 12328-12340 on that record): the deck's one measurement printed a
#: number, and the transient then gave up at t = 1.40 us of a ratified
#: `tran 5n 8.5u 0 5n`. Issue #341 -- the harness scored this as a completed
#: PASS because nothing was missing.
ABORTED_NGSPICE_OUTPUT = """\
 Reference value :  1.40238e-06
 Reference value :  1.40244e-06
No. of Data Rows : 712278
aerr_lt             =  0.00000e+00 at=  1.40244e-06
m_abs_err_delay_40ns = 0.0000000000e+00

Warning: m=xx on .subckt line will override multiplier m hierarchy!

doAnalyses: TRAN:  Timestep too small; time = 1.40244e-06, timestep = 6.25e-21: \
trouble with node "vvdd_gate#branch"


tran simulation(s) aborted
Error: incomplete or empty netlist
       or no ".plot", ".print", or ".fourier" lines in batch mode;
no simulations run!
"""

#: The same deck's output when the transient DOES reach 8.5 us -- shape taken
#: from `sim/sar-logic-timing-gates-ok/corners/20260918-233547-1d81aa1/`,
#: plus the stop-time probe line the deck prints since issue #1291
#: (`h_end_1`: the transient's final timepoint, as ngspice-47 prints it after
#: a completed `tran 5n 8.5u 0 5n`). The control for the test above: same
#: single measurement, same value, no abort marker.
COMPLETED_NGSPICE_OUTPUT = """\
 Reference value :  8.43919e-06
 Reference value :  8.47331e-06
No. of Data Rows : 7541
h_end_1 = 8.5000000000e-06
aerr_lt             =  0.00000e+00 at=  8.50000e-06
m_abs_err_delay_40ns = 0.0000000000e+00
Note: Simulation executed from .control section
"""

#: A transient that stopped early *without announcing it* (issue #1291): the
#: failure the abort scan cannot see. Everything the manifest named parsed --
#: the bounded `MAX` is a number over the truncated window like any other --
#: and no line matches `_ABORT_RE`; the only thing that says the run is
#: incomplete is its own probe, `h_end_1`. Shape measured on ngspice-47: a
#: `tran 50n 0.4u` under the deck's `meas ... MAX ... FROM=1.5u TO=8.5u`
#: prints exactly this tail, and no error.
SILENTLY_SHORT_NGSPICE_OUTPUT = """\
No. of Data Rows : 59
h_end_1 = 4.0000000000e-07
aerr_lt             =  0.00000e+00 at=  0.00000e+00
m_abs_err_delay_40ns = 0.0000000000e+00
Note: Simulation executed from .control section
"""


class AbortedAnalysisTests(unittest.TestCase):
    """A transient that aborts mid-run must never be scored as a completed point.

    ngspice prints every `meas` result it can compute from the data it got
    before giving up, so on a manifest with one always-parsing measurement an
    abort leaves nothing missing. Issue #341: ten points of
    `sim/sar-logic-timing-gates-lt/records/20260920-182006-2422cac.md` were
    recorded as scored PASS/FAIL that way.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdk = fake_pdk(self.root / "gf180mcuD")
        self.point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.63])[0]

    def _testbench(self, measure: dict[str, str]) -> testbench.Testbench:
        """A one-netlist manifest measuring exactly `measure`."""
        tb_dir = write_testbench(
            self.root / f"tb{len(measure)}",
            {
                "analyses": ["tran 5n 8.5u 0 5n", "meas tran aerr_lt MAX v(out) FROM=0.1u"],
                "measure": measure,
            },
        )
        return testbench.load(tb_dir)

    def _run(self, tb: testbench.Testbench, output: str, returncode: int = 0):
        """`run_point` against canned ngspice output -- no ngspice, no PDK."""
        completed = subprocess.CompletedProcess(
            args=["ngspice"], returncode=returncode, stdout=output, stderr=""
        )
        with mock.patch.object(runner.subprocess, "run", return_value=completed):
            return runner.run_point(tb, self.pdk, self.point, self.root / "work")

    def test_abort_marker_is_read_off_the_output(self):
        self.assertIn(
            "Timestep too small", runner.analysis_aborted(ABORTED_NGSPICE_OUTPUT)
        )
        self.assertEqual(runner.analysis_aborted(COMPLETED_NGSPICE_OUTPUT), "")

    def test_bare_aborted_line_without_doanalyses_is_still_an_abort(self):
        """A silent stop that only prints the summary line still disqualifies."""
        self.assertEqual(
            runner.analysis_aborted("m_x = 1.0\ntran simulation(s) aborted\n"),
            "tran simulation(s) aborted",
        )

    def test_single_measurement_abort_is_not_scored_ok(self):
        """THE regression: one measurement, it parsed, the run still aborted."""
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        result = self._run(tb, ABORTED_NGSPICE_OUTPUT)

        self.assertEqual(result.missing, [], "the measurement did parse -- that is the trap")
        self.assertEqual(result.measurements, {"abs_err_delay_40ns": 0.0})
        self.assertNotEqual(result.status, "ok")
        self.assertEqual(result.status, "failed")
        self.assertIn("truncated", result.message)
        self.assertIn("Timestep too small", result.message)

    def test_the_same_deck_completing_is_still_scored_ok(self):
        """The control: the fix must not disqualify a run that finished."""
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        result = self._run(tb, COMPLETED_NGSPICE_OUTPUT)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.measurements, {"abs_err_delay_40ns": 0.0})

    def test_a_recoverable_measure_error_alone_does_not_disqualify(self):
        """Only a hard ANALYSIS failure disqualifies, not any `Error:` line.

        ngspice prints `Error: measure ... out of interval` for a single
        `meas` it could not evaluate while the analysis itself ran to
        completion. Widening the existing `_ERROR_RE` scan instead of adding a
        dedicated abort pattern would fail such a point even when every
        measurement the manifest names parsed.
        """
        output = (
            "Error: measure  tdr_b  when(WHEN) : out of interval\n"
            "h_end_1 = 8.5000000000e-06\n"
            "m_abs_err_delay_40ns = 0.0000000000e+00\n"
        )
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        self.assertEqual(self._run(tb, output).status, "ok")

    def test_the_missing_measurement_path_is_unchanged(self):
        """An abort WITH a missing measurement keeps its pre-existing message.

        The `tie` deck's abort (issue #332) was already reported correctly
        because its second measurement went missing; this fix must not restate
        that path's diagnosis.
        """
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt", "second": "aerr_lt"})
        result = self._run(tb, ABORTED_NGSPICE_OUTPUT)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.missing, ["second"])
        self.assertTrue(
            result.message.startswith("doAnalyses:"),
            f"expected the pre-existing first-error message, got {result.message!r}",
        )

    def test_an_aborted_point_keeps_the_grid_out_of_pass(self):
        """A record built over an aborted point must not come out `pass`.

        `report.build_record` derives the grid verdict from how many points
        are `ok`, so scoring the abort `failed` is what makes the record say
        ERROR rather than quietly averaging truncated data into a claim.
        """
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        results = [
            self._run(tb, COMPLETED_NGSPICE_OUTPUT),
            self._run(tb, ABORTED_NGSPICE_OUTPUT),
        ]
        record = report.build_record(
            tb=tb,
            pdk=self.pdk,
            ngspice="ngspice-44",
            points=[r.point for r in results],
            results=results,
            record_id="20260921-000000-deadbee",
            started_utc="2026-09-21T00:00:00Z",
            wall_seconds=1.0,
            repo_root=self.root,
            git={"commit": "deadbee", "dirty": False},
        )
        self.assertEqual(record["status"], "error")

    # -- timeout transcript retention (issue #879) ---------------------- #

    def _run_timed_out(self, tb, exc: subprocess.TimeoutExpired, timeout_s: int = 300):
        with mock.patch.object(runner.subprocess, "run", side_effect=exc):
            return runner.run_point(
                tb, self.pdk, self.point, self.root / "work", timeout_s=timeout_s
            )

    def _timeout_log(self) -> str:
        return (self.root / "work" / f"{self.point.corner_id}.log").read_text()

    def test_timeout_keeps_the_partial_transcript_after_the_status_line(self):
        """A timed-out point's log is not a bare stub: `capture_output=True`
        carries what ngspice had already printed on `TimeoutExpired`, and the
        partial transcript is exactly the evidence whose cause a reader most
        wants to inspect (how far the integration got, that no abort preceded
        the kill). The `TIMEOUT after Ns` status stays the greppable first
        line, ahead of the retained output."""
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        exc = subprocess.TimeoutExpired("ngspice", 300)
        exc.stdout = (
            "Note: No compatibility mode selected!\n\n"
            "Doing analysis at TEMP = 27.000000\n"
            "doAnalyses: simulation(s) interrupted\n"
        )
        exc.stderr = ""
        result = self._run_timed_out(tb, exc)

        self.assertEqual(result.status, "error")
        self.assertEqual(result.message, "ngspice timed out after 300s")
        text = self._timeout_log()
        self.assertTrue(text.startswith("TIMEOUT after 300s\n"))
        self.assertIn("Doing analysis at TEMP = 27.000000", text)

    def test_timeout_output_can_arrive_as_bytes(self):
        """`text=True` is supposed to decode, but some Python versions hand
        `TimeoutExpired` raw `bytes` anyway -- decode defensively rather than
        crash on the write."""
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        exc = subprocess.TimeoutExpired("ngspice", 300)
        exc.stdout = b"partial output in bytes\n"
        exc.stderr = None
        self._run_timed_out(tb, exc)
        text = self._timeout_log()
        self.assertTrue(text.startswith("TIMEOUT after 300s\n"))
        self.assertIn("partial output in bytes", text)

    def test_timeout_with_no_captured_output_keeps_the_status_line_only(self):
        """`stdout`/`stderr` both `None` (nothing captured): the log is
        exactly the old stub -- the degenerate case of the new behaviour."""
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        exc = subprocess.TimeoutExpired("ngspice", 300)
        exc.stdout = None
        exc.stderr = None
        result = self._run_timed_out(tb, exc)
        self.assertEqual(result.status, "error")
        self.assertEqual(self._timeout_log(), "TIMEOUT after 300s\n")

    def test_a_partial_transcript_with_an_abort_line_stays_error(self):
        """The retained transcript may well contain `Timestep too small`-style
        lines -- the point timed out either way, and the timeout branch never
        re-scans its partial output into an abort diagnosis: it stays
        `status="error"` with the budget message, never mis-scored."""
        tb = self._testbench({"abs_err_delay_40ns": "aerr_lt"})
        exc = subprocess.TimeoutExpired("ngspice", 300)
        exc.stdout = "banner\nTimestep too small; time = 1.40244e-06\n"
        exc.stderr = ""
        result = self._run_timed_out(tb, exc)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.message, "ngspice timed out after 300s")


class StopTimeTests(unittest.TestCase):
    """A transient that stopped early *without announcing it* is never scored `ok`.

    Issue #1291. `runner.analysis_aborted` reads the stop ngspice announces;
    this class is about the one it does not. Measured on ngspice-47 with a
    harness-composed deck (these tests keep the suite's no-ngspice rule, so
    the transcript shapes below are canned from that run): a transient that
    ends at 0.4 us of a declared 8.5 us prints every `meas` the manifest asks
    for -- a right-bounded `MAX ... FROM=1.5u TO=8.5u` is `0.0` over the
    partial window -- exits 0, and writes nothing to stderr. The only witness
    is the deck's own stop-time probe, `h_end_1`.

    A completion check, not a relaxation: no spec bound, `tb.json` limit or
    solver option moves (#1291).
    """

    TIE_ANALYSES = [
        "tran 5n 8.5u 0 5n",
        "meas tran dev_tie MAX v(tie_dev) FROM=1.5u TO=8.5u",
        "meas tran tie_a WHEN v(tie_drdy)=1.4 RISE=2",
        "meas tran tie_b WHEN v(tie_drdy)=1.4 RISE=7",
    ]
    TIE_MEASURE = {"tie_code_deviation": "dev_tie", "tie_conv_period_ns": "(tie_b-tie_a)/5*1e9"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdk = fake_pdk(self.root / "gf180mcuD")
        self.point = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.63])[0]
        self.made = 0

    def _tb(self, analyses=TIE_ANALYSES, measure=TIE_MEASURE) -> testbench.Testbench:
        self.made += 1
        return testbench.load(write_testbench(
            self.root / f"tb{self.made}", {"analyses": list(analyses), "measure": measure}
        ))

    def _score(self, tb: testbench.Testbench, output: str, point=None, returncode: int = 0):
        """`score_output` against canned ngspice output -- no ngspice, no run."""
        return runner.score_output(
            tb, point or self.point, output, returncode, 1.0, f"{self.point.corner_id}.spice",
            f"{self.point.corner_id}.log", self.root / "log",
        )

    #: Illustrative, not from a run: the `tie` manifest as PR #413's review
    #: comment F4 would have hardened it (`TO=8.5u` on the `MAX`), stopping
    #: at 7.5 us -- after `tie_b`'s `RISE=7` (~7.06 us), before 8.5 us. Every
    #: measurement parsed, both bounds held, the run is still incomplete.
    TIE_ALL_PARSED_BUT_SHORT = (
        "No. of Data Rows : 3187\n"
        "h_end_1 = 7.5000000000e-06\n"
        "dev_tie             =  0.00000e+00 at=  7.50000e-06\n"
        "tie_a               =  2.06305e-06\n"
        "tie_b               =  7.06305e-06\n"
        "m_tie_code_deviation = 0.0000000000e+00\n"
        "m_tie_conv_period_ns = 1.0000000000e+03\n"
        "Note: Simulation executed from .control section\n"
    )
    TIE_COMPLETED = (
        "No. of Data Rows : 7541\n"
        "h_end_1 = 8.5000000000e-06\n"
        "dev_tie             =  0.00000e+00 at=  8.50000e-06\n"
        "tie_a               =  2.06305e-06\n"
        "tie_b               =  7.06305e-06\n"
        "m_tie_code_deviation = 0.0000000000e+00\n"
        "m_tie_conv_period_ns = 1.0000000000e+03\n"
        "Note: Simulation executed from .control section\n"
    )

    def test_a_silent_early_stop_is_failed_though_every_measurement_parsed(self):
        """THE regression (issue #1291): nothing missing, no abort marker, and
        the transient ended at 0.4 us of a declared 8.5 us."""
        tb = self._tb(["tran 5n 8.5u 0 5n", "meas tran aerr_lt MAX v(out) FROM=0.1u"],
                      {"abs_err_delay_40ns": "aerr_lt"})
        result = self._score(tb, SILENTLY_SHORT_NGSPICE_OUTPUT)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.missing, [], "the measurement did parse -- that is the trap")
        self.assertEqual(result.measurements, {"abs_err_delay_40ns": 0.0})
        self.assertIn("stopped at 4e-07, short of its declared stop time 8.5e-06",
                      result.message)
        self.assertIn("truncated data", result.message)
        self.assertEqual(runner.analysis_aborted(SILENTLY_SHORT_NGSPICE_OUTPUT), "",
                         "the abort scan of #341 cannot see this one")

    def test_transient_inside_a_multiline_entry_is_checked(self):
        tb = self._tb(["set autostop\ntran 5n 1u", "meas tran peak MAX v(out) FROM=0.1u TO=1u"],
                      {"peak": "peak"})
        for endpoint, expected in (("4.014e-07", "failed"), ("1.000e-06", "ok")):
            with self.subTest(endpoint=endpoint):
                result = self._score(tb, f"h_end_1 = {endpoint}\nm_peak = 1.0\n")
                self.assertEqual(result.measurements, {"peak": 1.0})
                self.assertEqual(result.status, expected)

    def test_right_bounding_the_max_does_not_make_the_short_run_ok_either(self):
        """`TO=8.5u` on the measurement is not a check on the run: the bounded
        `MAX` still yields a number over the partial window."""
        result = self._score(self._tb(), self.TIE_ALL_PARSED_BUT_SHORT)
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.measurements,
                         {"tie_code_deviation": 0.0, "tie_conv_period_ns": 1000.0})
        self.assertIn("'tran 5n 8.5u 0 5n' stopped at 7.5e-06", result.message)
        self.assertIn("short of its declared stop time 8.5e-06", result.message)

    def test_the_same_deck_completing_is_still_scored_ok(self):
        """The control: the fix must not disqualify a run that finished."""
        result = self._score(self._tb(), self.TIE_COMPLETED)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.measurements,
                         {"tie_code_deviation": 0.0, "tie_conv_period_ns": 1000.0})

    def test_a_transcript_that_never_printed_the_probe_is_not_trusted(self):
        """Fail closed: with no `h_end_1` line the finish is *unverified*, and
        unverified is never `ok` -- a stale log, a foreign deck, an engine
        that printed nothing for the probe all land here."""
        stripped = "\n".join(
            line for line in self.TIE_COMPLETED.splitlines() if not line.startswith("h_end_1")
        ) + "\n"
        result = self._score(self._tb(), stripped)
        self.assertEqual(result.status, "failed")
        self.assertIn("reported no h_end_1 (its stop-time probe)", result.message)
        self.assertIn("not verified to have reached its declared stop time 8.500000e-06",
                      result.message)

    def test_an_announced_abort_keeps_its_abort_diagnosis(self):
        """An abort ngspice announces keeps its #341 diagnosis even when the
        probe is there too: the stop-time check is the second line of defence,
        not a replacement for the first."""
        output = ABORTED_NGSPICE_OUTPUT.replace(
            "aerr_lt             =", "h_end_1 = 1.4024400000e-06\naerr_lt             ="
        )
        tb = self._tb(["tran 5n 8.5u 0 5n", "meas tran aerr_lt MAX v(out) FROM=0.1u"],
                      {"abs_err_delay_40ns": "aerr_lt"})
        result = self._score(tb, output)
        self.assertEqual(result.status, "failed")
        self.assertIn("Timestep too small", result.message)
        self.assertIn("aborted the analysis", result.message)

    # -- the deck -------------------------------------------------------- #

    def test_the_deck_probes_each_tran_right_where_it_runs(self):
        deck = runner.compose_deck(self._tb(), self.pdk, self.point)
        lines = deck.splitlines()
        at = lines.index("  tran 5n 8.5u 0 5n")
        self.assertEqual(
            lines[at + 1:at + 3],
            ["  let h_end_1 = time[length(time)-1]", "  print h_end_1"],
            "the probe reads the solver's own plot before any later line replaces it",
        )
        self.assertEqual([line for line in lines if line.startswith("  let h_end_")],
                         [lines[at + 1]])

    def test_a_deck_without_a_tran_carries_no_probe(self):
        deck = runner.compose_deck(self._tb(["op"], {"vout": "v(out)"}), self.pdk, self.point)
        self.assertNotIn("h_end_", deck)

    def test_the_probe_is_not_a_manifest_measurement(self):
        """`m_` is the manifest prefix `_MEAS_RE` reads; the probe must never
        land in `measurements` or in `missing`."""
        result = self._score(self._tb(), self.TIE_COMPLETED)
        self.assertNotIn("h_end_1", result.measurements)
        self.assertEqual(set(runner.parse_measurements(self.TIE_COMPLETED)),
                         {"tie_code_deviation", "tie_conv_period_ns"})
        self.assertEqual(runner.measured_vectors(self._tb()), ["v(tie_dev)", "v(tie_drdy)"],
                         "the probe reads `time`, the plot's scale, not a saved node")

    def test_each_tran_gets_its_own_probe_and_the_shortest_one_decides(self):
        analyses = [
            "tran 5n 8.5u 0 5n", "meas tran first MAX v(out)",
            "alterparam cload=2p", "reset",
            "tran 5n 1u", "meas tran second MAX v(out)",
        ]
        tb = self._tb(analyses, {"first": "first", "second": "second"})
        lines = runner.compose_deck(tb, self.pdk, self.point).splitlines()
        self.assertEqual(lines[lines.index("  tran 5n 8.5u 0 5n") + 1],
                         "  let h_end_1 = time[length(time)-1]")
        self.assertEqual(lines[lines.index("  tran 5n 1u") + 1],
                         "  let h_end_2 = time[length(time)-1]")
        stops = runner.transient_stops(analyses)
        self.assertEqual([(s.probe, s.tstop) for s in stops], [
            ("h_end_1", 8.5e-06),
            ("h_end_2", 1e-06),
        ])
        both = ("h_end_1 = 8.5000000000e-06\nh_end_2 = 1.0000000000e-06\n"
                "m_first = 1\nm_second = 1\n")
        self.assertEqual(self._score(tb, both).status, "ok")
        second_short = ("h_end_1 = 8.5000000000e-06\nh_end_2 = 2.0000000000e-07\n"
                        "m_first = 1\nm_second = 1\n")
        result = self._score(tb, second_short)
        self.assertEqual(result.status, "failed")
        self.assertIn("'tran 5n 1u' stopped at 2e-07", result.message)

    def test_a_tran_inside_a_loop_is_judged_by_its_shortest_pass(self):
        """Probed on every iteration, it prints once per pass; one truncated
        pass is a truncated run even if the others finished."""
        analyses = ["dowhile n < 3", "  tran 5n 1u", "  let n = n + 1", "end"]
        tb = self._tb(analyses, {"n": "n"})
        lines = runner.compose_deck(tb, self.pdk, self.point).splitlines()
        at = lines.index("    tran 5n 1u")
        self.assertEqual(lines[at + 1:at + 3],
                         ["  let h_end_1 = time[length(time)-1]", "  print h_end_1"])
        self.assertEqual(lines[at + 4], "  end", "the probe stays inside the loop body")
        passes = ("h_end_1 = 1.0000000000e-06\nh_end_1 = 1.0000000000e-06\n"
                  "h_end_1 = 5.0000000000e-07\nm_n = 3\n")
        result = self._score(tb, passes)
        self.assertEqual(result.status, "failed")
        self.assertIn("stopped at 5e-07", result.message)

    # -- reading the manifest -------------------------------------------- #

    def test_tstop_is_the_third_token_in_ngspice_scale_suffixes(self):
        for token, expected in (
            ("8.5u", 8.5e-06), ("1024.5u", 1.0245e-3), ("64500n", 6.45e-5), ("600n", 6e-7),
            ("135n", 1.35e-7), ("500n", 5e-7), ("21.999u", 2.1999e-5), ("2u", 2e-6),
            ("1.5u", 1.5e-6), ("1e-3", 1e-3), ("5", 5.0), ("10pF", 1e-11), ("1meg", 1e6),
            ("1mil", 25.4e-6), ("1M", 1e-3), ("8.5U", 8.5e-06), (".5u", 5e-7),
            ("1.0e3n", 1e-6),
        ):
            with self.subTest(token=token):
                (stop,) = runner.transient_stops([f"tran 1n {token}"])
                self.assertEqual(stop.token, token, "the manifest's own token, verbatim")
                self.assertAlmostEqual(stop.tstop, expected, places=18)
        for token in ("{tstop}", "x", "1e", "", "tstop", "8.5 µ", "u", "1e999s"):
            with self.subTest(token=token):
                self.assertIsNone(runner.spice_seconds(token))

    def test_only_a_tran_line_declares_a_stop_however_it_is_spelled(self):
        stops = runner.transient_stops([
            "TRAN 1n 2u", "let t = tran", "echo tran 1n 3u", "  tran 3n 9n 1n 3n",
            "tran", "tran 1n",
        ])
        self.assertEqual(
            [(s.line, s.token, s.probe) for s in stops],
            [("TRAN 1n 2u", "2u", "h_end_1"),
             ("  tran 3n 9n 1n 3n", "9n", "h_end_2"),
             ("tran", None, "h_end_3"),
             ("tran 1n", None, "h_end_4")],
        )
        self.assertEqual([s.tstop for s in stops[:1]], [2e-06])
        self.assertAlmostEqual(stops[1].tstop, 9e-09, places=18)
        self.assertEqual([s.tstop for s in stops[2:]], [None, None])

    def test_a_stop_time_this_harness_cannot_read_is_never_ok(self):
        """A `{param}` tstop is legal ngspice and beyond this harness's
        arithmetic: refused by name rather than guessed at."""
        stops = runner.transient_stops(["tran 1n {tstop}"])
        self.assertIsNone(stops[0].tstop)
        message = runner.transient_shortfall(stops, {"h_end_1": [1e-06]})
        self.assertIn("declares no stop time this harness can read (tstop '{tstop}')", message)

    def test_seconds_unit_on_a_completed_transient(self):
        for token, printed in (("1e-6s", "1.0000000000e-06"), ("1s", "1.0000000000e+00")):
            with self.subTest(token=token):
                tb = self._tb([f"tran 50n {token}"], {"vout": "v(out)[0]"})
                result = self._score(tb, f"h_end_1 = {printed}\nm_vout = 1\n")
                self.assertEqual(result.status, "ok", result.message)

    def test_a_shortfall_visible_at_the_probe_precision_fails(self):
        for token, printed, status in (
            ("8.5u", "8.4999950000e-06", "failed"),           # 5 ps short
            ("8.50000000004u", "8.5000000000e-06", "ok"),     # rounded on print
            ("8.50000000004u", "8.500000000000e-06", "failed"),
            ("1.0e3n", "9.9999999999999995e-07", "ok"),       # ngspice numdgt=16
        ):
            with self.subTest(token=token, printed=printed):
                tb = self._tb([f"tran 50n {token}"], {"vout": "v(out)[0]"})
                result = self._score(tb, f"h_end_1 = {printed}\nm_vout = 1\n")
                self.assertEqual(result.status, status, result.message)

    def test_no_tran_means_nothing_to_verify(self):
        self.assertEqual(runner.transient_stops(["op", "dc v 0 5"]), ())
        self.assertEqual(runner.transient_shortfall((), {}), "")

    def test_shortfall_checks_every_reported_endpoint(self):
        (stop,) = runner.transient_stops(["tran 5n 8.5u"])
        self.assertIn("short of", runner.transient_shortfall([stop], {"h_end_1": [8.5e-06 - 5e-9]}),
                      "one 5 ns timestep short of 8.5 us is short")
        self.assertIn("short of", runner.transient_shortfall(
            [stop], {"h_end_1": [8.5e-06, 4e-07, 8.5e-06]}))
        for junk in ([None], [True], ["8.5e-06"], [float("inf")], []):
            with self.subTest(evidence=junk):
                self.assertIn("reported no h_end_1",
                              runner.transient_shortfall([stop], {"h_end_1": junk}))

    def test_probe_lines_are_recognised_and_other_lines_are_not(self):
        text = (
            "h_end_1 = 8.5000000000e-06\n"
            "  h_end_2\t= -1.5E+00  \n"
            "h_end_3 = 8.50000e-06 at= 8.50000e-06\n"  # a manifest meas that borrowed the name
            "m_h_end_4 = 1.0\n"
            "h_end_x = 1.0\n"
            "h_end_5 = nan\n"
            "h_end_6 = 1.0 extra\n"
        )
        self.assertEqual(runner.parse_stop_times(text), {"h_end_1": [Decimal("8.5e-06")], "h_end_2": [-1.5]})
        self.assertTrue(runner.is_stop_probe("h_end_1"))
        self.assertTrue(runner.is_stop_probe("TRAN0.H_END_12"))
        for name in ("h_end_", "h_end_1x", "xh_end_1", "my_h_end_1", "h_end_1.5"):
            self.assertFalse(runner.is_stop_probe(name), name)

    # -- the record ------------------------------------------------------ #

    def test_a_failed_point_renders_n_a_not_the_value_it_parsed(self):
        """The second half of issue #1291: `20260920-020802-2043286.md:63`
        printed `0` in `tie_code_deviation` on an `ERROR` row."""
        points = corners.build_grid(corners.resolve_corners(["tt"]), (27,), [3.3, 3.63])
        tb = self._tb(["tran 5n 8.5u 0 5n", "meas tran aerr_lt MAX v(out) FROM=0.1u"],
                      {"abs_err_delay_40ns": "aerr_lt"})
        good = self._score(tb, COMPLETED_NGSPICE_OUTPUT, points[0])
        short = self._score(tb, SILENTLY_SHORT_NGSPICE_OUTPUT, points[1])
        self.assertEqual((good.status, short.status), ("ok", "failed"))
        record = report.build_record(
            tb=tb, pdk=self.pdk, points=points, results=[good, short], ngspice="ngspice-47",
            repo_root=self.root, record_id="20261206-000000-deadbee",
            started_utc="2026-12-06T00:00:00Z", wall_seconds=1.0,
            git={"commit": "c" * 40, "short": "ccccccc", "branch": "b", "dirty": False},
        )
        text = report.render_record(record, "x")
        self.assertIn("| `tt_27c_3.30v` | 0 | PASS |", text)
        self.assertIn(
            "| `tt_27c_3.63v` | n/a | ERROR — transient 'tran 5n 8.5u 0 5n' stopped at "
            "4e-07", text)
        self.assertNotIn("| `tt_27c_3.63v` | 0 |", text)
        # the parsed value is still in the record's data for a reader who wants it ...
        self.assertEqual(record["points"][1]["measurements"], {"abs_err_delay_40ns": 0.0})
        self.assertEqual(record["points"][1]["status"], "failed")
        # ... and it is not averaged into the spread
        self.assertEqual(record["summary"]["abs_err_delay_40ns"]["n"], 1)
        self.assertEqual(record["status"], "error")


class _StubPoint:
    def __init__(self, corner_id):
        self.corner_id = corner_id


class _StubResult:
    def __init__(self, corner_id, measurements, status="ok"):
        self.point = _StubPoint(corner_id)
        self.measurements = measurements
        self.status = status


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.results = [
            _StubResult("a", {"v": 1.0}),
            _StubResult("b", {"v": 1.2}),
            _StubResult("c", {"v": 0.8}),
        ]
        self.summary = report.summarize(self.results, ["v"])

    def test_summary_finds_the_extremes(self):
        stats = self.summary["v"]
        self.assertEqual((stats["min"], stats["min_at"]), (0.8, "c"))
        self.assertEqual((stats["max"], stats["max_at"]), (1.2, "b"))
        self.assertAlmostEqual(stats["spread_pct"], 40.0)

    def test_min_max_violations_are_reported_with_their_corner(self):
        failures = report.evaluate_checks({"v": {"min": 0.9}}, self.results, self.summary)
        self.assertEqual(len(failures), 1)
        self.assertEqual((failures[0]["kind"], failures[0]["at"]), ("min", "c"))

    def test_max_spread_violation(self):
        failures = report.evaluate_checks(
            {"v": {"max_spread_pct": 10.0}}, self.results, self.summary
        )
        self.assertEqual(failures[0]["kind"], "max_spread_pct")

    def test_min_spread_catches_a_grid_that_never_moved(self):
        flat = [_StubResult("a", {"v": 1.0}), _StubResult("b", {"v": 1.0})]
        summary = report.summarize(flat, ["v"])
        failures = report.evaluate_checks({"v": {"min_spread_pct": 5.0}}, flat, summary)
        self.assertEqual(failures[0]["kind"], "min_spread_pct")

    def test_passing_checks_produce_no_failures(self):
        self.assertEqual(
            report.evaluate_checks(
                {"v": {"min": 0.5, "max": 1.5, "max_spread_pct": 50.0}},
                self.results,
                self.summary,
            ),
            [],
        )


def _grid_results(value_of) -> list[runner.PointResult]:
    """A full 3x3x3 grid whose measurement is ``value_of(corner, temp, vdd)``."""
    points = corners.build_grid(
        corners.resolve_corners(["tt", "ff", "ss"]),
        (-40.0, 27.0, 125.0),
        corners.supply_points(3.3, 0.10),
    )
    return [
        runner.PointResult(
            point=p,
            status="ok",
            measurements={"v": value_of(p.corner.name, p.temp_c, p.vdd)},
        )
        for p in points
    ]


class AxisSensitivityTests(unittest.TestCase):
    """The guard against the silent failure: a grid that only *looks* swept."""

    def test_an_axis_that_moves_is_reported_per_axis(self):
        results = _grid_results(lambda c, t, v: {"tt": 1.0, "ff": 1.2, "ss": 0.8}[c])
        sensitivity = report.axis_sensitivity(results, ["v"])["v"]
        self.assertGreater(sensitivity["process"]["min_pct"], 30.0)
        self.assertEqual(sensitivity["temperature"]["min_pct"], 0.0)
        self.assertEqual(sensitivity["supply"]["min_pct"], 0.0)

    def test_grid_wide_min_spread_is_fooled_where_per_axis_is_not(self):
        """The precise reason this diverges from the upstream harness.

        Temperature moves; process is stuck on typical. The grid-wide
        min_spread_pct sees plenty of movement and passes. Only a per-axis
        floor notices that the process axis never moved.
        """
        results = _grid_results(lambda c, t, v: 1.0 + t / 1000.0)
        summary = report.summarize(results, ["v"])
        sensitivity = report.axis_sensitivity(results, ["v"])

        fooled = report.evaluate_checks(
            {"v": {"min_spread_pct": 5.0}}, results, summary, sensitivity
        )
        self.assertEqual(fooled, [], "grid-wide floor should be (misleadingly) satisfied")

        caught = report.evaluate_checks(
            {"v": {"min_spread_pct_by_axis": {"process": 5.0}}},
            results,
            summary,
            sensitivity,
        )
        self.assertEqual(len(caught), 1)
        self.assertEqual(caught[0]["kind"], "min_spread_pct_by_axis")
        self.assertEqual(caught[0]["axis"], "process")

    def test_a_single_stuck_slice_cannot_hide_behind_the_others(self):
        """min_pct is the weakest slice, so one dead slice still fails."""

        def value(corner, temp, vdd):
            if temp == 125.0:          # this temperature slice ignores process
                return 1.0
            return {"tt": 1.0, "ff": 1.3, "ss": 0.7}[corner]

        results = _grid_results(value)
        summary = report.summarize(results, ["v"])
        sensitivity = report.axis_sensitivity(results, ["v"])
        self.assertEqual(sensitivity["v"]["process"]["min_pct"], 0.0)
        self.assertGreater(sensitivity["v"]["process"]["max_pct"], 50.0)
        failures = report.evaluate_checks(
            {"v": {"min_spread_pct_by_axis": {"process": 5.0}}},
            results,
            summary,
            sensitivity,
        )
        self.assertEqual(len(failures), 1)

    def test_supply_and_temperature_axes_are_pinned_independently(self):
        results = _grid_results(lambda c, t, v: v * 2.0)
        summary = report.summarize(results, ["v"])
        sensitivity = report.axis_sensitivity(results, ["v"])
        failures = report.evaluate_checks(
            {
                "v": {
                    "min_spread_pct_by_axis": {
                        "process": 1.0,
                        "temperature": 1.0,
                        "supply": 1.0,
                    }
                }
            },
            results,
            summary,
            sensitivity,
        )
        axes = sorted(f["axis"] for f in failures)
        self.assertEqual(axes, ["process", "temperature"])

    def test_an_unswept_axis_is_a_failure_not_a_pass(self):
        points = corners.build_grid(corners.resolve_corners(["tt", "ff", "ss"]), (27.0,), [3.3])
        results = [
            runner.PointResult(point=p, status="ok", measurements={"v": 1.0 + i})
            for i, p in enumerate(points)
        ]
        summary = report.summarize(results, ["v"])
        sensitivity = report.axis_sensitivity(results, ["v"])
        spec = {"v": {"min_spread_pct_by_axis": {"temperature": 1.0}}}

        failures = report.evaluate_checks(spec, results, summary, sensitivity)
        self.assertEqual(len(failures), 1)
        self.assertIn("never swept", failures[0]["note"])

        allowed = report.evaluate_checks(
            spec, results, summary, sensitivity, allow_unswept_axes=True
        )
        self.assertEqual(allowed, [])

    def test_max_spread_by_axis_pins_an_invariant(self):
        results = _grid_results(lambda c, t, v: v * 0.5)
        summary = report.summarize(results, ["v"])
        sensitivity = report.axis_sensitivity(results, ["v"])
        failures = report.evaluate_checks(
            {"v": {"max_spread_pct_by_axis": {"supply": 1.0}}},
            results,
            summary,
            sensitivity,
        )
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["kind"], "max_spread_pct_by_axis")


class EvidenceExtensionTests(unittest.TestCase):
    """sim/README.md's ADC-specific extension groups, enforced not assumed."""

    def test_defaults_are_a_plain_corner_matrix_record(self):
        ext = evidence.Extensions()
        ext.validate()
        self.assertFalse(ext.is_characterization)
        self.assertEqual(ext.render_lines(), [])

    def test_characterization_record_requires_data_provenance(self):
        ext = evidence.Extensions(record_kind="characterization")
        with self.assertRaises(evidence.EvidenceFormatError):
            ext.validate()
        ext.data_provenance = "foundry-documentation — GF180MCU model card"
        ext.validate()

    def test_data_provenance_tag_must_be_ratified(self):
        ext = evidence.Extensions(
            record_kind="characterization", data_provenance="vibes — trust me"
        )
        with self.assertRaises(evidence.EvidenceFormatError):
            ext.validate()

    def test_linearity_method_tag_must_be_ratified(self):
        with self.assertRaises(evidence.EvidenceFormatError):
            evidence.Extensions(linearity_method="some-codes").validate()
        evidence.Extensions(linearity_method="code-density — 1e6 sine hits").validate()

    def test_transient_noise_needs_seed_and_duration_justification(self):
        ext = evidence.Extensions(noise_method="transient-noise")
        with self.assertRaises(evidence.EvidenceFormatError) as ctx:
            ext.validate()
        self.assertIn("seed", str(ctx.exception))
        ext.noise_seed = "1"
        ext.noise_duration_justification = "10x settling"
        ext.validate()

    def test_ac_based_noise_needs_neither(self):
        evidence.Extensions(noise_method="ac-based — 1 Hz..10 MHz integration").validate()

    def test_monte_carlo_needs_seed_scope_and_sigma(self):
        with self.assertRaises(evidence.EvidenceFormatError):
            evidence.Extensions(mc_seed="1-500").validate()
        evidence.Extensions(
            mc_seed="1-500", mc_scope="mismatch-only", mc_sigma="+/-3 sigma"
        ).validate()

    def test_monte_carlo_scope_is_constrained(self):
        with self.assertRaises(evidence.EvidenceFormatError):
            evidence.Extensions(
                mc_seed="1", mc_scope="everything", mc_sigma="3"
            ).validate()

    def test_fft_record_needs_the_whole_metadata_block(self):
        with self.assertRaises(evidence.EvidenceFormatError):
            evidence.Extensions(fft_n=4096).validate()
        evidence.Extensions(
            fft_n=4096, fft_input_hz=1.0e5, fft_bin=409, fft_window="none", fft_fs_hz=1e6
        ).validate()

    def test_a_windowed_fft_must_justify_abandoning_coherent_sampling(self):
        base = dict(fft_n=4096, fft_input_hz=1.0e5, fft_bin=409, fft_fs_hz=1e6)
        with self.assertRaises(evidence.EvidenceFormatError):
            evidence.Extensions(fft_window="hann", **base).validate()
        evidence.Extensions(
            fft_window="hann — source could not be made coherent", **base
        ).validate()

    def test_a_tag_and_its_free_text_render_with_one_separator(self):
        """`tag — text` in the manifest must not render as `tag — — text`."""
        for written in (
            "simulated — gf180mcu device models",
            "simulated -- gf180mcu device models",
            "simulated gf180mcu device models",
        ):
            with self.subTest(written=written):
                lines = evidence.Extensions(
                    record_kind="characterization", data_provenance=written
                ).render_lines()
                rendered = "\n".join(lines)
                self.assertIn("`simulated`", rendered)
                self.assertIn("gf180mcu device models", rendered)
                self.assertNotIn("— —", rendered)
                self.assertNotIn("— --", rendered)

    def test_manifest_rejects_unknown_evidence_keys(self):
        with self.assertRaises(evidence.EvidenceFormatError):
            evidence.from_manifest({"lienarity_method": "code-density"})

    def test_manifest_round_trips_a_string_note(self):
        ext = evidence.from_manifest({"notes": "one note"})
        self.assertEqual(ext.notes, ["one note"])

    def test_manifest_sets_the_base_statistical_convention(self):
        ext = evidence.from_manifest(
            {"statistical_convention": "N = 500 Monte Carlo samples, ±3σ spread"}
        )
        self.assertEqual(
            ext.statistical_convention, "N = 500 Monte Carlo samples, ±3σ spread"
        )


class RecordIdTests(unittest.TestCase):
    def test_record_id_matches_the_ratified_shape(self):
        """sim/README.md: <record-id> is <YYYYMMDD>-<HHMMSS>-<short-git-sha>."""
        when = datetime.datetime(2026, 7, 29, 15, 30, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(report.format_record_id("1a7ef75", when), "20260729-153000-1a7ef75")
        self.assertRegex(
            report.format_record_id("1a7ef75", when), r"^\d{8}-\d{6}-[0-9a-f]{7}$"
        )

    def test_allocation_never_reuses_an_existing_record_id(self):
        when = datetime.datetime(2026, 7, 29, 15, 30, 0, tzinfo=datetime.timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp)
            first = report.allocate_record_id(SIM_DIR, records, when)
            (records / f"{first}.md").write_text("# first\n")
            second = report.allocate_record_id(SIM_DIR, records, when)
            self.assertNotEqual(first, second)
            self.assertRegex(second, r"^\d{8}-\d{6}-")
            # the existing record was not touched
            self.assertEqual((records / f"{first}.md").read_text(), "# first\n")

    def test_concurrent_allocations_for_same_when_get_distinct_ids(self):
        """Issue #377: two runs started in the same second must not collide.

        A record file is only written at the *end* of a run, so two
        allocations for the same experiment/``when`` — neither having
        written a record yet, exactly the state two concurrent
        ``run_corners.py`` invocations are in — must still come back with
        distinct ids once ``reserve_dir`` is given.
        """
        when = datetime.datetime(2026, 9, 23, 0, 11, 18, tzinfo=datetime.timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            reserve = Path(tmp) / "work"
            first = report.allocate_record_id(SIM_DIR, records, when, reserve_dir=reserve)
            second = report.allocate_record_id(SIM_DIR, records, when, reserve_dir=reserve)
            self.assertNotEqual(first, second)
            self.assertRegex(second, r"^\d{8}-\d{6}-")
            # Neither record was actually written -- the collision this
            # guards against happens *before* either run gets that far.
            self.assertFalse((records / f"{first}.md").exists())
            self.assertFalse((records / f"{second}.md").exists())
            # Both ids got their reservation directory.
            self.assertTrue((reserve / first).is_dir())
            self.assertTrue((reserve / second).is_dir())

    def test_allocation_without_reserve_dir_still_advances_on_existing_record(self):
        """Backward compatibility: ``reserve_dir`` is optional."""
        when = datetime.datetime(2026, 7, 29, 15, 30, 0, tzinfo=datetime.timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp)
            first = report.allocate_record_id(SIM_DIR, records, when)
            (records / f"{first}.md").write_text("# first\n")
            second = report.allocate_record_id(SIM_DIR, records, when)
            self.assertNotEqual(first, second)


class MatrixConformanceTests(unittest.TestCase):
    """sim/README.md requires the full mandated matrix, or a stated reason."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        tb_dir = write_testbench(Path(self.tmp.name) / "an-experiment" / "testbench")
        self.tb = testbench.load(tb_dir)

    def _grid(self, corner_names, temps, supplies):
        return corners.build_grid(corners.resolve_corners(corner_names), temps, supplies)

    def test_full_matrix_is_recognised(self):
        grid = self._grid(["mos"], (-40, 27, 125), corners.supply_points(3.3, 0.10))
        self.assertEqual(report.matrix_conformance(self.tb, grid), {"full": True, "missing": []})

    def test_missing_temperature_is_flagged(self):
        grid = self._grid(["mos"], (27,), corners.supply_points(3.3, 0.10))
        result = report.matrix_conformance(self.tb, grid)
        self.assertFalse(result["full"])
        self.assertTrue(any("temperature" in m for m in result["missing"]))

    def test_missing_supply_and_process_are_flagged(self):
        grid = self._grid(["tt"], (-40, 27, 125), [3.3])
        result = report.matrix_conformance(self.tb, grid)
        self.assertFalse(result["full"])
        self.assertTrue(any("supply" in m for m in result["missing"]))
        self.assertTrue(any("process" in m for m in result["missing"]))


class RecordRenderingTests(unittest.TestCase):
    """The rendered record carries exactly the fields sim/README.md lists."""

    RATIFIED_FIELDS = (
        "Record ID",
        "Claim",
        "Netlist provenance",
        "Corner matrix run",
        "Statistical convention",
        "Result",
        "Links",
        "Timestamp / author",
        "Supersedes",
    )

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        tb_dir = write_testbench(
            root / "smoke-sar-bias" / "testbench",
            {"name": "smoke-sar-bias", "checks": VOUT_CHECKS},
        )
        self.tb = testbench.load(tb_dir)
        self.pdk = fake_pdk(root / "gf180mcuD")
        self.points = corners.build_grid(
            corners.resolve_corners(["mos"]), (-40, 27, 125), corners.supply_points(3.3, 0.10)
        )
        self.results = [
            runner.PointResult(point=p, status="ok", measurements={"vout": 1.0 + i * 0.01})
            for i, p in enumerate(self.points)
        ]
        self.record = self._build()

    def _build(self, **overrides):
        kwargs = dict(
            tb=self.tb,
            pdk=self.pdk,
            points=self.points,
            results=self.results,
            ngspice="ngspice-46",
            repo_root=SIM_DIR,
            record_id="20260729-153000-1a7ef75",
            started_utc="2026-07-29T15:30:00+00:00",
            wall_seconds=9.5,
            claim="spec/adc.md#example",
        )
        kwargs.update(overrides)
        return report.build_record(**kwargs)

    def test_every_ratified_field_is_present_and_in_order(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        positions = []
        for field in self.RATIFIED_FIELDS:
            marker = f"**{field}**"
            self.assertIn(marker, text, f"missing ratified field {field!r}")
            positions.append(text.index(marker))
        self.assertEqual(positions, sorted(positions), "fields are out of ratified order")

    def test_links_point_at_the_ratified_paths(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        self.assertIn("sim/smoke-sar-bias/testbench/x.spice", text)
        self.assertIn(
            "sim/smoke-sar-bias/netlist-snapshots/20260729-153000-1a7ef75.spice", text
        )
        self.assertIn("sim/smoke-sar-bias/corners/20260729-153000-1a7ef75/", text)

    def test_links_use_the_testbenchs_own_directory_name_not_a_hardcoded_one(self):
        """A manifest loaded from a non-standard directory name (e.g. a
        second, differently-scoped manifest sitting next to the schematic
        deck's own `testbench/`, per
        `layout/adc-top/parasitics/gen_extracted_dr0014_sampling_tb.py`'s
        pattern) must have its OWN directory name in the rendered Netlist
        provenance / Links lines, not a hardcoded `testbench/` that never
        matches -- a reader following that link must land on a real file."""
        root = Path(self.tmp.name)
        tb_dir = write_testbench(
            root / "smoke-sar-bias" / "testbench-extracted",
            {"name": "smoke-sar-bias", "checks": VOUT_CHECKS},
        )
        tb = testbench.load(tb_dir)
        record = report.build_record(
            tb=tb,
            pdk=self.pdk,
            points=self.points,
            results=self.results,
            ngspice="ngspice-46",
            repo_root=SIM_DIR,
            record_id="20260729-153000-1a7ef75",
            started_utc="2026-07-29T15:30:00+00:00",
            wall_seconds=9.5,
            claim="spec/adc.md#example",
        )
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("sim/smoke-sar-bias/testbench-extracted/x.spice", text)
        self.assertIn("sim/smoke-sar-bias/testbench-extracted/tb.json", text)
        self.assertNotIn("sim/smoke-sar-bias/testbench/x.spice", text)
        self.assertNotIn("sim/smoke-sar-bias/testbench/tb.json", text)

    def test_result_table_uses_corner_ids_and_reports_overall_verdict(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        self.assertIn("`tt_-40c_2.97v`", text)
        self.assertIn("`ff_125c_3.63v`", text)
        self.assertIn("**Overall: PASS**", text)

    def test_a_full_matrix_run_says_so(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        self.assertIn("Full PVT matrix per CLAUDE.md", text)

    def test_the_record_shows_per_axis_sensitivity(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        self.assertIn("Per-axis corner sensitivity", text)
        for axis in testbench.AXES:
            self.assertIn(axis, text)

    def test_environment_section_names_the_real_pdk_provenance(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        provenance = self.pdk.provenance()
        self.assertIn(str(provenance["open_pdks_version"]), text)
        self.assertIn(provenance["variant"], text)
        self.assertIn("m4m5", text)
        self.assertNotIn("open_pdks `None`", text)

    def test_environment_section_names_the_upstream_pattern_it_was_ported_from(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        self.assertIn("gf180-bandgap@", text)

    def test_git_state_is_taken_from_the_caller_not_resampled(self):
        """The harness dirties the tree by writing logs; provenance is pre-run."""
        pre_run = {"commit": "f" * 40, "short": "fffffff", "branch": "main", "dirty": False}
        env = report.environment(self.pdk, "ngspice-46", SIM_DIR, pre_run)
        self.assertEqual(env["git"], pre_run)

    def test_extracted_netlist_provenance_is_rendered_not_hardcoded_schematic(self):
        """report.render_record must not hardcode 'schematic' (#89): an
        extracted-netlist testbench's own netlist_provenance must survive
        into the rendered record's 'Netlist provenance' field."""
        import dataclasses

        extracted_tb = dataclasses.replace(
            self.tb, netlist_provenance="extracted (layout/foo.gds, remediated)"
        )
        record = self._build(tb=extracted_tb)
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(
            "**Netlist provenance**: extracted (layout/foo.gds, remediated) "
            "(`sim/smoke-sar-bias/testbench/x.spice`)",
            text,
        )
        self.assertNotIn("**Netlist provenance**: schematic", text)

    def test_a_dirty_tree_is_called_out_in_netlist_provenance(self):
        dirty = dict(self.record)
        dirty["environment"] = dict(self.record["environment"])
        dirty["environment"]["git"] = {
            "commit": "f" * 40, "short": "fffffff", "branch": "main", "dirty": True,
        }
        text = report.render_record(dirty, "smoke-sar-bias")
        self.assertIn("dirty working tree", text)

    def test_a_characterization_record_reports_measured_values(self):
        record = self._build(
            extensions=evidence.Extensions(
                record_kind="characterization",
                data_provenance="simulated — gf180mcu device models",
            )
        )
        text = report.render_record(record, "device-cdac-cap")
        self.assertIn("**Measured value(s)**", text)
        self.assertIn("**Data provenance**", text)
        self.assertNotIn("- **Result**", text)

    def test_adc_extension_fields_are_rendered_between_convention_and_result(self):
        record = self._build(
            extensions=evidence.Extensions(
                linearity_method="full-1024-code-ramp — all 1024 codes",
                fft_n=4096,
                fft_input_hz=1.0e5,
                fft_bin=409,
                fft_window="none",
                fft_fs_hz=1e6,
                mc_seed="1-500",
                mc_scope="mismatch-only",
                mc_sigma="+/-3 sigma",
            )
        )
        text = report.render_record(record, "smoke-sar-bias")
        for marker in (
            "**Dynamic-test (FFT) metadata**",
            "**Linearity methodology**",
            "**Seed handling**",
            "**Scope**",
            "**Sigma level**",
        ):
            self.assertIn(marker, text)
        self.assertLess(
            text.index("**Statistical convention**"), text.index("**Seed handling**")
        )
        self.assertLess(
            text.index("**Linearity methodology**"), text.index("- **Result**")
        )

    def test_a_corner_matrix_record_without_a_convention_says_not_a_distribution_claim(self):
        text = report.render_record(self.record, "smoke-sar-bias")
        self.assertIn(
            "**Statistical convention**: N/A (corner-matrix claim, "
            "not a distribution claim)",
            text,
        )

    def test_a_monte_carlo_record_without_a_stated_convention_claims_a_distribution(self):
        """Three committed Monte Carlo records read 'not a distribution
        claim' directly above their own seed/scope/sigma bullets (#810):
        the base field had no manifest route, so the renderer fell through
        to the corner-matrix default. The derived fall-through must not
        contradict the sub-bullets it sits above."""
        record = self._build(
            extensions=evidence.Extensions(
                mc_seed="seeds 1-500",
                mc_scope="mismatch-only",
                mc_sigma="±3σ",
            )
        )
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(
            "**Statistical convention**: Monte Carlo distribution claim "
            "(N samples not stated; seed handling / scope / sigma level below)",
            text,
        )
        self.assertNotIn("not a distribution claim", text)
        self.assertLess(
            text.index("**Statistical convention**"), text.index("**Seed handling**")
        )

    def test_a_stated_convention_travels_the_manifest_route_into_the_record(self):
        stated = "N = 500 Monte Carlo samples, ±3σ spread"
        record = self._build(
            extensions=evidence.Extensions(
                statistical_convention=stated,
                mc_seed="seeds 1-500",
                mc_scope="mismatch-only",
                mc_sigma="±3σ",
            )
        )
        self.assertEqual(record["statistical_convention"], stated)
        self.assertEqual(record["evidence"]["statistical_convention"], stated)
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(f"**Statistical convention**: {stated}", text)

    def test_netlist_snapshot_is_frozen_and_append_only(self):
        experiment = self.tb.experiment_dir
        path = report.write_netlist_snapshot(self.tb, experiment, "20260729-153000-1a7ef75")
        self.assertEqual(path.parent.name, report.SNAPSHOT_DIR)
        self.assertIn("v1 out 0 dc {vdd_val}", path.read_text())
        self.assertIn(self.tb.netlist_sha256, path.read_text())
        with self.assertRaises(report.RecordExists):
            report.write_netlist_snapshot(self.tb, experiment, "20260729-153000-1a7ef75")

    def test_a_pinned_run_says_so_without_a_drift_banner(self):
        pins = {"open_pdks": "deadbeef", "ngspice_min_major": 46}
        record = self._build(
            toolchain=toolchain.summary([], pins, allowed=False),
        )
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("Toolchain pins: **satisfied**", text)
        self.assertNotIn("Toolchain drift", text)

    def test_a_drifted_run_is_flagged_at_the_top_of_the_record(self):
        pins = {"open_pdks": "cafebabe"}
        drifts = toolchain.check("deadbeef", "ngspice-46", "3.12.0", pins=pins)
        self.assertTrue(drifts)
        record = self._build(toolchain=toolchain.summary(drifts, pins, allowed=True))
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("Toolchain drift", text)
        self.assertIn("not comparable with pinned records", text)
        self.assertIn("Toolchain pins: **DRIFTED**", text)
        # The banner must precede the record's own fields, so a reader cannot
        # scroll past it to the numbers.
        self.assertLess(text.index("Toolchain drift"), text.index("**Record ID**"))

    def test_an_unpinned_run_says_nothing_is_pinned(self):
        record = self._build(toolchain=toolchain.summary([], {}, allowed=False))
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("Toolchain pins: none configured", text)

    # --- environment provenance (issue #468) ---------------------------------

    def _with_notes(self, notes):
        results = [
            runner.PointResult(
                point=p, status="ok", measurements={"vout": 1.0},
                compat_note=notes[i % len(notes)],
            )
            for i, p in enumerate(self.points)
        ]
        return self._build(results=results)

    def test_host_id_and_banner_are_rendered(self):
        banner = "******\n** ngspice-46 : Circuit level simulation program\n** Compiled with KLU"
        record = self._build(ngspice_banner=banner, env_provenance=self.PUBLIC_PROVENANCE)
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(
            "- host id: `host-5e21c9b7` (Linux x86_64, release 7.0.0-1018-aws)", text
        )
        self.assertIn("```text", text)
        self.assertIn("** Compiled with KLU", text)

    def test_missing_banner_is_unavailable_not_invented(self):
        text = report.render_record(self._build(), "smoke-sar-bias")
        self.assertIn("full output: unavailable", text)

    def test_banner_cannot_break_out_of_its_fence(self):
        text = report.render_record(self._build(ngspice_banner="a\n```\nb"), "smoke-sar-bias")
        self.assertEqual(text.count("```"), 2)

    def test_uniform_note_names_the_mode_and_first_corner(self):
        text = report.render_record(
            self._with_notes(["Compatibility modes selected: hs a"]), "smoke-sar-bias"
        )
        self.assertIn("observed in point output): `Compatibility modes selected: hs a`", text)
        self.assertIn("not identified", text)

    def test_no_note_anywhere_is_unavailable_not_no_mode(self):
        text = report.render_record(self._build(), "smoke-sar-bias")
        self.assertIn("front-end mode: **unavailable**", text)
        self.assertEqual(self._build()["environment"]["front_end_mode"]["status"], "unavailable")

    def test_inconsistent_notes_are_flagged(self):
        record = self._with_notes(
            ["No compatibility mode selected!", "Compatibility modes selected: hs a"]
        )
        self.assertEqual(record["environment"]["front_end_mode"]["status"], "inconsistent")
        self.assertIn("inconsistent across points", report.render_record(record, "smoke-sar-bias"))

    def test_points_without_a_note_are_counted_not_assumed(self):
        results = list(self.results)
        results[0] = runner.PointResult(
            point=self.points[0], status="ok", compat_note="No compatibility mode selected!"
        )
        record = self._build(results=results)
        fem = record["environment"]["front_end_mode"]
        self.assertEqual(fem["status"], "uniform")
        self.assertEqual(fem["points_without_note"], len(results) - 1)

    def test_older_record_without_new_keys_still_renders(self):
        record = self._build()
        for key in ("ngspice_banner", "front_end_mode"):
            record["environment"].pop(key)
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("not recorded (record predates this field)", text)

    # --- PDK installer provenance (issue #599) --------------------------------

    BUNDLE = "ab" * 32

    def _store_placed_pdk(self) -> Pdk:
        """``self.pdk`` as the PDK store leaves it: a marker in the directory above."""
        parent = Path(self.tmp.name)
        marker = {
            "key": f"pdk/gf180mcu/deadbeef/{self.BUNDLE}",
            "name": "gf180mcu",
            "sha256": self.BUNDLE,
            "synced": "2026-11-23T06:48:48Z",
            "version": "deadbeef",
            "via": "artifact-broker",
        }
        (parent / pdk_mod.STORE_MARKER).write_text(json.dumps(marker))
        return Pdk(path=parent / "gf180mcuD", variant="gf180mcuD", source="search_root:~/.ciel")

    def test_record_names_the_store_that_placed_the_pdk(self):
        record = self._build(pdk=self._store_placed_pdk(), installer_tools={})
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("- PDK installer: PDK store (via `artifact-broker`)", text)
        self.assertIn(f"bundle sha256 `{self.BUNDLE}`", text)
        self.assertIn("synced `2026-11-23T06:48:48Z`", text)
        # The marker is named by where it sits, never by its path (#1252).
        self.assertIn(
            "store marker `.pdk-store.json` in the directory holding the variant directory",
            text,
        )
        self.assertNotIn(str(Path(self.tmp.name) / pdk_mod.STORE_MARKER), text)
        self.assertIn("no installer-tool version applies", text)

    def test_an_unmarked_pdk_is_rendered_unrecorded(self):
        text = report.render_record(self._build(installer_tools={}), "smoke-sar-bias")
        self.assertIn("- PDK installer: **unrecorded**", text)
        self.assertNotIn("PDK store", text)

    def test_ciel_on_path_is_reported_as_present_never_as_the_installer(self):
        text = report.render_record(
            self._build(installer_tools={"ciel": "2.6.1"}), "smoke-sar-bias"
        )
        self.assertIn("- `ciel` on the host PATH: `2.6.1`", text)
        self.assertIn("not proof that it placed the tree", text)

    def test_ciel_absent_from_path_is_said_not_implied(self):
        text = report.render_record(self._build(installer_tools={}), "smoke-sar-bias")
        self.assertIn("- `ciel` on the host PATH: not found", text)

    def test_a_failed_ciel_probe_is_rendered_unavailable(self):
        text = report.render_record(
            self._build(installer_tools={"ciel": "unavailable"}), "smoke-sar-bias"
        )
        self.assertIn("- `ciel` on the host PATH: on PATH, but `ciel --version` gave no version",
                      text)

    def test_on_a_batch_record_the_path_probed_is_the_launchers(self):
        execution = {"backend": "batch", "requested_backend": "batch", "klt_version": "1",
                     "engine": "ngspice", "engine_version": "46", "klt_status": "ok",
                     "pdk": {}, "models_lib_sha256": "x"}
        text = report.render_record(
            self._build(execution=execution, installer_tools={}), "smoke-sar-bias"
        )
        self.assertIn("- `ciel` on the launcher PATH: not found", text)

    def test_uncollected_tools_are_not_collected_not_absent(self):
        text = report.render_record(self._build(), "smoke-sar-bias")
        self.assertIn("- `ciel` on the host PATH: not collected", text)

    def test_older_record_without_the_installer_keys_still_renders(self):
        record = self._build()
        record["environment"]["pdk"].pop("installer")
        record["environment"].pop("installer_tools")
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("PDK installer: not recorded (record predates this field)", text)
        self.assertNotIn("`ciel` on the", text)

    def _all_error_results(self):
        return [
            runner.PointResult(
                point=p, status="error", message="ngspice timed out after 300s"
            )
            for p in self.points
        ]

    def test_all_error_run_withholds_the_requested_supersedes_pointer(self):
        """A run that measured nothing cannot displace a run that did (#755)."""
        record = self._build(
            results=self._all_error_results(), supersedes="20260917-044312-c7ff0ff"
        )
        self.assertEqual(record["grid"]["points_ok"], 0)
        self.assertEqual(record["supersedes"], "")
        self.assertEqual(record["supersedes_withheld"], "20260917-044312-c7ff0ff")
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(
            "- **Supersedes**: (none — no point reached ok, so this record "
            "supersedes nothing; requested 20260917-044312-c7ff0ff withheld)",
            text,
        )

    def test_withheld_supersedes_line_adds_no_chain_edge(self):
        """The withheld wording must read as "no edge" to the chain checker:
        `parse_supersedes_value` keys off the literal `(none` prefix, so the
        superseded record stays the tip rather than being displaced (#755)."""
        sys.path.insert(0, str(SIM_DIR / "tools"))
        import check_characterization_summary as chk  # noqa: PLC0415

        record = self._build(
            results=self._all_error_results(), supersedes="20260917-044312-c7ff0ff"
        )
        text = report.render_record(record, "smoke-sar-bias")
        values = [
            m.group("value")
            for m in map(chk.SUPERSEDES_FIELD_RE.match, text.splitlines())
            if m
        ]
        self.assertEqual(len(values), 1, f"expected one Supersedes field, got {values}")
        self.assertEqual(chk.parse_supersedes_value(values[0]), [])

    def test_partial_success_keeps_the_supersedes_pointer(self):
        """One measured point is enough to replace a prior record (#755) —
        the all-ERROR guard must not swallow a partial run's pointer."""
        results = self._all_error_results()
        results[0] = runner.PointResult(
            point=self.points[0], status="ok", measurements={"vout": 1.0}
        )
        record = self._build(results=results, supersedes="20260917-044312-c7ff0ff")
        self.assertEqual(record["grid"]["points_ok"], 1)
        self.assertEqual(record["supersedes"], "20260917-044312-c7ff0ff")
        self.assertEqual(record["supersedes_withheld"], "")
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("- **Supersedes**: 20260917-044312-c7ff0ff", text)
        self.assertNotIn("withheld", text)

    def test_all_ok_run_keeps_the_supersedes_pointer(self):
        record = self._build(supersedes="20260917-044312-c7ff0ff")
        self.assertEqual(record["supersedes"], "20260917-044312-c7ff0ff")
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("- **Supersedes**: 20260917-044312-c7ff0ff", text)

    def test_all_error_run_without_supersedes_renders_plain_none(self):
        record = self._build(results=self._all_error_results())
        self.assertEqual(record["supersedes_withheld"], "")
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("- **Supersedes**: (none)", text)

    def test_older_record_without_supersedes_withheld_key_still_renders(self):
        """Records built before #755 have no `supersedes_withheld` key."""
        record = self._build(supersedes="20260917-044312-c7ff0ff")
        record.pop("supersedes_withheld")
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn("- **Supersedes**: 20260917-044312-c7ff0ff", text)

    def test_batch_record_labels_launcher_not_worker(self):
        execution = {"backend": "batch", "requested_backend": "batch", "klt_version": "1",
                     "engine": "ngspice", "engine_version": "46", "klt_status": "ok",
                     "pdk": {}, "models_lib_sha256": "x"}
        text = report.render_record(
            self._build(execution=execution, env_provenance=self.PUBLIC_PROVENANCE),
            "smoke-sar-bias",
        )
        self.assertIn("- launcher host id: `host-5e21c9b7`", text)
        self.assertIn("not the batch worker", text)

    # --- public environment provenance (issue #1252) -------------------------

    #: Synthetic local identifiers. None is this machine's; each must stay out
    #: of every record, in both execution modes.
    SYN_HOST = "synth-dispatch-4f2a"
    SYN_LOGIN = "synth_login_7b3e"
    SYN_PDK_ROOT = "synthetic-pdk-root-9c1d"
    HOST_ID = "host-5e21c9b7"
    MODELS_SHA = "cd" * 32

    #: What `klt env-provenance emit` returns for a PDK outside the repo, in
    #: the documented shape: the install path is `{path: null, scope: external}`.
    PUBLIC_PROVENANCE = {
        "schema_version": 1,
        "host_id": HOST_ID,
        "os": {"system": "Linux", "release": "7.0.0-1018-aws", "machine": "x86_64"},
        "python_version": "3.12.3",
        "klt_version": "0.10.1",
        "klayout_version": "0.30.13",
        "paths": {"pdk": {"path": None, "scope": "external"}},
    }

    def _leak_fixture(self, marker: str | None = None) -> Pdk:
        """A PDK tree outside the repo, found under a path-bearing search
        root, with an optional store marker in the directory holding it:
        every route by which an install path used to reach a record."""
        root = Path(self.tmp.name) / self.SYN_PDK_ROOT
        pdk = fake_pdk(root / "gf180mcuD")
        if marker is not None:
            (root / pdk_mod.STORE_MARKER).write_text(marker)
        return Pdk(path=pdk.path, variant="gf180mcuD", source=f"search_root:{root}")

    def _store_marker(self) -> str:
        return json.dumps({
            "name": "gf180mcu", "version": "deadbeef", "sha256": self.BUNDLE,
            "via": "artifact-broker", "synced": "2026-11-23T06:48:48Z",
        })

    def _assert_no_local_identifiers(self, text: str, pdk: Pdk):
        self.assertNotIn(self.SYN_HOST, text)
        self.assertNotIn(self.SYN_LOGIN, text)
        self.assertNotIn(str(pdk.path.parent), text)

    def test_a_local_record_carries_no_hostname_login_or_install_path(self):
        """PR #413's F5: the writer put the hostname, the OS login and the
        absolute PDK path into public Markdown. Synthetic stand-ins for all
        three, through every route they took, must not reach the record."""
        cases = {
            "unrecorded": None,
            "store-placed": self._store_marker(),
            "unreadable marker": "{not json",
        }
        with mock.patch("socket.gethostname", return_value=self.SYN_HOST), \
             mock.patch("getpass.getuser", return_value=self.SYN_LOGIN):
            for label, marker in cases.items():
                with self.subTest(installer=label):
                    pdk = self._leak_fixture(marker=marker)
                    record = self._build(pdk=pdk, env_provenance=self.PUBLIC_PROVENANCE)
                    self._assert_no_local_identifiers(json.dumps(record), pdk)
                    self._assert_no_local_identifiers(
                        report.render_record(record, "smoke-sar-bias"), pdk)
            # ...and what a reader needs to compare environments survives.
            pdk = self._leak_fixture(marker=self._store_marker())
            record = self._build(pdk=pdk, env_provenance=self.PUBLIC_PROVENANCE)
            text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(
            f"- **Timestamp / author**: {record['started_utc']}, sim/run_corners.py", text
        )
        self.assertIn(
            "- host id: `host-5e21c9b7` (Linux x86_64, release 7.0.0-1018-aws)", text
        )
        self.assertIn(f"@ open_pdks `{pdk.version}`", text)
        self.assertIn(f"bundle sha256 `{self.BUNDLE}`", text)
        self.assertIn("(found via search_root; install location `<outside repo>`)", text)

    def test_a_batch_record_attributes_the_public_fields_to_the_launcher(self):
        """The klt block describes the host that ran the harness -- the
        launcher -- and the record says so. klt reported no worker identity,
        so nothing may be attributed to the worker."""
        pdk = self._leak_fixture(marker=self._store_marker())
        runner_root = f"/home/{self.SYN_LOGIN}/runner-pdks"
        runner_pdk = {
            "name": "gf180mcuD", "version": "open_pdks cafebabe",
            "source": f"search root: {runner_root}",
            "ambiguous_sources": [f"search root: {runner_root}-other", "--pdk-root flag"],
        }
        klt_report = {
            "status": "pass", "provenance": {"klt_version": "1", "pdk": runner_pdk},
            "environment": {"engine": "ngspice", "engine_version": "46",
                            "models_lib_sha256": self.MODELS_SHA},
        }
        member = batch.SupplyRequest(3.3, "nominal", "* nominal", {})
        outcome = batch.SupplyOutcome(3.3, member.request_name, report=klt_report)
        execution = batch.execution_summary([outcome], [member], "batch")
        with mock.patch("socket.gethostname", return_value=self.SYN_HOST), \
             mock.patch("getpass.getuser", return_value=self.SYN_LOGIN):
            record = self._build(pdk=pdk, execution=execution,
                                 env_provenance=self.PUBLIC_PROVENANCE)
            text = report.render_record(record, "smoke-sar-bias")
        self._assert_no_local_identifiers(json.dumps(record), pdk)
        self._assert_no_local_identifiers(text, pdk)
        public_pdk = record["environment"]["execution"]["pdk"]
        self.assertEqual(public_pdk["ambiguous_sources"], ["search root", "--pdk-root flag"])
        self.assertEqual(public_pdk["source"], "search root")
        self.assertEqual(runner_pdk["source"], f"search root: {runner_root}")
        self.assertIn(
            "runner PDK as reported by klt: gf180mcuD open_pdks cafebabe (source search root)", text
        )
        self.assertIn(
            "- launcher host id: `host-5e21c9b7` (Linux x86_64, release 7.0.0-1018-aws)",
            text,
        )
        self.assertIn("describes the launching host, not the batch worker", text)
        self.assertIn(
            "the worker's host id is unavailable unless listed under 'Executed via'", text
        )
        # Revision and model digest stand in for the install path.
        self.assertIn(f"@ open_pdks `{pdk.version}`", text)
        self.assertIn(f"models library sha256 `{self.MODELS_SHA}`", text)

    def test_without_the_klt_block_the_record_says_so_and_names_no_identifier(self):
        """No `klt env-provenance` (none on PATH, an old klt, a refusal): the
        record states it and loses the host id. It never falls back to the
        hostname, the login or the install path."""
        pdk = self._leak_fixture(marker=self._store_marker())
        with mock.patch("socket.gethostname", return_value=self.SYN_HOST), \
             mock.patch("getpass.getuser", return_value=self.SYN_LOGIN):
            record = self._build(pdk=pdk, env_provenance=None,
                                 env_provenance_error="`klt env-provenance emit` exited 2")
            text = report.render_record(record, "smoke-sar-bias")
        self._assert_no_local_identifiers(text, pdk)
        self.assertIn(
            "- host id: not collected (`klt env-provenance emit` exited 2)", text
        )
        self.assertIn("install location not collected", text)
        self.assertNotIn("Environment provenance:", text)
        self.assertIn(f"@ open_pdks `{pdk.version}`", text)
        self.assertIn(f"bundle sha256 `{self.BUNDLE}`", text)

    def test_the_environment_block_collects_no_local_identifier(self):
        env = self._build()["environment"]
        for key in ("host", "user", "platform"):
            self.assertNotIn(key, env)
        self.assertNotIn("path", env["pdk"])
        self.assertNotIn(str(self.pdk.path), json.dumps(env))

    def test_an_older_record_dict_renders_without_its_host_login_or_path(self):
        """A record dict built before #1252 carries `host`, `user`,
        `platform`, `pdk.path` and the marker's path; rendering it prints
        none of them."""
        record = self._build()
        env = record["environment"]
        del env["env_provenance"], env["env_provenance_error"]
        env.update(host=self.SYN_HOST, user=self.SYN_LOGIN, platform="Linux-x86_64")
        env["pdk"]["path"] = "/home/someone/gf180mcuD"
        env["pdk"]["discovered_via"] = "search_root:/home/someone"
        env["pdk"]["installer"] = {
            "kind": "pdk-store", "via": "artifact-broker", "bundle_sha256": "ab" * 32,
            "synced": "s", "marker": "/home/someone/.ciel/.pdk-store.json",
        }
        text = report.render_record(record, "smoke-sar-bias")
        self.assertIn(
            "- **Timestamp / author**: 2026-07-29T15:30:00+00:00, sim/run_corners.py", text
        )
        self.assertIn("- host id: not recorded (record predates this field)", text)
        self.assertIn("install location not recorded", text)
        self.assertIn("store marker `.pdk-store.json`\n", text)
        self.assertIn("found via search_root;", text)
        env["pdk"]["installer"] = {
            "kind": "unrecorded",
            "reason": "the PDK-store marker `/home/someone/.pdk-store.json` is not readable JSON",
        }
        for transport, source in (("corners", "search root: "), ("decks", "search_root:")):
            with self.subTest(transport=transport):
                env["execution"] = {"transport": transport, "pdk": {"source": source + "/home/someone"}}
                unreadable = report.render_record(record, "smoke-sar-bias")
                self.assertIn("PDK installer: **unrecorded**", unreadable)
                self.assertNotIn("/home/someone", unreadable)
        for identifier in (self.SYN_HOST, self.SYN_LOGIN, "/home/someone"):
            self.assertNotIn(identifier, text)

    def test_a_pdk_inside_the_repo_is_named_relative_to_it(self):
        for entry, shown in (
            ({"path": "pdk/gf180mcuD", "scope": "repo"}, "`pdk/gf180mcuD`"),
            ({"path": None, "scope": "external"}, "`<outside repo>`"),
            ({"path": None, "scope": "absent"}, "`<unresolved>`"),
        ):
            with self.subTest(entry=entry):
                provenance = dict(self.PUBLIC_PROVENANCE, paths={"pdk": entry})
                text = report.render_record(
                    self._build(env_provenance=provenance), "smoke-sar-bias"
                )
                self.assertIn(f"install location {shown})", text)

    def test_compat_note_parsing(self):
        self.assertEqual(runner.parse_compat_note("x\nNo compatibility mode selected!\ny"),
                         "No compatibility mode selected!")
        self.assertEqual(runner.parse_compat_note("Compatibility modes selected: hs a\n"),
                         "Compatibility modes selected: hs a")
        self.assertEqual(runner.parse_compat_note("TIMEOUT after 5s\n"), "")

    def test_ngspice_banner_failure_modes(self):
        with mock.patch.object(runner.shutil, "which", return_value=None):
            self.assertEqual(runner.ngspice_banner(), "")
        with mock.patch.object(runner.shutil, "which", return_value="/x/ngspice"), \
             mock.patch.object(runner.subprocess, "run", side_effect=OSError("boom")):
            self.assertEqual(runner.ngspice_banner(), "")
        fake = mock.Mock(stdout="", stderr="** ngspice-46 : stderr only\n")
        with mock.patch.object(runner.shutil, "which", return_value="/x/ngspice"), \
             mock.patch.object(runner.subprocess, "run", return_value=fake):
            self.assertIn("stderr only", runner.ngspice_banner())


class ToolchainPinTests(unittest.TestCase):
    """The pinned-toolchain gate: a version mismatch must fail loudly.

    ``docs/environment-setup.md`` §1 pins the tools this repo's evidence was
    validated against. Recording what was found is not enough — a run against
    a different open_pdks hash is a different model set, and produces
    plausible numbers with no error at all.
    """

    PINS = {
        "open_pdks": toolchain.load_pins(SIM_DIR)["open_pdks"],
        "ngspice_min_major": 46,
        "python_min": "3.9",
    }

    def test_the_committed_pins_match_the_documented_versions(self):
        """`sim/toolchain.json` and the setup doc must not drift apart."""
        pins = toolchain.load_pins(SIM_DIR)
        self.assertTrue(pins, "sim/toolchain.json is missing or empty")
        doc = (SIM_DIR.parent / "docs" / "environment-setup.md").read_text()
        self.assertIn(pins["open_pdks"], doc)
        self.assertIn(str(pins["ngspice_min_major"]), doc)

    def test_the_pinned_toolchain_conforms(self):
        self.assertEqual(
            toolchain.check(
                self.PINS["open_pdks"], "ngspice-46", "3.12.1", pins=self.PINS
            ),
            [],
        )

    def test_a_newer_ngspice_is_allowed(self):
        self.assertEqual(
            toolchain.check(
                self.PINS["open_pdks"], "ngspice-47", "3.12.1", pins=self.PINS
            ),
            [],
        )

    def test_an_older_ngspice_is_refused(self):
        drifts = toolchain.check(
            self.PINS["open_pdks"], "ngspice-42", "3.12.1", pins=self.PINS
        )
        self.assertEqual([d.tool for d in drifts], ["ngspice"])

    def test_a_different_pdk_revision_is_refused(self):
        """The hash IS the models — this is the silent-drift case."""
        drifts = toolchain.check("0000000badc0ffee", "ngspice-46", "3.12.1", pins=self.PINS)
        self.assertEqual([d.tool for d in drifts], ["open_pdks"])
        self.assertIn("device models", drifts[0].detail)

    def test_an_unidentifiable_pdk_is_refused_rather_than_assumed_ok(self):
        drifts = toolchain.check("unknown", "ngspice-46", "3.12.1", pins=self.PINS)
        self.assertEqual([d.tool for d in drifts], ["open_pdks"])

    def test_an_unparseable_ngspice_banner_is_refused(self):
        drifts = toolchain.check(
            self.PINS["open_pdks"], "some other simulator", "3.12.1", pins=self.PINS
        )
        self.assertEqual([d.tool for d in drifts], ["ngspice"])

    def test_an_old_python_is_refused(self):
        drifts = toolchain.check(
            self.PINS["open_pdks"], "ngspice-46", "3.8.10", pins=self.PINS
        )
        self.assertEqual([d.tool for d in drifts], ["python"])

    def test_every_drift_is_reported_not_just_the_first(self):
        drifts = toolchain.check("wrong", "ngspice-1", "3.1", pins=self.PINS)
        self.assertEqual(
            sorted(d.tool for d in drifts), ["ngspice", "open_pdks", "python"]
        )

    def test_no_pins_means_no_drift_but_is_reported_as_unpinned(self):
        self.assertEqual(toolchain.check("anything", "ngspice-1", "3.1", pins={}), [])
        self.assertFalse(toolchain.summary([], {})["pinned"])

    def test_parse_ngspice_major(self):
        self.assertEqual(toolchain.parse_ngspice_major("ngspice-46 : Circuit level"), 46)
        self.assertEqual(toolchain.parse_ngspice_major("** ngspice-7 :"), 7)
        self.assertIsNone(toolchain.parse_ngspice_major("no version here"))

    def test_the_drift_message_names_the_override_and_the_files_to_update(self):
        message = toolchain.format_drifts(
            toolchain.check("wrong", "ngspice-46", "3.12.1", pins=self.PINS)
        )
        self.assertIn("Nothing was simulated", message)
        self.assertIn("--allow-toolchain-drift", message)
        self.assertIn("sim/toolchain.json", message)
        self.assertIn("docs/environment-setup.md", message)

    def test_a_malformed_pins_file_is_a_loud_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / toolchain.PINS_FILENAME).write_text("{not json")
            with self.assertRaises(toolchain.PinsError):
                toolchain.load_pins(Path(tmp))

    def test_a_missing_pins_file_reads_as_unpinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(toolchain.load_pins(Path(tmp)), {})

    def test_comment_keys_are_not_treated_as_pins(self):
        pins = toolchain.load_pins(SIM_DIR)
        self.assertFalse([k for k in pins if k.startswith("_")])


class CliGateTests(unittest.TestCase):
    """The CLI's environment gates, exercised without ngspice or a PDK."""

    def test_check_env_separates_missing_tools_from_drifted_versions(self):
        """selftest.sh keys off these two codes; they must stay distinct."""
        self.assertNotEqual(cli.EXIT_ENVIRONMENT, cli.EXIT_CHECK_FAILED)

    def test_the_drift_override_flag_exists_and_defaults_off(self):
        args = cli.build_parser().parse_args(["smoke-sar-bias"])
        self.assertFalse(args.allow_toolchain_drift)
        args = cli.build_parser().parse_args(
            ["smoke-sar-bias", "--allow-toolchain-drift"]
        )
        self.assertTrue(args.allow_toolchain_drift)

    def test_sabotage_and_drift_are_independent_flags(self):
        args = cli.build_parser().parse_args(
            ["smoke-sar-bias", "--sabotage-corners", "--allow-toolchain-drift"]
        )
        self.assertTrue(args.sabotage_corners)
        self.assertTrue(args.allow_toolchain_drift)


class EvidenceOverrideRemovalTests(unittest.TestCase):
    """The 15 per-run evidence-override flags were withdrawn (#810): every
    evidence field travels the manifest's committed ``evidence`` block, the
    one route a record can prove. `--note` appends remain per-run."""

    WITHDRAWN = (
        "--statistical-convention", "--record-kind", "--fft-n", "--fft-input-hz",
        "--fft-bin", "--fft-window", "--fft-fs-hz", "--linearity-method",
        "--mc-seed", "--mc-scope", "--mc-sigma", "--noise-method",
        "--noise-seed", "--noise-duration-justification", "--data-provenance",
    )

    def test_the_withdrawn_flags_are_no_longer_accepted(self):
        for flag in self.WITHDRAWN:
            with self.assertRaises(SystemExit, msg=flag):
                cli.build_parser().parse_args(["smoke-sar-bias", flag, "value"])

    def test_notes_still_append_to_the_manifest_extensions(self):
        args = cli.build_parser().parse_args(
            ["smoke-sar-bias", "--note", "per-run note"]
        )
        merged = cli.merge_extensions(
            evidence.Extensions(notes=["manifest note"]), args
        )
        self.assertEqual(merged.notes, ["manifest note", "per-run note"])

    def test_merge_extensions_still_validates(self):
        args = cli.build_parser().parse_args(["smoke-sar-bias"])
        with self.assertRaises(evidence.EvidenceFormatError):
            cli.merge_extensions(evidence.Extensions(mc_seed="1-500"), args)


class NetlistOverrideCliTests(unittest.TestCase):
    """`--netlist` / `--netlist-provenance` (#89): reuse one manifest's
    measure/check machinery against an alternate (e.g. extracted) netlist
    fragment without editing tb.json. These checks all fire before the PDK/
    ngspice lookup, so no toolchain is needed to exercise them."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.experiment = Path(self.tmp.name) / "an-experiment"
        write_testbench(self.experiment / "testbench")
        self.alt = Path(self.tmp.name) / "alt.spice"
        self.alt.write_text("v2 out2 0 dc {vdd_val}\n")

    def _args(self, extra):
        return cli.build_parser().parse_args([str(self.experiment)] + extra)

    def test_netlist_override_requires_the_file_to_exist(self):
        args = self._args(
            ["--netlist", str(Path(self.tmp.name) / "nope.spice"),
             "--netlist-provenance", "extracted"]
        )
        self.assertEqual(cli.run(args), cli.EXIT_ENVIRONMENT)

    def test_netlist_override_without_explicit_provenance_is_rejected(self):
        """Silently leaving netlist_provenance at the manifest default
        ('schematic') while pointing --netlist at a different file would
        mislabel the record -- must be refused, not defaulted."""
        args = self._args(["--netlist", str(self.alt)])
        self.assertEqual(cli.run(args), cli.EXIT_ENVIRONMENT)

    def test_netlist_provenance_override_must_be_schematic_or_extracted(self):
        args = self._args(
            ["--netlist", str(self.alt), "--netlist-provenance", "layout"]
        )
        self.assertEqual(cli.run(args), cli.EXIT_ENVIRONMENT)


class SupersedesWithheldCliTests(unittest.TestCase):
    """`run_corners.py` must say on stderr when it withheld a `--supersedes`
    pointer, and must not change its exit code for it (#755). Driven through
    `cli.run()` with the PDK / ngspice / grid mocked out, so no toolchain is
    needed; `--no-write` keeps it out of the evidence tree entirely."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.experiment = root / "an-experiment"
        write_testbench(
            self.experiment / "testbench",
            {"name": "an-experiment", "checks": VOUT_CHECKS},
        )
        self.pdk = fake_pdk(root / "gf180mcuD")
        self.work = root / "work"

    def _run(self, statuses, extra):
        """Run the CLI over a one-point grid whose results have `statuses`."""
        args = cli.build_parser().parse_args(
            [str(self.experiment), "--no-write", "--quiet",
             "--corners", "tt", "--temps", "27", "--supply-tol", "0"] + extra
        )

        def fake_run_grid(tb, pdk, points, workdir, **kwargs):
            return [
                runner.PointResult(point=pt, status=st,
                                   measurements={"vout": 1.0} if st == "ok" else {},
                                   message="" if st == "ok" else "ngspice timed out")
                for pt, st in zip(points, statuses)
            ]

        err, out = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "find_pdk", return_value=self.pdk), \
             mock.patch.object(cli, "WORK_DIR", self.work), \
             mock.patch.object(cli, "STAGE_DIR", self.work / ".stage"), \
             mock.patch.object(runner, "ngspice_version", return_value="ngspice-46"), \
             mock.patch.object(runner, "ngspice_banner", return_value=""), \
             mock.patch.object(cli, "installer_tools", return_value={}), \
             mock.patch.object(cli.report, "klt_env_provenance",
                               return_value=(None, "unit test")), \
             mock.patch.object(runner, "run_grid", side_effect=fake_run_grid), \
             mock.patch.object(cli.toolchain_mod, "check", return_value=[]), \
             mock.patch.object(cli.batch_mod, "resolve_backend", return_value="local"), \
             contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = cli.run(args)
        return code, out.getvalue(), err.getvalue()

    def test_withheld_pointer_is_announced_on_stderr_without_changing_the_exit_code(self):
        baseline, _, _ = self._run(["error"], [])
        code, _, err = self._run(["error"], ["--supersedes", "20260917-044312-c7ff0ff"])
        self.assertEqual(code, baseline, "withholding must not change the exit code")
        self.assertIn("20260917-044312-c7ff0ff", err)
        self.assertIn("withheld", err)
        self.assertIn("no point", err)

    def test_a_measured_run_is_silent_about_withholding(self):
        _, out, err = self._run(["ok"], ["--supersedes", "20260917-044312-c7ff0ff"])
        self.assertNotIn("withheld", err)
        self.assertNotIn("withheld", out)


class InstallerProvenanceCliTests(unittest.TestCase):
    """`cli.run` collects the launcher's installer tools for the record it
    builds, beside the installer the PDK tree itself records (issue #599)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.experiment = root / "an-experiment"
        write_testbench(
            self.experiment / "testbench",
            {"name": "an-experiment", "checks": VOUT_CHECKS},
        )
        self.pdk = fake_pdk(root / "gf180mcuD")
        self.work = root / "work"
        self.built = []
        real_build = report.build_record

        def spy(**kwargs):
            record = real_build(**kwargs)
            self.built.append(record)
            return record

        def fake_run_grid(tb, pdk, points, workdir, **kwargs):
            return [
                runner.PointResult(point=pt, status="ok", measurements={"vout": 1.0})
                for pt in points
            ]

        self.spy, self.fake_run_grid = spy, fake_run_grid

    def _run(self):
        args = cli.build_parser().parse_args(
            [str(self.experiment), "--no-write", "--quiet",
             "--corners", "tt", "--temps", "27", "--supply-tol", "0"]
        )
        probe = mock.patch.object(cli, "installer_tools", return_value={"ciel": "9.9.9"})
        with mock.patch.object(cli, "find_pdk", return_value=self.pdk), \
             mock.patch.object(cli, "WORK_DIR", self.work), \
             mock.patch.object(cli, "STAGE_DIR", self.work / ".stage"), \
             probe as collect, \
             mock.patch.object(runner, "ngspice_version", return_value="ngspice-46"), \
             mock.patch.object(runner, "ngspice_banner", return_value=""), \
             mock.patch.object(cli.report, "klt_env_provenance",
                               return_value=(None, "unit test")), \
             mock.patch.object(runner, "run_grid", side_effect=self.fake_run_grid), \
             mock.patch.object(cli.toolchain_mod, "check", return_value=[]), \
             mock.patch.object(cli.batch_mod, "resolve_backend", return_value="local"), \
             mock.patch.object(cli.report, "build_record", side_effect=self.spy), \
             contextlib.redirect_stderr(io.StringIO()), \
             contextlib.redirect_stdout(io.StringIO()):
            code = cli.run(args)
        self.assertEqual(code, cli.EXIT_OK)
        collect.assert_called_once_with()
        return self.built

    def test_record_carries_the_collected_tools_beside_the_trees_own_installer(self):
        (record,) = self._run()
        self.assertEqual(record["environment"]["installer_tools"], {"ciel": "9.9.9"})
        self.assertEqual(record["environment"]["pdk"]["installer"]["kind"], "unrecorded")
        text = report.render_record(record, "an-experiment")
        self.assertIn("- `ciel` on the host PATH: `9.9.9`", text)
        self.assertIn("- PDK installer: **unrecorded**", text)


class KltEnvProvenanceTests(unittest.TestCase):
    """The one source of a record's host identity: `klt env-provenance emit`
    (issue #1252). Exercised through the injected runner; the real verb gets
    one live check below when `klt` is installed."""

    PAYLOAD = {
        "schema_version": 1,
        "host_id": "host-1f4c8a21",
        "os": {"system": "Darwin", "release": "25.6.0", "machine": "arm64"},
        "python_version": "3.12.11",
        "klt_version": "0.10.1",
        "klayout_version": "0.30.13",
        "paths": {"pdk": {"path": None, "scope": "external"}},
    }
    PDK = Path("/home/someone/.ciel/gf180mcuD")

    def _run(self, returncode=0, stdout=None):
        proc = mock.Mock(returncode=returncode,
                         stdout=json.dumps(self.PAYLOAD) if stdout is None else stdout)
        return mock.Mock(return_value=proc)

    def test_it_runs_the_verb_from_the_repo_root_with_the_pdk_path(self):
        run = self._run()
        payload, error = report.klt_env_provenance(
            "uvx --from klayout-tools==0.10.1 klt", SIM_DIR.parent, {"pdk": self.PDK},
            run=run, which=lambda name: f"/bin/{name}",
        )
        self.assertEqual((payload, error), (self.PAYLOAD, ""))
        call = run.call_args
        self.assertEqual(call.args[0], [
            "uvx", "--from", "klayout-tools==0.10.1", "klt",
            "env-provenance", "emit", "--format", "json", "--path", f"pdk={self.PDK}",
        ])
        # The repo root decides `scope`, so it is the record's own root, not cwd.
        self.assertEqual(call.kwargs["cwd"], str(SIM_DIR.parent))

    def test_no_klt_on_path_collects_nothing_and_runs_nothing(self):
        run = mock.Mock()
        self.assertEqual(
            report.klt_env_provenance("klt", SIM_DIR, run=run, which=lambda name: None),
            (None, "`klt` is not on PATH"),
        )
        run.assert_not_called()

    def test_a_refusal_or_an_old_klt_is_an_error_not_a_partial_block(self):
        for returncode in (1, 2):
            with self.subTest(returncode=returncode):
                run = self._run(returncode=returncode, stdout="")
                self.assertEqual(
                    report.klt_env_provenance("klt", SIM_DIR, run=run,
                                              which=lambda name: "/bin/klt"),
                    (None, f"`klt env-provenance emit` exited {returncode}"),
                )

    def test_output_that_is_not_the_block_is_not_adopted(self):
        for stdout in ("", "not json", '{"host_id": "host-0f0f0f0f"}',
                       json.dumps([self.PAYLOAD])):
            with self.subTest(stdout=stdout):
                run = self._run(stdout=stdout)
                self.assertEqual(
                    report.klt_env_provenance("klt", SIM_DIR, run=run,
                                              which=lambda name: "/bin/klt"),
                    (None, "`klt env-provenance emit` printed no environment-provenance "
                          "object"),
                )

    def test_a_klt_that_cannot_run_is_reported_by_exception_class_only(self):
        for exc in (OSError("exec format error"), subprocess.TimeoutExpired("klt", 60)):
            with self.subTest(exc=type(exc).__name__):
                run = mock.Mock(side_effect=exc)
                payload, error = report.klt_env_provenance(
                    "klt", SIM_DIR, run=run, which=lambda name: "/bin/klt")
                self.assertIsNone(payload)
                self.assertEqual(
                    error,
                    f"`klt env-provenance emit` did not run ({type(exc).__name__})",
                )

    @unittest.skipUnless(shutil.which("klt"), "klt not on PATH")
    def test_the_real_verb_reports_an_external_pdk_as_outside_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload, error = report.klt_env_provenance(
                "klt", SIM_DIR.parent, {"pdk": Path(tmp) / "gf180mcuD"}
            )
            self.assertEqual(error, "")
            self.assertRegex(payload["host_id"], r"^host-[0-9a-f]{8}$")
            self.assertEqual(payload["paths"]["pdk"], {"path": None, "scope": "external"})
            self.assertNotIn(tmp, json.dumps(payload))


class EnvProvenanceCliTests(unittest.TestCase):
    """`cli.run` hands the record the public block collected on the host that
    built it, and says on stderr when there is none (issue #1252)."""

    PAYLOAD = KltEnvProvenanceTests.PAYLOAD

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.experiment = root / "an-experiment"
        write_testbench(
            self.experiment / "testbench",
            {"name": "an-experiment", "checks": VOUT_CHECKS},
        )
        self.pdk = fake_pdk(root / "gf180mcuD")
        self.work = root / "work"
        self.built, self.err = [], io.StringIO()
        real_build = report.build_record

        def spy(**kwargs):
            record = real_build(**kwargs)
            self.built.append(record)
            return record

        self.spy = spy

    def _run(self, collected):
        args = cli.build_parser().parse_args(
            [str(self.experiment), "--no-write", "--quiet",
             "--corners", "tt", "--temps", "27", "--supply-tol", "0"]
        )
        with mock.patch.object(cli, "find_pdk", return_value=self.pdk), \
             mock.patch.object(cli, "WORK_DIR", self.work), \
             mock.patch.object(cli, "STAGE_DIR", self.work / ".stage"), \
             mock.patch.object(cli, "installer_tools", return_value={}), \
             mock.patch.object(cli.report, "klt_env_provenance",
                               return_value=collected) as collect, \
             mock.patch.object(runner, "ngspice_version", return_value="ngspice-46"), \
             mock.patch.object(runner, "ngspice_banner", return_value=""), \
             mock.patch.object(runner, "run_grid",
                               side_effect=lambda tb, pdk, points, workdir, **kw: [
                 runner.PointResult(point=pt, status="ok", measurements={"vout": 1.0})
                 for pt in points
             ]), \
             mock.patch.object(cli.toolchain_mod, "check", return_value=[]), \
             mock.patch.object(cli.batch_mod, "resolve_backend", return_value="local"), \
             mock.patch.object(cli.report, "build_record", side_effect=self.spy), \
             contextlib.redirect_stderr(self.err), \
             contextlib.redirect_stdout(io.StringIO()):
            code = cli.run(args)
        self.assertEqual(code, cli.EXIT_OK)
        collect.assert_called_once_with("klt", cli.REPO_ROOT, {"pdk": self.pdk.path})
        return self.built

    def test_the_record_carries_the_block_collected_on_the_launcher(self):
        (record,) = self._run((self.PAYLOAD, ""))
        env = record["environment"]
        self.assertEqual(env["env_provenance"], self.PAYLOAD)
        self.assertEqual(env["env_provenance_error"], "")
        self.assertEqual(self.err.getvalue(), "")
        text = report.render_record(record, "an-experiment")
        self.assertIn("- host id: `host-1f4c8a21` (Darwin arm64, release 25.6.0)", text)
        self.assertIn("install location `<outside repo>`", text)

    def test_an_uncollected_block_is_announced_and_recorded_as_absent(self):
        (record,) = self._run((None, "`klt env-provenance emit` exited 2"))
        env = record["environment"]
        self.assertIsNone(env["env_provenance"])
        self.assertEqual(env["env_provenance_error"], "`klt env-provenance emit` exited 2")
        self.assertIn(
            "note: environment provenance not collected (`klt env-provenance emit` exited 2)",
            self.err.getvalue(),
        )
        text = report.render_record(record, "an-experiment")
        self.assertIn("- host id: not collected (`klt env-provenance emit` exited 2)", text)


if __name__ == "__main__":
    unittest.main()
