# sql

Answers a question written in SQL about the files in the project folder. Every data file is a
table, every sheet of a workbook too, and so is every clean, combined or prepared version.
The files are NEVER modified: only questions are possible, no changes.

Use it when the user writes SQL, or when a question needs several files or several steps at
once. For one number or a ranking from one file, calculate is simpler and checks more.

It needs one more package, DuckDB. If the report says so, install it with the line from the
message and run the command again.

## How to run this command

1. Run: python scripts/sql.py "<query>"
   (SKILL.md says which Python to use)
   - --tables: only list the tables with their files, columns and types. Do this first, so
     that you know the names.
   - --save "<name>": also write the complete answer to <name>.csv in the project folder
   - --replace: overwrite that file if it is there already
   - --limit <number>: take at most this many rows (1,000,000 without it)
2. How the tables are called:
   - orders 2025.csv is the table orders_2025: signs that SQL doesn't allow become "_"
   - the clean version of orders.csv is orders_cleaned. There are also _gathered and _prepared.
   - the sheet Teams of plan.xlsx is plan_Teams. plan alone is the first sheet.
   - Columns keep their names. Put those with spaces in double quotes: "Order Date"
3. It is the SQL of DuckDB, which is close to PostgreSQL and Snowflake: with, window functions,
   qualify, group by all, pivot, date_trunc('month', day), try_cast(x as date). Names from
   Snowflake and SQL Server work too, such as iff, nvl, zeroifnull, div0, dateadd(month, 1, d)
   and datediff(day, a, b).
4. The script prints a JSON report:
   - columns with their kinds, rows (the first 20), row_count, rows_not_listed
   - files_used: the files the answer is from
   - notes: for example that a column is text because a few of its values are no dates. Say so
     if it matters for the answer.
   - limited_to: the answer was cut off
   - saved_file: with --save
   - If the query has a mistake, "error" says what is wrong and in which line.
5. Do NOT calculate anything from the rows yourself. Write a query that does it.
6. Explain the answer in plain words, and show the query if the user wrote SQL themselves.

## Example

user runs: /pandex sql which cities bring in the most?
-> python scripts/sql.py --tables
-> python scripts/sql.py "select c.city, sum(o.amount) as sales from orders_cleaned o join customers c using (customer_id) group by all order by sales desc limit 5"
-> "Cologne brings in the most, with 31,204, ahead of Essen with 24,870. I used the clean
   version of your orders, so repeated orders aren't counted twice."
