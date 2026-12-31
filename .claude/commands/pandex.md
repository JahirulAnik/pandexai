---
description: Run PandexAI commands (fetch, clean, gather, prepare, profile, analyze, calculate, forecast, difference, influences, customers, pivot, sql, validate, compare, anomalies, dashboard, report, app) for deterministic data work
---

# Pandex

You are handling a `/pandex` command. The arguments passed are: $ARGUMENTS

The first word is the subcommand. After it come the filename(s), if any, and sometimes a wish in
the user's own words ("fill age with the average", "this year with last year").

| Subcommand | Script | Files | What it does |
|---|---|---|---|
| fetch | scripts/fetch.py | a web address, a PDF, a folder, a database, or a program such as Shopify | gets data from somewhere else into the project |
| clean | scripts/clean.py | one, or none | fixes duplicates, blanks and formatting |
| gather | scripts/gather.py | two or more, one workbook, or none | combines files, or the sheets of a workbook |
| prepare | scripts/prepare.py | one, or none | changes the table step by step, like Power Query |
| profile | scripts/profile.py | one, or none | quick look at every column |
| analyze | scripts/analyze.py | one, or none | trends, correlations, group comparisons, outliers |
| calculate | scripts/calculate.py | one, or none | one exact answer: a number, a ranking, or the rows that meet conditions |
| forecast | scripts/forecast.py | one, or none | how a number will probably go on, with a range |
| difference | scripts/difference.py | one, or none | whether groups really differ, or only by chance |
| influences | scripts/influences.py | one, or none | which columns a number goes together with, and how much |
| customers | scripts/customers.py | one, or none | who comes back, the best customers, who has gone silent, the products with 80% of the sales |
| pivot | scripts/pivot.py | one (and others that belong to it), or none | a pivot table with all totals, as a workbook |
| sql | scripts/sql.py | none, a query instead | answers a question in SQL, with every file as a table |
| validate | scripts/validate.py | one, or none | checks the data against rules |
| compare | scripts/compare.py | two, one, or none | what changed between two files or periods |
| anomalies | scripts/anomalies.py | one or more, or none | what doesn't fit, inside and between files |
| dashboard | scripts/dashboard.py | one (and others that belong to it), or none | an interactive dashboard, like Power BI, in one file |
| report | scripts/report.py | one (and others that belong to it), or none | a finished report as PowerPoint, Word, PDF or Excel file |
| app | scripts/app.py | none | opens PandexAI in the browser, with buttons instead of commands |

## Steps

1. Read SKILL.md and commands/<subcommand>.md in this project. They explain the options, the
   report's fields, and how to present them.
2. Run the script with the filenames the user gave, using the project's virtual environment
   Python, not the system one:
   - Windows: .pandex\venv\Scripts\python.exe
   - Mac/Linux: .pandex/venv/bin/python
   If the user gave no filename, run the script without one. `gather` then combines every data
   file in the project folder, and the others use whatever `/pandex gather` last produced. If
   there is nothing to use, the script says so.
   For one sheet of a workbook, add its name to the file: "sales.xlsx::February".
   Turn anything the user asked for in their own words into the options described in
   commands/<subcommand>.md. If no option does what they asked, tell them rather than ignoring it.
3. The script prints a JSON report. Do NOT recompute, estimate, or guess any of its numbers. If it
   contains "error", tell the user what it says, and correct the command yourself if the mistake
   was in how you ran it.
4. Present it as a clear, short, readable summary, starting with what matters most:
   - Name every file that was created. Make clear the original files were never modified.
   - If "used_last_gathered_file", "used_last_gathered_files" or "auto_discovered_files" is
     present, say which files these were, since the user didn't type them.
   - Relay the notes about the input file listed in SKILL.md.

## If no subcommand is recognized

Show the table above as a short list, with an example such as `/pandex clean sales.csv`.
