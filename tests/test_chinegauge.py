"""Test suite for ChineGauge.

Plain stdlib unittest so it runs with `python3 -m pytest`, `python3 -m unittest`
or `python3 chinegauge.py --self-test`; no third-party test dependency.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chinegauge  # noqa: E402  (path set up above)


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in-process; returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = chinegauge.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TempProjectCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.dir = self._temp.name
        self.path = os.path.join(self.dir, "hull.json")

    def make_project(self, angle: str = "32", planks: str = "7") -> None:
        code, _, err = run_cli("new", self.path, "--name", "Test skiff")
        self.assertEqual(code, 0, err)
        code, _, err = run_cli(
            "--project", self.path, "hull",
            "--beam", "4500", "--angle", angle, "--planks", planks, "--save",
        )
        self.assertEqual(code, 0, err)

    def read_project(self) -> dict:
        with open(self.path, encoding="utf-8") as handle:
            return json.load(handle)


class TestBootstrap(TempProjectCase):
    def test_new_writes_project_and_prints_summary(self) -> None:
        code, out, err = run_cli("new", self.path, "--name", "Osprey 4.2")
        self.assertEqual(code, 0, err)
        self.assertIn(os.path.basename(self.path), err)
        self.assertIn('hull "Osprey 4.2"', err)
        self.assertIn("offcuts 0", err)
        self.assertIn("Created project", out)
        self.assertEqual(self.read_project()["hull"]["name"], "Osprey 4.2")

    def test_new_refuses_to_clobber_existing_file(self) -> None:
        run_cli("new", self.path, "--name", "Test skiff")
        before = self.read_project()
        code, _, err = run_cli("new", self.path, "--name", "Other")
        self.assertNotEqual(code, 0)
        self.assertIn("already exists", err)
        self.assertEqual(self.read_project(), before)

    def test_summary_prints_before_subcommand_output(self) -> None:
        self.make_project()
        code, out, err = run_cli("--project", self.path, "state")
        self.assertEqual(code, 0, err)
        self.assertIn(self.path, err)
        self.assertIn("planks 7", err)
        self.assertIn("offcuts 0", err)
        self.assertIn("Hull:         Test skiff", out)

    def test_session_only_summary_and_what_if(self) -> None:
        code, out, err = run_cli("--beam", "4500", "--angle", "32", "--planks", "5", "bevels")
        self.assertEqual(code, 0, err)
        self.assertIn("session-only", err)
        self.assertIn("planks 5", err)
        self.assertIn("Edge Bevel", out)
        self.assertFalse(os.path.exists(self.path))

    def test_missing_project_names_the_path(self) -> None:
        code, _, err = run_cli("--project", self.path, "bevels")
        self.assertNotEqual(code, 0)
        self.assertIn(self.path, err)

    def test_corrupt_project_is_reported_and_left_alone(self) -> None:
        payload = "{ this is not json"
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(payload)
        code, _, err = run_cli("--project", self.path, "bevels")
        self.assertNotEqual(code, 0)
        self.assertIn(self.path, err)
        self.assertIn("not valid JSON", err)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), payload)

    def test_unreadable_project_shape_is_reported(self) -> None:
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"schema_version": 1, "hull": {"name": "Broken", "beam_mm": -5}}, handle)
        code, _, err = run_cli("--project", self.path, "bevels")
        self.assertNotEqual(code, 0)
        self.assertIn("beam_mm", err)

    def test_save_from_session_only_creates_the_file(self) -> None:
        code, out, err = run_cli(
            "--beam", "4200", "--angle", "28", "--planks", "6",
            "--name", "Garage skiff", "--to", self.path, "save",
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Saved", out)
        self.assertTrue(os.path.exists(self.path))
        saved = self.read_project()
        self.assertEqual(saved["hull"]["name"], "Garage skiff")
        self.assertEqual(saved["hull"]["plank_count"], 6)
        code, _, err = run_cli("--project", self.path, "state")
        self.assertEqual(code, 0, err)
        self.assertIn("planks 6", err)


class TestHullGeometry(TempProjectCase):
    def test_hull_stores_geometry_and_state_reads_it_back(self) -> None:
        self.make_project()
        code, out, err = run_cli("--project", self.path, "state")
        self.assertEqual(code, 0, err)
        self.assertIn("Beam:         4500.0 mm", out)
        self.assertIn("Chine angle:  32.0 deg", out)
        self.assertIn("Plank count:  7", out)
        self.assertIn("Derived rows: 7", out)
        self.assertIn("Overrides:    0", out)

    def test_state_without_geometry_invites_the_hull_command(self) -> None:
        run_cli("new", self.path, "--name", "Bare hull")
        code, out, err = run_cli("--project", self.path, "state")
        self.assertEqual(code, 0, err)
        self.assertIn("No hull geometry has been entered yet", out)
        self.assertIn("hull --beam", out)
        self.assertIn("--angle", out)
        self.assertIn("--planks", out)

    def test_per_field_validation(self) -> None:
        self.make_project()
        cases = [
            ("--beam", "abc"),
            ("--beam", "0"),
            ("--beam", "-100"),
            ("--angle", "95"),
            ("--angle", "89.5"),
            ("--angle", "90"),
            ("--angle", "abc"),
            ("--planks", "0"),
            ("--planks", "2.5"),
            ("--planks", "abc"),
        ]
        for flag, value in cases:
            with self.subTest(flag=flag, value=value):
                code, _, err = run_cli("--project", self.path, "hull", flag, value)
                self.assertNotEqual(code, 0)
                self.assertIn(flag, err)
        # nothing leaked into the stored project
        hull = self.read_project()["hull"]
        self.assertEqual(hull["beam_mm"], 4500.0)
        self.assertEqual(hull["chine_angle_deg"], 32.0)
        self.assertEqual(hull["plank_count"], 7)

    def test_chine_angle_accepts_zero_through_eighty_nine(self) -> None:
        self.make_project()
        for accepted in ("0", "89", "45.5"):
            with self.subTest(angle=accepted):
                code, _, err = run_cli("--project", self.path, "hull", "--angle", accepted, "--save")
                self.assertEqual(code, 0, err)
                self.assertEqual(self.read_project()["hull"]["chine_angle_deg"], float(accepted))
        code, _, err = run_cli("--project", self.path, "hull", "--angle", "89.5")
        self.assertNotEqual(code, 0)
        self.assertIn("between 0 and 89 degrees", err)
        self.assertEqual(self.read_project()["hull"]["chine_angle_deg"], 45.5)

    def test_hull_without_flags_is_a_usage_error(self) -> None:
        self.make_project()
        code, _, err = run_cli("--project", self.path, "hull")
        self.assertNotEqual(code, 0)
        self.assertIn("at least one of", err)


class TestBevelTable(TempProjectCase):
    def test_table_has_one_row_per_plank_and_all_columns(self) -> None:
        self.make_project()
        code, out, err = run_cli("--project", self.path, "bevels")
        self.assertEqual(code, 0, err)
        self.assertIn('Hull "Test skiff" - bevel table for 7 planks', out)
        for column in chinegauge.COLUMNS:
            self.assertIn(column, out)
        payload = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        self.assertEqual(len(payload["rows"]), 7)
        for row in payload["rows"]:
            self.assertIsNone(row["override_deg"])
            self.assertIsNone(row["delta_deg"])
            self.assertFalse(row["is_overridden"])
        self.assertNotRegex(out, r"(?m)^\s+\d+\*")

    def test_derived_bevels_are_stable_for_a_known_hull(self) -> None:
        self.make_project()
        payload = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        self.assertEqual(
            [round(row["edge_bevel_deg"], 1) for row in payload["rows"]],
            [16.0, 4.7, 4.5, 4.4, 4.5, 4.7, 16.0],
        )
        self.assertEqual(
            [round(row["facet_angle_deg"], 1) for row in payload["rows"]],
            [27.1, 17.7, 8.7, 0.0, 8.7, 17.7, 27.1],
        )
        self.assertEqual(
            [round(row["plank_width_mm"], 1) for row in payload["rows"]],
            [642.9] * 7,
        )

    def test_plank_widths_sum_to_the_beam(self) -> None:
        self.make_project()
        payload = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        total = sum(row["plank_width_mm"] for row in payload["rows"])
        self.assertAlmostEqual(total, 4500.0, delta=1.0)

    def test_bevels_scale_with_beam_but_turn_with_angle(self) -> None:
        self.make_project(angle="32")
        shallow = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        run_cli("--project", self.path, "hull", "--beam", "6000", "--save")
        wider = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        self.assertEqual(
            [row["edge_bevel_deg"] for row in shallow["rows"]],
            [row["edge_bevel_deg"] for row in wider["rows"]],
        )
        self.assertAlmostEqual(
            sum(row["plank_width_mm"] for row in wider["rows"]), 6000.0, delta=1.0
        )
        run_cli("--project", self.path, "hull", "--angle", "45", "--save")
        steep = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        self.assertNotEqual(
            [row["edge_bevel_deg"] for row in shallow["rows"]],
            [row["edge_bevel_deg"] for row in steep["rows"]],
        )

    def test_empty_geometry_prints_a_message_not_a_table(self) -> None:
        run_cli("new", self.path, "--name", "Bare hull")
        code, out, err = run_cli("--project", self.path, "bevels")
        self.assertEqual(code, 0, err)
        self.assertIn("No hull geometry yet", out)
        self.assertIn("hull --beam", out)
        self.assertNotIn("Station Start", out)


class TestOverrides(TempProjectCase):
    def test_bevel_set_marks_the_row_and_shows_delta(self) -> None:
        self.make_project()
        code, out, err = run_cli("--project", self.path, "bevel-set", "3", "41.5", "--save")
        self.assertEqual(code, 0, err)
        self.assertIn("3*", out)
        self.assertIn("41.5", out)
        self.assertIn("Edge Bevel", out)
        row = self.read_project()["hull"]["overrides"]["3"]
        self.assertEqual(row, 41.5)
        payload = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])
        plank_three = payload["rows"][2]
        self.assertTrue(plank_three["is_overridden"])
        self.assertAlmostEqual(
            plank_three["delta_deg"],
            round(41.5 - plank_three["edge_bevel_deg"], 3),
            places=2,
        )

    def test_bevel_clear_removes_the_override(self) -> None:
        self.make_project()
        run_cli("--project", self.path, "bevel-set", "3", "41.5", "--save")
        code, out, err = run_cli("--project", self.path, "bevel-clear", "3", "--save")
        self.assertEqual(code, 0, err)
        self.assertIn("Override cleared on plank 3", out)
        self.assertNotRegex(out, r"(?m)^\s+3\*")
        self.assertEqual(self.read_project()["hull"]["overrides"], {})

    def test_invalid_plank_and_angle_are_rejected(self) -> None:
        self.make_project()
        for argv in (("bevel-set", "9", "40"), ("bevel-set", "3", "abc"), ("bevel-set", "0", "40")):
            with self.subTest(argv=argv):
                code, _, err = run_cli("--project", self.path, *argv)
                self.assertNotEqual(code, 0)
                self.assertTrue(err.strip())
        self.assertEqual(self.read_project()["hull"]["overrides"], {})

    def test_clearing_a_plank_without_an_override_says_so(self) -> None:
        self.make_project()
        code, _, err = run_cli("--project", self.path, "bevel-clear", "4")
        self.assertNotEqual(code, 0)
        self.assertIn("no override", err)

    def test_override_needs_geometry_first(self) -> None:
        run_cli("new", self.path, "--name", "Bare hull")
        code, _, err = run_cli("--project", self.path, "bevel-set", "3", "41.5")
        self.assertNotEqual(code, 0)
        self.assertIn("no hull geometry yet", err)


class TestRecompute(TempProjectCase):
    def test_angle_edit_keeps_override_and_warns(self) -> None:
        self.make_project(angle="32")
        run_cli("--project", self.path, "bevel-set", "3", "41.5", "--save")
        before = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])["rows"][2]
        code, out, err = run_cli("--project", self.path, "hull", "--angle", "45", "--save")
        self.assertEqual(code, 0, err)
        self.assertIn("plank 3 derived bevel moved", err)
        self.assertIn(chinegauge.fmt_deg(before["edge_bevel_deg"]), err)
        self.assertEqual(self.read_project()["hull"]["overrides"]["3"], 41.5)
        after = json.loads(run_cli("--project", self.path, "bevels", "--json")[1])["rows"][2]
        self.assertEqual(after["override_deg"], 41.5)
        self.assertAlmostEqual(after["delta_deg"], round(41.5 - after["edge_bevel_deg"], 3), places=2)
        self.assertNotEqual(after["edge_bevel_deg"], before["edge_bevel_deg"])

    def test_edit_that_leaves_derived_unchanged_does_not_warn(self) -> None:
        self.make_project(angle="32")
        run_cli("--project", self.path, "bevel-set", "3", "41.5", "--save")
        # beam is a pure scale factor, so the derived angles do not move
        code, _, err = run_cli("--project", self.path, "hull", "--beam", "5000", "--save")
        self.assertEqual(code, 0, err)
        self.assertNotIn("derived bevel moved", err)
        self.assertEqual(self.read_project()["hull"]["beam_mm"], 5000.0)
        self.assertEqual(self.read_project()["hull"]["overrides"]["3"], 41.5)

    def test_override_outside_new_plank_count_is_reported(self) -> None:
        self.make_project(planks="7")
        run_cli("--project", self.path, "bevel-set", "7", "20", "--save")
        code, _, err = run_cli("--project", self.path, "hull", "--planks", "3", "--save")
        self.assertEqual(code, 0, err)
        self.assertIn("outside 1..3", err)
        self.assertEqual(self.read_project()["hull"]["overrides"]["7"], 20.0)


class TestOffcuts(TempProjectCase):
    def test_empty_tally_invites_offcut_add(self) -> None:
        self.make_project()
        code, out, err = run_cli("--project", self.path, "offcuts")
        self.assertEqual(code, 0, err)
        self.assertIn("No offcuts yet", out)
        self.assertIn("offcut-add", out)

    def test_add_list_and_total(self) -> None:
        self.make_project()
        run_cli("--project", self.path, "offcut-add", "1200", "150", "--save")
        run_cli("--project", self.path, "offcut-add", "800", "95", "--save")
        code, out, err = run_cli("--project", self.path, "offcuts")
        self.assertEqual(code, 0, err)
        self.assertIn("1200.0", out)
        self.assertIn("800.0", out)
        self.assertIn("150.0", out)
        self.assertIn("95.0", out)
        self.assertIn("Total: 2 board(s)", out)
        self.assertIn("245.0 mm of width", out)
        payload = json.loads(run_cli("--project", self.path, "offcuts", "--json")[1])
        self.assertEqual(payload["total_count"], 2)
        self.assertEqual(payload["total_width_mm"], 245.0)

    def test_remove_drops_one_and_summary_follows(self) -> None:
        self.make_project()
        run_cli("--project", self.path, "offcut-add", "1200", "150", "--save")
        run_cli("--project", self.path, "offcut-add", "800", "95", "--save")
        code, out, err = run_cli("--project", self.path, "offcut-remove", "1", "--save")
        self.assertEqual(code, 0, err)
        self.assertIn("Total: 1 board(s)", out)
        self.assertIn("95.0 mm of width", out)
        code, _, err = run_cli("--project", self.path, "state")
        self.assertIn("offcuts 1", err)

    def test_invalid_dimensions_and_indices_are_rejected(self) -> None:
        self.make_project()
        for argv in (("offcut-add", "-5", "100"), ("offcut-add", "abc", "100"), ("offcut-add", "0", "10")):
            with self.subTest(argv=argv):
                code, _, err = run_cli("--project", self.path, *argv)
                self.assertNotEqual(code, 0)
                self.assertTrue(err.strip())
        code, _, err = run_cli("--project", self.path, "offcut-remove", "99")
        self.assertNotEqual(code, 0)
        self.assertIn("out of range", err)


class TestExports(TempProjectCase):
    def test_export_csv_has_override_and_delta(self) -> None:
        self.make_project()
        run_cli("--project", self.path, "bevel-set", "2", "12.5", "--save")
        target = os.path.join(self.dir, "out.csv")
        code, out, err = run_cli("--project", self.path, "export-csv", target)
        self.assertEqual(code, 0, err)
        self.assertIn(target, out)
        self.assertIn("7 rows", out)
        with open(target, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertIn("Override", lines[0])
        self.assertIn("Delta", lines[0])
        self.assertIn("12.5", "\n".join(lines))

    def test_export_refuses_to_overwrite_without_force(self) -> None:
        self.make_project()
        target = os.path.join(self.dir, "out.csv")
        run_cli("--project", self.path, "export-csv", target)
        with open(target, encoding="utf-8") as handle:
            before = handle.read()
        code, _, err = run_cli("--project", self.path, "export-csv", target)
        self.assertNotEqual(code, 0)
        self.assertIn("--force", err)
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), before)
        code, _, err = run_cli("--project", self.path, "export-csv", target, "--force")
        self.assertEqual(code, 0, err)

    def test_export_txt_matches_terminal_columns(self) -> None:
        self.make_project()
        run_cli("--project", self.path, "bevel-set", "4", "6.5", "--save")
        target = os.path.join(self.dir, "out.txt")
        code, out, err = run_cli("--project", self.path, "export-txt", target)
        self.assertEqual(code, 0, err)
        with open(target, encoding="utf-8") as handle:
            content = handle.read()
        for column in chinegauge.COLUMNS:
            self.assertIn(column, content)
        self.assertIn("4*", content)

    def test_export_needs_geometry(self) -> None:
        run_cli("new", self.path, "--name", "Bare hull")
        code, _, err = run_cli("--project", self.path, "export-csv", os.path.join(self.dir, "x.csv"))
        self.assertNotEqual(code, 0)
        self.assertIn("no hull geometry yet", err)


class TestPersistence(TempProjectCase):
    def test_save_is_atomic_and_leaves_valid_json(self) -> None:
        self.make_project()
        before = self.read_project()
        code, out, err = run_cli("--project", self.path, "offcut-add", "700", "80", "--save")
        self.assertEqual(code, 0, err)
        after = self.read_project()
        self.assertEqual(len(after["offcuts"]), len(before["offcuts"]) + 1)
        leftovers = [name for name in os.listdir(self.dir) if name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_failed_save_leaves_the_original_file_untouched(self) -> None:
        self.make_project()
        before = self.read_project()
        blocked = os.path.join(self.dir, "no-such-dir", "wrong.json")
        os.makedirs(os.path.dirname(blocked))
        os.rmdir(os.path.dirname(blocked))
        with open(os.path.join(self.dir, "no-such-dir"), "w", encoding="utf-8") as handle:
            handle.write("not a directory")
        code, _, err = run_cli("--project", self.path, "offcut-add", "700", "80", "save", "--to", blocked)
        self.assertNotEqual(code, 0)
        self.assertTrue(err.strip())
        self.assertEqual(self.read_project(), before)

    def test_example_project_prints_a_full_table_with_overrides(self) -> None:
        example = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "example_project.json")
        code, out, err = run_cli("--project", example, "bevels")
        self.assertEqual(code, 0, err)
        self.assertIn('Hull "Osprey 4.2"', out)
        self.assertIn("3*", out)
        self.assertIn("41.5", out)
        code, out, err = run_cli("--project", example, "offcuts")
        self.assertEqual(code, 0, err)
        self.assertIn("Total: 4 board(s)", out)
        self.assertIn("540.0 mm of width", out)

    def test_example_project_file_is_unchanged_by_reads(self) -> None:
        example = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "example_project.json")
        with open(example, "rb") as handle:
            before = handle.read()
        run_cli("--project", example, "bevels")
        run_cli("--project", example, "state")
        with open(example, "rb") as handle:
            self.assertEqual(handle.read(), before)


class TestSelfTestAndHelp(unittest.TestCase):
    def test_self_test_exits_zero(self) -> None:
        code, _, err = run_cli("--self-test")
        self.assertEqual(code, 0, err)

    def test_help_lists_every_command(self) -> None:
        code, out, _ = run_cli("--help")
        self.assertEqual(code, 0)
        for command in chinegauge.HANDLERS:
            self.assertIn(command, out)

    def test_bare_invocation_prints_help(self) -> None:
        code, out, err = run_cli()
        self.assertEqual(code, 0)
        self.assertIn("usage: chinegauge.py", out)
        self.assertIn("session-only", err)

    def test_version(self) -> None:
        code, out, _ = run_cli("--version")
        self.assertEqual(code, 0)
        self.assertIn(chinegauge.VERSION, out)


if __name__ == "__main__":
    unittest.main()
