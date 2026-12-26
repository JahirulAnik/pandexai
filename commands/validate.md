# validate

Checks a CSV, Excel (.xlsx), or JSON file against rules, such as "amount can
never be negative" or "every order_id appears once", and lists every row that
breaks one. The original file is NEVER modified.

Where the rules come from, in this order:
1. Rules the user gives in the command.
2. A file called pandex-rules.txt in the project folder, one rule per line.
   It can cover several datasets: rules about columns this file doesn't have
   are reported as "not checked".
3. Neither: automatic checks picked from the column names and types (the ID is
   unique and filled in, prices and quantities aren't negative, percentages lie
   between 0 and 100, emails look like emails, dates are real dates, things
   aren't shipped before they were ordered).

If no filename is given, it checks whatever "/pandex gather" last produced.

## Writing rules

The user will usually describe rules in their own words. Translate each one
into a line of this form, starting with the column name exactly as it is in the
file (in double quotes if it contains spaces):

    amount >= 0                      also >  <  <=  =  !=
    ship_date >= order_date          another column
    order_date <= today              or a date like 2024-12-31
    age between 0 and 120
    status in open, shipped, closed  also: not in
    order_id is unique
    email is required
    price is a number                also: whole number, date, email
    postcode matches \d{5}           a regular expression for the whole value

Blank values only break "is required". They are ignored by every other rule.

## How to run this command

1. Run: python scripts/validate.py <path-to-file>
   with one --rule for each rule the user gave:
   python scripts/validate.py sales.csv --rule "amount >= 0" --rule "order_id is unique"
   (use the project's .pandex/venv Python interpreter, not the system one)
   Another rules file can be given with --rules <path>.
2. The script prints a JSON report. Fields to look for:
   - rules_source: "command", the name of the rules file, or "automatic"
   - rules_passed, rules_failed, rules_not_checked, rows_with_a_failure
   - results: one entry per rule, failed ones first, with status ("passed",
     "failed" or "not checked"), rows_checked and rows_failed. Failed rules also
     have percent_failed, failed_row_numbers (first 20) and examples (first 5).
     Rules that were not checked have "why".
   - failed_rows_file: present only if something failed. An Excel file with every
     failing row, its row number, and a "reason" column listing the rules it
     breaks.
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Lead with what failed: the rule, how many rows, and one or two examples with
   their row numbers. Row numbers are the ones Excel shows for the original file.
   Then say in one line how many rules passed. Always mention rules that were
   not checked and why, never count them as passed.
5. If rules_source is "automatic", say these were general checks, not the user's
   own rules, and that a failure is something to look at rather than certainly
   wrong. Suggest one or two rules that would make sense for this data.
6. If the user wants to keep their rules, write them to pandex-rules.txt, one per
   line. Lines starting with # are comments. They are then used automatically.
7. If the script reports an error about a rule, correct the rule (usually a
   column name) and run it again.

## Example

user runs: /pandex validate sales.csv amounts must be positive and every order needs a customer
-> python scripts/validate.py sales.csv --rule "amount > 0" --rule "customer_id is required"
-> "3 of 990 amounts are not positive (rows 5, 17 and 90, for example -5 in row 5).
   Every order has a customer. The 3 rows are in sales_validated_results/failed_rows.xlsx."
