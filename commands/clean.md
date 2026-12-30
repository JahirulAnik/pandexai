# clean

Diagnoses AND cleans a CSV, Excel (.xlsx), or JSON file:
- Removes exact duplicate rows
- Standardizes inconsistent casing (e.g. "North" vs "north")
- Converts blank-like values ("", "N/A", "NULL", "?", "\N", "-", "--", "none") to real missing values
- Trims extra whitespace from text values
- Converts numeric columns that were stored as text (because of a "?" or similar) back to numbers
- Standardizes date columns to YYYY-MM-DD, keeping the time of day if there is one.
  Whether 05/06/2024 means 5 June or May 6 is worked out from the other dates in
  the column (25/06/2024 can only be day first)
- Standardizes known category values (M/Male/male -> Male, Y/Yes -> Yes, etc.)
- Fills missing values: numeric columns get the column median, text columns get "Unknown".
  The user can choose something else, for all columns or one by one. IDs are left
  blank, because a made-up customer_id would point at the wrong customer

The original file is NEVER modified. Instead, a results folder is created
next to it, named "<name>_cleaned_results", containing:

- cleaned.xlsx        - the final cleaned data. Always .xlsx with AutoFilter
                        dropdowns on every column (region, date, gender,
                        status, etc.) and auto-sized column widths, so the
                        user can filter or sort directly in Excel regardless
                        of the original file's format. (always created)
                        Only a result with more than 1,048,575 rows, which is
                        more than Excel can hold, is saved as cleaned.csv.
- duplicates.xlsx     - only if exact duplicates were found. Has a "reason"
                        column explaining the match.
- conflicts.xlsx      - only if same-ID rows with differing data were found.
                        Has a "reason" column listing which fields differ.
- missing_values.xlsx - only if some rows had missing values. Has a "reason"
                        column listing which fields were blank.
- empty_rows.xlsx     - only if some rows were COMPLETELY blank.

All files have AutoFilter dropdowns and auto-sized columns.

If no filename is given, clean falls back to whatever "/pandex gather"
most recently produced in this project (it remembers this automatically),
so the two commands can be chained: gather first, then clean with no
arguments to clean the combined result.

## How to run this command

1. Run: python scripts/clean.py <path-to-file>
   or, with no filename, to clean whatever gather last produced:
   python scripts/clean.py
   (SKILL.md says which Python to use)
   Options, when the user asks for them in their own words:
   - --fill <how>: how to fill blanks in every column it suits
   - --fill <column>=<how>: the same for one column. Can be repeated, and wins
     over the general one.
     <how> is median, mean or zero (numbers only), unknown (text only), mode (the
     most common value), leave (keep them blank), or value:<anything>
     Example: "fill age with the average and don't touch notes" is
     --fill age=mean --fill notes=leave
   - --day-first: read 05/06/2024 as 5 June. Only needed if the report says
     date_order_assumed and that was wrong.
2. The script prints a JSON report. Fields to look for:
   - used_last_gathered_file: present only when no filename was given -
     the file clean picked up automatically. Tell the user which file
     this was.
   - output_folder: the results folder that was created
   - cleaned_file: path to the main cleaned .xlsx file
   - too_long_for_excel: present only if it had to be a .csv file. Say so, and that
     Excel would only show its beginning. Every command here reads all of it.
   - duplicates_file / conflicts_file / missing_values_file / empty_rows_file:
     present only if that category had data
   - columns_cleaned: per-column details of what was changed. Possible keys:
     blank_like_converted_to_null, whitespace_trimmed, dates_standardized,
     categories_standardized, casing_standardized, converted_to_numeric,
     missing_values_filled with filled_with (the strategy and the exact value
     used), missing_values_left_blank, date_order_assumed, dates_left_alone
   - duplicate_rows_removed, conflicting_duplicate_rows,
     rows_with_missing_values, empty_rows_removed
   - malformed_rows_skipped / malformed_row_numbers: present only if some
     CSV lines had too many fields (usually an unquoted comma inside a
     value). Those lines were NOT included in the output.
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
   Present a clear summary and list every file inside the results folder.
   Mention that cleaned.xlsx has AutoFilter dropdowns so the user can filter
   by region, date, or any other column directly in Excel.
4. Always make clear their original file was left untouched.
5. If the output contains "warning" instead of a report, the file has no
   data rows - tell the user plainly rather than trying to summarize.
6. If a column has "date_order_assumed", its dates work both ways round and were
   read as month/day/year. Tell the user, with one example from their file, and
   offer to run it again with --day-first. This matters: if it is wrong, those
   dates are wrong. If a column has "dates_left_alone", say why.
7. If the output contains "malformed_rows_skipped", tell the user how many
   lines were skipped and give the line numbers so they can fix them in the
   original file. Do not describe the cleaned file as complete in that case.
   Relay the other notes about the input file listed in SKILL.md too.

## Example

user runs: /pandex clean sales.csv
-> python scripts/clean.py sales.csv
-> creates sales_cleaned_results/ containing cleaned.xlsx (with AutoFilter)
   and, if applicable, duplicates.xlsx, conflicts.xlsx, missing_values.xlsx,
   empty_rows.xlsx
-> present the JSON report as a readable summary, listing every file created
