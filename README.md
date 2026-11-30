# ChineGauge — complete Full-stack app command-line tool example app

**ChineGauge** gives you two paths: self-host the Apache-2.0-licensed Full-stack app source as your own command-line tool, or [open it on cenius.ai](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp), describe the changes you want, and receive a new ChineGauge build with full rebrand rights. ChineGauge is a single-file, standard-library-only Python command-line tool for boatbuilders working a single-chine hull: you enter hull name, beam, chine angle and plank count, and it prints a plank bevel table whose…. Everything ships in this repo — no paywall, no hidden features, no separate ChineGauge download.


[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) ![Stack](https://img.shields.io/badge/Stack-Full--stack%20app-3b82f6) [![Built with cenius.ai](https://img.shields.io/badge/Built%20with-cenius.ai-8b5cf6)](https://cenius.ai)

[![Open in cenius.ai](https://img.shields.io/badge/▶%20Open%20%26%20edit%20in-cenius.ai-8b5cf6?style=for-the-badge)](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp)

> **▶ [Open & edit in cenius.ai](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp)** — one click to an editable workspace: describe changes in plain English, get an instant preview, one-click deploy and host. Modifications made on the platform come with full rebrand & relicense rights.

_Local clone? See [Quick start](#quick-start) below. cenius.ai is the zero-setup path._

## Demo

![ChineGauge demo — command-line tool built with Full-stack app](.github/media/hero.gif)

▶ **[See it in action](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp)** — full demo on the project page · [MP4](.github/media/demo.mp4)

## Screenshots

<img src=".github/media/shot-1.png" width="32%" alt="ChineGauge command-line tool screenshot 1"/> <img src=".github/media/shot-2.png" width="32%" alt="ChineGauge command-line tool screenshot 2"/>

## Features

- Local JSON project persistence with session mode
- Hull and chine angle entry
- Plank bevel table generator
- Offcut board tally
- Manual per-plank bevel override

## Architecture

`./install.sh` gets you from a fresh clone to a running instance with sample data in a single step. The Full-stack app codebase (22 files) is self-contained — no external services needed to evaluate it. Top-level layout: `tests/`. Step-by-step setup guide: [`INSTALL.md`](INSTALL.md).

## Quick start

```bash
./install.sh   # installs dependencies + seeds demo data
```

See [`INSTALL.md`](INSTALL.md) for full setup and usage instructions.

## Usage guide

Every example below assumes you are in the directory that holds `chinegauge.py`.
All dimensions are millimetres, all angles are degrees, and nothing needs a network.

### Create a project

```bash
python3 chinegauge.py new osprey.json --name "Osprey 4.2"
```

```
chinegauge 1.0.0 · osprey.json · hull "Osprey 4.2" · planks - · offcuts 0
Created project "Osprey 4.2" at osprey.json
next: enter it with: chinegauge.py --project osprey.json hull --beam 4500 --angle 32 --planks 7
```

`new` refuses to overwrite an existing file — use `--project` to open one instead.

### Enter the geometry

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

### Read the bevel table

```bash
python3 chinegauge.py --project osprey.json bevels
```

```
Hull "Osprey 4.2" - bevel table for 7 planks
beam 4500.0 mm · chine angle 32.0 deg · 7 planks · 0 override(s) · all dimensions mm, all angles degrees

_Full guide: [`USAGE.md`](USAGE.md)_

## FAQ

### How do I run ChineGauge on my own server?

Grab the repo and run `./install.sh` — it handles packages and seed data in one go. After that, [`INSTALL.md`](INSTALL.md) walks you through starting the server. No external accounts required.

### How is ChineGauge built technically?

The app is built with Full-stack app. What you see in this repo is the full production source, demo data included. Highlights include hull and chine angle entry.

### What if I want to add features to ChineGauge without coding?

[cenius.ai](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp) handles the implementation. Tell it what you want in everyday words, pick up the updated build. No coding needed.

### How do I customise ChineGauge's branding?

Absolutely. [Open it on cenius.ai](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp) and remix it there — platform modifications come with full rebrand and relicense rights over your derivative, so the result is entirely yours.

### What license does ChineGauge use?

It is. Apache-2.0 licensing means you can build a product on it, sell it, or use it inside a company with no fees. Details: [LICENSE](LICENSE).

## License & rebranding

Released under the [Apache License 2.0](LICENSE) (© 2026 Cenius AI) — free for personal and commercial use. The Cenius name/logo are trademarks (see NOTICE).

**Need a customized version?** [Remix this app on cenius.ai](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp) — modifications made on the platform come with **full rebrand & relicense rights** over your derivative.

## Built with cenius.ai

This entire application — code, design, seeded demo data — was generated on **[cenius.ai](https://cenius.ai)** from a plain-English description.

- 🚀 [Build your own app on cenius.ai](https://cenius.ai)
- 🎛️ [Remix ChineGauge on the marketplace](https://cenius.ai/marketplace/p/chinegauge?ref=gh&utm_campaign=chinegauge-webapp) — open it in a workspace, prompt for changes, and ship your own version.

More open-source apps: [the Cenius-ai catalog](https://github.com/Cenius-ai) · [showcase index](https://github.com/Cenius-ai/showcase)
