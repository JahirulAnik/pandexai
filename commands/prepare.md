# prepare

Changes a table step by step, like Power Query in Excel and Power BI: renames, splits and
calculates columns, keeps or removes rows, looks things up in another file, groups, and turns
columns into rows or back. The result is a new Excel file. The original is NEVER modified.

Use clean for duplicates, blanks and messy spelling in general. Use prepare when the user
wants something specific done with the columns or rows, or the table in another shape.

If no filename is given, it uses whatever "/pandex gather" last produced.

## Steps

Every step is one line in plain words. They are done one after the other, so a step can use
what the ones before it have made.

    rename "old name" to "new name"
    remove columns a, b                          also: keep columns a, b
    move amount first                            also: last, before region, after region

    keep rows where region = North               also: remove rows where ...
    keep rows where [amount] > [cost] * 2        a formula, if the condition is longer
    keep the first 100 rows                      also: remove the last 3 rows
    keep the 10 rows with the highest amount
    remove duplicates by email                   without "by": rows where everything is the same
    remove empty rows
    sort by region, amount descending
    use row 2 as the names                       for a title above the table
    add rows from "february.csv"

    replace "Nort" with "North" in region        the whole value. blank can be replaced too
    replace text "EUR" with "" in price          also inside longer texts
    fill blanks in region with the value above   also: below, the average, the median, the most
                                                 common value, or a value such as "unknown"
    change price to number                       also: whole number, text, date, yes or no
    change day to date, the day comes first      if 05/06/2025 is the 5th of June
    change name to title case                    also: upper case, lower case
    trim name                                    extra spaces. Without a name: everywhere

    split name at " " into first, last           also: at the last " ", after 2 letters
    join first, last with " " as name
    add total = [price] * [quantity]             a new column from a formula
    add columns city from "customers.csv" by customer_id
                                                 like VLOOKUP. If the names differ: by a = b
    number the rows as no

    group by region: total amount as revenue, number of rows as orders
    unpivot jan, feb, mar into month, amount     columns become rows. Also: unpivot everything
                                                 except name into month, amount
    pivot month with total amount by region      rows become columns

Conditions after "where" are written as for calculate. Upper and lower case don't matter.
Put names that contain spaces, commas or other signs in double quotes.

### Formulas

They work like in Excel and Power BI. Columns go in square brackets, texts in quotes:

    [price] * [quantity]                         + - * / ^ and & for joining texts
    if([amount] > 100, "big", "small")           also: and, or, not, switch, ifblank, isblank
    round([price] * 1.19, 2)                     also: roundup, rounddown, abs, mod, max, min
    year([order date])                           also: month, monthname, quarter, week, weekday,
                                                 day, startofmonth, addmonths, adddays, today()
    [shipped] - [ordered]                        days. Also: datediff([a], [b], "month")
    upper(left([code], 2))                       also: right, mid, part, trim, length, replace,
                                                 contains, startswith, text, value
    [amount] / total([amount])                   its share. Also: average, highest, lowest, median
    rank([amount] per [region])                  "per" does it for each group. Also: running,
                                                 previous, next, countrows, rownumber

A blank stays a blank: if the amount is unknown, so is whether it is above 100.

## How to run this command

1. Run: python scripts/prepare.py <path-to-file> --step "<step>" --step "<step>" ...
   (SKILL.md says which Python to use)
   - --step "<step>": once for each step, in the right order
   - --steps <file>: the steps from a file with one per line. The script writes such a file,
     steps.txt, next to every result, so the same can be done with next month's file.
2. The script prints a JSON report:
   - prepared_file: <name>_prepared_results/prepared.xlsx
   - too_long_for_excel: present only if there are more rows than Excel can hold (1,048,575).
     Then it is prepared.csv. Tell the user.
   - row_count_before, column_count_before, row_count, column_count, columns
   - steps: each one with its row_count, column_count and sometimes a note, such as "3 rows
     without a match" or "2 values couldn't be changed and are blank now". Pass these on.
   - not_all_dates: columns that hold a few values that are no dates, so they are still text
   - If a step doesn't work, "error" says which one and why. Nothing is written then.
3. If the user describes what they want in their own words, turn it into steps yourself, and
   say in one sentence what each of them does. If something can't be done with these steps,
   say so.
4. Do NOT recompute any numbers yourself.

## Example

user runs: /pandex prepare sales.csv split the name, add the city from customers.csv, and I
only need this year
-> python scripts/prepare.py sales.csv --step "split name at \" \" into first, last"
   --step "add columns city from \"customers.csv\" by customer_id" --step "keep rows where year = 2025"
-> "The new table is in sales_prepared_results/prepared.xlsx: 1,204 of 3,310 rows, with first
   name, last name and city. 12 rows have a customer who isn't in customers.csv, so their
   city is blank."
