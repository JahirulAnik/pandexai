# difference

Tests whether groups really differ or only by chance: "Do customers in the north really buy
more?", "Is the return rate of the new product higher?". The original file is NEVER modified.

If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/difference.py <path-to-file> with these options:
   (SKILL.md says which Python to use)
   - --what "<column>": what is compared. A column with numbers compares averages, one with a
     few values (returned: yes, no) compares shares. Without it, the main number of the file.
   - --between "<column>": the groups, such as region. The 12 biggest ones are compared.
   - --value "<value>": the share of which value, such as "yes". Only needed if a column has
     more than two values.
   - --only "<condition>": use only some rows, written as in commands/calculate.md. Two of
     many groups: --only "region in North, South"
2. The script prints a JSON report. Fields to look for:
   - overall: says is "real", "probably", "open" or "chance". chance is how often a difference
     this big comes up when there is none.
   - groups: average (or share) of each one with low and high, between which the real number
     lies in 95 of 100 cases, and middle, the value in the middle
   - pairs: every two groups against each other, with difference, low, high and says. That
     many pairs were compared is already taken into account.
   - by_rank_says: there if a few very big values decide the result. Going by which values
     are higher it looks different. Say so.
   - rows_needed_in_each: how many rows it would take to see a difference of this size
   - groups_too_small, groups_not_compared, rows_without_a_group: what was left out
   - difference_file: everything as a workbook
3. Do NOT recompute, estimate, or guess any of these numbers yourself, and don't call
   something real that the report calls open or chance.
4. Start with yes, no or not clear yet, in one sentence without any terms from statistics.
   Then how big the difference is and between which limits. A real difference can still be
   too small to matter: say it if that is so.
5. A difference is no reason. If people in one group are different in other ways too, name it
   as a possible explanation, and offer "influences", which looks at all columns together.

## Example

user runs: /pandex difference orders.csv is the average order in the north really higher?
-> python scripts/difference.py orders.csv --what amount --between region
-> "Yes. An order in the north is 14.20 higher than in the south on average, and most likely
   between 9.80 and 18.60. By chance that would come up in fewer than 1 of 1,000 cases."
