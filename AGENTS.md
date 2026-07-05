# AGENTS.md — medicens-in-danger

This file governs all AI coding agents working on this repository.

## Git workflow

- **Never push directly to `main`.** All changes must be developed on a feature branch and merged via pull request.
- Branch names: `fix/`, `feat/`, `chore/`, `refactor/` prefix with a short kebab-case description (e.g. `fix/kyokyu-url-discovery`).
- Keep commits atomic and use conventional commit messages (`fix:`, `feat:`, `chore:`, `refactor:`, `docs:`).

## Before making changes

1. Read the existing code and match its style and patterns.
2. Run `python3 etl/fetch.py && python3 etl/build.py` to verify data pipeline integrity.
3. If changing a URL or external source, verify it responds 200 before landing the fix.

## Code style

- Python 3.11+, standard library preferred over heavy dependencies.
- Astro + vanilla JS on the frontend.
- Keep ETL scripts idempotent (skip existing files unless `--force`).
- Prefer `pathlib.Path` over `os.path`, `urllib.request` over `requests`.

## Data sources

All data comes from MHLW open data (政府標準利用規約 2.0) and JGA member company self-disclosures.
Never commit data/raw/ files to git — CI regenerates them.
