# Using ChineGauge

Every example below assumes you are in the directory that holds `chinegauge.py`.
All dimensions are millimetres, all angles are degrees, and nothing needs a network.

## Create a project

```bash
python3 chinegauge.py new osprey.json --name "Osprey 4.2"
```

```
chinegauge 1.0.0 · osprey.json · hull "Osprey 4.2" · planks - · offcuts 0
Created project "Osprey 4.2" at osprey.json
next: enter it with: chinegauge.py --project osprey.json hull --beam 4500 --angle 32 --planks 7
```

`new` refuses to overwrite an existing file — use `--project` to open one instead.

## Enter the geometry

```bash
python3 chinegauge.py --project osprey.json hull --beam 4500 --angle 32 --planks 7 --save
```

```
chinegauge 1.0.0 · osprey.json · hull "Osprey 4.2" · planks 7 · offcuts 0
Hull "Osprey 4.2": beam 4500.0 mm · chine angle 32.0 deg · 7 planks
Derived 7 plank rows; 0 override(s) kept in place.
Saved to osprey.json
```

Validation is per field, names the flag and its range, writes to stderr and exits non-zero:

```
$ python3 chinegauge.py --project osprey.json hull --angle 95
error: --angle must be between 0 and 89 degrees (got '95')
```

Without `--save` the edit stays in memory for that invocation and the tool says so:

```
note: changes are in memory only - re-run with --save to write osprey.json
```

## Read the bevel table

```bash
python3 chinegauge.py --project osprey.json bevels
```

```
Hull "Osprey 4.2" - bevel table for 7 planks
beam 4500.0 mm · chine angle 32.0 deg · 7 planks · 0 override(s) · all dimensions mm, all angles degrees

Plank #  Station Start  Station End  Plank Width  Facet Angle  Edge Bevel  Override  Delta
───────  ─────────────  ───────────  ───────────  ───────────  ──────────  ────────  ─────
      1        -2250.0      -1607.1        642.9         27.1        16.0         -      -
      2        -1607.1       -964.3        642.9         17.7         4.7         -      -
      3         -964.3       -321.4        642.9          8.7         4.5         -      -
      4         -321.4        321.4        642.9          0.0         4.4         -      -
      5          321.4        964.3        642.9          8.7         4.5         -      -
      6          964.3       1607.1        642.9         17.7         4.7         -      -
      7         1607.1       2250.0        642.9         27.1        16.0         -      -

* = hand-measured override, kept through recomputes; Delta = override - derived (deg).
```

Before any geometry is entered you get a message and an invitation, never an empty grid:

```
No hull geometry yet for "Osprey 4.2" - no bevel table to show.
Next: enter it with: chinegauge.py --project osprey.json hull --beam 4500 --angle 32 --planks 7
```

## Pin a hand-measured bevel

You measured plank 3 at the bench and it disagrees with the derivation. Pin it:

```bash
python3 chinegauge.py --project osprey.json bevel-set 3 41.5 --save
```

```
Plank 3 of "Osprey 4.2" now carries a hand-measured bevel:
Plank #  Station Start  Station End  Plank Width  Facet Angle  Edge Bevel  Override  Delta
───────  ─────────────  ───────────  ───────────  ───────────  ──────────  ────────  ─────
     3*         -964.3       -321.4        642.9          8.7         4.5      41.5  +37.0
derived 4.5 deg · override 41.5 deg · delta +37.0 deg
```

Plank numbers out of range, or a non-numeric angle, are refused and nothing is stored:

```
$ python3 chinegauge.py --project osprey.json bevel-set 9 40
error: plank 9 is out of range: this hull has planks 1 to 7
$ python3 chinegauge.py --project osprey.json bevel-set 3 abc
error: <degrees> must be a number of degrees (got 'abc')
```

Clear it again and plank 3 follows the derivation:

```bash
python3 chinegauge.py --project osprey.json bevel-clear 3 --save
```

## Recompute without losing overrides

Changing the geometry recomputes every derived bevel but never touches a pinned one, and
you are told when a pinned bevel no longer matches its geometry:

```bash
python3 chinegauge.py --project osprey.json hull --angle 40 --save
```

```
warning: plank 3 derived bevel moved 4.5 -> 5.5 deg (override 41.5 deg kept)
Hull "Osprey 4.2": beam 4500.0 mm · chine angle 40.0 deg · 7 planks
Derived 7 plank rows; 1 override(s) kept in place.
Saved to osprey.json
```

The Delta column is refreshed at the same time, so `bevels` shows derived, override and
delta together. If a change leaves a derived bevel alone (a beam change is a pure scale
factor and moves no angle), no warning appears.

Shrinking the plank count keeps an out-of-range override rather than silently deleting
your measurement — it is reported and parked:

```
warning: plank 7 override 20.0 deg kept, but plank 7 is outside 1..3 and is ignored for now
```

## Tally offcuts

```bash
python3 chinegauge.py --project osprey.json offcut-add 1200 150 --save
python3 chinegauge.py --project osprey.json offcut-add 800 95 --save
python3 chinegauge.py --project osprey.json offcuts
```

```
Offcut boards (2)
#  Length (mm)  Width (mm)  Added run
─  ───────────  ──────────  ─────────
1       1200.0       150.0         #4
2        800.0        95.0         #5

Total: 2 board(s) · 245.0 mm of width tallied
```

`added_run` tells you which invocation added the board. Remove one by its 1-based index:

```bash
python3 chinegauge.py --project osprey.json offcut-remove 1 --save
```

Empty tally:

```
No offcuts yet.
Add one with: offcut-add <length_mm> <width_mm>  (millimetres)
```

Bad dimensions and bad indices are refused with non-zero exits:

```
$ python3 chinegauge.py --project osprey.json offcut-add -5 100
error: <length_mm> must be greater than 0 mm (got -5.0)
$ python3 chinegauge.py --project osprey.json offcut-remove 99
error: index 99 is out of range: the tally holds 2 board(s)
```

## Inspect everything

```bash
python3 chinegauge.py --project osprey.json state
```

```
Hull:         Osprey 4.2
Beam:         4500.0 mm
Chine angle:  32.0 deg
Plank count:  7
Run:          #6
Stored in:    osprey.json
Derived rows: 7
Overrides:    1 (planks 3)
Offcuts:      2 (245.0 mm of width)

Pinned bevels:
  plank 3  override 41.5  derived 4.5  delta +37.0
```

## Export for the workshop wall or a spreadsheet

```bash
python3 chinegauge.py --project osprey.json export-csv bevels.csv
python3 chinegauge.py --project osprey.json export-txt bevels.txt
```

```
Wrote 7 rows to bevels.csv (CSV, 8 columns incl. Override and Delta)
```

Both carry exactly the columns the terminal table shows. An existing file is never
overwritten without `--force`:

```
$ python3 chinegauge.py --project osprey.json export-csv bevels.csv
error: 'bevels.csv' already exists
hint: pass --force to overwrite it
```

## What-if runs (session-only mode)

No `--project` means nothing is loaded and nothing is written — handy for a quick
"what if we went to nine planks?":

```bash
python3 chinegauge.py --beam 4500 --angle 32 --planks 9 bevels
```

```
chinegauge 1.0.0 · session-only · hull "Untitled hull" · planks 9 · offcuts 0
```

Keep a what-if that turns out to be useful with `--to` plus `save`:

```bash
python3 chinegauge.py --beam 4500 --angle 32 --planks 9 --name "Nine-strake study" --to study.json save
```

## Scripting

`--json` gives a stable payload on stdout for `state`, `bevels` and `offcuts`; the
one-line load summary goes to stderr, so the two never mix:

```bash
python3 chinegauge.py --project osprey.json bevels --json | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["rows"]))'
```

Exit codes: `0` success, `1` a failure (bad file, missing geometry, out-of-range value,
refused overwrite), `2` bad command-line usage. Colour is enabled only on a TTY and
never when `NO_COLOR` is set or `--no-color` is passed; box-drawing characters fall back
to ASCII on non-UTF-8 terminals.
