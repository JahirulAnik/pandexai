# Why the numbers are right

A dashboard is only worth something if you can rely on it. So this page says how PandexAI makes sure of its
numbers, and just as openly what hasn't been tried yet.

## The one rule

| | Who does it | Where |
|---|---|---|
| **Everything that is calculated**: counts, sums, averages, forecasts, tests | Real pandas code. The same file always gives the same result | `scripts/` |
| **Everything that is a judgment**: what matters, what to do next, how to say it | You, or an AI if you want one | The chat, `SKILL.md`, `commands/*.md` |

An AI that reads a table guesses. It is often close, and sometimes wrong without anybody noticing. Here it may only
press buttons and read results. If it writes a number in the chat that is in none of the results, the app marks it.

## How it is checked

About 1,300 tests run on every change, on Windows, macOS and Linux, and with Python 3.10 to 3.13.

- **Dashboards:** the page calculates every click by itself. Tests compare it with pandas for hundreds of
  combinations of filters and charts, and every number has to be the same. The same goes for PowerPoint, Word and
  the pivot tables.
- **Statistics:** the tests behind "Real or chance" are compared with published results, such as those for the
  example data that comes with R.
- **Forecasts:** each one foretells your past first, and tells you how far off it was.
- **Nothing counts twice:** in linked tables every number is counted in its own table.
- **It would rather refuse than mislead.** A name that the file doesn't have is an error with the similar ones, and
  not a total of 0. Rows that are left out are counted and named. A month that isn't over yet is drawn paler.
- **The original stays as it is.** Results are always new files, and older versions are kept.

## Results on real data

These datasets live in [`real_data/`](../real_data/README.md) unmodified, and
[`tests/test_real_data.py`](../tests/test_real_data.py) checks every number below on each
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

## What has been tried for real, and what hasn't

Some things can't be tested without an account at the service. They are written after its documentation, and tested
with a stand-in that answers the way the service does. Please [say so](https://github.com/JahirulAnik/pandexai/issues) if one of them
makes trouble.

| How | What |
|---|---|
| **Tried with the real thing** | Reading from PostgreSQL, writing into it, and adding up big tables there. PowerPoint and Word open the reports, and Edge prints the PDF. The address on the internet with Cloudflare. Locked files in a browser. Google Sheets, GitHub and Wikipedia as a source |
| **Only with a stand-in so far** | Snowflake, SQL Server, MySQL and ODBC. Shopify, WooCommerce, Google Analytics, Salesforce, HubSpot, Stripe and Airtable. Mails, and messages in Slack, Teams, Discord and Google Chat. The AI in the chat, so have a look at the steps that a real one takes |

## Good to know

**Files**

- A table has to start in the first row of its file or sheet, with the column names. If there is a title above it, the
  report says so, and "Prepare" can use a lower row as the names.
- A PDF doesn't say where a column begins. PandexAI goes by the lines and gaps, so compare the result with the original
  once. Scans are pictures and can't be read.
- Pages and links that need a sign-in can't be fetched.
- Broken lines of a CSV file are left out, not repaired. The report names their line numbers, so you can fix them.
- If every date in a column works both ways round (`05/06/2024`), month first is assumed, and the report says so.

**Size**

- Cleaning 100,000 rows takes about 15 seconds, including the Excel files.
- One table of a database brings at most 1,000,000 rows, or 20,000,000 if you choose that. Bigger ones are added up in
  the database.
- An Excel file holds 1,048,575 rows. A longer result becomes a CSV file.
- A dashboard holds up to 200,000 rows as they are. Above that, rows are added up per day and category first. Every
  number stays exact, but the editor then only offers the columns that are shown.

**The app**

- It is for one person. Colleagues open dashboards and write comments, but can't work in it.
- Data is fetched, alerts ring and mails go out only while it is running, so the computer has to be on and awake. A mail
  that was missed goes out as soon as the app runs again.
- A dashboard made with the command is a snapshot. In the app it follows its file.

**Judgment**

- A forecast knows only the past. It can't know about a new competitor, or a holiday that moves.
- "What influences it" shows what goes together, and not what causes what.
- PandexAI can't know that a number such as a shipping code is a name and not an amount. Look twice at the total of such a column.
