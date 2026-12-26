# compare

Shows what changed, in one of two ways:

- Two files: what is different between an old and a new version, or between two
  files with the same columns (January and February).
- One file with a date column: how the newest month (or year, week, ...) differs
  from the one before it.

If no filename is given, it compares the periods inside whatever "/pandex gather"
last produced. The original files are NEVER modified.

With two files, rows are matched by an ID column that is unique in both, whatever
order they are in, or by a date together with something else (date and store). If
there is neither, complete rows are matched instead. Two sheets of a workbook can be
compared too: prices.xlsx::2024 and prices.xlsx::2025. Only real
differences count: 1.50 and 1.5, extra spaces, and the same date written another
way are not changes.

## How to run this command

1. Run one of:
   python scripts/compare.py <old-file> <new-file>
   python scripts/compare.py <file>
   (use the project's .pandex/venv Python interpreter, not the system one)
   Options for two files:
   - --key <column>: match rows by this column. Several, separated by commas, if
     only the combination is unique: --key date,store
   Options for one file:
   - --period day|week|month|quarter|year: the default depends on how much time
     the data covers
   - --between <period> <period>: two particular ones, such as --between 2024 2025,
     --between 2024Q1 2025Q1, or --between 2024-03 2024-04
   - --date <column>: which date column to use, if there are several
2. The script prints a JSON report. Fields to look for:
   - mode: "files" or "periods"
   - before / after: which file or period, and its row_count
   - numbers: total and average of every numeric column, before and after, with
     the change and percent_change (null if it was 0 before)
   - groups: for each category column, its movers: the group with the
     biggest_increase and biggest_decrease in rows and in totals. Also new_groups
     and gone_groups.
     Not present when rows were matched by an ID.
   Only for two files:
   - columns_added, columns_removed, columns_type_changed
   - matched_rows_by: the ID column(s), or null if there was none
   - with an ID: rows_added, rows_removed, rows_changed, rows_unchanged,
     changed_cells_by_column, changed_examples
   - without an ID: rows_identical, rows_only_in_before, rows_only_in_after
   - rows_repeating_an_id: present if an ID appears more than once in a file. The
     first is matched with the first, the second with the second, so a duplicate
     that was cleaned away shows up as a removed row.
   - rows_without_a_key: rows whose ID is blank, in both files together. They
     can't be matched and are in none of the counts.
   - comparison_file: present only if there are differences. An Excel file with
     every changed value (before and after) and every added and removed row.
     If there are too many for Excel, file_cut_short says so.
   Only for periods:
   - date_column, and period if it was chosen automatically
   - incomplete_periods_left_out: periods the data only partly covers, usually the
     current month. They were not compared, because 6 days against a full month
     would look like a collapse.
   - incomplete_periods_compared: there was nothing else to compare, so one side
     is only partly covered. Warn the user that the totals aren't comparable.
   - rows_without_a_date
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Start with the answer in one sentence ("April had 10 more orders than March and
   36% more freight"), then the two or three changes that matter most, using the
   groups to say where they come from. Don't list every column. Totals of codes,
   ratings or ages mean nothing, so use the average there, or leave them out.
5. Say which file or period is "before" and which is "after", and mention any
   period that was left out.
6. If rows_changed is close to all rows, look at changed_cells_by_column: one
   column that changed everywhere is usually a formatting change.

## Example

user runs: /pandex compare prices_old.xlsx prices_new.xlsx
-> python scripts/compare.py prices_old.xlsx prices_new.xlsx
-> say how many products were added, removed and changed, which columns changed,
   a few examples, and where the full list is

user runs: /pandex compare sales.csv this year with last year
-> python scripts/compare.py sales.csv --period year
