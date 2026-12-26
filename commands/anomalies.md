# anomalies

Looks for what doesn't fit:

- Between files: references that lead nowhere (an order whose customer isn't in
  the customer list), and values that contradict each other (the same customer in
  two different countries).
- Inside each file: values extremely far from the rest, sudden spikes and drops
  over time, and months (or days, weeks, years) without any rows.

If no filenames are given, it checks the original files that "/pandex gather" last
combined. The original files are NEVER modified.

This differs from analyze, which describes what is normal in a file: its trends,
averages and ordinary outliers. An extreme value here lies twice as far out.

## How to run this command

1. Run: python scripts/anomalies.py <file1> [<file2> ...]
   or, with no filenames, for the files gather last combined:
   python scripts/anomalies.py
   (use the project's .pandex/venv Python interpreter, not the system one)
   Option: --period day|week|month|quarter|year for the timeline.
2. The script prints a JSON report. Fields to look for:
   - relationships: only with two or more files. One entry per pair that belongs
     together. "from" is the file that refers to the other ("orders.csv",
     "customer_id"), "to" is the list it refers to.
       The column can be two together, such as "date + store".
     - rows_without_a_match, percent_without_a_match, examples: references that
       lead nowhere
     - rows_with_a_blank_link: rows with no reference at all
     - never_referred_to: entries in the list nothing refers to, such as customers
       without orders. Usually normal.
     - repeated_in_the_list: how many times an ID appears again in the list that
       should have it once
     - disagreements: columns both files have that nearly always agree, and the
       rows where they don't
   - files_without_a_link: pairs with no column that connects them
   - per_file, for every file:
     - extreme_values: per column the count, percent, normal_range and the most
       extreme examples with their row numbers
     - timeline: null without a date column. Otherwise spikes (metric, period,
       value, what is usual, percent_difference), missing_periods, and
       spikes_note if there is too little history to judge.
   - rows_flagged, and anomalies_file if there are any: an Excel file with one
     sheet per input file, holding every flagged row, its row number and the reason
   - used_last_gathered_files: present only when no filenames were given. Tell the
     user which files these were.
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. An anomaly is not necessarily an error. Say what stands out, then what could
   explain it, and what to check. Order by how much it matters:
   references that lead nowhere and contradictions first, then spikes and missing
   periods, then extreme values.
5. If more than about 5% of a column is "extreme", the values are simply spread out
   (fares, incomes). Say that instead of calling them errors.
6. If nothing was found, say so plainly and name what was checked.

## Example

user runs: /pandex anomalies orders.csv customers.csv
-> python scripts/anomalies.py orders.csv customers.csv
-> "14 orders belong to customers that aren't in customers.csv, for example C99 in
   row 30. October has 3 times its usual sales. All flagged rows are in
   orders_anomalies_results/anomalies.xlsx."
