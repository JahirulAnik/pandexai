# pivot

Makes a pivot table like the one in Excel: lines and columns with groups inside of groups, a
total for each of them, and the numbers in a workbook. The original file is NEVER modified.

If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/pivot.py <path-to-file> with these options:
   (SKILL.md says which Python to use)
   - --rows "<column>": what stands on the left. Repeat it for groups inside of groups:
     --rows region --rows customer
   - --columns "<column>": what stands on top. A time works too: month, quarter, year, or
     "month of ship_date"
   - --values "<measure>": the numbers, written as in commands/calculate.md: "total amount",
     "number of rows", "average price", "total profit / total amount", or a key figure. Repeat
     it for several numbers next to each other.
   - --share <all|row|column>: percent of everything, of the line or of the column
   - --order <highest|lowest>: sort by the numbers instead of by name
   - --top <n>: only the first n of each group. The others are added up in one line.
   - --only "<condition>": use only some rows. Repeat it for more.
   - --with <file> and --link "<table>.<column> = <table>.<column>": use the columns of other
     files too, as in commands/dashboard.md
   - --show, --model and --picks are used by the app itself. Don't use them.
   Without any option the script chooses a table that suits the data.
2. The script prints a JSON report. Fields to look for:
   - lines: up to 60 of them, each with its group, one field for each column, and all (the
     total of the line). line_count says how many there are.
   - all: the totals at the bottom
   - pivot_file: a workbook with the table as it is seen, and a second sheet "data" with one
     line for each group, for formulas
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Say what stands out in one or two sentences, and where the file is. Don't repeat a big
   table in the chat.
5. In a dashboard the same is written "pivot of total amount by region, customer across year".
   For dragging the columns around, the app has a page of its own: /pandex app, "Pivot tables".

## Example

user runs: /pandex pivot orders.csv sales by product and year, in percent of the year
-> python scripts/pivot.py orders.csv --rows product --columns year --values "total amount" --share column
-> "Machines went from 28% to 41% of the sales, and coffee fell from 35% to 27%. The table is
   in orders_pivot_results/pivot.xlsx."
