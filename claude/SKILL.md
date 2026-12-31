---
name: pandexai
description: Cleans, combines, reshapes, checks, compares and analyzes spreadsheets and other data files (Excel, CSV, JSON, Parquet, SQLite) with real pandas scripts, answers SQL about them, and builds interactive dashboards. Use it whenever someone adds a data file and wants it cleaned, deduplicated, merged with another file, reshaped, given new calculated columns, validated against rules, compared with an older version or last year, searched for errors or unusual values, summarized, analyzed, forecast, tested for real differences, or shown as charts, a pivot table, a dashboard or a finished report (PowerPoint, Word), even if they don't name PandexAI.
license: MIT
---

# PandexAI

Scripts calculate, you talk. Every number you mention has to come from a script's report.
Never estimate, recompute or complete one yourself, and never replace a script with pandas
code of your own when one of the commands below does the job.

## Before the first command

1. **Scripts.** They are in the `scripts` folder next to this file:
   `${CLAUDE_SKILL_DIR}/scripts`. If that still starts with a dollar sign, use the folder
   you read this file from. The instructions in `commands/` write `python scripts/clean.py`;
   replace that with the full path to the script.
2. **Python.** Use `python3`. Check once that `python3 -c "import pandas, openpyxl"` works.
   If it doesn't, install both with pip (in a virtual environment if pip refuses).
3. **A working folder.** Results are written next to the input file, and the folder with
   uploaded files may be read-only. Copy the person's files into a new folder, such as
   `~/pandexai`, and run every command from inside it. The original stays untouched.

## Commands

Read `commands/<name>.md` before you run a command for the first time. It explains the
options, the fields of the report, and how to present them.

| Name | What people ask for |
|---|---|
| fetch | a table in a PDF, on a web page, or a file on the web, if this environment can go online |
| clean | duplicates, blanks, messy dates and spelling |
| gather | several files, or the sheets of a workbook, combined into one |
| prepare | columns renamed, split, calculated or looked up, rows filtered, tables turned around |
| profile | a quick look at what is in each column |
| analyze | trends, connections, differences between groups, outliers |
| calculate | one exact number or ranking: sales in March, the ten best customers, every open order |
| forecast | how a number will probably go on: the sales of the next months |
| difference | whether two or more groups really differ, or only by chance |
| influences | what makes a number high or low |
| customers | who comes back, the best customers, who has gone silent, which products bring 80% |
| pivot | a pivot table like in Excel, with groups in groups and all totals |
| sql | questions in SQL, or ones that need several files at once |
| validate | checking the data against rules |
| compare | what changed between two files, or between two months or years |
| anomalies | what doesn't fit: unknown customers, contradictions, sudden jumps, gaps |
| dashboard | charts, maps and key figures to click through, like in Power BI, from one file or several that belong together |
| report | a finished report as PowerPoint, Word or Excel file, for a meeting or the boss |

- Every script prints one JSON report. If it contains "error", fix the command if that was
  the cause, otherwise pass the message on in plain words.
- One sheet of a workbook is written `sales.xlsx::February`, in quotes if there are spaces.
- After gather, the other commands use the combined file if you give them no file name.
- A number that isn't in a report yet comes from calculate, even a difference or a share.
- For a dashboard about files that belong together (orders and customers), use `--with`
  instead of gather: every number is then counted in its own table.
- What a company means with a key figure ("our margin is without shipping") goes into
  `pandex-figures.txt`, and what a column means into `pandex-columns.txt`. See
  `commands/dashboard.md`. Every command knows them then.
- Messy data first needs clean. Offer it before you analyze or build a dashboard.
- If a report contains `needs`, install the package that "error" names with pip, and run the
  command again. If this environment can't install it, say what isn't possible because of that.

Mention these notes from a report whenever they appear, because they affect the result:
`malformed_rows_skipped` (lines that were left out), `sheet_note` (other sheets weren't
read), `header_note` (the table doesn't start in the first row: say this first, the other
results aren't usable), `encoding_note`, `separator_note`, `records_note`,
`date_order_assumed`, `not_all_dates`, `limited_to` (rows are missing: totals are too low),
`too_long_for_excel` (the result is a CSV file, because Excel couldn't show all of it).

## Handing over the result

- Give the person the finished files as downloads: copy them to the place this environment
  uses for that (in the Claude apps usually `/mnt/user-data/outputs`), with a clear name
  such as `sales_cleaned.xlsx` instead of `cleaned.xlsx`.
- A dashboard is one HTML file. Hand over the file itself. Never retype, shorten or rebuild
  it, and don't draw charts of your own instead.
- The person can change a dashboard with "Edit dashboard". Inside Claude the page can't
  save files, so it offers "Copy layout" instead. When they paste that text into the chat,
  write it to `pandex-dashboard.txt` in the working folder and build the dashboard again.
- Before a dashboard is shared or published as a link, say which columns are inside
  (`columns_in_the_page`), and offer to build it with `--locked`.

## Talking to the person

They are usually not programmers. Start with the answer, then the two or three things that
matter most, then the files. Don't show commands, JSON or script names. The files in
`commands/` mention `/pandex` commands: those belong to the command line version. Here
people just say what they want.
