# influences

Finds out what a number goes together with: "What makes an order big?", "Which customers
cancel?". Every other column gets the part of the differences that it explains, together
with all the others. The original file is NEVER modified.

If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/influences.py <path-to-file> with these options:
   (SKILL.md says which Python to use)
   - --what "<column>": what should be understood: a number (amount), or a column with a few
     values (cancelled: yes, no). Without it, the main number of the file.
   - --value "<value>": the share of which value, such as "yes". Only needed if a column has
     more than two values.
   - --without "<column>": leave a column out. Do this with columns that are the same thing
     in other words, such as the tax of an amount. Repeat it for more.
   - --only "<condition>": use only some rows, written as in commands/calculate.md
2. The script prints a JSON report. Fields to look for:
   - explained_percent: how much all columns together explain. tried_out_percent is the same
     on rows that weren't used for finding it. If it is much lower, or below 10, say that
     these columns explain little.
   - influences: for each column percent (its part, they add up), alone_percent (if nothing
     else was known), says ("real", "probably", "open" or "chance"), and what it does: values
     with their effect, or how much higher the result is from the low to the high end
   - segments: the rows where the number is highest and lowest, with their conditions
   - columns_left_out, and why
   - influences_file: everything as a workbook
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Start with the strongest one or two influences and what they do, then how much stays
   unexplained. Leave out what the report calls chance.
5. Always say that this shows what goes together, and not what causes what. Whether a
   discount brings bigger orders, or big orders get a discount, the numbers can't tell.

## Example

user runs: /pandex influences orders.csv what makes an order big?
-> python scripts/influences.py orders.csv --what amount
-> "Mostly the product: it explains 70% of the differences, and orders with P4 are 521 higher.
   The quantity explains 9%. A fifth stays open. The weekday makes no difference."
