# The commands

For people who work with Claude Code, Cursor or a similar tool. You say what you want, a real pandas script does
the work, and the AI explains the result to you. It never calculates or estimates a number itself.

Would you rather click? The same things are in [the app](app.md).

## Install

Inside the project where your data is:

```bash
npx pandexai@latest init
```

This adds the `/pandex` commands. It makes a Python of its own in `.pandex/venv` and puts `SKILL.md`, `commands/`,
`scripts/` and `.claude/` into your project, so that the AI finds them. What only some people need, such as DuckDB
for SQL or the driver of a database, is installed when it is used for the first time. You need Python 3.10+ and
Node 18+.

**Updating:** run the same line again. If it replaces a file that is different from the new one, the old one is
kept in `.pandex/backup`.

## All of them at a glance

| Command | What it is for | For example |
|---|---|---|
| **Get data** | | |
| [`fetch`](#fetch-address-or-folder) | A file or table from the web, a PDF, a folder, a database, or a program such as Shopify | `/pandex fetch https://example.com/prices.csv` |
| **Put it in order** | | |
| [`clean`](#clean-file) | Duplicates, blanks, dates and spelling | `/pandex clean sales.csv` |
| [`gather`](#gather-file1-file2-) | Several files, or the sheets of a workbook, as one table | `/pandex gather orders.csv customers.csv` |
| [`prepare`](#prepare-file) | Change a table step by step, like Power Query | `/pandex prepare orders.csv split the name` |
| [`validate`](#validate-file) | Check it against your rules | `/pandex validate orders.csv amounts are never negative` |
| [`compare`](#compare-old-new-or-compare-file) | What changed between two files, or two months | `/pandex compare january.csv february.csv` |
| [`anomalies`](#anomalies-file1-file2-) | What doesn't fit, inside and between files | `/pandex anomalies orders.csv customers.csv` |
| **Find the answers** | | |
| [`profile`](#profile-file) | A quick look at every column | `/pandex profile sales.csv` |
| [`analyze`](#analyze-file) | Trends, connections, groups and outliers | `/pandex analyze orders.csv` |
| [`calculate`](#calculate-file) | One exact number, a ranking, or a list | `/pandex calculate orders.csv our ten best customers` |
| [`pivot`](#pivot-file) | A pivot table with all totals, like in Excel | `/pandex pivot orders.csv sales by product and year` |
| [`sql`](#sql-query) | A question in SQL, with every file as a table | `/pandex sql which cities bring in the most?` |
| [`forecast`](#forecast-difference-influences-and-customers) | How a number will probably go on | `/pandex forecast orders.csv the next quarter` |
| [`difference`](#forecast-difference-influences-and-customers) | Whether groups really differ, or only by chance | `/pandex difference orders.csv north against south` |
| [`influences`](#forecast-difference-influences-and-customers) | What makes a number high or low | `/pandex influences orders.csv what makes an order big?` |
| [`customers`](#forecast-difference-influences-and-customers) | Who comes back, and who has gone silent | `/pandex customers orders.csv` |
| **Show it** | | |
| [`dashboard`](#dashboard-file) | A dashboard to click through and edit | `/pandex dashboard orders.csv with our best customers` |
| [`report`](#report-file) | A finished report for PowerPoint, Word, Excel or as a PDF | `/pandex report orders.csv for the board` |
| `app` | All of this with buttons, in the browser | `/pandex app` |

- **Your files are never changed.** Results go into a new folder next to the file, such as
  `sales_cleaned_results`. `profile`, `analyze` and `calculate` only read.
- **It reads** Excel, CSV, TSV, OpenDocument, JSON, XML, Parquet, SQLite, Stata and SAS files. CSV files from
  European Excel (semicolons, decimal commas, `31.12.2024`) work too.
- **No file name?** Every command then takes what `gather` has last made, so you type the names only once.
- **One sheet of a workbook** is written as `sales.xlsx::February`.

## How it works

```mermaid
flowchart LR
    U([You]) -- "/pandex clean sales.csv" --> AI[AI coding tool<br/>Claude Code, Cursor, ...]
    AI -- "reads SKILL.md +<br/>commands/clean.md" --> AI
    AI -- "runs" --> PY[".pandex/venv/python<br/>scripts/clean.py"]
    PY -- "writes" --> OUT[("sales_cleaned_results/<br/>cleaned.xlsx<br/>duplicates.xlsx<br/>conflicts.xlsx<br/>missing_values.xlsx<br/>empty_rows.xlsx")]
    PY -- "prints one JSON report" --> AI
    AI -- "plain words,<br/>no numbers of its own" --> U
    style PY fill:#0a7d5a,color:#fff,stroke:none
    style AI fill:#0c3b3c,color:#fff,stroke:none
```

Every script prints a single JSON object and exits with 0 if it worked, or with 1 and `{"error": "the reason in
plain words"}`. The files in `commands/` tell the AI which fields to read, and forbid it to estimate anything that a
script can calculate. Why that matters is in [Why the numbers are right](trust.md).

---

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
that opens with a double-click, works without internet and sends nothing anywhere.

![A dashboard with three pages: key figures, a revenue line, shares of the channels, and bars per product and customer](dashboard.png)

*Made from the made-up orders in [`examples/`](../examples). Open `shop_dashboard.html` there to try it.*

- **Everything is connected.** Filter by date or category, or click any bar, legend entry
  or table row, and every other number follows. Click a month to zoom in to its weeks.
- **Pages, like in Power BI**, comparisons with last year, running totals, growth and goals.
  Save the numbers of any chart for Excel.
- **Maps** of countries, their states, and almost 70,000 towns, drawn without the internet.
- **Several files at once:** `/pandex dashboard orders.csv with customers.csv and returns.csv`.
  The links between them are found by themselves, and every number is counted in its own table.

![A dashboard about a coffee shop: sales next to their targets, categories, a map of cities, and the best customers](map.png)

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
