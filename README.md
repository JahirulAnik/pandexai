# PandexAI

[![CI](https://github.com/jahirulanik/pandexai/actions/workflows/ci.yml/badge.svg)](https://github.com/jahirulanik/pandexai/actions/workflows/ci.yml)
[![npm](https://img.shields.io/npm/v/pandexai)](https://www.npmjs.com/package/pandexai)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Get data from files, the web, databases and business programs, put it in order, and turn it into dashboards and reports for your whole team, with numbers you can trust.**

Every number is calculated by a real pandas script, never estimated by an AI. Use it in the
way that suits you:

| | For whom | How it starts |
|---|---|---|
| [**The app**](#the-app) | Everybody. Press buttons, or write what you want in your own words. Works without any AI too | `npx pandexai app`, afterwards a double-click |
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
  and how much is missing. Or [get the data](#getting-data) from the web, a folder or a database.
- **Clean, combine, check, compare, analyze** with a click. The choices are written as plain
  questions, and so is the result: "8 duplicate rows removed, 32 blanks filled". Every report
  is kept, and the new Excel files are one click away.
- **[Prepare](#preparing-a-table)** a table step by step, like Power Query in Power BI.
- **Calculate** what you want to know: a total, the ten best customers, sales per month. Or
  drag the columns of a [pivot table](#pivot-tables) around, like in Excel.
- **[Understand it](#forecasts-tests-and-customers):** how the sales will probably go on, whether a
  difference is real or chance, what influences a number, and which customers don't come back.
- **Write your own** [SQL](#asking-in-sql), like in Snowflake, or [Python](#python), like in Jupyter.
- **[Key figures](#key-figures)** such as the margin are explained once, and then used by their name
  everywhere.
- **[Link tables](#linked-tables)** that belong together, and one dashboard uses the orders,
  the customers and the products.
- **Make a [dashboard](#dashboard-file)** with several pages and maps, compare this year with the
  last one, change every chart without code, and give it your company's name, color and logo.
- **[Finished reports](#reports-and-mails)** as PowerPoint, Word, PDF or Excel, by mail every Monday
  at 7:00 if you like.
- **Or just say it.** Open the [chat](#the-chat) and write "clean this and show our best
  customers".
- **[Alerts](#alerts)** tell you when a number gets too high, too low, or unlike it usually is.
- **[Share it with your team](#sharing-with-your-team).** They can filter and click through the
  dashboards from their own computers, but not change them, and they never see your files. You
  can decide for each person which rows they see.
- **It stays up to date.** Replace a file with a newer one and its clean version and its
  dashboards follow, on your colleagues' screens too. What you corrected by hand in a clean
  file is never overwritten.
- **Nothing gets lost.** Whenever a file changes, also in Excel, the version before is kept. "Versions"
  shows what has changed since, and brings it back.

**What stays where:** the app runs on your computer and sends nothing anywhere, unless you
connect its chat to Claude, let it send alerts or reports by mail or to a chat, or share dashboards
outside of your network. When you add data from the web, a program or a database, it asks only that place. Only the
browser you started it in can use it. Colleagues reach a second, separate page that knows
nothing but the shared dashboards, and those hold only the columns their charts need.

### Getting data

Press **+** next to "Files". Whatever you add becomes a file in your folder, and everything
works with it as usual. Where it came from is only read.

| From | What you can add |
|---|---|
| **This computer** | Excel (also `.xls` and `.xlsb`), CSV, OpenDocument, JSON, XML, Parquet, SQLite, Stata and SAS files. Tables in a PDF, if a program has made it (scans don't work). A whole folder, with all its files under each other. A table you copied from Excel, an email or a web page |
| **The web** | The address of a file, or of a page with a table on it. Links from Google Sheets, OneDrive, SharePoint, Dropbox and GitHub |
| **A program** | Orders, products and customers from Shopify and WooCommerce, visits from Google Analytics, Salesforce, HubSpot, Stripe, Airtable, and any other program that gives out JSON on the web |
| **A database** | Tables, views and queries from Snowflake, SQL Server, PostgreSQL, MySQL and MariaDB, and others through ODBC |

Press "Fetch now" for the newest numbers, or let the app fetch them every 15 minutes, every
hour or every day. Dashboards follow by themselves. With "Keep PandexAI running" in the settings
this goes on when no window is open, and after the computer was started again. For a program you
make a key there, which only needs to read. The page of each program says where. Keys and passwords
are kept outside your folder, locked with your Windows account, or on other systems in a
file only you can read.

**Tables that are too big for your computer** can stay where they are. The database adds them up
by day and by the columns you choose, and only the sums come to you:

![A table with 1.5 million orders in a database, and next to it the choice to fetch only its sums](docs/sums.png)

These 1.5 million orders become 2,100 rows, and every total and average on a dashboard is still
exact. If you need the rows themselves, up to 20 million can be fetched. They are kept as a Parquet
file.

**The other way round** works too. "Put it in a database" writes a table from your folder into
Snowflake, SQL Server, PostgreSQL or MySQL, where other programs find it, and does it again
whenever the file changes, if you like. A table that is there already is only replaced if you say so.

### Linked tables

![The tables of a shop, connected with threads between the columns that belong together](docs/links.png)

Orders, customers, products and returns are different lists, but they belong together. On the page
"Linked tables" PandexAI shows which columns fit and how well, and one click links them. A dashboard
about the orders then also knows the city of each customer and the price of each product.

Every number is counted in its own table. If orders and returns were put into one table, an order
with two returns would count twice. Here the sales stay right, and the returns next to them too. Two
tables with amounts can be compared, such as sales and targets.

### Key figures

![The share of returned goods as a key figure, with its chart, and the form in which it is explained](docs/figures.png)

"Margin" is the total profit divided by the total sales, or in your company something else. Explain
it once on the page "Key figures", and use the name from then on: in charts, calculations, alerts,
pivot tables and the chat. When you change it there, everything follows. On the page "Columns" of a
file you write down what each column means, and your colleagues see it on the dashboards.

### Pivot tables

![A pivot table with product groups on the left and years on top, and the columns that can be dragged into it](docs/pivot.png)

Drag columns to the lines, to the top or to the filters, and the totals are there at once. Dates
become years, quarters or months, groups open and close, and the numbers can be percent of the line,
the column or everything. A click on a number shows the rows behind it. Save it as an Excel file, or
put it on a dashboard.

### Forecasts, tests and customers

![The sales of the next months with the range in which they are expected](docs/forecast.png)

| | What it says |
|---|---|
| **Forecast** | How a number will probably go on, and the range in which it lies in 8 of 10 cases. It tries itself out on your past, and says how far off it was |
| **Real or chance** | Whether two or more groups really differ, how big the difference is, and how many rows it would take to know |
| **What influences it** | How much of the differences each column explains, together with all the others, and where the number is highest and lowest |
| **Customers** | Who comes back and after how many days, the best customers, the good ones who have gone silent, and which few products bring 80% of the sales |

The words are plain, but the tests behind them are the ones that statisticians use (Welch, chi-squared,
Holm, Mann-Whitney), and their results are compared with published ones on every commit.

### Preparing a table

![A list of orders with five steps next to it, and the menu of the column "city"](docs/prepare.png)

Click on a column to rename, split, fill, sort or filter it, or add a step from the list: look
something up in another file (like VLOOKUP), group, turn columns into rows and back, or calculate
a new column with a formula such as `if([amount] > 100, "big", "small")` or
`[amount] / total([amount] per [region])`. You see the table after every step, and can change a
step later. When the file changes, the steps are done again by themselves.

### Asking in SQL

![A question in SQL, its answer, and how the values of one column are spread](docs/sql.png)

Every file is a table, and so is every clean or prepared version. Names are completed while you
write, Ctrl Enter runs the question, and a click on a column shows how its values are spread. Save
an answer as a file, and it follows its files like everything else. Worksheets are kept, and so are
your last 100 questions. The same worksheets ask a connected database. Only questions are possible, so
nothing can be changed or deleted by mistake. "Chart" shows the answer as a chart, and puts it on a
dashboard if you like it.

### Python

![Code in Python, and below it the chart that it has drawn](docs/python.png)

For everything that has no button. The page works like Jupyter: a cell runs with Ctrl Enter, and its
table or chart appears below it. `load("orders.csv")` reads a file, `save(table, "name")` puts one into
your folder, and `sql("select ...")` asks in SQL. Packages such as matplotlib or scikit-learn are
installed with one click. Pages can be saved for Jupyter, and notebooks from there can be opened.

Code can do whatever you can do on your computer. So nothing runs by itself, the chat can't use this
page, and in every new folder you are asked first.

### Reports and mails

![A slide with a chart and a sentence that says what is to be seen](docs/report.png)

"Save as" makes a finished report out of a dashboard: PowerPoint and Word with real charts that can be
changed there, a PDF, or an Excel file with the numbers. Each chart gets a sentence that says what is
to be seen. On the page "Scheduled mails" you choose who gets it, and when: every day, on some days of
the week, or once a month. The newest data is fetched before. A PDF needs Microsoft Edge or Google
Chrome on the computer.

### Alerts

![An alert for weekly sales: a chart with the weeks that would have rung in orange](docs/alerts.png)

Choose a number, such as the sales of each week or the share of returned orders, and when you want
to hear about it: below or above a limit, after a sudden change, or when it is unlike it usually is.
The chart shows how often that would have happened until now, so you find a good limit before you
save it. You are told on this computer, by mail, or in a chat (Slack, Teams, Discord, Google Chat).

### Sharing with your team

![Three colleagues: Anna sees only the rows of the North, Ben those of the South and the West, Clara everything](docs/team.png)

Turn on sharing on the page "Team" and send your colleagues the address. There are two ways to let
them in:

- **One password for everybody.** Everybody sees the same.
- **Each person signs in by themselves.** You invite them with a link that works once, and they choose
  their own password. For each person you decide which rows they see, such as only the region North,
  and which columns they don't, such as the salaries. Their pages don't hold the rest at all, so there
  is nothing hidden in them that somebody could find.

Everybody can write **comments** next to a dashboard, and you see which ones are new.

This works in the network of your office or through a VPN. For colleagues outside of it:

| | How it works | Good to know |
|---|---|---|
| **Locked files** | The dashboards become one file that only opens with the password. It goes into a folder that OneDrive or Google Drive keeps in step, or onto your web space (FTPS), and is renewed there when the numbers change | Works in any browser, even when your computer is off. Whoever finds the file without the password can't read it (AES-256) |
| **An address on the internet** | A free tunnel of Cloudflare leads to the page for your team | The computer has to be on and awake. The first time, the app downloads Cloudflare's program (20 to 56 MB), and it can take a quarter of an hour until a new address is known. The address is a new one every time the app starts, unless you have a domain and make your own tunnel at Cloudflare. The pages travel through Cloudflare, under its terms and without a guarantee |

Inside your network the connection isn't encrypted. Choose passwords that you use nowhere else.

### The chat

Open **Ask** and write what you want, in any language: "clean this file and show our best
customers", "how did sales develop per month?", "make a dashboard for the team". The AI
presses the same buttons as you do. Every step appears in the chat, and its result next to it.

![A dashboard, and next to it a chat in which it was asked for](docs/chat.png)

*An example with the made-up orders that come with the app. The answers were written for this picture.*

You choose who answers, and can change it at any time:

| | Claude | A free model on your computer |
|---|---|---|
| **Good at** | Finding out what you mean, also in long or unclear sentences | Simple wishes |
| **Costs** | You pay Anthropic with your own key: roughly 10 cents a question with the best model, less than a cent with the smallest. The chat shows what it has cost so far | Nothing |
| **What is sent** | Your questions, the names of files and columns, and the results with some example rows. Never a whole file | Nothing leaves the computer |
| **Needs** | A key from [platform.claude.com](https://platform.claude.com/keys/api-keys) with some credit | [Ollama](https://ollama.com/download), and a model of about 3 GB that the app downloads for you. Without a strong graphics card, an answer takes a minute or longer |

- **The AI doesn't calculate.** It asks PandexAI to do it. If it writes a number that is in none
  of the results, the app marks it, so you know which ones to rely on.
- **It can't break anything.** It cleans, combines, prepares, checks and calculates into new
  files, makes dashboards, and sets alerts. It can't change or delete your files, share them,
  write into a database, or go to addresses on the internet. It can only fetch a file again that
  you have added from there. What you corrected by hand is left alone.
- **Your key stays with you.** It is kept outside the folder with your files, locked with your
  Windows account, or on other systems in a file only you can read.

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
/pandex fetch https://example.com/a.csv    # get a file, a web table, a folder, or a database table
/pandex clean sales.csv                    # fix it: duplicates, missing values, formatting
/pandex gather orders.csv customers.csv    # combine files, or all sheets of a workbook
/pandex prepare orders.csv                 # change it step by step, like Power Query
/pandex profile sales.csv                  # per-column stats and data-quality signals
/pandex analyze orders.csv                 # correlations, trends, group comparisons, outliers
/pandex calculate orders.csv               # one exact number, a ranking, or a list
/pandex pivot orders.csv                   # a pivot table with all totals, like in Excel
/pandex forecast orders.csv                # how a number will probably go on
/pandex difference orders.csv              # whether groups really differ, or only by chance
/pandex influences orders.csv              # what makes a number high or low
/pandex customers orders.csv               # who comes back, and who has gone silent
/pandex sql "select ..."                   # a question in SQL, with every file as a table
/pandex validate orders.csv                # check it against your rules
/pandex compare january.csv february.csv   # what changed between two files, or two periods
/pandex anomalies orders.csv customers.csv # what doesn't fit, inside and between files
/pandex dashboard orders.csv               # an interactive dashboard to click through and edit
/pandex report orders.csv                  # a finished report for PowerPoint, Word or as a PDF
/pandex app                                # all of this as an app, with buttons
```

![A dashboard with three pages: key figures, a revenue line, shares of the channels, and bars per product and customer](docs/dashboard.png)

- **Input:** Excel, CSV, TSV, OpenDocument, JSON, XML, Parquet, SQLite, Stata and SAS files.
  Originals are never modified. CSV files from European Excel (semicolons, decimal commas,
  `31.12.2024`) work too.
- **Results** go to a new folder next to the input file. **`profile`/`analyze`/`calculate`**
  only read, and write nothing unless you ask `calculate` for a file.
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
openpyxl into it (what only some people need, such as DuckDB for SQL or the driver of a
database, is installed when it is used for the first time), and copies `SKILL.md`, `commands/`, `scripts/` and `.claude/` into
your project so the AI can find them. Requirements: Python 3.10+ and Node 18+.

**Upgrading:** run `npx pandexai@latest init` in the same project. If it replaces a file
that is different from the new one, the old one is kept in `.pandex/backup`. What changed
in each version is in the [changelog](CHANGELOG.md).

## `fetch <address or folder>`

Gets data from somewhere else and keeps it as a file in the project:

```
/pandex fetch the largest cities from https://en.wikipedia.org/wiki/List_of_largest_cities
/pandex fetch all sales files from C:/Reports/Exports as one table
```

It reads files on the web, tables on web pages and in PDFs, whole folders, and databases and programs
that you have connected once in the app. Passwords and keys never go on the command line.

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

## `prepare [file]`

Changes the columns and rows of a table step by step, and writes a new Excel file. Say it in
your own words, and the AI turns it into steps that you can read:

```
/pandex prepare orders.csv split the name, add the city from customers.csv, only this year
```

| Step | Example |
|---|---|
| Columns | `rename amt to amount`, `split name at " " into first, last`, `join first, last with " " as name` |
| Rows | `keep rows where region = North`, `remove duplicates by email`, `sort by amount descending` |
| Values | `replace "Nort" with "North" in region`, `fill blanks in region with the value above`, `change price to number` |
| New columns | `add total = [price] * [quantity]`, `add year = year([order date])`, `add columns city from "customers.csv" by customer_id` |
| The whole table | `group by region: total amount as revenue`, `unpivot jan, feb into month, amount`, `pivot month with total amount by region` |

Formulas work like in Excel and Power BI, with almost 60 functions. `per` calculates for each
group: `rank([amount] per [region])`. A blank stays a blank instead of becoming 0 or "small".
The steps are saved next to the result, so the same can be done with next month's file.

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

## `calculate [file]`

One exact answer to one question, in your own words:

```
/pandex calculate sales.csv who were our ten best customers this year?
```

| You ask | What runs |
|---|---|
| What did we sell in March? | `--what "total amount" --only "month = 2025-03"` |
| Who are our ten best customers? | `--what "total amount" --by customer --top 10` |
| How did the margin in the north develop? | `--what "total profit / total amount" --by month --only "region = North"` |
| Which orders above 1,000 are still open? | `--rows --only "amount > 1000" --only "status = open"` |

What to calculate is written as in a [dashboard](#dashboard-file), and conditions as in
[rules](#validate-file). Say that you want a file, and the complete result is saved as a
workbook.

It would rather refuse than mislead. A name the file doesn't have is an error with the
similar ones, not a total of 0. Rows without a value are counted and mentioned. A month that
isn't over yet is named, and orders without a customer never win a ranking.

## `pivot [file]`

```
/pandex pivot orders.csv sales by product and customer for each year, in percent of the year
```

A pivot table with groups inside of groups and a total for each of them, as a workbook: one sheet as
you know it from Excel, and one with a plain list for formulas. `--with customers.csv` uses the columns
of other files too, and every number is still counted in its own table.

## `forecast`, `difference`, `influences` and `customers`

```
/pandex forecast orders.csv what will we sell in the next quarter?
/pandex difference orders.csv is the average order in the north really higher?
/pandex influences orders.csv what makes an order big?
/pandex customers orders.csv who are our best customers, and who has stopped buying?
```

- **`forecast`** knows the direction so far and what comes back every year or week. It foretells the
  past first, to find out how far off it usually is, and compares that with simply saying "as before".
- **`difference`** compares averages or shares between groups. The answer is real, probably, open or
  chance, with the size of the difference and its limits. When many groups are compared, it takes into
  account that one of them stands out by chance.
- **`influences`** gives every column the part of the differences that it explains. Two columns that say
  the same share their part, so the parts add up. It says what goes together, and not what causes what.
- **`customers`** needs one line for each purchase. "Silent" follows from how often your customers
  usually buy, and not from a fixed number of days.

Each of them writes a workbook with everything it has found.

## `report [file]`

```
/pandex report sales.csv for the board, as PowerPoint and as a PDF
```

One page with the key figures and one for each chart, with a sentence that says what is to be seen.
The charts in PowerPoint and Word are real ones. What is in it is written as for a
[dashboard](#dashboard-file), and `pandex-dashboard.txt` is used if it is there.

## `sql "<query>"`

```
/pandex sql which cities bring in the most?
```

Every data file in the project is a table, every sheet of a workbook, and every clean, combined or
prepared version. DuckDB answers: joins, window functions, `qualify`, `pivot`, `group by all`, and
names people know from Snowflake such as `iff`, `nvl` and `dateadd`. It works with copies and can't
reach other files or the internet. `--save "<name>"` keeps the whole answer as a file.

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
- **Pages, like in Power BI**, comparisons with last year, running totals, growth and goals.
  Save the numbers of any chart for Excel.
- **Maps** of countries, their states, and almost 70,000 towns, drawn without the internet.
- **Several files at once:** `/pandex dashboard orders.csv with customers.csv and returns.csv`.
  The links between them are found by themselves, and every number is counted in its own table.

![A dashboard about a coffee shop: sales next to their targets, categories, a map of cities, and the best customers](docs/map.png)

*Five linked tables: orders, customers, products, returns and targets.*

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
| `total amount by month`, `... by month and region`, `... as columns`, `... as area` | Lines, columns or areas. A month that isn't over yet is drawn paler |
| `total amount by region`, `... by customer top 10`, `... as columns` | Bars, biggest first, or columns |
| `total amount by region and product`, `... as matrix`, `average price by region and product` | Stacked bars, a table with totals on both sides, or a heatmap where adding up makes no sense |
| `total amount by channel as share`, `as donut`, `as treemap`, `as funnel`, `as waterfall` | Parts of the whole |
| `total profit / total amount by region in %`, `(total sales - total cost) / total sales` | A rate or any other formula, calculated from the totals |
| `... vs last year`, `... running within the year`, `... as growth`, `... smoothed over 3`, `... goal 5000` | Compared with the year before, added up, in percent, as a moving average, or with a goal |
| `table of total amount, number of rows by region` | A table to sort |
| `scatter of total sales, total profit by customer`, `spread of amount` | One dot for each customer, or how often which amounts occur |
| `map of total amount by country`, `... by state`, `... by city` | A map. Other places work with a latitude and a longitude |
| `total amount vs total target by month`, `number of returns by month` | Two numbers next to each other, or the rows of another table |
| `total amount by month forecast 3` | How the next 3 months will probably be, with their range |
| `pivot of total amount by region, customer across year`, `... as share of row` | A pivot table |
| `page: Details`, `text: Returns are not included.` | A new page, or a note |

**Your own key figures** go into `pandex-figures.txt`, one per line, such as
`Margin = total profit / total amount in %`. Then `Margin by month` works in every command. What the
columns mean goes into `pandex-columns.txt`: `amount = In euros, with tax`.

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

- All eighteen commands, as described above, and the app with a button or a page for each of them.
- Getting data from PostgreSQL, writing into it and letting it add up a big table have been tried
  with a real server, and the address on the internet with the real Cloudflare. For Snowflake, SQL
  Server, MySQL and ODBC the tests use stand-ins, and so do mails, alerts in a chat, and all the
  business programs (Shopify, WooCommerce, Google Analytics, Salesforce, HubSpot, Stripe, Airtable).
  They are written after the documentation of each service. Please report it if one makes trouble.
- PowerPoint and Word files were opened with the real programs. LibreOffice wasn't tried.
- The chat in the app. It is new, and its tests use a stand-in for the AI, so have a look at the
  steps a real one takes. A small free model will misunderstand you more often than Claude.
- Sharing dashboards with a team, with one password or with only their own rows for each person.
- Cleaning 100,000 rows takes about 15 seconds, including writing the Excel files.
- Non-UTF-8 files are read as Windows text, and the report says so.
- Malformed CSV lines are skipped and reported by line number instead of failing the file.
- Every JSON field the AI is told to present is covered by a test.

**Known limitations**

- A table has to start in the first row of its file or sheet, with the column names. If
  there is a title above it, the report says so, and `prepare` can use a lower row as the names.
- Pages and links that need a sign-in can't be fetched.
- A PDF doesn't say where a column begins. PandexAI goes by the lines and gaps, so compare the result
  with the original once. Scans are pictures and can't be read.
- A forecast knows only the past. It can't know about a new competitor, or a holiday that moves.
- Data is fetched, alerts ring and mails go out only while the app is running, so the computer has to
  be on and awake. A mail that was missed goes out as soon as the app runs again.
- One table or query of a database brings at most 1,000,000 rows, or 20,000,000 if you choose that,
  and the app says so if there were more. Bigger ones are added up in the database.
- An Excel file holds 1,048,575 rows. A longer result is saved as a CSV file, which PandexAI reads
  completely and Excel only in part.
- The app itself is for one person. Colleagues open dashboards, but can't work in it.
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

**Ideas for later**: an installer without Node and Python, signing in with the account of the
company, working on the same dashboard with several people, exporting results to Notion.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). It covers the layout, how to run the tests,
what CI checks, how to add a cleaning rule or a dataset, and how releases work. The
short version:

```bash
git clone https://github.com/jahirulanik/pandexai && cd pandexai
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest            # about 1,300 tests. With pytest-xdist, "pytest -n 4" is much faster
ruff check scripts tests tools
```

Good first contributions: a public dataset that breaks a rule (add it to `real_data/`
with a failing test), a new blank-like marker you have met in the wild, or a category
group beyond gender / yes-no / true-false.

## License

MIT. The maps are made from [Natural Earth](https://www.naturalearthdata.com) (public domain), and the
names and positions of towns from [GeoNames](https://www.geonames.org)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
