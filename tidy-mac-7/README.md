# Tidy Mac 7.0 — Clean Architecture

A local-first personal archive organizer for Apple Silicon macOS, built with Python and Tkinter. This repository contains the exact production code from the 7.0 release, its tests, the original launcher, and reproducible packaging utilities. No archive files, personal documents, photographs, model weights or live catalog databases are included.

> **Private repository recommended:** The original release contains personalized names, project titles, folder conventions and a hard-coded list of vessel permit holders. They are intentionally preserved for reproducibility. See [privacy and security notes](docs/PRIVACY-AND-SECURITY.md) before sharing the source or making it public.

## What it does

- Organize incoming files and refine existing collections, including selected subfolders of the working archive.
- Apply editable naming rules and collection-specific overrides; preserve meaningful original information and surface conflicts.
- Register independent, pinned and protected collections; index read-only archives.
- Preview proposals and execute approved file changes, with recorded history and undo where supported.
- Copy, verify and retrieve archived files; separately authorize removal of originals.
- Use a local SQLite catalog and optional local Ollama inference. Show operation progress and support compatible offline software snapshots.

This is a release candidate, not a validated production replacement for every 6.x feature. See [release instructions and limitations](START%20HERE.txt).

## Repository layout

```text
tidy7/            Production package (analysis, catalog, decision, rules, UI, transfer)
updater.py        Stable offline snapshot launcher
launch            macOS application launcher
macos/Info.plist   Application bundle metadata
VERSION.txt       Release version
requirements.txt  PyMuPDF and Pillow
tests/            Automated regression tests
tools/            App and update packaging utilities
docs/             Privacy notes and historical benchmark script
.github/workflows/ Automated Linux regression checks
```

## Development setup

Use Python 3.13 (the version used for the supplied Linux tests) with Tkinter available from the Python distribution or OS package manager. The application is intended for Apple Silicon macOS; the automated core tests also run on Linux. Windows is not supported by the native file-operation and updater code.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

PyMuPDF and Pillow are the two direct Python package dependencies. Other optional tools are detected on the local PATH: ExifTool, Tesseract, FFmpeg and FFprobe. Ollama uses a loopback HTTP endpoint; the existing model defaults are `qwen3.5:4b`, `qwen3-vl:4b-instruct`, and `qwen3-embedding:0.6b` (embedding-based features are not fully implemented in this release). Tests do not require model downloads or network access after dependencies are installed.

For a development GUI session use a separate catalog and keep file changes disabled until permissions are reviewed:

```sh
mkdir -p "$PWD/local-data"
TIDY_MAC_DATA="$PWD/local-data" python updater.py
```

This starts the actual launcher/UI against a new local catalog; it is not a sandbox for filesystem access. Use only disposable test folders. The application still resolves the real home directory and its configured protected root. Do not run concurrent versions against the same real archive.

## Build the macOS app

```sh
python tools/build_app.py
```

The generated ZIP in `dist/` contains `Tidy Mac 7.app`. Its launcher is the original 7.0 launcher: it expects the existing Tidy Mac private Apple Silicon runtime, and does **not** provision a runtime for a new installation. For a new developer, use the development setup above instead. The bundle is unsigned and unnotarized. The build script packages code, not Python dependencies or models.

## Build a compatible update

The installed 7.0 updater expects a complete 7.x code snapshot with the same catalog schema and unchanged launcher/dependency requirements. Change `VERSION.txt` in a working copy to the intended new version, run the tests, then run (example):

```sh
python tools/build_update.py --base-version 7.0
```

The generated `.tidyupdate` in `dist/` can be selected in Software Updates. This does not update the stable launcher or change dependencies. Checksums detect corruption, not publisher identity. Only install trusted packages. Incompatible schema or launcher changes need a separate installation strategy.

## Validation and limitations

The supplied 30 tests cover naming, archive permission rules, scoped analysis, cache behavior, undo, verified copy, legacy settings import and snapshot update logic. The CI workflow repeats these on Linux. Passing them does not validate native macOS behavior, live AI identification, APFS semantics, Finder Trash or external-drive transfers. The historical benchmark script in `docs/` requires the original private sample files and report; those are deliberately excluded. No live personal archive is used by the tests.

## Licensing

No license for this project has been selected or added in this repository. Before public distribution, choose appropriate project licensing and review the terms of all third-party dependencies and external tools. See the privacy notes before sharing.
