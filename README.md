# PandexAI

[![CI](https://github.com/jahirulanik/pandexai/actions/workflows/ci.yml/badge.svg)](https://github.com/jahirulanik/pandexai/actions/workflows/ci.yml)
[![npm](https://img.shields.io/npm/v/pandexai)](https://www.npmjs.com/package/pandexai)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Clean, combine, analyze, check and compare data files, and turn them into dashboards your whole team can open, with numbers you can trust.**

Every number is calculated by a real pandas script, never estimated by an AI. Use it in the
way that suits you:

| | For whom | How it starts |
|---|---|---|
| [**The app**](#the-app) | Everybody. Buttons instead of commands, works without any AI | `npx pandexai app`, afterwards a double-click |
| [**In Claude**](#in-claude) | People who use the Claude app. Add a file to the chat and say what you want | Add `pandexai-for-claude.zip` once |
| [**In your AI coding CLI**](#install) | Developers, with Claude Code, Cursor and similar tools | `npx pandexai init`, then `/pandex clean sales.csv` |

![The app: a list of orders on green and white striped paper, and next to it what can be done with it](docs/app.png)

## The app

In the folder where your files are (or an empty one), run:

```bash
npx pandexai app
```

It opens in your browser and puts a "Start PandexAI" file into the folder, for a double-click
the next time. It needs Python 3.10+ and Node 18+ on the computer. To get a newer version, run
`npx pandexai@latest app` in the same folder.

- **Drop a file into the window** and see what is in it: the rows, what each column holds,
  and how much is missing.
- **Clean, combine, check, compare, analyze** with a click. The choices are written as plain
  questions, and so is the result: "8 duplicate rows removed, 32 blanks filled". Every report
  is kept, and the new Excel files are one click away.
- **Make a dashboard**, change every chart in it without code, and give it your company's
  name, color and logo.
- **Share it with your team.** Turn on sharing, choose a password, and send your colleagues
  one address. They can filter and click through the dashboards from their own computers, but
  not change them, and they never see your files.
- **It stays up to date.** Replace a file with a newer one and its clean version and its
  dashboards follow, on your colleagues' screens too. What you corrected by hand in a clean
  file is never overwritten.

**What stays where:** the app runs on your computer and sends nothing anywhere. Only the
browser you started it in can use it. Colleagues reach a second, separate page that knows
nothing but the shared dashboards, and those hold only the columns their charts need. It is
made for the network of your office or a VPN, not for the open internet: the connection isn't
encrypted. The computer has to be on, with the app open, when somebody wants to look.

## In Claude

PandexAI is also a plugin for the Claude app. Claude understands what you want and explains
the result, and the same scripts do the calculating.

1. Download this repository and run `python tools/build_claude_plugin.py` in it. That writes
   the plugin to `dist/pandexai-for-claude.zip`.
2. In Claude, turn on **Settings > Capabilities > Code execution and file creation**.
3. Open **Plugins**, choose **Add**, then **Upload plugin**, and pick the ZIP file.

Then add a file to a chat and write, for example, "clean this and make a dashboard with
revenue per month and our ten best customers". Claude accepts files up to 30 MB. The file goes
to Claude like everything else you add to a chat. If it must not leave your computer, use the app.

## In your AI coding CLI

You type a command like `/pandex clean sales.csv`; a real pandas script does the work,
deterministically, and prints one JSON report. The AI never recomputes or estimates a number.
It only reads the report and explains it to you in plain English.

```
/pandex clean sales.csv                    # fix it: duplicates, missing values, formatting
/pandex gather orders.csv customers.csv    # combine files, or all sheets of a workbook
/pandex profile sales.csv                  # per-column stats and data-quality signals
/pandex analyze orders.csv                 # correlations, trends, group comparisons, outliers
/pandex validate orders.csv                # check it against your rules
/pandex compare january.csv february.csv   # what changed between two files, or two periods
/pandex anomalies orders.csv customers.csv # what doesn't fit, inside and between files
/pandex dashboard orders.csv               # an interactive dashboard to click through and edit
/pandex app                                # all of this as an app, with buttons
```

![A dashboard with key figures, a revenue line, bars per product and customer, and a heatmap of margins](docs/dashboard.png)

- **Input:** any `.csv`, `.xlsx` or `.json` file. Originals are never modified. CSV files
  from European Excel (semicolons, decimal commas, `31.12.2024`) work too.
- **Results** go to a new folder next to the input file. **`profile`/`analyze`** are
  read-only — nothing is written to disk.
- **No filename?** Every command automatically picks up whatever `gather` last produced
  in the project, so a `gather` → `clean` → `analyze` chain needs a filename only once.
- **One sheet of a workbook** is written as `sales.xlsx::February`.
- **Tested on real data:** UCI Adult, UCI Automobile, Titanic, OpenFlights and
  Northwind are in the repository and checked on every commit. See the results below.

## How it works

```mermaid
flowchart LR
    U([You]) -- "/pandex clean sales.csv" --> AI[AI coding CLI<br/>Claude Code, Cursor, ...]
    AI -- "reads SKILL.md +<br/>commands/clean.md" --> AI
    AI -- "runs" --> PY[".pandex/venv/python<br/>scripts/clean.py"]
    PY -- "writes" --> OUT[("sales_cleaned_results/<br/>cleaned.xlsx<br/>duplicates.xlsx<br/>conflicts.xlsx<br/>missing_values.xlsx<br/>empty_rows.xlsx")]
    PY -- "prints one JSON report" --> AI
    AI -- "plain-English summary,<br/>no recomputed numbers" --> U
    style PY fill:#1f6feb,color:#fff,stroke:none
    style AI fill:#8957e5,color:#fff,stroke:none
```

Every command follows the same shape, written into `SKILL.md` so the AI reads it first:

| | Who | Where |
|---|---|---|
| **Execution**: anything that computes a number (counts, medians, correlations, joins) | Python / pandas, deterministically | `scripts/` |
| **Judgment**: interpreting the report, deciding what matters, explaining it | The AI | `SKILL.md`, `commands/*.md` |

Every script prints a single JSON object and exits 0 on success, or exits 1 with
`{"error": "plain English reason"}`. The markdown files tell the AI which fields to
read and forbid it from estimating anything a script could compute.

## Install

Inside the project where your data lives:

```bash
npx pandexai init
```

This adds the `/pandex` commands. (For the app, see [above](#the-app).) It creates an
isolated Python environment at `.pandex/venv`, installs pandas and
openpyxl into it, and copies `SKILL.md`, `commands/`, `scripts/` and `.claude/` into
your project so the AI can find them. Requirements: Python 3.10+ and Node 18+.

**Upgrading:** run `npx pandexai@latest init` in the same project. If it replaces a file
that is different from the new one, the old one is kept in `.pandex/backup`. What changed
in each version is in the [changelog](CHANGELOG.md).

## `clean [file]`

Runs every column through the rules below, in order, then looks at the rows.

```mermaid
flowchart TD
    A[Load file<br/>CSV / Excel / JSON] --> B{Text column?}
    B -- no --> R
    B -- yes --> C["Blank-like markers to null<br/>'', N/A, NULL, ?, \N, -, --, none, ..."]
    C --> D[Trim whitespace]
    D --> E["Dates to YYYY-MM-DD<br/>(only if 90%+ of values parse;<br/>day or month first is worked out<br/>from the whole column)"]
    E --> F["Known categories<br/>m/male to Male, y/yes to Yes, t/true to True"]
    F --> G["Casing: pick the most common spelling<br/>north / North / NORTH to North"]
    G --> H["Numbers stored as text<br/>back to numbers"]
    H --> R[Row checks]
    R --> R1[Empty rows: every non-ID field blank]
    R --> R2[Exact duplicate rows]
    R --> R3["Conflicts: same ID,<br/>different data"]
    R --> R4[Rows with any missing value]
    R1 & R2 & R3 & R4 --> S["Fill remaining blanks<br/>numbers: median, text: 'Unknown'<br/>IDs: left blank"]
    S --> T[("cleaned.xlsx + review files")]
```

The results folder contains:

| File | Created when | Contents |
|---|---|---|
| `cleaned.xlsx` | always | Final data. AutoFilter on every column, auto-sized widths |
| `duplicates.xlsx` | exact duplicates found | Every copy, with a `reason` column |
| `conflicts.xlsx` | rows share an ID but differ elsewhere | The rows, with a `reason` listing the differing fields |
| `missing_values.xlsx` | some rows had blanks | The original rows before filling, with a `reason` listing the blank fields |
| `empty_rows.xlsx` | rows were blank apart from the ID | The removed rows |

Rules are deliberately conservative. A column is only treated as dates if at least
90% of its values parse; categories are only mapped when every value in the column
belongs to one known group; numbers with leading zeros (postal codes) stay text.
When the tool is unsure, it leaves the data alone and lets the AI flag it.

**Choosing how blanks are filled.** Say it in your own words, such as
`/pandex clean sales.csv, fill age with the average and leave notes empty`. The AI turns
that into `--fill age=mean --fill notes=leave`. The choices are `median`, `mean`, `mode`
(most common value), `zero`, `unknown`, `leave` and `value:<anything>`, for one column or
for all of them. The report always names the exact value that was used.

## `gather <file1> <file2> [...]`

Combines files into one workbook. A column is used as the join key only if its
**values** overlap, not just its name. Two files that both have a `notes` column will not
be joined on it. Run with no filenames and it auto-discovers every CSV/Excel/JSON file in
the project folder instead. Run with one workbook and it combines its sheets.

```mermaid
flowchart LR
    A[Load every file] --> S{Same columns?}
    S -- yes --> I["Stack the rows, with a<br/>source_file column"]
    S -- no --> B["Columns that mean the same<br/>customer_id, customerID, cust_id,<br/>or id in customers.csv"]
    I -- "other files left" --> B
    I --> G
    B --> C{"Do 30% of the values match, and<br/>is each unique in one of the files?"}
    C -- yes --> E["Outer join<br/>no rows dropped"]
    C -- "only together<br/>(date and store)" --> E
    C -- no --> F["Own sheet<br/>in the same workbook"]
    E & F --> G[("<first file>_gathered_results/gathered.xlsx")]
```

Every file can be linked through a different column. Give it the orders of January and
February, the customers and the products, and you get one table with every order, its
customer and its product.

Three things it refuses to do, because the result would look fine and be wrong:

- Join on a column that repeats in both files. 200 orders and 200 invoices sharing a
  `status` would become 20,000 rows.
- Put two lists about the same thing in one table, such as the orders and the payments of
  the same customers. Every order would be paired with every payment. The second list gets
  its own sheet.
- Join two lists just because both are numbered 1, 2, 3.

The report says what was rejected and why. If you know better, say so: "join them on id"
becomes `--on id`, and "on date and store" becomes `--on date,store`.

## `profile [file]`

A quick, read-only look at one file before deciding what to do with it. Reports, per
column: null percentage, unique-value count, mean/median/min/max for numeric columns,
top values for categorical ones, blank-like value counts, inconsistent casing, and
duplicate values. Nothing is written to disk.

## `analyze [file]`

Everything `profile` reports, plus the next questions a data analyst would ask:

| Analysis | What it does |
|---|---|
| **Correlations** | Pearson correlation between every pair of numeric columns (ID-like columns excluded), strongest pairs first |
| **Trends over time** | If a date column is found, buckets rows into an auto-picked period (day/week/month/year, based on how much time the data spans) and reports the first-vs-last period change, direction, and percent change |
| **Group comparisons** | For every categorical-shaped column, compares each numeric column's average across groups (e.g. "average order value by region"), highlighting the highest- and lowest-scoring group |
| **Outliers** | Classic IQR fences (1.5x interquartile range beyond Q1/Q3) per numeric column, with counts, percentages, and example values |

Entirely read-only.

## `validate [file]`

Checks a file against rules you write in plain words:

```
/pandex validate sales.csv amounts can't be negative and every order needs a customer
```

The AI turns each one into a rule like the ones below, and the script checks every row.
You get the number of rows that fail, their row numbers in Excel, and
`failed_rows.xlsx` with every one of them and the reason.

| Rule | Example |
|---|---|
| Compare with a number, a date or another column | `amount >= 0`, `order_date <= today`, `ship_date >= order_date` |
| Range | `age between 0 and 120` |
| Allowed values | `status in open, shipped, closed` |
| Unique, filled in | `order_id is unique`, `email is required` |
| Type | `price is a number`, `email is an email` |
| Pattern | `postcode matches \d{5}` |

Put the rules you always want in `pandex-rules.txt` in your project, one per line, and
`/pandex validate sales.csv` uses them automatically. Without any rules it runs a cautious
set of general checks: unique IDs, no negative prices or quantities, percentages between
0 and 100, real dates, nothing shipped before it was ordered.

## `compare <old> <new>` or `compare [file]`

- **Two files:** rows are matched by their ID (or by date and store, say), whatever order
  they are in. Reports added, removed and changed rows, how many cells changed per column,
  and the change in every total and average. `comparison.xlsx` lists every changed value,
  before and after.
- **One file with dates:** the newest month (or week, quarter, year) against the one
  before, and which groups are behind the change. A month that is still running is left
  out, since 6 days against 30 always looks like a collapse. Or pick two:
  `/pandex compare sales.csv 2024 with 2025`.

Only real differences count. `1.50` and `1.5`, extra spaces, and the same date written
another way are not changes.

## `anomalies [file1] [file2] [...]`

What doesn't fit, with every flagged row and the reason in `anomalies.xlsx`:

| Where | What it finds |
|---|---|
| **Between files** | References that lead nowhere (orders whose customer isn't in the customer list), and contradictions (the same customer in two countries) |
| **Over time** | Sudden spikes and drops compared with the periods around them, and periods with no rows at all |
| **In a column** | Values more than three times the interquartile range beyond Q1/Q3, twice as far out as the outliers in `analyze` |

## `dashboard [file]`

An interactive dashboard, like one in Power BI, from any data file. It is a single HTML file
that opens with a double-click, works without internet and sends nothing anywhere. The one
above is made from the made-up orders in [`examples/`](examples).

- **Everything is connected.** Filter by date or category, or click any bar, legend entry
  or table row, and every other number follows. Click a month to zoom in to its weeks.
- **Say what you want to see:** `/pandex dashboard sales.csv with revenue per month, margin by
  product and our best customers, in our green`. Say nothing, and it picks visuals that suit
  the data.
- **Or build it by hand.** "Edit dashboard" adds, changes, moves and removes visuals without
  code, with a live preview, and sets the title, color and logo.
- **Use it again.** "Save layout" writes `pandex-dashboard.txt`. With that file in the project,
  `/pandex dashboard` builds the same dashboard from next month's data, or a colleague's.
- **Share it.** Everyone who has the file can read the data inside it. `--locked` leaves out
  the editor and every column that isn't shown.

| You write | You get |
|---|---|
| `total amount`, `number of rows`, `number of different customer_id` | A key figure, with its change since the last complete month |
| `total amount by month`, `... by month and region`, `... as columns` | Lines or columns. A month that isn't over yet is drawn paler |
| `total amount by region`, `... by customer top 10` | Bars, biggest first |
| `total amount by region and product`, `average price by region and product` | Stacked bars, or a heatmap where adding up makes no sense |
| `total amount by channel as share` | Shares of the whole |
| `total profit / total amount by region in %` | A rate, calculated from the totals |
| `table of total amount, number of rows by region` | A table to sort |

The page calculates every click itself. Tests compare it with pandas on real data, for
hundreds of combinations of filters and visuals, and every number has to be the same.

## Results on real data

These datasets live in [`real_data/`](real_data/README.md) unmodified, and
[`tests/test_real_data.py`](tests/test_real_data.py) checks every number below on each
commit, recomputing the expected values from the raw files with plain pandas.

| Dataset | What is wrong with it | What `clean` did | Verified |
|---|---|---|---|
| **Titanic** (891 rows) | 177 missing ages, 687 missing cabins, lowercase sexes | Ages filled with the median (28), cabins with "Unknown", `male`/`female` mapped to `Male`/`Female`, PassengerId confirmed unique | no nulls left, numeric columns byte-identical to the input |
| **UCI Adult** (1500 rows) | every text cell has a leading space, `?` marks 244 missing cells, one exact duplicate row | 13,000+ cells trimmed, all 244 `?` cells found and filled, 1 duplicate removed and written to `duplicates.xlsx` | counts match an independent pandas scan of the raw file |
| **UCI Automobile** (205 rows) | `?` in price, horsepower and four other numeric columns, which makes pandas read them as text | `?` removed, columns converted back to numbers, gaps filled with each column's median (price: 10,295) | every affected column is numeric in `cleaned.xlsx`; no `?` remains |
| **OpenFlights airlines** (1500 rows) | MySQL `\N` for null in 1496 alias cells, `Y`/`N` flags | `\N` recognised as missing, flags mapped to `Yes`/`No` | no `\N` in the output, IDs unchanged |
| **Northwind customers + orders** | 24 of 91 customer lines and 176 of 830 order lines have an unquoted comma inside a company name, so pandas refuses the files | Malformed lines skipped and their line numbers reported; `gather` then joined the two files on `customerID` with a 1.0 overlap score | 654 orders, one row each, every order matched to its customer |

The commands also check each other. `compare`, run on the Titanic file before and after
`clean`, finds exactly the 177 ages, 687 cabins, 2 ports and 891 sexes that `clean` said it
changed, and nothing else. The Automobile file rewritten as a European CSV (semicolons,
decimal commas) cleans to the same result as the original. And the general checks of
`validate` raise no false alarm on any of these datasets.

Bugs in the tool found this way are fixed and covered by tests. Any column whose name
merely *contained* "id" (like `width`) was treated as an ID column, producing 190 false
conflicts on the Automobile data. `?` / `\N` / `NULL` were not recognised as missing values
at all. And cleaning the gathered Northwind file flagged 653 of its 654 orders as
conflicts, because a customer who orders twice looked like a duplicate.

## Project status

**Works today**

- All eight commands, as described above, on CSV, Excel and JSON, and the app with a button
  for each of them.
- Sharing dashboards with a team in the same network, with a password.
- Cleaning 100,000 rows takes about 15 seconds, including writing the Excel files.
- Non-UTF-8 files are read as Windows text, and the report says so.
- Malformed CSV lines are skipped and reported by line number instead of failing the file.
- Every JSON field the AI is told to present is covered by a test.

**Known limitations**

- A table has to start in the first row of its file or sheet, with the column names. If
  there is a title above it, the report says so.
- Old `.xls` files have to be saved as `.xlsx` first.
- If every date in a column works both ways round (`05/06/2024`), month first is assumed
  and the report says so. `--day-first` on `clean` turns it around.
- Malformed CSV lines are dropped, not repaired. The line numbers are in the report so
  you can fix them by hand.
- The scripts don't know that a number like a shipping-method code is a category rather
  than a quantity, so a correlation, trend or total involving one should be read with
  judgment, not taken at face value.
- A dashboard made with the command is a snapshot: new data means running the command again.
  In the app it follows its file. It holds up to 200,000 rows as they are. Above that, rows
  are summed per day and category first, which keeps every number exact, but the editor then
  only offers the columns that are shown.
- Sharing works inside a network. Colleagues outside of it need a VPN.

**Ideas for later**: a chat inside the app (with Claude, or a free model on your own computer),
an installer without Node and Python, several pages in one dashboard, maps, exporting results
to Notion.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). It covers the layout, how to run the tests,
what CI checks, how to add a cleaning rule or a dataset, and how releases work. The
short version:

```bash
git clone https://github.com/jahirulanik/pandexai && cd pandexai
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest            # 374 tests, about two minutes
ruff check scripts tests tools
```

Good first contributions: a public dataset that breaks a rule (add it to `real_data/`
with a failing test), a new blank-like marker you have met in the wild, or a category
group beyond gender / yes-no / true-false.

## License

MIT
