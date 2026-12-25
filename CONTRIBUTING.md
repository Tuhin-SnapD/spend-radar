# Contributing to Spend Radar

Thanks for taking a look. This is a small, deliberately dependency-light project: the batch pipeline is standard-library Python, the web app is FastAPI, and the dashboard is a single generated HTML file. That makes it quick to run and easy to reason about, and contributions are welcome as long as they keep it that way.

If you are picking up work, the open issues are written to be self-contained: each names the file and function, what happens now, why it matters, what a fix looks like, and the test that proves it. Start with one labelled **good first issue** if you want something scoped.

## Development setup

Requires **Python 3.11+**. Node 22 is only needed if you want to run the dashboard's inline-JavaScript check locally (CI does it for you).

```bash
git clone https://github.com/<your-fork>/spend-radar.git
cd spend-radar

# The batch pipeline needs nothing beyond the standard library.
python -m src.cli run

# The web app, tests and linter need a few extras.
pip install "fastapi>=0.115" "uvicorn>=0.30" "httpx>=0.27" "pytest>=8.0" "ruff>=0.6"
```

There is no build step and no virtualenv requirement; `pythonpath = ["."]` in `pyproject.toml` is what lets `pytest` and `python -m src.cli` import `src` from the repository root.

## Running the pipeline

```bash
python -m src.cli run      # clean -> load-db -> build -> verify
python -m src.cli clean    # rewrite data/processed/*
python -m src.cli load-db  # rebuild data/expenses.db from data/processed/*
python -m src.cli build    # regenerate dashboard/index.html
python -m src.cli verify   # reconcile raw, processed, SQLite and the dashboard
python -m src.cli serve    # FastAPI app on http://127.0.0.1:8000
```

`python -m src.cli run` must leave `git status` clean. `data/processed/*.csv`, `data/processed/cleaning_report.json` and `dashboard/index.html` are committed outputs, so a pipeline change that alters them has to include the regenerated files in the same commit. CI fails if a run dirties the tree.

## Running the tests

```bash
python -m pytest                 # the whole suite
python -m pytest tests/test_pipeline.py -q
python -m ruff check src tests   # lint (CI uses the same command)
```

CI runs, in order: `ruff check src tests`, `python -m src.cli run`, `git diff --exit-code`, `python -m pytest`, a `node --check` of the dashboard's inline JavaScript, then a Docker build and a `/healthz` smoke test against the container. If a change passes locally but fails CI, it is almost always the clean-tree check or the JavaScript syntax check.

## The rule that matters most: no silent data loss

The project's whole claim is that it never loses a row, a decision or a flag without telling someone. A pull request has to respect that, and it is the first thing a review will look for.

Concretely:

- **Quarantine, do not drop.** A row that fails validation goes to `quarantine_queue` with its original CSV line number. Do not `continue` past a bad row without recording it.
- **Never overwrite a human decision.** Review statuses, notes and promotions survive a pipeline run. If you write to SQLite, make sure the write survives `python -m src.cli run` — that command rebuilds `transactions` from the CSVs, so anything held only in that table is gone. Promotions are the worked example: they live in `promotions` and are re-applied by `src/load_db.py`.
- **Do not truncate an export or a response.** If a result set can be larger than one page, page it and say how many rows there are (`X-Total-Rows` on the CSV export) rather than quietly returning the first N.
- **Make `verify` able to catch you.** Any new derived state needs a reconciliation check in `verify_pipeline`, so a mismatch fails the build instead of surfacing as a wrong number in a QBR.
- **Say what changed when behaviour changes.** The README states the project's real limits; if you add or remove one, update it in the same PR.

If a fix would make the project quieter about a problem, it is probably the wrong fix.

## One issue per pull request

- **One issue, one pull request.** Keep them small and single-purpose; a PR that fixes three unrelated things is hard to review and hard to revert. If you find a second bug while working, open a second issue.
- Reference the issue in the PR description (`Fixes #12`) so it closes on merge.
- Describe the change, then **the test that proves it**. A behaviour change without a test will be sent back.
- Commit messages follow the history: `fix:`, `feat:`, `docs:`, `chore:`.
- Do not reformat unrelated files, rename public functions, or bump dependencies in a bug-fix PR.

## Reporting a bug

Open an issue with the shape the existing ones use: the file and function involved, what happens now (a command and its output is ideal), why it matters, and what a correct fix would look like. A reproduction against `python -m src.cli run` or a `TestClient` snippet is worth more than a paragraph of description.

Security issues should not be filed as public issues; contact the maintainer directly instead.

## License

By contributing you agree that your work is released under the [MIT License](LICENSE).
