# Contributing to OTA-Gate

Contributions that improve reliability, honesty of reporting, test coverage, and cross-platform reproducibility are welcome.

## Development Setup

Use Python 3.12–3.14 (matching `requires-python = ">=3.12,<3.15"` in `pyproject.toml`) and Node.js 20+ for the web frontend. Do not reintroduce standalone `requirements*.txt` or `Makefile` wrappers; dependencies are managed via `pyproject.toml` and pinned scientific constraints in `constraints.txt`.

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -e ".[dev]" -c constraints.txt
cd web; npm ci; cd ..
python scripts\build_web.py
```

### Linux / macOS (bash)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]" -c constraints.txt
cd web && npm ci && cd ..
python3 scripts/build_web.py
```

## Verification Checks

Run all checks locally before opening a pull request targeting `develop`:

```bash
ruff check src tests scripts
ruff format --check src tests scripts
mypy src tests scripts
mypy --platform linux src tests scripts
pytest -q
cd web && npm run build && npm run test:e2e
python scripts/run_ci_locally.py
```

On Windows PowerShell, substitute `;` instead of `&&` when chaining frontend build and test commands (`cd web; npm run build; npm run test:e2e; cd ..`).

To intentionally refresh tracked UI screenshots under `docs/assets/screens/` and `docs/assets/fallback/`, set `UPDATE_SCREENSHOTS=1` (`cd web && npm run screenshots`). Normal `npm run test:e2e` runs verify the live UI without mutating tracked screenshots.

## Immutable Repository Artefacts

Do not alter or overwrite the following frozen files and refs unless explicitly developing calibrated replacements in a separate documented change:

- `golden/` (`corpus.npz`, `results.json`, `summary.csv`, `manifest.json`, `automut_screen.json`)
- `results/` (`results.json`, `summary.csv`, `stream.json`, `sensitivity.json`)
- `config/` (`blocks.yaml`, `impact_graph.yaml`, `oracle.yaml`, `tiers.yaml`)
- `research/` reference prototype
- Git tag `baseline` (`9ce86f4`) and the `39` `release/*` branches

## Pull Requests and Commit Style

- Follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `perf:`, `docs:`, `test:`, `chore:`, `ci:`).
- Ensure every documented CLI command runs on both PowerShell and bash.
- Preserve honest reporting boundaries: never label a `GO` result as proof of safety, preserve `MC/DC: not measured` until structural instrumentation is built, and never display runner-local absolute paths in user-facing reports or UI output.
