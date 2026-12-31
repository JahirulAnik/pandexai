# PandexAI

PandexAI is an AI-native data CLI: getting, cleaning, combining, reshaping,
analyzing, validating and comparing data, and dashboards from it. It runs
inside AI coding CLIs (Claude Code, Cursor, etc.) to handle deterministic data
work as real code, and hands the AI clean, structured output to reason over.

## Core rule: judgment vs execution

- Execution (deterministic): anything that computes numbers from data MUST
  run as real Python/pandas code in scripts/. Never let the AI estimate or
  guess statistics, column types, null counts, or any other figure that a
  script can compute exactly.
- Judgment (AI): interpreting results, flagging likely issues, suggesting
  next steps, and writing human-readable summaries is the AI's job.

This split exists so PandexAI's numbers are always trustworthy: they come
from real computation, not a language model's guess.

## Running scripts

Always use the project's own interpreter, never the system Python:

- Mac/Linux: `.pandex/venv/bin/python scripts/<script>.py ...`
- Windows: `.pandex\venv\Scripts\python.exe scripts\<script>.py ...`

Every script prints exactly one JSON object. Exit code 0 means success;
exit code 1 means the JSON contains an "error" field with a plain-English
message to relay to the user.

A successful report may also carry notes about the input file. Always relay
these, because they affect the result:

- "malformed_rows_skipped" with "malformed_row_numbers": CSV lines with too
  many fields were left out
- "sheet_note": the workbook has more sheets, and only the first was read. If
  the user meant another one, run the command again with its name added:
  sales.xlsx::February
- "header_note": the table probably doesn't start in the first row. Say this
  first, and don't present the other results as if they were right
- "encoding_note": the file was not UTF-8, so some characters may look wrong
- "separator_note": the CSV uses semicolons, tabs or bars instead of commas
  (normal in much of Europe, one short mention is enough)
- "records_note": the rows were found inside a bigger JSON document

If the JSON contains "needs", one more package is missing that only some people
need, such as DuckDB for SQL. "error" then holds the line that installs it. Run
that line, and then the command again.

## Available commands

- fetch - gets a file or a table from the web, a table in a PDF, a whole folder
  of files, a table of a database, or a list of a program such as Shopify into
  the project. See commands/fetch.md.
- clean - diagnoses and cleans a CSV, Excel or JSON file, writing
  cleaned.xlsx and review files into <name>_cleaned_results/. (Results with
  more rows than Excel can hold are .csv files, for every command.) See
  commands/clean.md.
- gather - combines two or more files into one workbook: joined on a column
  with real value overlap, stacked if they have the same columns, or kept as
  linked sheets. See commands/gather.md.
- prepare - changes a table step by step, like Power Query: rename, split,
  calculate, filter, look up, group, unpivot and pivot. See commands/prepare.md.
- profile - read-only per-column statistics and data-quality signals for a
  single file (nulls, blanks, casing, duplicates). Nothing is written to
  disk. See commands/profile.md.
- analyze - the full read-only analysis: everything profile reports, plus
  correlations, trends over time, group comparisons, and outlier flagging.
  Nothing is written to disk. See commands/analyze.md.
- calculate - answers one question exactly: a number, a ranking, a development over
  time, or the rows that meet conditions. Use it for every number that isn't in
  another report. See commands/calculate.md.
- forecast - how a number will probably go on, with a range, and how well that
  worked for the past. See commands/forecast.md.
- difference - tests whether groups really differ or only by chance. See
  commands/difference.md.
- influences - what a number goes together with: the part of the differences that
  each column explains. See commands/influences.md.
- customers - who comes back, who the best customers are, who has gone silent, and
  which products bring 80% of the sales. See commands/customers.md.
- pivot - a pivot table like the one in Excel, with groups inside of groups and all
  totals, as a workbook. See commands/pivot.md.
- sql - answers a question written in SQL. Every file in the project folder is
  a table. See commands/sql.md.
- validate - checks a file against the user's rules ("amount >= 0"), or
  against general checks, and lists every row that breaks one. See
  commands/validate.md.
- compare - what changed between two files, or between the two newest periods
  in one file. See commands/compare.md.
- anomalies - references between files that lead nowhere, contradictions,
  extreme values, spikes and gaps over time. See commands/anomalies.md.
- dashboard - an interactive dashboard in a single HTML file, from one table or
  several linked ones: pages, key figures, charts, maps, comparisons with last year,
  filters, and an editor to change all of it without code. See commands/dashboard.md.
- report - a finished report as PowerPoint, Word, PDF or Excel file, with charts and
  a sentence for each. See commands/report.md.
- app - opens all of this as an app in the browser, with buttons, a chat, linked
  tables and alerts, and shares dashboards with colleagues. See commands/app.md.

Every command except fetch, sql and app can be run without a filename after
gather, and then uses what gather last produced. One sheet of a workbook is written as
sales.xlsx::February, for every command (in quotes if there are spaces).
No command ever modifies the user's original files.
Results are written to a new folder next to the input file, named
<name>_<cleaned|gathered|prepared|validated|compared|anomalies|dashboard|report|...>_results.
Only fetch and sql write their file into the project folder itself, because it is
data that the other commands can use.

If the project folder has pandex-figures.txt (key figures and how they are calculated) or
pandex-columns.txt (what the columns mean), read them first and use their names and words. See
commands/dashboard.md.
