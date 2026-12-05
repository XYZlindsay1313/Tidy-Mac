# Privacy and security

This repository preserves the personalized 7.0 release, including defaults intended for its original user. Do not publish it without reviewing and, if necessary, replacing these values:

- `tidy7/evidence.py`: hard-coded names of two vessel permit holders.
- `tidy7/fcc.py`, `tidy7/decision.py`, `tidy7/analysis.py`, and `tidy7/rules.py`: named vessel, named personal collection, identifying terms and research titles.
- `tidy7/catalog.py`, tests, launcher documentation and `macos/Info.plist`: the specific protected project, default archive name and related organizational conventions.

No actual archive, original media, database, report containing filenames or credentials is packaged. The legacy benchmark refers to a development directory and private data that are not included. `.gitignore` reduces accidental inclusion of common generated files and local data, but is not a security boundary: review every staged file before pushing. Never copy the live Application Support directory into the repository.

The updater installs executable Python snapshots from explicitly selected local files. Hash validation is not code signing. Do not install untrusted snapshots. The original application is unsigned and unnotarized. The software does not have a general-purpose security audit. Native macOS permission enforcement and file operation behavior are not independently verified by Linux tests.

Keep a separate backup before authorizing changes or removing local archive copies. Migration is not backup when only one copy remains. Protection settings should be verified before enabling file changes.
