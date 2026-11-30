#!/usr/bin/env python3
"""ChineGauge - chine-angle bevel tables and offcut board tallies for small boat builders.

Every dimension is millimetres, every angle is degrees. Standard library only,
single file, no network access. State lives in one human-readable JSON project
file (or in memory only for a session-only what-if run).

Computed bevels are workshop aids, not a structural or seaworthiness sign-off.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import json
import math
import os
import sys
import tempfile
import unittest
from dataclasses import dataclass, field
from typing import Any, Sequence

VERSION = "1.0.0"
SCHEMA_VERSION = 1
PROGRAM = "chinegauge.py"
MAX_PLANKS = 60
MAX_ANGLE = 89.0

# ---------------------------------------------------------------------------
# Design tokens.
#
# Committed direction: calm-precise, terminal dark, monospace, compact density,
# aligned columns, box-drawing rules, exactly one accent used for primary
# status. oklch(0.58 0.12 52) == #b1632f; ANSI truecolour takes the hex form
# because terminals cannot parse oklch().
# ---------------------------------------------------------------------------
THEME = {
    "accent_hex": "#b1632f",
    "accent": "\x1b[38;2;177;99;47m",
    "dim": "\x1b[38;2;138;134;128m",
    "reset": "\x1b[0m",
}

_COLOR = False
_BULLET = "\u00b7"
_RULE = "\u2500"

COLUMNS = (
    "Plank #",
    "Station Start",
    "Station End",
    "Plank Width",
    "Facet Angle",
    "Edge Bevel",
    "Override",
    "Delta",
)

UNITS_NOTE = "all dimensions mm, all angles degrees"


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def _can_encode(text: str, stream: Any) -> bool:
    encoding = getattr(stream, "encoding", None) or "ascii"
    try:
        text.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def configure_output(no_color: bool) -> None:
    """Pick colour/box-drawing based on the real streams; never crash on ascii."""
    global _COLOR, _BULLET, _RULE
    _COLOR = bool(sys.stdout.isatty()) and not no_color and not os.environ.get("NO_COLOR")
    if not (_can_encode("\u2500\u00b7", sys.stdout) and _can_encode("\u2500\u00b7", sys.stderr)):
        _BULLET = "-"
        _RULE = "-"


def style(text: str, code: str) -> str:
    return f"{code}{text}{THEME['reset']}" if _COLOR else text


def accent(text: str) -> str:
    return style(text, THEME["accent"])


def dim(text: str) -> str:
    return style(text, THEME["dim"])


def fmt_mm(value: float) -> str:
    return f"{value:.1f}"


def fmt_deg(value: float) -> str:
    return f"{value:.1f}"


def fmt_signed(value: float) -> str:
    return f"{value:+.1f}"


def plural(count: int, singular: str) -> str:
    return f"{count} {singular}" if count == 1 else f"{count} {singular}s"


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class ChineGaugeError(Exception):
    """A user-facing failure: printed to stderr, process exits non-zero."""

    def __init__(self, message: str, hint: str | None = None, code: int = 1) -> None:
        super().__init__(message)
        self.hint = hint
        self.code = code


class UsageError(ChineGaugeError):
    """Bad command-line input (exit code 2, matching argparse)."""

    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message, hint=hint, code=2)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
@dataclass
class Offcut:
    length_mm: float
    width_mm: float
    added_run: int


@dataclass
class Hull:
    name: str = "Untitled hull"
    beam_mm: float | None = None
    chine_angle_deg: float | None = None
    plank_count: int | None = None
    overrides: dict[int, float] = field(default_factory=dict)

    @property
    def has_geometry(self) -> bool:
        return (
            self.beam_mm is not None
            and self.chine_angle_deg is not None
            and self.plank_count is not None
        )


@dataclass
class Project:
    hull: Hull = field(default_factory=Hull)
    offcuts: list[Offcut] = field(default_factory=list)
    run_counter: int = 0


@dataclass(frozen=True)
class BevelRow:
    plank_no: int
    station_start_mm: float
    station_end_mm: float
    plank_width_mm: float
    facet_angle_deg: float
    edge_bevel_deg: float
    override_deg: float | None
    delta_deg: float | None
    is_overridden: bool


@dataclass
class Session:
    project: Project
    path: str | None
    save_path: str | None
    run_no: int


# ---------------------------------------------------------------------------
# Project file (de)serialisation - atomic writes, never a truncated file
# ---------------------------------------------------------------------------
def project_to_dict(project: Project) -> dict[str, Any]:
    hull = project.hull
    return {
        "schema_version": SCHEMA_VERSION,
        "run_counter": project.run_counter,
        "hull": {
            "name": hull.name,
            "beam_mm": hull.beam_mm,
            "chine_angle_deg": hull.chine_angle_deg,
            "plank_count": hull.plank_count,
            "overrides": {str(key): value for key, value in sorted(hull.overrides.items())},
        },
        "offcuts": [
            {"length_mm": offcut.length_mm, "width_mm": offcut.width_mm, "added_run": offcut.added_run}
            for offcut in project.offcuts
        ],
    }


def _optional_number(value: Any, field_name: str, where: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ChineGaugeError(f"{where} has a non-numeric {field_name}: {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ChineGaugeError(f"{where} has a non-finite {field_name}: {value!r}")
    return number


def project_from_dict(data: Any, path: str) -> Project:
    where = f"project file {path!r}"
    if not isinstance(data, dict):
        raise ChineGaugeError(f"{where} is not a JSON object", hint="the file has been left untouched")

    schema = data.get("schema_version", SCHEMA_VERSION)
    if isinstance(schema, bool) or not isinstance(schema, int) or schema != SCHEMA_VERSION:
        raise ChineGaugeError(
            f"{where} declares unsupported schema_version {schema!r}",
            hint=f"this build reads schema_version {SCHEMA_VERSION}",
        )

    hull_raw = data.get("hull", {})
    if not isinstance(hull_raw, dict):
        raise ChineGaugeError(f"{where} has a non-object 'hull' entry")

    name = hull_raw.get("name", "Untitled hull")
    if not isinstance(name, str) or not name.strip():
        raise ChineGaugeError(f"{where} has an empty or non-text hull name")

    beam = _optional_number(hull_raw.get("beam_mm"), "hull.beam_mm", where)
    if beam is not None and beam <= 0:
        raise ChineGaugeError(f"{where} has hull.beam_mm {beam:.1f}, which must be greater than 0")

    angle = _optional_number(hull_raw.get("chine_angle_deg"), "hull.chine_angle_deg", where)
    if angle is not None and not (0 <= angle <= MAX_ANGLE):
        raise ChineGaugeError(
            f"{where} has hull.chine_angle_deg {angle:.1f}, which must be between 0 and "
            f"{MAX_ANGLE:.0f} degrees"
        )

    planks_raw = hull_raw.get("plank_count")
    planks: int | None
    if planks_raw is None:
        planks = None
    elif isinstance(planks_raw, bool) or not isinstance(planks_raw, int):
        raise ChineGaugeError(f"{where} has a non-integer hull.plank_count: {planks_raw!r}")
    elif not 1 <= planks_raw <= MAX_PLANKS:
        raise ChineGaugeError(
            f"{where} has hull.plank_count {planks_raw}, which must be between 1 and {MAX_PLANKS}"
        )
    else:
        planks = planks_raw

    overrides_raw = hull_raw.get("overrides", {})
    if not isinstance(overrides_raw, dict):
        raise ChineGaugeError(f"{where} has a non-object 'hull.overrides' entry")
    overrides: dict[int, float] = {}
    for key, value in overrides_raw.items():
        try:
            plank_no = int(str(key))
        except (TypeError, ValueError):
            raise ChineGaugeError(f"{where} has a non-numeric override key {key!r}")
        number = _optional_number(value, f"hull.overrides[{key}]", where)
        if number is None:
            raise ChineGaugeError(f"{where} has a null override for plank {plank_no}")
        overrides[plank_no] = number

    offcuts_raw = data.get("offcuts", [])
    if not isinstance(offcuts_raw, list):
        raise ChineGaugeError(f"{where} has a non-list 'offcuts' entry")
    offcuts: list[Offcut] = []
    for index, entry in enumerate(offcuts_raw, start=1):
        if not isinstance(entry, dict):
            raise ChineGaugeError(f"{where} has a non-object offcut at index {index}")
        length = _optional_number(entry.get("length_mm"), f"offcuts[{index}].length_mm", where)
        width = _optional_number(entry.get("width_mm"), f"offcuts[{index}].width_mm", where)
        if length is None or width is None:
            raise ChineGaugeError(f"{where} has an offcut at index {index} with a missing dimension")
        if length <= 0 or width <= 0:
            raise ChineGaugeError(f"{where} has an offcut at index {index} with a non-positive dimension")
        run_raw = entry.get("added_run", 0)
        if isinstance(run_raw, bool) or not isinstance(run_raw, int):
            raise ChineGaugeError(f"{where} has a non-integer added_run for offcut {index}")
        offcuts.append(Offcut(length_mm=length, width_mm=width, added_run=run_raw))

    run_counter = data.get("run_counter", 0)
    if isinstance(run_counter, bool) or not isinstance(run_counter, int) or run_counter < 0:
        raise ChineGaugeError(f"{where} has an invalid run_counter: {run_counter!r}")

    return Project(
        hull=Hull(
            name=name,
            beam_mm=beam,
            chine_angle_deg=angle,
            plank_count=planks,
            overrides=overrides,
        ),
        offcuts=offcuts,
        run_counter=run_counter,
    )


def load_project(path: str) -> Project:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise ChineGaugeError(
            f"no project file at {path!r}",
            hint=f'create one with: {PROGRAM} new {path} --name "<hull name>"',
        )
    except OSError as exc:
        raise ChineGaugeError(f"cannot read project file {path!r}: {exc.strerror or exc}")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ChineGaugeError(
            f"project file {path!r} is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}",
            hint="the file has been left untouched; fix it or point --project somewhere else",
        )
    return project_from_dict(data, path)


def write_project(project: Project, path: str, *, force: bool = False) -> None:
    """Serialise fully, write a temp file next to the target, then os.replace."""
    payload = json.dumps(project_to_dict(project), indent=2) + "\n"
    if not force and os.path.exists(path):
        raise ChineGaugeError(f"{path!r} already exists", hint="pass --force to overwrite it")

    directory = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as exc:
        raise ChineGaugeError(f"cannot create directory for {path!r}: {exc.strerror or exc}")

    try:
        handle_fd, temp_path = tempfile.mkstemp(dir=directory, prefix=".chinegauge-", suffix=".tmp")
    except OSError as exc:
        raise ChineGaugeError(f"cannot write {path!r}: {exc.strerror or exc}")

    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.unlink(temp_path)
        raise ChineGaugeError(f"cannot write {path!r}: {exc.strerror or exc}")


def write_text_file(path: str, lines: Sequence[str], *, force: bool = False) -> None:
    """Same atomic discipline for exports: refuse overwrite unless forced."""
    if not force and os.path.exists(path):
        raise ChineGaugeError(
            f"{path!r} already exists",
            hint="pass --force to overwrite it",
        )
    payload = "".join(line + "\n" for line in lines)
    directory = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(directory, exist_ok=True)
        handle_fd, temp_path = tempfile.mkstemp(dir=directory, prefix=".chinegauge-", suffix=".tmp")
    except OSError as exc:
        raise ChineGaugeError(f"cannot write {path!r}: {exc.strerror or exc}")

    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.unlink(temp_path)
        raise ChineGaugeError(f"cannot write {path!r}: {exc.strerror or exc}")


# ---------------------------------------------------------------------------
# Derived bevel geometry
#
# The section is modelled as one fair circular arc from port chine to starboard
# chine, straight through the keel. The radius is fixed so the tangent at each
# chine makes the chine angle with the horizontal: R = (beam / 2) / sin(angle).
# The beam is split into `plank_count` equal horizontal strakes, so the Plank
# Width column always sums back to the beam. Each strake's Facet Angle is the
# chord angle over its span. Edge Bevel is the bevel cut on the strake's
# outboard edge: half of the dihedral turn at that joint, with the two
# outermost strakes taking half the chine angle itself.
# ---------------------------------------------------------------------------
def _profile_height(x: float, radius: float) -> float:
    """Height above the keel plane at breadth x (numerically stable form)."""
    root = math.sqrt(max(0.0, radius * radius - x * x))
    return (x * x) / (radius + root)


def derive_rows(hull: Hull) -> list[BevelRow]:
    if not hull.has_geometry:
        raise ChineGaugeError(
            "no hull geometry yet - nothing to compute",
            hint=hull_command_hint(None, hull),
        )
    beam = float(hull.beam_mm)  # type: ignore[arg-type]
    angle = float(hull.chine_angle_deg)  # type: ignore[arg-type]
    count = int(hull.plank_count)  # type: ignore[arg-type]

    width = beam / count
    stations = [-beam / 2 + index * width for index in range(count + 1)]
    sin_angle = math.sin(math.radians(angle))
    if sin_angle <= 1e-12:
        heights = [0.0 for _ in stations]
    else:
        radius = (beam / 2) / sin_angle
        heights = [_profile_height(x, radius) for x in stations]

    facet_angles = [
        abs(math.degrees(math.atan2(heights[index + 1] - heights[index], width)))
        for index in range(count)
    ]

    rows: list[BevelRow] = []
    for index in range(count):
        turns: list[float] = []
        if index > 0:
            turns.append(abs(facet_angles[index] - facet_angles[index - 1]))
        if index < count - 1:
            turns.append(abs(facet_angles[index + 1] - facet_angles[index]))
        is_outermost = index == 0 or index == count - 1
        bevel = angle / 2 if is_outermost or not turns else max(turns) / 2
        plank_no = index + 1
        override = hull.overrides.get(plank_no)
        rows.append(
            BevelRow(
                plank_no=plank_no,
                station_start_mm=stations[index],
                station_end_mm=stations[index + 1],
                plank_width_mm=width,
                facet_angle_deg=facet_angles[index],
                edge_bevel_deg=bevel,
                override_deg=override,
                delta_deg=None if override is None else override - bevel,
                is_overridden=override is not None,
            )
        )
    return rows


def changed_derived_warnings(
    before: Sequence[BevelRow],
    after: Sequence[BevelRow],
    overrides: dict[int, float],
    plank_count: int | None,
) -> list[str]:
    old = {row.plank_no: row.edge_bevel_deg for row in before}
    new = {row.plank_no: row.edge_bevel_deg for row in after}
    warnings: list[str] = []
    for plank_no in sorted(overrides):
        override = overrides[plank_no]
        if plank_no not in new:
            warnings.append(
                f"warning: plank {plank_no} override {fmt_deg(override)} deg kept, but plank "
                f"{plank_no} is outside 1..{plank_count or 0} and is ignored for now"
            )
            continue
        previous = old.get(plank_no)
        if previous is None:
            continue
        if round(previous, 1) != round(new[plank_no], 1):
            warnings.append(
                f"warning: plank {plank_no} derived bevel moved {fmt_deg(previous)} -> "
                f"{fmt_deg(new[plank_no])} deg (override {fmt_deg(override)} deg kept)"
            )
    return warnings


# ---------------------------------------------------------------------------
# Input validation (one message per field, naming the field and its range)
# ---------------------------------------------------------------------------
def parse_hull_name(raw: str) -> str:
    name = raw.strip()
    if not name:
        raise UsageError("--name must not be empty", hint='example: --name "Osprey 4.2"')
    return name


def parse_beam(raw: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise UsageError(f"--beam must be a number in millimetres (got {raw!r})", hint="example: --beam 4500")
    if not math.isfinite(value):
        raise UsageError(f"--beam must be a finite number of millimetres (got {raw!r})")
    if value <= 0:
        raise UsageError(f"--beam must be greater than 0 mm (got {fmt_mm(value)})")
    return value


def parse_angle(raw: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise UsageError(f"--angle must be a number of degrees (got {raw!r})", hint="example: --angle 32")
    if not math.isfinite(value):
        raise UsageError(f"--angle must be a finite number of degrees (got {raw!r})")
    if not 0 <= value <= MAX_ANGLE:
        raise UsageError(f"--angle must be between 0 and {MAX_ANGLE:.0f} degrees (got {raw!r})")
    return value


def parse_plank_count(raw: str) -> int:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise UsageError(
            f"--planks must be a whole number of planks (got {raw!r})",
            hint=f"example: --planks 7  (1 to {MAX_PLANKS})",
        )
    if not math.isfinite(value) or not float(value).is_integer():
        raise UsageError(f"--planks must be a whole number of planks (got {raw!r})")
    count = int(value)
    if not 1 <= count <= MAX_PLANKS:
        raise UsageError(f"--planks must be between 1 and {MAX_PLANKS} (got {count})")
    return count


def parse_bevel_angle(raw: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise UsageError(
            f"<degrees> must be a number of degrees (got {raw!r})",
            hint="example: bevel-set 3 41.5",
        )
    if not math.isfinite(value):
        raise UsageError(f"<degrees> must be a finite number of degrees (got {raw!r})")
    if not 0 <= value <= MAX_ANGLE:
        raise UsageError(f"<degrees> must be between 0 and {MAX_ANGLE:.0f} degrees (got {raw!r})")
    return value


def parse_plank_no(raw: str) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        raise UsageError(f"<plank#> must be a whole plank number (got {raw!r})", hint="example: bevel-set 3 41.5")
    if value < 1:
        raise UsageError(f"<plank#> must be 1 or more (got {value})")
    return value


def parse_dimension(raw: str, label: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise UsageError(
            f"{label} must be a number in millimetres (got {raw!r})",
            hint="example: offcut-add 1200 150",
        )
    if not math.isfinite(value):
        raise UsageError(f"{label} must be a finite number of millimetres (got {raw!r})")
    if value <= 0:
        raise UsageError(f"{label} must be greater than 0 mm (got {fmt_mm(value)})")
    return value


def parse_index(raw: str) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        raise UsageError(f"<index> must be a whole number (got {raw!r})", hint="run offcuts to see the 1-based indices")
    if value < 1:
        raise UsageError(f"<index> must be 1 or more (got {value})")
    return value


# ---------------------------------------------------------------------------
# Startup summary
# ---------------------------------------------------------------------------
def summary_line(session: Session) -> str:
    hull = session.project.hull
    where = session.path if session.path else "session-only"
    planks = str(hull.plank_count) if hull.plank_count is not None else "-"
    parts = [
        dim(f"chinegauge {VERSION}"),
        accent(where),
        f'hull "{hull.name}"',
        f"planks {planks}",
        f"offcuts {len(session.project.offcuts)}",
    ]
    return f" {_BULLET} ".join(parts)


def emit_summary(session: Session) -> None:
    print(summary_line(session), file=sys.stderr)


def hull_command_hint(path: str | None, hull: Hull) -> str:
    prefix = f"{PROGRAM} --project {path}" if path else PROGRAM
    beam = "4500" if hull.beam_mm is None else fmt_deg(hull.beam_mm).split(".")[0]
    angle = "32" if hull.chine_angle_deg is None else fmt_deg(hull.chine_angle_deg).split(".")[0]
    planks = "7" if hull.plank_count is None else str(hull.plank_count)
    return f"enter it with: {prefix} hull --beam {beam} --angle {angle} --planks {planks}"


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def bevel_table_lines(hull: Hull, rows: Sequence[BevelRow]) -> list[str]:
    body: list[list[str]] = []
    for row in rows:
        body.append(
            [
                f"{row.plank_no}*" if row.is_overridden else str(row.plank_no),
                fmt_mm(row.station_start_mm),
                fmt_mm(row.station_end_mm),
                fmt_mm(row.plank_width_mm),
                fmt_deg(row.facet_angle_deg),
                fmt_deg(row.edge_bevel_deg),
                "-" if row.override_deg is None else fmt_deg(row.override_deg),
                "-" if row.delta_deg is None else fmt_signed(row.delta_deg),
            ]
        )
    widths = [len(label) for label in COLUMNS]
    for cells in body:
        for index, cell in enumerate(cells):
            widths[index] = max(widths[index], len(cell))

    def render(cells: Sequence[str]) -> str:
        return "  ".join(cell.rjust(widths[index]) for index, cell in enumerate(cells))

    lines = [render(COLUMNS), "  ".join(_RULE * width for width in widths)]
    lines.extend(render(cells) for cells in body)
    return lines


def bevel_report_lines(session: Session) -> list[str]:
    hull = session.project.hull
    rows = derive_rows(hull)
    override_count = sum(1 for row in rows if row.is_overridden)
    plank_phrase = plural(len(rows), "plank")
    lines = [
        f'Hull "{hull.name}" - bevel table for {plank_phrase}',
        f"beam {fmt_mm(float(hull.beam_mm))} mm {_BULLET} chine angle "
        f"{fmt_deg(float(hull.chine_angle_deg))} deg {_BULLET} {plank_phrase} {_BULLET} "
        f"{override_count} override(s) {_BULLET} {UNITS_NOTE}",
        "",
    ]
    lines.extend(bevel_table_lines(hull, rows))
    lines.append("")
    lines.append("* = hand-measured override, kept through recomputes; Delta = override - derived (deg).")
    return lines


def offcut_lines(project: Project) -> list[str]:
    if not project.offcuts:
        return [
            "No offcuts yet.",
            "Add one with: offcut-add <length_mm> <width_mm>  (millimetres)",
        ]
    header = ("#", "Length (mm)", "Width (mm)", "Added run")
    body = [
        (str(index), fmt_mm(offcut.length_mm), fmt_mm(offcut.width_mm), f"#{offcut.added_run}")
        for index, offcut in enumerate(project.offcuts, start=1)
    ]
    widths = [len(label) for label in header]
    for cells in body:
        for index, cell in enumerate(cells):
            widths[index] = max(widths[index], len(cell))

    def render(cells: Sequence[str]) -> str:
        return "  ".join(cell.rjust(widths[index]) for index, cell in enumerate(cells))

    total_width = sum(offcut.width_mm for offcut in project.offcuts)
    lines = [f"Offcut boards ({len(project.offcuts)})", render(header), "  ".join(_RULE * w for w in widths)]
    lines.extend(render(cells) for cells in body)
    lines.append("")
    lines.append(
        f"Total: {len(project.offcuts)} board(s) {_BULLET} {fmt_mm(total_width)} mm of width tallied"
    )
    return lines


def state_lines(session: Session) -> list[str]:
    hull = session.project.hull
    lines = [f"Hull:         {hull.name}"]
    lines.append("Beam:         " + (f"{fmt_mm(hull.beam_mm)} mm" if hull.beam_mm is not None else "-"))
    lines.append(
        "Chine angle:  " + (f"{fmt_deg(hull.chine_angle_deg)} deg" if hull.chine_angle_deg is not None else "-")
    )
    lines.append("Plank count:  " + (str(hull.plank_count) if hull.plank_count is not None else "-"))
    lines.append("Run:          #" + str(session.run_no))
    lines.append("Stored in:    " + (session.path if session.path else "session-only (memory until exit)"))

    if not hull.has_geometry:
        lines.append("Derived rows: -")
        lines.append("Overrides:    -")
        lines.append("")
        lines.append("No hull geometry has been entered yet.")
        lines.append("Next: " + hull_command_hint(session.path, hull))
    else:
        rows = derive_rows(hull)
        lines.append(f"Derived rows: {len(rows)}")
        overrides = sorted(hull.overrides)
        if overrides:
            listed = ", ".join(str(no) for no in overrides)
            lines.append(f"Overrides:    {len(overrides)} (planks {listed})")
        else:
            lines.append("Overrides:    0")
    total_width = sum(offcut.width_mm for offcut in session.project.offcuts)
    lines.append(
        f"Offcuts:      {len(session.project.offcuts)}"
        + (f" ({fmt_mm(total_width)} mm of width)" if session.project.offcuts else "")
    )

    if hull.has_geometry and hull.overrides:
        rows_by_no = {row.plank_no: row for row in derive_rows(hull)}
        lines.append("")
        lines.append("Pinned bevels:")
        for plank_no in sorted(hull.overrides):
            override = hull.overrides[plank_no]
            row = rows_by_no.get(plank_no)
            if row is None:
                lines.append(
                    f"  plank {plank_no}  override {fmt_deg(override)}  "
                    f"(dormant: outside 1..{hull.plank_count})"
                )
            else:
                lines.append(
                    f"  plank {plank_no}  override {fmt_deg(override)}  derived "
                    f"{fmt_deg(row.edge_bevel_deg)}  delta {fmt_signed(float(row.delta_deg or 0.0))}"
                )
    return lines


# ---------------------------------------------------------------------------
# JSON payloads
# ---------------------------------------------------------------------------
def state_payload(session: Session) -> dict[str, Any]:
    hull = session.project.hull
    payload: dict[str, Any] = {
        "mode": "project" if session.path else "session-only",
        "path": session.path,
        "run": session.run_no,
        "hull": {
            "name": hull.name,
            "beam_mm": hull.beam_mm,
            "chine_angle_deg": hull.chine_angle_deg,
            "plank_count": hull.plank_count,
        },
        "has_geometry": hull.has_geometry,
        "overrides": {str(key): value for key, value in sorted(hull.overrides.items())},
        "offcuts": {
            "count": len(session.project.offcuts),
            "total_width_mm": sum(offcut.width_mm for offcut in session.project.offcuts),
        },
    }
    payload["derived_rows"] = len(derive_rows(hull)) if hull.has_geometry else 0
    return payload


def bevels_payload(session: Session) -> dict[str, Any]:
    hull = session.project.hull
    rows = derive_rows(hull)
    return {
        "hull": hull.name,
        "beam_mm": hull.beam_mm,
        "chine_angle_deg": hull.chine_angle_deg,
        "plank_count": hull.plank_count,
        "columns": list(COLUMNS),
        "rows": [
            {
                "plank_no": row.plank_no,
                "station_start_mm": round(row.station_start_mm, 3),
                "station_end_mm": round(row.station_end_mm, 3),
                "plank_width_mm": round(row.plank_width_mm, 3),
                "facet_angle_deg": round(row.facet_angle_deg, 3),
                "edge_bevel_deg": round(row.edge_bevel_deg, 3),
                "override_deg": None if row.override_deg is None else round(row.override_deg, 3),
                "delta_deg": None if row.delta_deg is None else round(row.delta_deg, 3),
                "is_overridden": row.is_overridden,
            }
            for row in rows
        ],
    }


def offcuts_payload(project: Project) -> dict[str, Any]:
    return {
        "offcuts": [
            {"index": index, "length_mm": offcut.length_mm, "width_mm": offcut.width_mm, "added_run": offcut.added_run}
            for index, offcut in enumerate(project.offcuts, start=1)
        ],
        "total_count": len(project.offcuts),
        "total_width_mm": sum(offcut.width_mm for offcut in project.offcuts),
    }


# ---------------------------------------------------------------------------
# Session + mutation plumbing
# ---------------------------------------------------------------------------
def open_session(args: argparse.Namespace) -> Session:
    if args.project:
        project = load_project(args.project)
        run_no = int(project.run_counter) + 1
        session = Session(
            project=project,
            path=args.project,
            save_path=getattr(args, "to", None) or args.project,
            run_no=run_no,
        )
    else:
        project = Project()
        session = Session(project=project, path=None, save_path=getattr(args, "to", None), run_no=1)
    session.project.run_counter = session.run_no
    return session


def apply_global_geometry(session: Session, args: argparse.Namespace) -> list[str]:
    what_if = {
        "--name": args.whatif_name,
        "--beam": args.whatif_beam,
        "--angle": args.whatif_angle,
        "--planks": args.whatif_planks,
    }
    if not any(value is not None for value in what_if.values()):
        return []
    if session.path:
        raise UsageError(
            "the top-level --name/--beam/--angle/--planks flags are for session-only what-if runs",
            hint=f"edit a saved project with: {PROGRAM} --project {session.path} hull --beam 4500 --angle 32 --planks 7",
        )
    return update_hull(
        session.project.hull,
        name=args.whatif_name,
        beam=args.whatif_beam,
        angle=args.whatif_angle,
        planks=args.whatif_planks,
    )


def update_hull(
    hull: Hull,
    *,
    name: str | None,
    beam: str | None,
    angle: str | None,
    planks: str | None,
) -> list[str]:
    """Apply validated edits in place, returning changed-derived warnings."""
    before = derive_rows(hull) if hull.has_geometry else []
    if name is not None:
        hull.name = parse_hull_name(name)
    if beam is not None:
        hull.beam_mm = parse_beam(beam)
    if angle is not None:
        hull.chine_angle_deg = parse_angle(angle)
    if planks is not None:
        hull.plank_count = parse_plank_count(planks)
    after = derive_rows(hull) if hull.has_geometry else []
    return changed_derived_warnings(before, after, hull.overrides, hull.plank_count)


def emit_warnings(warnings: Sequence[str]) -> None:
    for warning in warnings:
        print(warning, file=sys.stderr)


def require_rows(session: Session) -> list[BevelRow]:
    hull = session.project.hull
    if not hull.has_geometry:
        raise ChineGaugeError(
            "no hull geometry yet - nothing to compute",
            hint=hull_command_hint(session.path, hull),
        )
    return derive_rows(hull)


def save_target(session: Session) -> str:
    target = session.save_path or session.path
    if not target:
        raise UsageError(
            "nowhere to save: this run has no project file",
            hint=f"pass --project <path> (existing) or --to <path> (new file), then re-run save",
        )
    return target


def finish_mutation(session: Session, args: argparse.Namespace) -> None:
    if getattr(args, "save", False):
        target = save_target(session)
        same_file = bool(session.path) and os.path.abspath(target) == os.path.abspath(str(session.path))
        write_project(session.project, target, force=same_file or bool(getattr(args, "force", False)))
        session.path = target
        session.save_path = target
        print(f"Saved to {accent(target)}")
    elif session.path:
        print(f"note: changes are in memory only - re-run with --save to write {session.path}", file=sys.stderr)
    else:
        print(
            "note: session-only mode - re-run with --save --to <path> or save --to <path> to keep this work",
            file=sys.stderr,
        )


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_new(args: argparse.Namespace) -> int:
    path = args.path
    if os.path.exists(path):
        raise ChineGaugeError(
            f"project file already exists: {path!r}",
            hint=f"open it with --project {path}, or choose another path",
        )
    project = Project(hull=Hull(name=parse_hull_name(args.name)), offcuts=[], run_counter=1)
    warnings = update_hull(project.hull, name=None, beam=args.beam, angle=args.angle, planks=args.planks)
    write_project(project, path, force=False)
    session = Session(project=project, path=path, save_path=path, run_no=1)
    emit_summary(session)
    emit_warnings(warnings)
    print(f'Created project "{project.hull.name}" at {accent(path)}')
    if not project.hull.has_geometry:
        print("next: " + hull_command_hint(path, project.hull))
    return 0


def cmd_hull(session: Session, args: argparse.Namespace) -> int:
    if all(value is None for value in (args.name, args.beam, args.angle, args.planks)):
        raise UsageError(
            "hull needs at least one of --name, --beam, --angle or --planks",
            hint="example: hull --beam 4500 --angle 32 --planks 7",
        )
    hull = session.project.hull
    warnings = update_hull(hull, name=args.name, beam=args.beam, angle=args.angle, planks=args.planks)
    emit_warnings(warnings)

    if not hull.has_geometry:
        print(f'Hull "{hull.name}" updated; geometry still incomplete.')
        print("next: " + hull_command_hint(session.path, hull))
        finish_mutation(session, args)
        return 0

    rows = derive_rows(hull)
    plank_phrase = plural(len(rows), "plank")
    print(
        f'Hull "{hull.name}": beam {fmt_mm(float(hull.beam_mm))} mm {_BULLET} chine angle '
        f"{fmt_deg(float(hull.chine_angle_deg))} deg {_BULLET} {plank_phrase}"
    )
    active = sum(1 for row in rows if row.is_overridden)
    print(f"Derived {len(rows)} plank rows; {active} override(s) kept in place.")
    finish_mutation(session, args)
    return 0


def cmd_state(session: Session, args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(state_payload(session), indent=2))
        return 0
    for line in state_lines(session):
        print(line)
    return 0


def cmd_bevels(session: Session, args: argparse.Namespace) -> int:
    hull = session.project.hull
    if not hull.has_geometry:
        print(f'No hull geometry yet for "{hull.name}" - no bevel table to show.')
        print("Next: " + hull_command_hint(session.path, hull))
        return 0
    if args.json:
        print(json.dumps(bevels_payload(session), indent=2))
        return 0
    for line in bevel_report_lines(session):
        print(line)
    return 0


def cmd_bevel_set(session: Session, args: argparse.Namespace) -> int:
    rows = require_rows(session)
    plank_no = parse_plank_no(args.plank)
    if plank_no > len(rows):
        raise UsageError(
            f"plank {plank_no} is out of range: this hull has planks 1 to {len(rows)}",
            hint=f"run: {PROGRAM} --project {session.path} bevels" if session.path else "run: bevels",
        )
    degrees = parse_bevel_angle(args.degrees)
    session.project.hull.overrides[plank_no] = degrees
    rows = derive_rows(session.project.hull)
    row = rows[plank_no - 1]
    print(f'Plank {plank_no} of "{session.project.hull.name}" now carries a hand-measured bevel:')
    for line in bevel_table_lines(session.project.hull, [row]):
        print(line)
    print(
        f"derived {fmt_deg(row.edge_bevel_deg)} deg {_BULLET} override {fmt_deg(degrees)} deg "
        f"{_BULLET} delta {fmt_signed(float(row.delta_deg or 0.0))} deg"
    )
    finish_mutation(session, args)
    return 0


def cmd_bevel_clear(session: Session, args: argparse.Namespace) -> int:
    rows = require_rows(session)
    plank_no = parse_plank_no(args.plank)
    if plank_no > len(rows):
        raise UsageError(f"plank {plank_no} is out of range: this hull has planks 1 to {len(rows)}")
    hull = session.project.hull
    if plank_no not in hull.overrides:
        pinned = ", ".join(str(no) for no in sorted(hull.overrides)) or "none"
        raise ChineGaugeError(
            f"plank {plank_no} has no override to clear",
            hint=f"planks currently overridden: {pinned}",
        )
    del hull.overrides[plank_no]
    rows = derive_rows(hull)
    row = rows[plank_no - 1]
    print(f"Override cleared on plank {plank_no}; it follows the derived bevel again:")
    for line in bevel_table_lines(hull, [row]):
        print(line)
    finish_mutation(session, args)
    return 0


def cmd_offcut_add(session: Session, args: argparse.Namespace) -> int:
    length = parse_dimension(args.length_mm, "<length_mm>")
    width = parse_dimension(args.width_mm, "<width_mm>")
    project = session.project
    project.offcuts.append(Offcut(length_mm=length, width_mm=width, added_run=session.run_no))
    total_width = sum(offcut.width_mm for offcut in project.offcuts)
    print(
        f"Added offcut {len(project.offcuts)}: {fmt_mm(length)} x {fmt_mm(width)} mm "
        f"(run #{session.run_no})"
    )
    print(f"Total: {len(project.offcuts)} board(s) {_BULLET} {fmt_mm(total_width)} mm of width")
    finish_mutation(session, args)
    return 0


def cmd_offcuts(session: Session, args: argparse.Namespace) -> int:
    if args.json:
        print(json.dumps(offcuts_payload(session.project), indent=2))
        return 0
    for line in offcut_lines(session.project):
        print(line)
    return 0


def cmd_offcut_remove(session: Session, args: argparse.Namespace) -> int:
    index = parse_index(args.index)
    project = session.project
    if index > len(project.offcuts):
        raise UsageError(
            f"index {index} is out of range: the tally holds {len(project.offcuts)} board(s)",
            hint="run offcuts to see the 1-based indices" if project.offcuts else "add one with offcut-add <length_mm> <width_mm>",
        )
    removed = project.offcuts.pop(index - 1)
    total_width = sum(offcut.width_mm for offcut in project.offcuts)
    print(
        f"Removed offcut {index}: {fmt_mm(removed.length_mm)} x {fmt_mm(removed.width_mm)} mm "
        f"(run #{removed.added_run})"
    )
    print(f"Total: {len(project.offcuts)} board(s) {_BULLET} {fmt_mm(total_width)} mm of width")
    finish_mutation(session, args)
    return 0


def cmd_save(session: Session, args: argparse.Namespace) -> int:
    target = getattr(args, "to", None) or session.save_path or session.path
    if not target:
        raise UsageError(
            "save needs a path: this run has no project file",
            hint="pass --to <path> (or start with --project <path>)",
        )
    same_file = bool(session.path) and os.path.abspath(target) == os.path.abspath(str(session.path))
    write_project(session.project, target, force=same_file or args.force)
    session.path = target
    session.save_path = target
    hull = session.project.hull
    planks = hull.plank_count if hull.plank_count is not None else "-"
    print(
        f'Saved "{hull.name}" to {accent(target)} '
        f"({planks} planks, {len(session.project.offcuts)} offcut(s))"
    )
    return 0


def cmd_export_csv(session: Session, args: argparse.Namespace) -> int:
    rows = require_rows(session)
    path = args.path
    if not args.force and os.path.exists(path):
        raise ChineGaugeError(f"{path!r} already exists", hint="pass --force to overwrite it")
    directory = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(directory, exist_ok=True)
        handle_fd, temp_path = tempfile.mkstemp(dir=directory, prefix=".chinegauge-", suffix=".tmp")
    except OSError as exc:
        raise ChineGaugeError(f"cannot write {path!r}: {exc.strerror or exc}")
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(COLUMNS)
            for row in rows:
                writer.writerow(
                    [
                        row.plank_no,
                        fmt_mm(row.station_start_mm),
                        fmt_mm(row.station_end_mm),
                        fmt_mm(row.plank_width_mm),
                        fmt_deg(row.facet_angle_deg),
                        fmt_deg(row.edge_bevel_deg),
                        "" if row.override_deg is None else fmt_deg(row.override_deg),
                        "" if row.delta_deg is None else fmt_signed(row.delta_deg),
                    ]
                )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.unlink(temp_path)
        raise ChineGaugeError(f"cannot write {path!r}: {exc.strerror or exc}")
    print(f"Wrote {len(rows)} rows to {accent(path)} (CSV, {len(COLUMNS)} columns incl. Override and Delta)")
    return 0


def cmd_export_txt(session: Session, args: argparse.Namespace) -> int:
    rows = require_rows(session)
    lines = bevel_report_lines(session)
    write_text_file(args.path, lines, force=args.force)
    print(f"Wrote {len(rows)} rows to {accent(args.path)} (fixed-width text table)")
    return 0


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
EPILOG = f"""\
units and ranges
  beam            millimetres, greater than 0
  chine angle     degrees, 0 to 89
  plank count     whole number, 1 to {MAX_PLANKS}
  bevel overrides degrees, 0 to 89
  offcuts         millimetres, both dimensions greater than 0

files
  one JSON project file per hull. Every mutating command takes --save to write
  it immediately; `save` writes whatever is in memory. Without --project the
  tool runs session-only and keeps state in memory for that one invocation.
  The one-line load summary goes to stderr so stdout stays pipeable.

examples
  {PROGRAM} new osprey.json --name "Osprey 4.2"
  {PROGRAM} --project osprey.json hull --beam 4500 --angle 32 --planks 7 --save
  {PROGRAM} --project osprey.json bevels
  {PROGRAM} --project osprey.json bevel-set 3 41.5 --save
  {PROGRAM} --project osprey.json offcut-add 1200 150 --save
  {PROGRAM} --project osprey.json offcuts
  {PROGRAM} --project osprey.json export-csv out.csv
  {PROGRAM} --beam 4500 --angle 32 --planks 5 bevels
  {PROGRAM} --self-test
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description=(
            "ChineGauge - chine-angle bevel tables and offcut board tallies for small boat "
            "builders. Computed bevels are workshop aids, not a structural sign-off."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--project",
        "-p",
        metavar="PATH",
        help="JSON project file to load (omit for session-only, in-memory mode)",
    )
    parser.add_argument(
        "--to",
        metavar="PATH",
        help="path that --save / save writes to, when it differs from the loaded project",
    )
    parser.add_argument(
        "--name", dest="whatif_name", metavar="TEXT", help="what-if: hull name, session-only runs only"
    )
    parser.add_argument(
        "--beam", dest="whatif_beam", metavar="MM", help="what-if: beam in millimetres, session-only runs only"
    )
    parser.add_argument(
        "--angle", dest="whatif_angle", metavar="DEG", help="what-if: chine angle in degrees, session-only runs only"
    )
    parser.add_argument(
        "--planks", dest="whatif_planks", metavar="N", help="what-if: plank count, session-only runs only"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable JSON on stdout for state, bevels and offcuts",
    )
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colour (NO_COLOR is honoured too)")
    parser.add_argument("--self-test", action="store_true", help="run the bundled smoke tests and exit")
    parser.add_argument("--version", action="version", version=f"ChineGauge {VERSION}")

    subparsers = parser.add_subparsers(dest="command", metavar="<command>", title="commands")

    def json_flag(sub: argparse.ArgumentParser) -> None:
        sub.add_argument(
            "--json",
            action="store_true",
            default=argparse.SUPPRESS,
            help="print machine-readable JSON on stdout",
        )

    def save_flag(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--save", action="store_true", help="write the project file now instead of holding changes in memory")

    new_cmd = subparsers.add_parser("new", help="create a new project file", description="Create a new project file for one hull.")
    new_cmd.add_argument("path", metavar="PATH", help="where to write the new JSON project file")
    new_cmd.add_argument("--name", metavar="TEXT", required=True, help='hull name, e.g. "Osprey 4.2"')
    new_cmd.add_argument("--beam", metavar="MM", help="optional initial beam in millimetres")
    new_cmd.add_argument("--angle", metavar="DEG", help="optional initial chine angle in degrees")
    new_cmd.add_argument("--planks", metavar="N", help="optional initial plank count")

    hull_cmd = subparsers.add_parser(
        "hull",
        help="set or edit the hull geometry",
        description="Set or edit beam, chine angle, plank count and hull name. Overrides are preserved.",
    )
    hull_cmd.add_argument("--name", metavar="TEXT", help="hull name")
    hull_cmd.add_argument("--beam", metavar="MM", help="beam in millimetres (greater than 0)")
    hull_cmd.add_argument("--angle", metavar="DEG", help="chine angle in degrees (0 to 89)")
    hull_cmd.add_argument("--planks", metavar="N", help=f"plank count (1 to {MAX_PLANKS})")
    save_flag(hull_cmd)

    state_cmd = subparsers.add_parser("state", help="print the stored hull and counts")
    json_flag(state_cmd)

    bevels_cmd = subparsers.add_parser("bevels", help="print the derived plank bevel table")
    json_flag(bevels_cmd)

    set_cmd = subparsers.add_parser("bevel-set", help="pin a hand-measured bevel on one plank")
    set_cmd.add_argument("plank", metavar="<plank#>", help="plank number, 1-based")
    set_cmd.add_argument("degrees", metavar="<degrees>", help="bevel in degrees (0 to 89)")
    save_flag(set_cmd)

    clear_cmd = subparsers.add_parser("bevel-clear", help="remove a plank's manual bevel override")
    clear_cmd.add_argument("plank", metavar="<plank#>", help="plank number, 1-based")
    save_flag(clear_cmd)

    add_cmd = subparsers.add_parser("offcut-add", help="append an offcut board to the tally")
    add_cmd.add_argument("length_mm", metavar="<length_mm>", help="board length in millimetres")
    add_cmd.add_argument("width_mm", metavar="<width_mm>", help="board width in millimetres")
    save_flag(add_cmd)

    offcuts_cmd = subparsers.add_parser("offcuts", help="list the offcut tally with totals")
    json_flag(offcuts_cmd)

    remove_cmd = subparsers.add_parser("offcut-remove", help="remove one offcut board by 1-based index")
    remove_cmd.add_argument("index", metavar="<index>", help="1-based index shown by `offcuts`")
    save_flag(remove_cmd)

    save_cmd = subparsers.add_parser("save", help="write the in-memory project to disk")
    save_cmd.add_argument(
        "--to",
        metavar="PATH",
        default=argparse.SUPPRESS,
        help="write to this path instead of the loaded project",
    )
    save_cmd.add_argument("--force", action="store_true", help="overwrite an existing file at --to")

    csv_cmd = subparsers.add_parser("export-csv", help="write the bevel table to a CSV file")
    csv_cmd.add_argument("path", metavar="PATH", help="CSV file to write")
    csv_cmd.add_argument("--force", action="store_true", help="overwrite an existing file")

    txt_cmd = subparsers.add_parser("export-txt", help="write the fixed-width bevel table to a text file")
    txt_cmd.add_argument("path", metavar="PATH", help="text file to write")
    txt_cmd.add_argument("--force", action="store_true", help="overwrite an existing file")

    return parser


HANDLERS = {
    "hull": cmd_hull,
    "state": cmd_state,
    "bevels": cmd_bevels,
    "bevel-set": cmd_bevel_set,
    "bevel-clear": cmd_bevel_clear,
    "offcut-add": cmd_offcut_add,
    "offcuts": cmd_offcuts,
    "offcut-remove": cmd_offcut_remove,
    "save": cmd_save,
    "export-csv": cmd_export_csv,
    "export-txt": cmd_export_txt,
}


def main(argv: Sequence[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    try:
        args = parser.parse_args(raw_args)
    except SystemExit as exc:  # argparse owns --help, --version and usage exits
        return int(exc.code) if isinstance(exc.code, int) else 0

    configure_output(bool(getattr(args, "no_color", False)))
    try:
        if getattr(args, "self_test", False):
            return run_self_tests()
        if args.command == "new":
            return cmd_new(args)
        session = open_session(args)
        warnings = apply_global_geometry(session, args)
        emit_summary(session)
        emit_warnings(warnings)
        if args.command is None:
            parser.print_help()
            return 0
        handler = HANDLERS[args.command]
        return handler(session, args)
    except ChineGaugeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        return exc.code
    except BrokenPipeError:
        with contextlib.suppress(OSError):
            sys.stdout.close()
        return 1


# ---------------------------------------------------------------------------
# Bundled smoke tests (--self-test). No project file on disk is touched beyond
# throwaway temp directories.
# ---------------------------------------------------------------------------
class SelfTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.dir = self._temp.name
        self.path = os.path.join(self.dir, "hull.json")

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        import io

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def make_hull(self, angle: str = "32") -> None:
        code, _, err = self.run_cli("new", self.path, "--name", "Test skiff")
        self.assertEqual(code, 0, err)
        code, _, err = self.run_cli(
            "--project", self.path, "hull", "--beam", "4500", "--angle", angle, "--planks", "7", "--save"
        )
        self.assertEqual(code, 0, err)

    def test_new_prints_summary_and_writes_json(self) -> None:
        code, out, err = self.run_cli("new", self.path, "--name", "Osprey 4.2")
        self.assertEqual(code, 0, err)
        self.assertIn(self.path, err)
        self.assertIn(os.path.basename(self.path), err)
        self.assertTrue(os.path.exists(self.path))
        with open(self.path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["hull"]["name"], "Osprey 4.2")

    def test_session_only_summary(self) -> None:
        code, out, err = self.run_cli("--beam", "4500", "--angle", "32", "--planks", "7", "bevels")
        self.assertEqual(code, 0, err)
        self.assertIn("session-only", err)
        self.assertIn("planks 7", err)
        self.assertIn("Edge Bevel", out)

    def test_bevels_table_has_seven_rows_and_sums_to_beam(self) -> None:
        self.make_hull()
        code, out, err = self.run_cli("--project", self.path, "bevels")
        self.assertEqual(code, 0, err)
        self.assertIn("Station Start", out)
        self.assertIn("Delta", out)
        self.assertNotRegex(out, r"(?m)^\s+\d+\*")
        payload_path = os.path.join(self.dir, "bevels.json")
        code, out, err = self.run_cli("--project", self.path, "bevels", "--json")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(len(payload["rows"]), 7)
        total_width = sum(row["plank_width_mm"] for row in payload["rows"])
        self.assertAlmostEqual(total_width, 4500.0, delta=1.0)
        for row in payload["rows"]:
            self.assertIsNone(row["override_deg"])
            self.assertIsNone(row["delta_deg"])
        self.assertTrue(os.path.exists(payload_path) is False)

    def test_derived_bevels_are_stable_for_a_known_hull(self) -> None:
        self.make_hull()
        payload = json.loads(self.run_cli("--project", self.path, "bevels", "--json")[1])
        bevels = [round(row["edge_bevel_deg"], 1) for row in payload["rows"]]
        facets = [round(row["facet_angle_deg"], 1) for row in payload["rows"]]
        self.assertEqual(bevels, [16.0, 4.7, 4.5, 4.4, 4.5, 4.7, 16.0])
        self.assertEqual(facets, [27.1, 17.7, 8.7, 0.0, 8.7, 17.7, 27.1])

    def test_override_roundtrip_and_delta(self) -> None:
        self.make_hull()
        code, out, err = self.run_cli("--project", self.path, "bevel-set", "3", "41.5", "--save")
        self.assertEqual(code, 0, err)
        self.assertIn("*", out)
        self.assertIn("41.5", out)
        code, out, err = self.run_cli("--project", self.path, "bevels", "--json")
        payload = json.loads(out)
        row = payload["rows"][2]
        self.assertAlmostEqual(row["override_deg"], 41.5)
        self.assertAlmostEqual(row["delta_deg"], 41.5 - row["edge_bevel_deg"], places=2)

        code, out, err = self.run_cli("--project", self.path, "bevel-clear", "3", "--save")
        self.assertEqual(code, 0, err)
        self.assertNotIn("*", out)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["hull"]["overrides"], {})

    def test_recompute_warns_and_keeps_override(self) -> None:
        self.make_hull()
        self.run_cli("--project", self.path, "bevel-set", "3", "41.5", "--save")
        code, out, err = self.run_cli(
            "--project", self.path, "hull", "--angle", "40", "--save"
        )
        self.assertEqual(code, 0, err)
        self.assertIn("plank 3 derived bevel moved", err)
        with open(self.path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["hull"]["overrides"]["3"], 41.5)

    def test_invalid_input_is_rejected(self) -> None:
        self.make_hull()
        for flag, value in (
            ("--beam", "abc"),
            ("--beam", "0"),
            ("--angle", "95"),
            ("--angle", "89.5"),
            ("--planks", "0"),
        ):
            code, _, err = self.run_cli("--project", self.path, "hull", flag, value)
            self.assertNotEqual(code, 0, f"{flag} {value} was accepted")
            self.assertIn(flag, err)

    def test_corrupt_project_is_never_overwritten(self) -> None:
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{ not json")
        before = open(self.path, "rb").read()
        code, _, err = self.run_cli("--project", self.path, "bevels")
        self.assertNotEqual(code, 0)
        self.assertIn(self.path, err)
        self.assertEqual(open(self.path, "rb").read(), before)

    def test_offcut_tally(self) -> None:
        self.make_hull()
        code, out, err = self.run_cli("--project", self.path, "offcuts")
        self.assertEqual(code, 0, err)
        self.assertIn("No offcuts yet", out)
        self.run_cli("--project", self.path, "offcut-add", "1200", "150", "--save")
        self.run_cli("--project", self.path, "offcut-add", "800", "95", "--save")
        code, out, err = self.run_cli("--project", self.path, "offcuts")
        self.assertIn("1200.0", out)
        self.assertIn("245.0", out)
        self.assertIn("2", out)
        code, _, err = self.run_cli("--project", self.path, "offcut-add", "-5", "100")
        self.assertNotEqual(code, 0)

    def test_exports_and_overwrite_guard(self) -> None:
        self.make_hull()
        self.run_cli("--project", self.path, "bevel-set", "2", "12.5", "--save")
        csv_path = os.path.join(self.dir, "out.csv")
        code, out, err = self.run_cli("--project", self.path, "export-csv", csv_path)
        self.assertEqual(code, 0, err)
        self.assertIn("7 rows", out)
        with open(csv_path, encoding="utf-8") as handle:
            content = handle.read()
        self.assertIn("Override", content)
        self.assertIn("12.5", content)
        code, _, err = self.run_cli("--project", self.path, "export-csv", csv_path)
        self.assertNotEqual(code, 0)
        self.assertEqual(open(csv_path, encoding="utf-8").read(), content)
        txt_path = os.path.join(self.dir, "out.txt")
        code, out, err = self.run_cli("--project", self.path, "export-txt", txt_path)
        self.assertEqual(code, 0, err)
        self.assertIn("Edge Bevel", open(txt_path, encoding="utf-8").read())


def run_self_tests() -> int:
    suite = unittest.TestLoader().loadTestsFromTestCase(SelfTests)
    result = unittest.TextTestRunner(stream=sys.stderr, verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
