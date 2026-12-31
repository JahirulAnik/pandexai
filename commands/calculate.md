# calculate

Answers one question about a CSV, Excel (.xlsx), or JSON file exactly: a number
("What did we sell in March?"), a ranking ("Who are our ten best customers?"),
a development ("sales by month"), or the rows themselves ("Show me every open
order above 1000"). The original file is NEVER modified.

Use this whenever the answer is a number that isn't in another report. Never
work one out yourself, not even a sum of two numbers from a report.

If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/calculate.py <path-to-file> with these options:
   (SKILL.md says which Python to use)
   - --what "<measure>": what to calculate. Repeat it for more than one. Without
     it, the rows are counted.

         number of rows                    how many orders
         total amount                      also: average, lowest, highest
         number of different customer_id   how many customers
         total profit / total amount       a ratio
         Margin                            a key figure of pandex-figures.txt, see commands/dashboard.md

   - --by "<column or period>": one result for each value of a column (region),
     or for each day, week, month, quarter or year. "month of ship_date" picks one
     of several date columns. Give it twice for two groups, such as month and region.
   - --only "<condition>": use only the rows that meet it. Repeat it for several
     conditions, which then all have to be met.

         region = North                    also: != (upper and lower case don't matter)
         status in open, shipped           one of several. Also: not in
         amount >= 100                     also: >  <  <=  and: between 10 and 20
         ship_date > order_date            another column
         month = 2025-03                   also: year = 2025, quarter = 2025Q1
         order_date between 2025-01-15 and 2025-02-15
         product contains chair            also: doesn't contain
         email is blank                    also: is not blank

   - --top <n> or --bottom <n>: only the n highest or lowest groups or rows
   - --rows: show the rows themselves instead of a number
   - --sort "<column>": order these rows, highest first (lowest first with --bottom)
   - --save "<name>": also write the complete result to
     <name>_calculated_results/<the name you gave>.xlsx. Use it when the user wants
     a list or a file. Choose a name that says what is in it.
   Column names are written exactly as in the file, in double quotes if they contain
   spaces: --by "\"Order Date\"".
2. The script prints a JSON report. Fields to look for:
   - row_count, rows_used: all rows of the file, and those that met the conditions
   - conditions: for each one rows_that_meet_it, and rows_left_out_because_blank if
     the value is missing in some rows. If rows_used is 0, this shows which condition
     nothing meets.
   - overall: the result for all rows that were used
   - with --by: groups (up to 100), group_count, groups_not_listed, order. "percent of
     all" is there if the parts add up to a whole. blank_groups_left_out: rows without
     a customer, for example, aren't a customer, so a ranking leaves them out.
   - with a period: incomplete_periods (the file only covers a part of them, so their
     numbers are too low), latest_complete (the newest complete one compared with the
     one before it), rows_without_a_date
   - with --rows: rows (up to 20) with their Excel row numbers, rows_not_listed
   - saved_file: only with --save
3. Do NOT recompute, estimate, or guess any of these numbers yourself. If something is
   missing, run the command again with other options.
4. Start with the answer in one sentence, then what it is based on if there were
   conditions. Mention rows_left_out_because_blank and incomplete_periods if they could
   change the picture.
5. If the script reports an error, correct the options and run it again. It says how
   the columns and values are really written. A value the file doesn't have is an error
   and not a 0, because it is usually a spelling mistake.

## Example

user runs: /pandex calculate sales.csv who were our best customers this year?
-> python scripts/calculate.py sales.csv --what "total amount" --by customer --only "year = 2025" --top 10
-> "Miller Ltd is in front with 48,210, that is 12% of this year's sales. Then come
   Garcia with 39,775 and Lund with 31,020."
