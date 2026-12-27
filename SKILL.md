# PandexAI

PandexAI is an AI-native data CLI: cleaning, combining, analyzing, validating
and comparing data files. It runs inside AI coding CLIs
(Claude Code, Cursor, etc.) to handle deterministic data work as real code,
and hands the AI clean, structured output to reason over.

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

## Available commands

- clean - diagnoses and cleans a CSV, Excel or JSON file, writing
  cleaned.xlsx and review files into <name>_cleaned_results/. See
  commands/clean.md.
- gather - combines two or more files into one workbook: joined on a column
  with real value overlap, stacked if they have the same columns, or kept as
  linked sheets. See commands/gather.md.
- profile - read-only per-column statistics and data-quality signals for a
  single file (nulls, blanks, casing, duplicates). Nothing is written to
  disk. See commands/profile.md.
- analyze - the full read-only analysis: everything profile reports, plus
  correlations, trends over time, group comparisons, and outlier flagging.
  Nothing is written to disk. See commands/analyze.md.
- validate - checks a file against the user's rules ("amount >= 0"), or
  against general checks, and lists every row that breaks one. See
  commands/validate.md.
- compare - what changed between two files, or between the two newest periods
  in one file. See commands/compare.md.
- anomalies - references between files that lead nowhere, contradictions,
  extreme values, spikes and gaps over time. See commands/anomalies.md.
- dashboard - an interactive dashboard in a single HTML file: key figures,
  charts, filters, and an editor to add and change charts without code. See
  commands/dashboard.md.
- app - opens all of this as an app in the browser, with buttons, and shares
  dashboards with colleagues in the same network. See commands/app.md.

Every command except app can be run without a filename after gather, and then
uses what gather last produced. One sheet of a workbook is written as
sales.xlsx::February, for every command (in quotes if there are spaces).
No command ever modifies the user's original files.
Results are written to a new folder next to the input file, named
<name>_<cleaned|gathered|validated|compared|anomalies|dashboard>_results.
