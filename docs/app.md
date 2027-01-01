# The app, page by page

Everything you can do in the app, in the order in which most people need it. New here? Begin with the
[README](../README.md#start-in-one-minute).

| What you want | Where to look |
|---|---|
| **Get your data** | [Add data](#add-data) · [Big databases](#tables-that-are-too-big) · [Linked tables](#linked-tables) |
| **Put it in order** | [Clean, combine, check, compare](#clean-combine-check-and-compare) · [Prepare](#prepare-a-table) · [Older versions](#older-versions) |
| **Find the answers** | [Pivot tables](#pivot-tables) · [Forecasts, tests, customers](#forecasts-tests-and-customers) · [Key figures](#key-figures) · [SQL](#sql) · [Python](#python) · [The chat](#the-chat) |
| **Show and share** | [Dashboards](#dashboards) · [Reports and mails](#reports-and-mails) · [Alerts](#alerts) · [Your team](#share-it-with-your-team) |
| **Good to know** | [Starting and updating](#starting-closing-and-updating) · [Keys](#keys-that-save-time) · [What stays where](#what-stays-where) |

---

## Add data

![The page "Add data" with its four groups: on this computer, on the web, in a program, in a database](add-data.png)

Press **+** next to "Files", or drop something into the window. Whatever you add becomes a file in your
folder, and everything works with it as usual. Where it came from is only read, never changed.

| From | What you can add |
|---|---|
| **This computer** | Excel (also `.xls` and `.xlsb`), CSV, OpenDocument, JSON, XML, Parquet, SQLite, Stata and SAS files. Tables in a PDF, if a program has made it (scans don't work). A whole folder, with all its files under each other. A table you copied from Excel, an email or a web page |
| **The web** | The address of a file, or of a page with a table on it. Links from Google Sheets, OneDrive, SharePoint, Dropbox and GitHub |
| **A program** | Orders, products and customers from Shopify and WooCommerce, visits from Google Analytics, Salesforce, HubSpot, Stripe, Airtable, and any other program that gives out JSON on the web |
| **A database** | Tables, views and queries from Snowflake, SQL Server, PostgreSQL, MySQL and MariaDB, and others through ODBC |

**It stays fresh.** Press "Fetch now" for the newest numbers, or let the app fetch them every 15 minutes,
every hour or every day. Everything made from them follows by itself.

**Programs need a key**, which you make there. It only has to be allowed to read. The page of each program
says where to find it. Keys and passwords are kept outside your folder, locked with your Windows account,
or on other systems in a file only you can read.

### Tables that are too big

A table with many millions of rows can stay where it is. The database adds it up by day and by the columns
you choose, and only the sums come to you:

![A table with 1.5 million orders in a database, and next to it the choice to fetch only its sums](sums.png)

Every total and average on a dashboard is still exact. If you need the rows themselves, up to 20 million can
be fetched. They are kept as a Parquet file.

**The other way round** works too. "Put it in a database" writes a table from your folder into Snowflake, SQL
Server, PostgreSQL or MySQL, where other programs find it, and does it again whenever the file changes, if
you like. A table that is there already is only replaced if you say so.

### Linked tables

![The tables of a shop, connected with threads between the columns that belong together](links.png)

Orders, customers, products and returns are different lists, but they belong together. The page "Linked
tables" shows which columns fit and how well, and one click links them. A dashboard about the orders then
also knows the city of each customer and the price of each product.

Every number is counted in its own table. If orders and returns were put into one table, an order with two
returns would count twice. Here the sales stay right, and the returns next to them too. Two tables with
amounts can be compared, such as sales and targets.

---

## Clean, combine, check and compare

![A list of orders on striped paper, and next to it what can be done with it](app.png)

Pick a file and press one of the buttons next to it. The choices are plain questions, and so is the answer:
"8 duplicate rows removed, 32 blanks filled".

| Button | What it does |
|---|---|
| **Clean** | Removes rows that are there twice, fills blanks, and makes dates and spellings the same |
| **Combine** | Puts several files into one table, by a column they share or one below the other |
| **Quick look** and **Analyze** | What each column holds, what is missing, trends, connections, and values that stand out |
| **Calculate** | One number or a ranking, such as your ten best customers in March |
| **Check** | Tests the data against your own rules: "no amount is negative", "every order has a customer" |
| **Compare** | What changed between two files, or between two months |
| **Find problems** | Orders without a customer, contradictions, sudden jumps and gaps |

The original file is never changed. Each result is a new Excel file, and every report is kept on the page
"Reports".

### Prepare a table

![A list of orders with five steps next to it, and the menu of the column "city"](prepare.png)

For everything that "Clean" doesn't do by itself. Click on a column to rename, split, fill, sort or filter
it, or add a step from the list: look something up in another file (like VLOOKUP), group, turn columns into
rows and back, or calculate a new column.

```
if([amount] > 100, "big", "small")
[amount] / total([amount] per [region])
```

You see the table after every step, and can change a step later. When the file changes, the steps are done
again by themselves.

### Older versions

Whenever a file changes, also in Excel, the version before is kept. "Versions" shows what has changed since,
brings an older one back, or saves it as a file of its own. Files that you have removed can be brought back
too, from the bottom of the page "Add data". Up to 40 versions of a file are kept, and 2 GB in all.

---

## Pivot tables

![A pivot table with product groups on the left and years on top, and the columns that can be dragged into it](pivot.png)

Drag columns to the lines, to the top or to the filters, and the totals are there at once. Dates become
years, quarters or months, groups open and close, and the numbers can be percent of the line, the column or
everything. A click on a number shows the rows behind it. Save it as an Excel file, or put it on a dashboard.

## Forecasts, tests and customers

![The sales of the next months with the range in which they are expected](forecast.png)

| Button | What it says |
|---|---|
| **Forecast** | How a number will probably go on, and the range in which it lies in 8 of 10 cases. It tries itself out on your past, and says how far off it was |
| **Real or chance** | Whether two or more groups really differ, how big the difference is, and how many rows it would take to know |
| **What influences it** | How much of the differences each column explains, together with all the others, and where the number is highest and lowest |
| **Customers** | Who comes back and after how many days, the best customers, the good ones who have gone silent, and which few products bring 80% of the sales |

The words are plain, but the tests behind them are the ones that statisticians use (Welch, chi-squared, Holm,
Mann-Whitney), and their results are compared with published ones on every commit.

## Key figures

![The share of returned goods as a key figure, with its chart, and the form in which it is explained](figures.png)

"Margin" is the total profit divided by the total sales, or in your company something else. Explain it once,
and use the name from then on: in charts, calculations, alerts, pivot tables and the chat. When you change it
there, everything follows.

On the page "Columns" of a file you write down what each column means. Your colleagues see it on the
dashboards, and the AI understands your questions better.

## SQL

![A question in SQL, its answer, and how the values of one column are spread](sql.png)

Every file is a table, and so is every clean or prepared version. Names are completed while you write, and a
click on a column shows how its values are spread. Worksheets are kept, and so are your last 100 questions.
The same worksheets ask a connected database.

Save an answer as a file, and it follows its files like everything else. "Chart" draws the answer, and puts
it on a dashboard if you like it. Only questions are possible, so nothing can be changed or deleted by
mistake.

## Python

![Code in Python, and below it the chart that it has drawn](python.png)

For everything that has no button. The page works like Jupyter: you run a cell, and its table or chart
appears below it.

```python
orders = load("orders.csv")                      # reads a file of your folder
best = orders.groupby("customer")["amount"].sum().nlargest(10)
save(best, "best customers")                     # puts a table into your folder
sql("select region, sum(amount) from orders group by region")
```

Packages such as matplotlib or scikit-learn are installed with one click. Pages can be saved for Jupyter, and
notebooks from there can be opened.

> [!IMPORTANT]
> Code can do whatever you can do on your computer. So nothing runs by itself, the chat can't use this page,
> and in every new folder you are asked first.

## The chat

![A dashboard, and next to it a chat in which it was asked for](chat.png)

*An example with the made-up orders that come with the app. The answers were written for this picture.*

Open **Ask** and write what you want, in any language: "clean this file and show our best customers", "how did
sales develop per month?", "make a dashboard for the team". The AI presses the same buttons as you do. Every
step appears in the chat, and its result next to it.

You choose who answers, and can change it at any time:

| | Claude | A free model on your computer |
|---|---|---|
| **Good at** | Finding out what you mean, also in long or unclear sentences | Simple wishes |
| **Costs** | You pay Anthropic with your own key: roughly 10 cents a question with the best model, less than a cent with the smallest. The chat shows what it has cost so far | Nothing |
| **What is sent** | Your questions, the names of files and columns, and the results with some example rows. Never a whole file | Nothing leaves the computer |
| **Needs** | A key from [platform.claude.com](https://platform.claude.com/keys/api-keys) with some credit | [Ollama](https://ollama.com/download), and a model of about 3 GB that the app downloads for you. Without a strong graphics card, an answer takes a minute or longer |

- **The AI doesn't calculate.** It asks PandexAI to do it. If it writes a number that is in none of the
  results, the app marks it, so you know which ones to rely on.
- **It can't break anything.** It cleans, combines, prepares, checks and calculates into new files, makes
  dashboards, and sets alerts. It can't change or delete your files, share them, write into a database, run
  code, or go to addresses on the internet. What you corrected by hand is left alone.
- **Your key stays with you.** It is kept outside the folder with your files, locked with your Windows
  account, or on other systems in a file only you can read.

---

## Dashboards

![A dashboard about a coffee shop: sales next to their targets, categories, a map of cities, and the best customers](map.png)

Pick a file and press **Dashboard**. PandexAI chooses charts that suit your data, and "Edit" changes every one
of them without code: several pages, maps, comparisons with last year, goals, running totals and more. Set the
name, color and logo of your company once in the settings.

- **Everything is connected.** Click a bar, a month or a place on the map, and every other number follows.
- **It follows its data.** Replace a file with a newer one, and the dashboard shows it, on your colleagues'
  screens too.
- **Comments.** You and your colleagues can write next to a dashboard, and you see which comments are new.

What can be shown, and how it is written down, is in [the commands](commands.md#dashboard-file).

### Reports and mails

![A slide with a chart and a sentence that says what is to be seen](report.png)

"Save as" makes a finished report out of a dashboard: PowerPoint and Word with real charts that can be changed
there, a PDF, or an Excel file with the numbers. Each chart gets a sentence that says what is to be seen.

On the page "Scheduled mails" you choose who gets it, and when: every day, every working day, once a week or
once a month. The newest data is fetched before. A PDF needs Microsoft Edge or Google Chrome on the computer.

### Alerts

![An alert for weekly sales: a chart with the weeks that would have rung in orange](alerts.png)

Choose a number, such as the sales of each week or the share of returned orders, and when you want to hear
about it: below or above a limit, after a sudden change, or when it is unlike it usually is. The chart shows
how often that would have happened until now, so you find a good limit before you save it. You are told on this
computer, by mail, or in a chat (Slack, Teams, Discord, Google Chat).

---

## Share it with your team

![Three colleagues: Anna sees only the rows of the North, Ben those of the South and the West, Clara everything](team.png)

Turn on sharing on the page "Team" and send your colleagues the address. They can filter and click through the
dashboards, but not change them, and they never see your files. There are two ways to let them in:

- **One password for everybody.** Everybody sees the same.
- **Each person signs in by themselves.** You invite them with a link that works once, and they choose their own
  password. For each person you decide which rows they see, such as only the region North, and which columns
  they don't, such as the salaries. Their pages don't hold the rest at all, so there is nothing hidden in them
  that somebody could find.

This works in the network of your office or through a VPN. For colleagues outside of it:

| | How it works | Good to know |
|---|---|---|
| **Locked files** | The dashboards become one file that only opens with the password. It goes into a folder that OneDrive or Google Drive keeps in step, or onto your web space (FTPS), and is renewed there when the numbers change | Works in any browser, even when your computer is off. Whoever finds the file without the password can't read it (AES-256) |
| **An address on the internet** | A free tunnel of Cloudflare leads to the page for your team | The computer has to be on and awake. The first time, the app downloads Cloudflare's program (20 to 56 MB), and it can take a quarter of an hour until a new address is known. The address is a new one every time the app starts, unless you have a domain and make your own tunnel at Cloudflare. The pages travel through Cloudflare, under its terms and without a guarantee |

> [!NOTE]
> Inside your network the connection isn't encrypted. Choose passwords that you use nowhere else.

---

## Starting, closing and updating

- **Start:** `npx pandexai@latest app` in the folder with your files. After that, a double-click on "Start
  PandexAI" in the same folder is enough. Each folder has its own files, dashboards and settings.
- **Update:** run the same line again. Your files and dashboards stay as they are.
- **Close:** it closes by itself when nobody has used it for an hour, unless dashboards are shared. With "Keep
  PandexAI running" in the settings it goes on fetching data, watching alerts and sending mails without a window,
  and starts together with the computer.
- **More room:** the bar on the left folds away with the button next to the name. The mouse slides it out again.
- **Light or dark:** it follows your computer, or what you choose in the settings.

### Keys that save time

| Keys | |
|---|---|
| **Ctrl K** | Opens and closes the chat |
| **Ctrl B** | Folds the bar on the left, and brings it back |
| **Ctrl Enter** | Runs a question in SQL, or a cell in Python |
| **Shift Enter** | Runs a cell in Python and goes to the next one |

On a Mac it is the ⌘ key instead of Ctrl.

## What stays where

The app runs on your computer and sends nothing anywhere, unless you connect its chat to Claude, let it send
alerts or reports by mail or to a chat, or share dashboards outside of your network. When you add data from the
web, a program or a database, it asks only that place.

Only the browser you started it in can use it. Colleagues reach a second, separate page that knows nothing but
the shared dashboards, and those hold only the columns their charts need.

What the app remembers is in the folder `.pandex` next to your files: reports, dashboards, older versions, and a
Python of its own, so nothing else on your computer changes.
