# Install and run ChineGauge

ChineGauge is a single Python file that uses only the standard library. There is
nothing to compile, no service to start and no database to migrate — "install" means
putting the file somewhere and having a Python interpreter.

## Prerequisites

| requirement | detail |
| --- | --- |
| Python | 3.9 or newer (`python3 --version`). Tested on 3.11. |
| Disk | none beyond the project JSON files you create |
| Network | not required, at install time or at run time |
| Anything else | nothing: no pip packages, no system packages, no service |

The only package manager this project uses is **pip**, with `requirements.txt` at the
repository root. That file pins one thing only: `pytest`, the *test runner*. The tool
itself imports nothing outside the standard library, so `python3 chinegauge.py --help`
works on a bare interpreter with no install step at all.

## Step 1 — get the files

Unpack or clone the repository so that `chinegauge.py` sits at the top level,
next to `example_project.json`, `tests/` and the scripts.

## Step 2 (optional) — install the declared dependency

```bash
bash install.sh
```

`install.sh` is idempotent and safe to re-run. It:

1. checks the interpreter version;
2. installs `requirements.txt` (pytest) with pip, skipping the install if pytest is
   already importable — it never uses `sudo`, `apt`, `brew` or any system installer;
3. runs the self-check (`import chinegauge` plus `python3 chinegauge.py --self-test`);
4. **exits**. It never starts anything long-running.

If you would rather not run a script:

```bash
python3 -m pip install -r requirements.txt   # pytest, for the test suite only
```

Skip this step entirely if you only want to use the tool — it needs no packages.

## Step 3 — verify

```bash
python3 chinegauge.py --version
python3 chinegauge.py --self-test
python3 -m pytest -q
```

## Step 4 — a first project (this is the "seed" step)

There is no seed command and no datastore to populate: a project file is created on
demand, and the checked-in `example_project.json` is already a fully populated example
(one hull, two pinned bevels, four offcut boards).

```bash
# look at the shipped example
python3 chinegauge.py --project example_project.json bevels
python3 chinegauge.py --project example_project.json offcuts

# create your own
python3 chinegauge.py new osprey.json --name "Osprey 4.2"
python3 chinegauge.py --project osprey.json hull --beam 4500 --angle 32 --planks 7 --save
python3 chinegauge.py --project osprey.json bevels
```

## Step 5 — run it

ChineGauge has no server and no daemon. Every command is a one-shot process; the
"entrypoint" is the script itself, always invoked through the interpreter so that lost
executable bits cannot break it:

```bash
python3 chinegauge.py --help
python3 chinegauge.py --project osprey.json <command> [args]
```

Want to see every command exercised end to end (including the refusal paths) without
touching your own files?

```bash
bash demo.sh
```

`demo.sh` works in a throwaway temp directory, is fully non-interactive, prints the
transcript, and exits 0.

## Testing

```bash
python3 -m pytest -q                     # full suite
python3 -m unittest discover -s tests -v # same suite, no pytest needed
python3 chinegauge.py --self-test        # bundled smoke tests inside the script
```

## Troubleshooting

| symptom | cause and fix |
| --- | --- |
| `error: ---beam must be between` style messages | values are validated per field; the message names the flag and its range |
| `error: no project file at 'osprey.json'` | pass an existing path after `--project`, or create one with `new <path> --name "<hull>"` |
| `error: project file ... is not valid JSON` | the file was hand-edited into invalid JSON. ChineGauge refuses to touch it; fix the JSON (or restore a backup) and re-run |
| changes vanish after a command | edits are held in memory until you add `--save` or run `save`; the tool prints a note reminding you |
| `hint: the top-level --name/--beam/--angle/--planks flags are for session-only what-if runs` | to edit a saved project, use the `hull` subcommand after `--project <path>` |

## Uninstall

Delete `chinegauge.py`. Delete any `*.json` project files you created. Nothing was
installed system-wide (unless you chose to install pytest, which lives in your user
site-packages like any other pip package).
