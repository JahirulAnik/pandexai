# forecast

Says how a number will probably go on: the sales of the next months, the orders of the next
weeks. It looks at the direction so far and at what comes back every year (or every week),
and tries itself out on the past, so it can say how far off it usually is. The original
file is NEVER modified.

If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/forecast.py <path-to-file> with these options:
   (SKILL.md says which Python to use)
   - --what "<measure>": written as in commands/calculate.md, such as "total amount",
     "number of rows" or a key figure. Without it, the main number of the file is taken.
   - --per <day|week|month|quarter|year>: how the time is counted. Without it, what fits
     the length of the data.
   - --steps <n>: how many periods to look ahead, 60 at the most. Without it 14 days, 8 weeks,
     3 months, 2 quarters or 1 year. The further ahead, the wider the range.
   - --only "<condition>": use only some rows, such as "region = North". Repeat it for more.
2. The script prints a JSON report. Fields to look for:
   - forecast: each coming period with value, and low and high. The real number is expected
     between them in 8 of 10 cases.
   - together: all coming periods added up, and compared with the time before
   - tried_out: how it did when it had to foretell the past. percent_off is how far it was
     off on average, next to percent_off_if_simply_the_same_as_before. If the second number
     is smaller, say that the forecast knows nothing better than "as before".
   - season_found and usual_course: what comes back every year or week
   - too_short_for_a_season: less than two years, so nobody can tell yet
   - unfinished: the newest period is not over and was left out
   - forecast_file (Excel, with a chart) and page_file (a page to look at)
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Start with the number that was asked for, together with its range, then how sure it is.
   Never present a forecast as a fact, and never leave out the range.
5. In a dashboard the same is written "total amount by month forecast 3".
6. If the script reports an error, correct the options and run it again.

## Example

user runs: /pandex forecast orders.csv what will we sell in the next quarter?
-> python scripts/forecast.py orders.csv --what "total amount" --per month --steps 3
-> "Probably about 16,100 in the next three months, 2% more than a year ago. Each month is
   expected between 3,400 and 7,400. Tried out on the past, it was 18% off on average."
