#!/usr/bin/env bash
# ChineGauge end-to-end demo: every command, including the refusal paths.
# Non-interactive, works in a throwaway temp directory, exits 0 on success.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

PROJECT="$WORK/osprey.json"

step() {
    printf '\n== %s\n' "$1"
}

run() {
    printf '$ chinegauge.py %s\n' "$*"
    "$PYTHON" chinegauge.py "$@"
}

expect_failure() {
    printf '$ chinegauge.py %s\n' "$*"
    if "$PYTHON" chinegauge.py "$@" >"$WORK/last.txt" 2>&1; then
        printf 'unexpected success - this command was supposed to fail\n' >&2
        exit 1
    fi
    sed 's/^/    /' "$WORK/last.txt"
    printf '    (exit non-zero, as expected)\n'
}

printf 'ChineGauge demo - working in %s\n' "$WORK"

step "1. the shipped example project"
run --project example_project.json bevels
run --project example_project.json offcuts
run --project example_project.json state

step "2. create a project for a new hull"
run new "$PROJECT" --name "Osprey 4.2"

step "3. enter the hull geometry"
run --project "$PROJECT" hull --beam 4500 --angle 32 --planks 7 --save

step "4. read the derived bevel table"
run --project "$PROJECT" bevels

step "5. pin a hand-measured bevel on plank 3"
run --project "$PROJECT" bevel-set 3 41.5 --save

step "6. change the chine angle - the override survives, the warning names both values"
run --project "$PROJECT" hull --angle 40 --save

step "7. the table shows derived, override and the refreshed delta together"
run --project "$PROJECT" bevels

step "8. clear the override again"
run --project "$PROJECT" bevel-clear 3 --save

step "9. tally offcut boards"
run --project "$PROJECT" offcut-add 2350 180 --save
run --project "$PROJECT" offcut-add 1200 145 --save
run --project "$PROJECT" offcut-add 640 95 --save
run --project "$PROJECT" offcuts
run --project "$PROJECT" offcut-remove 2 --save

step "10. inspect the whole project"
run --project "$PROJECT" state

step "11. export the table for the workshop wall and a spreadsheet"
run --project "$PROJECT" export-csv "$WORK/bevels.csv"
run --project "$PROJECT" export-txt "$WORK/bevels.txt"
printf '\n$ head -4 %s/bevels.csv\n' "$WORK"
sed -n '1,4p' "$WORK/bevels.csv" | sed 's/^/    /'
printf '\n$ head -4 %s/bevels.txt\n' "$WORK"
sed -n '1,4p' "$WORK/bevels.txt" | sed 's/^/    /'

step "12. scripting: --json on stdout, load summary on stderr"
run --project "$PROJECT" offcuts --json

step "13. a session-only what-if, kept with --to plus save"
run --beam 4500 --angle 32 --planks 9 --name "Nine-strake study" --to "$WORK/study.json" save

step "14. refusal paths (each exits non-zero and changes nothing)"
expect_failure --project "$PROJECT" hull --beam abc
expect_failure --project "$PROJECT" hull --angle 95
expect_failure --project "$PROJECT" bevel-set 99 40
expect_failure --project "$PROJECT" bevel-set 3 zero
expect_failure --project "$PROJECT" bevel-clear 4
expect_failure --project "$PROJECT" offcut-add -5 100
expect_failure --project "$PROJECT" offcut-remove 99
expect_failure --project "$PROJECT" export-csv "$WORK/bevels.csv"
expect_failure new "$PROJECT" --name "Duplicate"
expect_failure --project "$WORK/absent.json" bevels

step "15. a corrupt project file is named and left byte-for-byte untouched"
printf '{ this is not json' >"$WORK/broken.json"
BEFORE="$(cksum <"$WORK/broken.json")"
expect_failure --project "$WORK/broken.json" bevels
AFTER="$(cksum <"$WORK/broken.json")"
if [ "$BEFORE" != "$AFTER" ]; then
    printf 'the corrupt file was modified - that must never happen\n' >&2
    exit 1
fi
printf '    file unchanged: %s\n' "$AFTER"

step "16. the bundled smoke tests"
"$PYTHON" chinegauge.py --self-test 2>&1 | tail -3

step "done"
printf 'Project files live wherever you name them; this demo used %s and cleaned up.\n' "$WORK"
printf 'Start your own with: python3 chinegauge.py new osprey.json --name "Osprey 4.2"\n'
