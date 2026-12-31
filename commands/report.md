# report

Makes a finished report for people who don't click through a dashboard: a PowerPoint or Word
file, a PDF, or a workbook with the numbers. It has a page with the key figures and one for
each chart, with a sentence that says what is to be seen. The charts in PowerPoint and Word
are real ones, which can be changed there. The original file is NEVER modified.

If no filename is given, it uses whatever "/pandex gather" last produced.

## How to run this command

1. Run: python scripts/report.py <path-to-file> --as <pptx|docx|pdf|xlsx>
   (SKILL.md says which Python to use)
   Options:
   - --as: the kind of file. Repeat it for several at once. A PDF needs Microsoft Edge or
     Google Chrome on this computer.
   - --show "<visual>": what is in it, written as in commands/dashboard.md, in the right order.
     Without it, the layout of pandex-dashboard.txt, or what suits the data.
   - --title "<text>", --color "#0a7d5a", --logo <picture file>, --layout <file>
   - --with <file>, --link "<table>.<column> = <table>.<column>", --only "<condition>": as in
     commands/dashboard.md
   - --model is used by the app itself. Don't use it.
2. The script prints a JSON report. Fields to look for:
   - report_files: each kind with its file
   - key_figures and shows: what stands in it, with the sentence for each chart
   - visuals_left_out: what doesn't fit this data, and why
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Say where the file is, and in two or three sentences what it says.
5. For sending it every Monday, the app does that by itself: /pandex app, "Scheduled mails".

## Example

user runs: /pandex report sales.csv for the board, as PowerPoint
-> python scripts/report.py sales.csv --as pptx --title "Sales" --show "Revenue: total amount in €"
   --show "total amount by month vs last year in €" --show "total amount by product top 10 in €"
-> "The slides are in sales_report_results/Sales.pptx. Revenue is 365,202 €, and November was
   41% above October. Machines bring in the most."
