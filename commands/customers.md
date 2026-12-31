# customers

Looks at every customer's purchases: who comes back, who the best ones are, who has gone
silent, and which products bring most of the sales. The original file is NEVER modified.

It needs a file with one line for each purchase: a customer, a date, and usually an amount.
If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/customers.py <path-to-file> with these options:
   (SKILL.md says which Python to use)
   - --customer "<column>", --date "<column>", --amount "<column>", --product "<column>":
     only if the script doesn't find the right ones by itself. customer_column, date_column,
     amount_column and product_column in the report say what it took.
   - --only "<condition>": use only some rows, written as in commands/calculate.md, such as
     "status != cancelled"
   - --model is used by the app itself. Don't use it.
2. The script prints a JSON report. Fields to look for:
   - customers, purchases, sales, until (the newest day in the file. All "days silent" count
     to this day, and not to today)
   - came_back: how many bought more than once, and usual_days_between two purchases
   - silent_after_days: whoever is silent for longer than this is called silent. It follows
     from how often customers usually buy.
   - groups: best, regular (both also as "but silent"), new, occasional (two purchases) and
     once, each with its number of customers and share of the sales
   - best_customers, and silent_best: good customers who have stopped. This list is worth the
     most to the user.
   - customers_80 and products_80: how few of them bring 80% of the sales
   - cohorts: of the customers who began in one month, how many bought again later
   - customers_file: every customer with their group, for writing to them or calling them
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Start with how many come back, then the good customers who have gone silent, by name. Offer
   the list as a file. Customers are people: name only those that matter for the question.
5. If the wrong columns were taken, or cancelled orders are counted, run it again with the
   options.

## Example

user runs: /pandex customers orders.csv
-> python scripts/customers.py orders.csv
-> "All 42 customers came back, usually after 13 days. Four good ones have been silent for
   more than 39 days: C021, C004, C017 and C030 brought 12% of the sales together. The whole
   list is in orders_customers_results/customers.xlsx."
