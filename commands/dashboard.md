# dashboard

Makes an interactive dashboard from a data file, like one in Power BI: pages with key
figures, charts and tables that all react to filters and to each other.
It is a single HTML file that opens in any browser, works without internet, and
sends nothing anywhere. The original file is NEVER modified.

In the page, the user can:
- filter by date and category, and click any bar, legend entry or table row to
  filter everything else by it. Clicking a month zooms in to its weeks or days.
- hover for exact numbers, show any chart as a table, save its numbers for Excel,
  print or save as PDF
- press "Edit dashboard" to add, change, move and remove visuals and pages, choose the
  filters, and set the title, color and logo, all without code. "Save dashboard"
  downloads the changed page. "Save layout" downloads pandex-dashboard.txt.

If no filename is given, it uses whatever "/pandex gather" last produced.

## Writing visuals

Without instructions the script chooses visuals that suit the data. If the user says
what they want to see, or you know what this data is about, choose them yourself and
pass each one with --show. A visual is written like this:

    number of rows                              one number
    total amount                                also: average, lowest, highest
    number of different customer_id
    total amount by month                       a line. Also day, week, quarter, year
    total amount by region                      bars, biggest first
    total amount by customer top 10
    total amount by month and region            one line per region
    total amount by region and product          stacked bars (or a heatmap for averages)
    total profit / total amount by region in %  a rate or share
    (total sales - total cost) / total sales    any formula with + - * / and brackets
    table of total amount, number of rows by region
    scatter of total sales, total profit by customer   one dot for each customer
    spread of amount                            how often which amounts occur
    text: Returns are not included.             a note between the charts

- Use column names exactly as they are in the file, in double quotes if they contain
  spaces. "by month" uses the main date column, "by month of ship_date" another one.
- A title in front: "Revenue: total amount by month"
- At the end, in any order: "top 5", "in €" (any unit), "narrow", "half", "wide" or "full"
  for the width, and what it is shown as:
  - over time: "as columns", "as waterfall", "as table"
  - over time, split by something: "as columns" (on top of each other), "as area", "as
    share", "as matrix"
  - by something: "as columns", "as share", "as donut", "as treemap", "as funnel", "as
    waterfall", "as table"
  - by two things: "as heatmap", "as matrix" (a table with totals on both sides)
  Shares, donuts and the like only work for totals and numbers of rows.
- Comparisons, also at the end:
  - "vs last year": the same time a year before. For one number and for categories that is
    the chosen time, or the newest year as far as it goes.
  - "running" or "running within the year": added up from period to period (year to date)
  - "as growth": the change in percent from one period to the next, or with "vs last year"
    from the year before
  - "smoothed over 3": the average of the last 3 periods
  - "goal 5000": a line that should be reached. For one number, how much of it is reached.
- Visuals that are one number become the key figures at the top.
- Pages: "page: Details" begins a new page. Everything after it is on that page. Give a page
  one question it answers, and leave it out for a small dashboard.

A good dashboard has 3 to 5 key figures, then how the main one develops over time, then
what it is made of. About 6 charts are enough. Add up amounts, but never prices, ages,
ratings or percentages: use the average for those. For a margin or an average per
order, divide two totals instead of averaging a column of percentages.

## How to run this command

1. Run: python scripts/dashboard.py <path-to-file>
   (SKILL.md says which Python to use)
   Options:
   - --show "<visual>": once per visual, in the order they should appear
   - --filter <column>: once per filter shown at the top. The date is always there.
   - --title "<text>", --color "#0a7d5a", --logo <picture file>: to make it look like
     the user's company
   - --layout <file>: visuals and settings from a file. pandex-dashboard.txt in the
     project folder is used automatically if there is no --show.
   - --locked: for sharing. Leaves out the editor and every column no visual uses.
2. The script prints a JSON report. Fields to look for:
   - dashboard_file: the page
   - visuals_source: "command", the name of the layout file, or "automatic"
   - visuals: the main numbers of every visual, calculated from the data:
     - key figures have a value, and latest_complete: the newest complete month (or week,
       year, ...) compared with the one before
     - visuals over time have highest, lowest, latest_complete, and incomplete_periods,
       which are drawn paler because the data doesn't cover them completely
     - the others have groups (how many there are), the 3 highest, and the lowest
     - with "vs last year": against_last_year (the newest complete period and the same one a
       year before), or value, a_year_before and percent_change, with the days they are about
   - pages, filters, date_column, rows_without_a_date
   - columns_in_the_page: every column whose values are inside the file
   - visuals_left_out: lines of the layout file that don't fit this data, and why
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
4. Tell the user where the file is and that a double-click opens it. Offer to open it.
   Then say in two or three sentences what it shows, using the numbers from the report,
   starting with the most important one.
5. If the visuals were chosen automatically, say so, and suggest one or two changes that
   would make it more useful for this data. Mention "Edit dashboard" for doing it by hand.
6. If the user wants the same dashboard again with new data, or for several files or
   colleagues, write the layout to pandex-dashboard.txt (see below). From then on
   "/pandex dashboard <new file>" builds it again.
7. Before the user sends the file to someone, tell them that everyone who has it can
   read the values of columns_in_the_page. If that is too much, build it with --locked.
8. If the data is messy (several spellings, many blanks), suggest "/pandex clean" first,
   and build the dashboard from the cleaned file.

## The layout file

pandex-dashboard.txt has one visual per line, and settings with a colon:

    title: Sales
    color: #0a7d5a
    logo: logo.png
    filter: region, product

    page: Overview
    Orders: number of rows
    Revenue: total amount vs last year in €
    Revenue per month: total amount by month vs last year in € wide
    total amount by region as donut in €

    page: Products
    total amount by product and region as matrix in €

Lines starting with # are comments. The logo is looked up next to the layout file.

## Example

user runs: /pandex dashboard sales.csv for my boss, revenue and margin, our color is green
-> python scripts/dashboard.py sales.csv --title "Sales" --color "#0a7d5a" --filter region
   --show "Revenue: total amount in €" --show "Margin: total profit / total amount in %"
   --show "Revenue: total amount by month in €" --show "total amount by product top 10 in €"
   --show "Margin: total profit / total amount by region in %"
-> "Your dashboard is in sales_dashboard_results/dashboard.html, a double-click opens it.
   Revenue is 365,202 €, and November was 41% above October. Machines bring in the most."
