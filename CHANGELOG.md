# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- The bar on the left can be folded to a strip of signs, with its button or Ctrl B. The mouse slides it out over
  the page when you need it. In a small window it is folded from the start.

### Changed
- Slim scroll bars in the colors of the app, also in dashboards.
- The README is short now and shows what PandexAI does in pictures. The details have pages of their own in `docs/`:
  the app page by page, all commands, and why the numbers are right.
- Dashboards that were made with an older version get the new page by themselves, not only when their data changes.

## [0.6.0] - 2027-01-01

### Added
- Pivot tables, like in Excel. Drag columns to the lines, the top or the filters, open and close groups,
  show percent of the line, the column or everything, and click on a number to see the rows behind it.
  They can be saved as an Excel file or put on a dashboard. On the command line: `/pandex pivot`.
- Key figures of your own. `Margin = total profit / total amount in %` is written down once, in the app or
  in `pandex-figures.txt`, and used by its name in charts, calculations, alerts, pivot tables and the chat.
- Finished reports. "Save as" turns a dashboard into a PowerPoint, Word, PDF or Excel file, with real charts
  and a sentence that says what is to be seen. "Scheduled mails" sends it by itself, such as every Monday at
  7:00, with the newest data. On the command line: `/pandex report`.
- `/pandex forecast`: how a number will probably go on, with the range in which it lies in 8 of 10 cases, and
  how far off such a forecast was in the past. In a dashboard: `total amount by month forecast 3`.
- `/pandex difference`: whether groups really differ or only by chance. `/pandex influences`: how much of the
  differences each column explains.
- `/pandex customers`: who comes back, the best customers, the good ones who have gone silent, and which few
  products bring 80% of the sales.
- Business programs as a source: Shopify, WooCommerce, Google Analytics, Salesforce, HubSpot, Stripe, Airtable,
  and any other program that gives out JSON on the web. Lists that come in several parts are put together.
- Tables from PDF files, also when they go on over several pages.
- A Python page that works like Jupyter, with charts of matplotlib, a list of what is in memory, and
  notebooks that can be opened and saved. Code only runs when you press the button, and in a new folder you
  are asked first. The chat can't use it.
- Older versions. Whenever a file changes, also in Excel, the version before is kept. "Versions" shows what
  has changed since, brings it back, or saves it as a file of its own. Removed files can be brought back too.
- Hidden columns. For each colleague you decide which columns they don't get, such as salaries. Their pages
  don't hold them at all. `--hide salary` does the same for a dashboard that is made with the command.
- Comments next to a dashboard, by you and your colleagues, and a place to write down what each column means.
- The chat knows key figures, forecasts, tests and customers.

### Changed
- The bar on the left is sorted: files, dashboards, tools, and what goes to other people.
- A window that is opened while another one is still loading isn't turned away any more.

### Security
- The processes in which the app reads files didn't leave out the folder with the data when they looked for
  their own parts. A folder from somebody else with a file called `pandas.py` in it could have run code that
  way. Now they never look there.

## [0.5.0] - 2026-12-31

### Added
- Linked tables. A dashboard can use several files at the same time, such as orders, customers,
  products and returns. The page "Linked tables" suggests which columns belong together, and
  `/pandex dashboard orders.csv --with customers.csv` finds the links by itself. Every number is
  counted in its own table, so nothing counts twice.
- Two numbers next to each other, also from different tables: `total amount vs total target by month`.
- Maps: `map of total amount by country`, by state or by city, or by any place with a latitude and a
  longitude. They are drawn in the page itself and load nothing from the internet.
- Charts from SQL. An answer can be shown as a chart, and the chart put on a dashboard.
- Alerts in the app. A number is watched for each day, week or month, or for all rows, and you are
  told when it is below or above a limit, changes suddenly, or is unlike it usually is: on the
  computer, by mail, or in Slack, Teams, Discord or Google Chat. Before you save an alert, you see how
  often it would have rung until now.
- Private rows. Colleagues can sign in by themselves instead of sharing one password, and you decide
  which rows each of them sees. Their pages hold no others. `--only "region = North"` does the same for
  a dashboard that is made with the command.
- Dashboards outside of the network: as a file that only opens with the password, kept up to date in a
  shared folder or on a web space, or with an address on the internet through a tunnel of Cloudflare.
  The address is only shown when it works, because Cloudflare needs some time to make it known.
- "Keep PandexAI running" in the settings: it goes on fetching data, watching alerts and sharing when no
  window is open, and starts together with the computer.
- Big tables. The app shows about how many rows a table of a database has. The database can add it up by
  day and category, so that only the sums are fetched, or up to 20,000,000 rows are kept as a Parquet file.
- "Put it in a database" writes a table into Snowflake, SQL Server, PostgreSQL or MySQL, and again when the
  file changes, if you want that. Nothing there is replaced without asking.
- The chat knows linked tables and maps, and can set an alert.
- A button "Open PandexAI" on the page that says that it has no key.

### Changed
- Results with more rows than Excel can hold are saved as CSV files. Before, they were refused.
- Combining files is only refused for too many rows if the rows would multiply.
- The page "Team" is new, and holds all of this.

## [0.4.0] - 2026-12-28

### Added
- A chat in the app. Write "clean this file and show our best customers", and the AI does it
  with the same commands as the buttons, shows every step, and explains the result.
  - Each company chooses who answers: Claude with its own key, or a free model on its own
    computer with Ollama, which the app downloads. Everything else works without an AI.
  - Numbers in an answer are compared with the results. One that nobody calculated is marked.
  - The AI only gets file names, columns and shortened results, never a whole file. It can't
    change or delete files, share dashboards or go to addresses on the internet.
  - What talks to Claude (Anthropic's official package) is installed when somebody connects
    Claude, and not before.
- `/pandex calculate [file]`: one exact number, a ranking, a development over time, or the rows
  that meet conditions, such as `--what "total amount" --by customer --only "year = 2025"
  --top 10`. A value the file doesn't have is an error and never a 0. `--save` keeps the
  complete result as a workbook. In the app it is the button "Calculate".
- "Add data" in the app, and `/pandex fetch`: a file or a table from the web, links from Google
  Sheets, OneDrive, SharePoint, Dropbox and GitHub, a whole folder as one table, a table that was
  copied, and databases (Snowflake, SQL Server, PostgreSQL, MySQL, others through ODBC).
  - Everything becomes a file in the folder, so all commands work with it. It can be fetched again
    with one click, or by itself while the app is open, and dashboards follow.
  - Databases are only read. Passwords are kept like the key of the chat, and never appear on a
    command line.
- `/pandex prepare [file]` and the page "Prepare": change a table step by step, like Power Query.
  Rename, split, join, filter, sort, replace, fill, look up in another file, group, unpivot, pivot,
  and formulas like in Excel and Power BI. The steps are done again when the file changes.
- `/pandex sql "<query>"` and the page "SQL": every file is a table. Worksheets with completion, a
  history, and a look at every column of an answer. An answer can be saved as a file that follows
  its files, also with `create table x as select ...`. A worksheet can ask a connected database too.
- More in dashboards: several pages, notes, comparisons with last year, running totals, growth,
  moving averages, goals, formulas with `+ - * /` and brackets, and areas, donuts, treemaps, funnels,
  waterfalls, matrices with totals, scatter plots and histograms. Tables have quiet bars, and the
  numbers of every chart can be saved for Excel.
- More kinds of files: `.xls`, `.xlsb`, `.xlsm`, `.ods`, `.tsv`, `.jsonl`, `.xml`, `.parquet`, SQLite,
  Stata and SAS, and JSON documents with the records somewhere inside.
- The chat can prepare tables, ask in SQL, and fetch a file again that the person has added.

### Changed
- What only some people need is installed when it is used for the first time: DuckDB for SQL and
  Parquet, the driver of a database, and the reader for old Excel files. pandas and openpyxl are
  still the only packages that everybody gets.
- Dates without a time are written to Excel files as days, without 00:00:00.
- In the app, a report comes before its buttons when there is no room for both side by side.

### Fixed
- Dropping a file into the app that isn't a table, such as a PDF, now says so. Before, it said
  that the file might be open in another program.

## [0.3.0] - 2026-12-27

### Added
- `npx pandexai app`: PandexAI as an app in the browser, with buttons instead of commands and
  without any AI. Drop files into the window, clean, combine, check, compare and analyze them,
  and read the result in plain words. It runs only on your computer and starts with a
  double-click after the first time. `/pandex app` opens it from an AI CLI.
  - Dashboards for the whole team: turn on sharing and colleagues open them in their own
    browser with one address and a password. They get only the columns the charts use.
  - A cleaned or combined file, and every dashboard, is made again when the file it comes from
    changes. A clean file that was corrected by hand is left alone.
  - The company's name, color and logo are set once, for every new dashboard.
- PandexAI as a plugin for the Claude app: `python tools/build_claude_plugin.py` writes
  `dist/pandexai-for-claude.zip`. Add a file to a chat and say what you want.
- `/pandex dashboard [file]`: an interactive dashboard in a single HTML file that works
  without internet. Key figures with their change, line, column, bar, stacked, share and
  heatmap charts, and tables. Clicking a bar or a month filters everything else.
  - Without any instructions it picks visuals that suit the data. Or say what you want:
    `total amount by month`, `total profit / total amount by region in %`.
  - "Edit dashboard" in the page adds, changes, moves and removes visuals without code,
    sets the title, color and logo, and saves the result as a new file.
  - The layout can be kept in `pandex-dashboard.txt` to build the same dashboard from new
    data, or from another company's.
  - `--locked` leaves out the editor and every column that isn't shown, for sharing.

### Changed
- A dashboard made from a cleaned or combined file is named after the original file, not
  "Cleaned" or "Gathered".

## [0.2.0] - 2026-12-26

### Fixed

Results that were wrong without any warning:

- `gather`: two files that each have their own `id` (customers and orders, the usual
  database export) were joined on it, giving order 5 to customer 5. `customers.id` is now
  matched with `orders.customer_id`, and two plain `id` or row-number columns that only
  count 1, 2, 3 in each file are no longer joined on.
- `gather`: joining on a column that repeats in both files multiplied the rows (200 rows
  and 200 rows sharing a `status` became 20,000). Such columns are now rejected.
- `gather`: rows with a missing key were matched with each other. Keys that differ only in
  case or spacing counted as a match when choosing the column, but then weren't joined.
- `gather`: with two equally good columns, the one joined on changed from run to run.
- `gather`: of two files with the same name (`sales_cleaned_results/cleaned.xlsx` and
  `cost_cleaned_results/cleaned.xlsx`), only one ended up in the workbook.
- All commands: codes with leading zeros (`01067`) lost them when a column held nothing else.
- All commands: CSV files separated by semicolons, as saved by Excel in much of Europe,
  lost columns. They are now read correctly, including decimal commas.
- All commands: if the first row of a CSV had too many fields, every column was shifted.
- `clean`: in a column with `13/06/2024` and `01/06/2024`, the second became 6 January. The
  day/month order is now worked out from the whole column, and reported if it is unclear.
- `clean`: the time of day was cut off timestamps.
- `clean`: a missing ID was filled with the median ID, which belongs to someone else. IDs
  are now left blank.
- `clean`: filling a blank could make two different rows identical, and one was removed.
- `clean`: in gathered files, every order of a repeat customer was reported as a conflict.
- `clean`: a column holding only `m` (metres) was turned into `Male`.
- `clean`: with pandas 3, a column with month names (`Jan`, `Feb`) became `0001-01-01` and
  `0001-02-01`.
- `gather`: files were joined on any number column they both had, such as `visitors`, if
  its values happened to be unique. Numbers now only count if the column is named like an
  identifier (`invoice`, `zip`, `year`).
- `malformed_rows_skipped` also counted rows that were too short, though they were kept.

Crashes and other problems:

- `profile` and `analyze` failed on Excel files with dates in repeated rows, and `clean`,
  `profile` and `analyze` on nested JSON and on dates with different time zones.
- `gather` with no filenames also picked up `package.json` and Excel's `~$` lock files.
- `clean` took minutes on large files with repeated IDs. 100,000 rows now take about 15
  seconds.
- `clean` no longer relies on a pandas feature that is announced to be removed.
- Text starting with `=` became a live formula in the resulting workbook.
- `npx pandexai init` replaced files of the same name in the project (`scripts/clean.py`)
  without keeping a copy. They are now saved in `.pandex/backup`. It also checks for
  Python 3.10+, and finds Python through the `py` launcher on Windows.
- `.xls` files were documented as supported but could not be read. There is now a message
  explaining how to convert them.

Also fixed since 0.1.14:

- `clean`: columns whose name merely contained "id" (`width`, `valid`, `paid`, `holiday`)
  were treated as the ID column. On the UCI Automobile data this produced 190 false
  "conflicting duplicate" rows. Only whole-word ids count now (`id`, `order_id`,
  `Order ID`, `customerID`, `PassengerId`).
- `clean`: `?`, `\N`, `NULL`, `#N/A`, `--`, `nil`, `missing` are now recognised as
  missing values. Previously 244 `?` cells in a UCI Adult sample and 1496 `\N` cells in
  OpenFlights data survived untouched.
- `clean`: numeric columns that pandas read as text because of a missing marker
  (`price` with a `?`) were filled with the string "Unknown". They are converted back to
  numbers and filled with the median; the report shows `converted_to_numeric`.
- `gather`: results were written into the current working directory instead of next to
  the first input file.
- `clean`: `whitespace_trimmed`, `categories_standardized` and `dates_standardized`
  counts in the JSON report no longer include null cells (NaN != NaN was being counted
  as a change; more visible under pandas 3's `str` dtype).
- `npx pandex init` success message referenced the removed `scan` command.
- npm tarball no longer includes `__pycache__` bytecode.
- `clean`'s no-filename fallback could return a path with mixed `\` and `/` separators
  on Windows, since joining a path doesn't normalize slashes already inside a string.
  Fixed with `os.path.normpath`.

### Added
- `/pandex validate [file]`: checks a file against rules like `amount >= 0`,
  `order_id is unique` or `ship_date >= order_date`, given in the command or kept in
  `pandex-rules.txt`, and writes every failing row to `failed_rows.xlsx`. Without rules it
  runs general checks picked from the column names and types.
- `/pandex compare <old> <new>`: added, removed and changed rows between two files, matched
  by ID, with every changed value in `comparison.xlsx`. With one file, it compares the two
  newest complete periods (or any two with `--between`) and shows which groups moved.
- `/pandex anomalies [files]`: references between files that lead nowhere, contradicting
  values, spikes, gaps over time, and extreme values, with the flagged rows in `anomalies.xlsx`.
- `clean --fill`: choose how blanks are filled, for one column or all of them. The report
  now names the strategy and the exact value used.
- `clean --day-first`: for dates that work both ways round.
- `gather` matches differently written column names (`cust_id`, `customerID`, `customer_no`,
  `id` in `customers.csv`), stacks files with the same columns, and accepts `--on` to choose
  the column. It reports rows without a match, and why a column was rejected.
- `analyze` includes numeric columns that contain markers like `?`.
- `profile` run with no filename uses the last gathered file, like every other command.
- `gather` links three or more files through different columns (orders with customers and
  with products), stacks files with the same columns before joining them with others, and
  joins on several columns together (`date` and `store`) when no single one identifies a
  row. A second list about the same thing (orders and payments of the same customers) is
  kept on its own sheet, because in one table every order would be paired with every payment.
- `gather book.xlsx` combines the sheets of one workbook.
- Every command can read one sheet of a workbook: `sales.xlsx::February`. Without that, the
  first is read, and the report names the others.
- `compare` also matches rows by a date together with something else (date and store).
- Excel sheets with a title above the table: the report warns that the column names
  weren't found.
- `/pandex profile <file>`: read-only per-column statistics and data-quality signals
  (nulls, blank-like values, inconsistent casing, duplicate values) for a single file.
  Nothing is written to disk.
- `/pandex analyze [file]`: the full read-only analysis - everything `profile` reports,
  plus correlations between numeric columns, trends over time (when a date column is
  found, bucketed into an auto-picked day/week/month/year period), group-by comparisons
  ("average order value by region"), and outlier flagging (IQR fences). Falls back to
  the last gathered file when run with no filename, same as `clean`.
- `gather` with no filenames auto-discovers every CSV/Excel/JSON file in the project
  folder and combines them, instead of requiring filenames every time.
- `gather` remembers its own output, so `clean` and `analyze` run with no filename
  automatically pick up and operate on whatever `gather` last produced.
- CSV files with a few malformed lines (unquoted commas, typical of SQL exports) are
  read anyway; the lines are skipped and reported as `malformed_rows_skipped` and
  `malformed_row_numbers`. `gather` reports the same per file under `file_notes`.
- `real_data/`: unmodified public datasets (Titanic, UCI Adult, UCI Automobile,
  OpenFlights airlines, Northwind customers and orders) with a README of sources.
- pytest suite (`tests/`): real-data end-to-end tests whose expected values are
  recomputed from the raw files, unit tests for every transform, and CLI contract tests.
- GitHub Actions CI (lint, Python 3.10-3.13 on Linux/Windows/macOS, package
  consistency) and a tag-driven npm release workflow.
- README diagrams of the architecture, the `clean` pipeline and the `gather` decision,
  plus a results table on the real datasets.
- `CONTRIBUTING.md`, PR template, issue templates.
- `pyproject.toml` now declares dependencies, ruff and pytest config; version aligned
  with `package.json`.

## [0.1.14] - 2026-09-16

- Add `/pandex gather`: joins files on a real shared column (name + value overlap),
  falls back to linked sheets if no reliable connection exists.
- `cleaned.xlsx` always saved as .xlsx with AutoFilter.
- Review files (duplicates, conflicts, missing_values, empty_rows) saved as formatted .xlsx.
- Conflict detection for same-ID rows with differing data.
