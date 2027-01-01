# Contributing to PandexAI

Thanks for helping. This document covers how the project is put together, how to run
it locally, what CI checks, and how a change goes from your branch to npm.

## The one rule that shapes everything

PandexAI splits data work into two halves:

| Half | Who does it | Where it lives |
|---|---|---|
| **Execution** - any number computed from data (counts, nulls, medians, joins) | Python / pandas, deterministically | `scripts/` |
| **Judgment** - interpreting results, deciding what matters, writing summaries | The AI CLI (Claude Code, Cursor, ...) | `SKILL.md`, `commands/*.md`, `.claude/commands/pandex.md` |

Every script prints a **single JSON object** to stdout and exits `0` on success or `1` with
`{"error": "..."}` on failure. The markdown files tell the AI which fields to read and
explicitly forbid it from recomputing or guessing them. If you change what a script
prints, you must update the matching markdown file in the same PR. That contract is
the product.

## Repository layout

```
bin/pandex.js              npx installer. "init" creates .pandex/venv, installs pandas+openpyxl, and copies
                           SKILL.md, commands/, scripts/, .claude/ into the user's project. "app" puts the scripts
                           into .pandex/program, writes the start file, and opens the app
scripts/
  discovery.py, command.py what counts as a data file, and reading a command line. Both work without pandas,
                           so that the app opens at once
  loaders.py               load_dataframe(path) -> (df, duplicate_column_names, notes)
  readers.py               the less common kinds of files, tables on web pages, records inside JSON documents
  extras.py                packages that only some people need, and how to get them
  storage.py               writing small files safely, and keeping keys and passwords
  sources.py               the web, folders and databases. Here every database is only read
  programs.py              Shopify, Google Analytics, Salesforce and others: how each is asked, and how its lists go on
  pdf_tables.py            finds the tables on the pages of a PDF
  saving.py                the only place that writes into a database, in one step at the very end
  fetch.py                 CLI entry: gets data from one of them and keeps it as a file
  cleaner.py               pure-pandas transforms + clean_dataframe() orchestrator, date and ID helpers
  clean.py                 CLI entry: clean_file(path) -> writes <name>_cleaned_results/*.xlsx, prints JSON.
                           Also holds what every entry script shares: open_table(), write_workbook(),
                           resolve_input_path(), run_command()
  gatherer.py              which columns connect the files (name AND value overlap), how to reach every file
                           without multiplying rows, then join, stack or linked sheets
  gather.py                CLI entry: gather_files(paths) -> writes <first>_gathered_results/gathered.xlsx
  formula.py               formulas for new columns: taken apart here and calculated with pandas, never run as a program
  preparer.py              the steps of prepare.py, each written as one line in plain words
  prepare.py               CLI entry: prepare_file(path, steps) -> writes <name>_prepared_results/prepared.xlsx
  sql.py                   CLI entry: every file is a table in DuckDB, which is told that there is nothing else
  checks.py                data-quality heuristics used by profile.py
  profile.py               CLI entry: per-column profile
  analyze.py               CLI entry: profile + correlations, trends, group comparisons, outliers
  calculate.py             CLI entry: one exact answer. Measures and groups as in visuals.py, conditions as in validator.py
  validator.py             rule parser and checker, automatic rules
  validate.py              CLI entry: validate_file(path) -> writes <name>_validated_results/failed_rows.xlsx
  comparer.py              row matching, cell differences, totals, periods
  compare.py               CLI entry: two files -> <new>_compared_results/comparison.xlsx, or two periods
  anomaly_finder.py        broken references, contradictions, extreme values, spikes and gaps
  anomalies.py             CLI entry: find_anomalies(paths) -> writes <first>_anomalies_results/anomalies.xlsx
  visuals.py               reads "total amount by month", suggests visuals, packs the data for the page
  figures.py, meanings.py  the key figures and the meaning of columns, which stand in text files next to the data
  forecaster.py            how a development goes on, and how well that worked for the past
  forecast.py              CLI entry: forecast_file(path) -> writes <name>_forecast_results/forecast.xlsx and a page
  chance.py                the tests of statistics, without another package
  difference.py, influences.py, customers.py   CLI entries, each writes a workbook with what it has found
  pivoter.py, pivot.py     a pivot table with all its totals, and the CLI entry that writes it as a workbook
  model.py                 several linked tables as one: which columns belong together, and every number
                           counted in the rows of its own table
  places.py, maps/         finds countries, states and towns, and draws them. The data is made by tools/build_maps.py
  dashboard.py             CLI entry: dashboard_file(path) -> writes <name>_dashboard_results/dashboard.html
  views.py, wording.py     what a chart shows, as plain data, and the sentence that says what is to be seen in it
  reporter.py, report.py   the same visuals as a PowerPoint, Word, PDF or Excel file, and its CLI entry
  dashboard_page.*         the page itself: HTML, CSS and plain JavaScript without libraries. The first half of
                           the script only calculates, and runs in Node.js for the tests
  app.py                   starts, finds and closes the app of a folder. "--serve" is the part that keeps running
  app_server.py            the app's own server, for one browser on this computer: the key, the addresses, the actions
  app_team.py              the server for colleagues: who may come in, which rows they see, the shared
                           dashboards, and nothing else
  app_online.py            the ways from outside of the network: locked files, and the tunnel
  lockbox.py, locked_page.*  a dashboard as a file that only opens with its password
  startup.py               lets the app start together with the computer
  app_http.py              what both servers have in common (headers, limits, the rules for pages)
  app_workspace.py         the folder as the app sees it: files, runs, reports, dashboards, keeping them up to date.
                           Runs the scripts above, each in a process of its own
  app_helper.py            a process that stays there between two jobs, with files loaded and databases signed in
  app_sources.py           connections, where each file came from, and fetching it again
  app_stores.py            which files are also kept in a database, and writing them again
  app_links.py             which tables of the folder are linked, and which version of each is used
  app_alerts.py, watch.py, messenger.py  the numbers that are watched, how they went on, and telling somebody
  app_sql.py               worksheets, their history, and answers that become files
  app_python.py, pythoner.py, drawn.py, matplotlibrc   the Python pages: the app's side, the process in which the
                           cells run, and how matplotlib draws into the page. Nothing else may start code from there
  app_pivots.py, app_figures.py, app_columns.py   what the pages with these names keep
  app_mailings.py          reports that are sent at a fixed time
  app_versions.py          the older versions of the files
  app_comments.py          what the owner and the colleagues write next to a dashboard
  app_prepare.py           the page on which a table is changed step by step
  app_chat.py              the chat: the AI's instructions and tools, what it gets to see, the loop, and the check of
                           its numbers. Changing the instructions or tools starts running chats anew
  app_ai.py                the connection to Claude (official package, installed on demand) or Ollama, and the key
  web/                     the app's pages. base.css has the colors, report.js turns reports into sentences,
                           app.js is the window, chat.js the chat, data.js "Add data", talk.js the comments, and prepare.js,
                           sql.js, python.js, pivot.js, figures.js, links.js, alerts.js, mailings.js, versions.js and
                           sharing.js the pages with these names. team.*, join.html and sign-in*.html are for colleagues
docs/                      the app page by page, all commands, why the numbers are right, and the pictures. The README
                           only shows the most important things and also stands on npm, so its links are whole addresses
claude/                    what is different in the plugin for the Claude app: SKILL.md, README, manifest, icon
tools/build_claude_plugin.py  puts claude/, commands/ and scripts/ (without the app) into dist/pandexai-for-claude.zip
tools/build_maps.py        makes scripts/maps/ from public data. Only needed when the maps should change
commands/*.md              per-command instructions for the AI (input, how to run, JSON fields, tone)
.claude/commands/pandex.md the /pandex slash command router
SKILL.md                   the top-level skill file the AI reads first
tests/                     pytest suite: unit tests, real-data end-to-end tests, CLI contract tests
real_data/                 unmodified public datasets (Titanic, UCI, OpenFlights, Northwind); see its README
examples/                  made-up shop data, a dashboard layout for it, and the finished dashboard. Build it again
                           after changing the page (see its README), and docs/dashboard.png with it
test_fixtures/             failure-path inputs only: empty file, corrupted .xlsx, latin-1 file, one hand-made edge case
```

The scripts use flat imports (`from loaders import ...`) on purpose: they are copied
into end-user projects as loose files with no package install, so they must run as
`python scripts/clean.py` from any working directory.

## Local setup

Requirements: Python 3.10+ and Node 18+.

```bash
git clone https://github.com/jahirulanik/pandexai
cd pandexai
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

Run the scripts directly against the fixtures:

```bash
python scripts/clean.py real_data/uci_adult_sample.csv
python scripts/gather.py real_data/northwind_customers.csv real_data/northwind_orders.csv
python scripts/profile.py real_data/titanic.csv
python scripts/validate.py real_data/titanic.csv --rule "Fare > 0"
python scripts/compare.py real_data/northwind_orders.csv
```

Output folders (`*_cleaned_results/`, `*_gathered_results/`, ...) are written next to the
input file. Don't commit new ones.

## Running the checks

| What | Command | Notes |
|---|---|---|
| Lint | `ruff check scripts tests tools` | `ruff check --fix` auto-fixes import order |
| Tests | `pytest` (or `npm test`) | With `pytest-xdist`, `pytest -n 4` is much faster. Real-data tests and CLI tests run the scripts as subprocesses, exactly like the AI does |

CI runs both on every push and PR (see below). Please run them before opening a PR.

## Writing tests

The rule: test against real data, not data invented to pass. There is no smoke test.

- **Real datasets** are the primary tests. `tests/test_real_data.py` runs `clean` and
  `gather` on the files in `real_data/` and asserts on the report. Expected numbers must
  be recomputed from the raw file inside the test with plain pandas, or be documented
  properties of the dataset (Titanic has 891 rows and 177 missing ages). When you fix a
  bug found on real data, add the dataset (or a contiguous slice of it) and a test that
  fails without the fix. `real_data/README.md` explains how to add one.
- **Pure transforms** (`cleaner.py`, `gatherer.py`, `checks.py`) get unit tests in
  `tests/test_cleaner.py` / `tests/test_gatherer.py`. Build a tiny `pd.Series` inline;
  assert both the transformed values and the change count.
- **The dashboard page** calculates in JavaScript what `visuals.py` calculates in pandas.
  `tests/test_dashboard.py` runs both on real data with random filters and compares every
  number, so a new kind of visual needs an entry in its `VISUALS` list, or a test in
  `tests/test_dashboard_more.py`. Those tests need Node.js and are skipped without it. How the
  page looks has to be checked in a browser.
- **Databases.** `tests/test_sources.py` puts SQLite behind a stand-in for every driver, so the
  queries are really carried out. Whether a real server accepts the connection has to be tried.
- **The app.** `tests/test_app.py` is mostly about who can reach what: the key, other web pages,
  paths that lead outside the folder, and what colleagues get to see. A new address in one of the
  servers needs a test there. `tests/test_app_report.py` runs the commands on real data and reads
  the sentences the app makes of them, so a new field in a report needs a sentence in
  `web/report.js` too. How the app looks has to be checked in a browser, in light and dark.
- **The chat.** `tests/test_app_chat.py` writes down what the AI says and checks everything around
  it. `tests/fake_ai.py` stands in for Anthropic and Ollama, and refuses what the real ones would
  refuse, above all a history that was changed afterwards. Whether an AI picks the right tool can't
  be tested that way: try new instructions with a real one.
- **The JSON contract** (field names, exit codes, output file names, friendly error
  text) is in `tests/test_scripts_cli.py`. `test_fixtures/` holds only inputs that cannot
  be downloaded: an empty file, a corrupted `.xlsx`, a latin-1 export, and one hand-made
  CSV that has a same-ID conflict and a fully empty row in the same file.
- Watch for **null handling**. pandas 3 uses a `str` dtype where `NaN != NaN` and
  `NA` comparisons are truthy. Counts must be computed with `_count_changes()` in
  `cleaner.py`, never with `(a != b).sum()` over a column that may contain nulls.
  We've been bitten by this three times.
- New file-format or edge-case inputs go in `test_fixtures/` and stay small (< 50 KB,
  `large_data.csv` is the one exception).

## Making a change

1. Branch from `main`: `git checkout -b feat/short-description` or `fix/...`.
2. Keep PRs focused on one command or one rule. A new cleaning rule is one PR; the
   docs update for it is part of the same PR, not a second one.
3. Add or update tests. If the JSON report gained or renamed a field, update
   `commands/<command>.md` so the AI knows about it.
4. **Do not bump the version.** Maintainers bump `package.json` + `pyproject.toml`
   together at release time.
5. Open the PR; the template will ask you to tick the checklist.

### Adding a new `/pandex` subcommand

1. `scripts/<name>.py` - CLI entry with a `main(argv)` that returns the report and is run
   through `run_command()`, plus a pure module (`scripts/<name>er.py`) with the pandas
   logic, following `validate.py` / `validator.py`. `run_command()` takes care of the JSON
   contract: dates, missing values, and plain-English errors.
2. `commands/<name>.md` - what it does, how to run it, which JSON fields to present,
   what to say to the user. Copy the structure of `commands/clean.md`.
3. Add a row to the table in `.claude/commands/pandex.md` and a line to `SKILL.md`.
4. Unit tests in `tests/test_<name>er.py`, and a real-data test in `tests/test_real_data.py`.
5. In the app: an entry in `COMMANDS` and `command_line()` in `app_workspace.py`, in `TOOLS` in
   `web/app.js`, and in `EXPLAIN` in `web/report.js` (`fetch`, `sql` and `prepare` have pages of
   their own instead). In the Claude plugin: a row in
   `claude/SKILL.md`. Tests fail if one of these is missing.
6. Nothing in `bin/pandex.js` needs to change: it copies whole directories.

### Adding a cleaning rule

Add a function `rule(series) -> (new_series, changed_count)` in `cleaner.py`, wire it
into the per-column loop in `clean_dataframe()`, add its count key to the
`columns_cleaned` report, and document that key in `commands/clean.md`. Rules must be
conservative: when unsure, leave the data alone and let the AI flag it. Find a public
dataset that needs the rule and add it to `real_data/` with a test; a rule nothing real
needs is a rule we do not add.

Mistakes we have already made, so you do not have to:

- Substring checks on column names. `"id" in name` matched `width` and `paid`. Use
  `is_id_column()`.
- Counting changes with `(before != after).sum()`. NaN never equals NaN, so every null
  cell counted as a change. Use `_count_changes()`.
- `pd.to_datetime(..., dayfirst=True)`. On pandas 3 it also turns `2024-01-05` into 1 May.
  Use `parse_dates()`, which works out the order from the whole column.
- Merging on raw keys. pandas matches missing keys with each other, and `7` never matches
  `7.0` or `"7"`. Compare `join_key()` or `combined_key()` values instead.
- Joining two "many" sides. One customer with 3 orders and 3 payments becomes 9 rows, and
  every total is three times too high. Only look things up where the key is unique.

## The app: design and safety

- Colors come from `web/base.css` only. They are one scale from spruce to mint, written in OKLCH,
  with persimmon for the one thing to do next. Text needs a contrast of 4.5:1 in both themes, and
  a state is never shown by color alone.
- Write what a button does ("Clean this file"), what went wrong and what helps. No technical words,
  no exclamation marks.
- Values from files only reach the page as text (`textContent`), never as HTML.
- The app's server listens on 127.0.0.1 and needs its key for everything. The team's server must
  never get a way to the files, the reports or the commands.
- A page for somebody who may only see some rows is made without the others. Hiding them in the page
  isn't enough, because everybody can read the source of a page.
- Only `saving.py` opens a connection that can write. It never replaces a table without the word for it
  in the request, and until the last step the old table is untouched.
- A program from the internet is only run if its fingerprint is the one written down in `app_online.py`.
  For a newer version, take it from the release page of Cloudflare and change both.
- Dashboards run in a sandboxed frame, because they hold data from files.
- The AI in the chat gets a tool only if the worst it can do with it is make a new file. Whatever it
  gets to see is put together in `app_chat.py`. The key never goes to the page, into the folder with
  the data, or into a log.

## Style

- Python: `ruff` with `E`, `F`, `I` rules, 120-column lines. No type-checker yet.
- Prefer plain functions over classes. No new runtime dependencies beyond pandas and
  openpyxl without a discussion first: everything gets `pip install`ed into every
  user's project. What only some people need goes into `extras.py`. Get it with `need("duckdb")`:
  the app installs it at that moment, and on the command line the error says how.
- Error messages shown to end users are plain English, no stack traces. Add new cases
  to `friendly_error_message()` in the relevant entry script.
- Commit messages: imperative, explain the *why* in the body if it isn't obvious.

## CI/CD

`.github/workflows/ci.yml` runs on every push to `main`, every PR, and on demand:

| Job | What it checks |
|---|---|
| `lint` | `ruff check`; `ruff format --check` is advisory only for now |
| `python-tests` | `pytest` on Python 3.10 and 3.13 across Ubuntu, Windows, macOS, plus 3.11/3.12 on Ubuntu. Python 3.10 gets pandas 2.x, 3.11+ gets pandas 3.x, so both are covered |
| `package-consistency` | `package.json` and `pyproject.toml` versions match; every `files` entry exists; tarball has no `__pycache__`, tests, real data, or sandbox |

`.github/workflows/release.yml` runs when a `v*.*.*` tag is pushed: it verifies the tag
equals the `package.json` version, re-runs the full CI workflow, publishes to npm with
provenance unless this version is there already, and creates a GitHub Release. Its text is the
part of the changelog about this version (`tools/release_notes.py`), and the plugin for Claude is
attached to it.

### Releasing (maintainers)

One-time setup, only if npm should get new versions from GitHub: create an npm **Automation**
token and add it as the `NPM_TOKEN` secret in a GitHub environment named `npm` (Settings -> Environments). Optionally add
required reviewers to that environment to gate publishes.

Per release:

```bash
git checkout main && git pull
# bump BOTH files to the same version
npm version 0.1.15 --no-git-tag-version
sed -i '' 's/^version = ".*"/version = "0.1.15"/' pyproject.toml   # macOS sed; drop '' on Linux
# add a section to CHANGELOG.md
git commit -am "Release 0.1.15"
git tag v0.1.15
git push origin main --tags
```

Without a token, run `npm login` and `npm publish` before you push the tag. The `Release`
workflow does the rest. If it fails at the verify step, the tag and
`package.json` disagree: delete the tag, fix, re-tag.

## Reporting bugs and proposing features

Use the issue templates. For bugs, a 3-5 row sample file that reproduces the problem
is worth more than any amount of description.

## License

By contributing you agree your contributions are licensed under the MIT License in
`LICENSE`.
