<p align="center">
  <img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/banner.png" alt="PandexAI: from messy files to dashboards your whole team can open. On your own computer, with numbers you can trust." width="100%">
</p>

<p align="center">
  <a href="https://github.com/JahirulAnik/pandexai/actions/workflows/ci.yml"><img src="https://github.com/JahirulAnik/pandexai/actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
  <a href="https://www.npmjs.com/package/pandexai"><img src="https://img.shields.io/npm/v/pandexai?color=0a7d5a&label=npm" alt="Version on npm"></a>
  <a href="https://github.com/JahirulAnik/pandexai/releases/latest"><img src="https://img.shields.io/github/v/release/JahirulAnik/pandexai?color=0a7d5a&label=release" alt="Newest release"></a>
  <img src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-0c3b3c" alt="Runs on Windows, macOS and Linux">
  <a href="https://github.com/JahirulAnik/pandexai/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-c94713" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="#start-in-one-minute"><b>Start in one minute</b></a> ·
  <a href="#what-you-can-do-with-it">What you can do</a> ·
  <a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md">The app, page by page</a> ·
  <a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/commands.md">All commands</a> ·
  <a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/trust.md">Why the numbers are right</a> ·
  <a href="https://github.com/JahirulAnik/pandexai/blob/main/CHANGELOG.md">What is new</a>
</p>

PandexAI turns messy spreadsheets into clean tables, dashboards and finished reports. It gets your data from files,
the web, databases and programs such as Shopify or Google Analytics, puts it in order, and shows you what is in it.

It runs **on your own computer**. Your files stay where they are, the originals are never changed, and every number
is calculated by real code. An AI can help you if you like, but it never guesses a number, and everything works
without one.

## Start in one minute

Open a terminal in the folder with your files, and run:

```bash
npx pandexai@latest app
```

PandexAI opens in your browser. The next time, a double-click on **Start PandexAI** in the same folder is enough.
No files at hand? Press **Try it with an example**.

> You need [Python](https://www.python.org/downloads/) 3.10 or newer and [Node.js](https://nodejs.org) 18 or newer.
> Both are free, and PandexAI gets everything else by itself.

There are three ways to use it. They all calculate with the same code.

| | For whom | How it starts |
|---|---|---|
| **The app** | Everybody. Press buttons, or say what you want in your own words | `npx pandexai@latest app` |
| **In Claude** | People who use the Claude app | [Add the plugin](#in-the-claude-app) |
| **In your AI coding tool** | Developers with Claude Code, Cursor and similar tools | `npx pandexai@latest init`, then [`/pandex clean sales.csv`](#for-developers) |

Your colleagues need none of this. They open a link, and see the dashboards.

## What you can do with it

### 1. Bring your data together

<img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/add-data.png" alt="The page &quot;Add data&quot;: from this computer, the web, a program or a database" width="100%">

- **Files:** Excel, CSV, JSON, Parquet, SQLite and more, tables in a PDF, or a whole folder at once
- **The web:** a link to a file or to a page with a table, Google Sheets, OneDrive, SharePoint and Dropbox
- **Programs:** Shopify, WooCommerce, Google Analytics, Salesforce, HubSpot, Stripe, Airtable and others
- **Databases:** Snowflake, SQL Server, PostgreSQL, MySQL, and others through ODBC

The newest numbers come by themselves, as often as every 15 minutes. Tables that belong together are
[linked](https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#linked-tables) with one click, so that a dashboard about your orders also knows the city of each
customer.

### 2. Put it in order

<img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/app.png" alt="A list of orders on striped paper, and next to it what can be done with it" width="100%">

- **Clean** it: rows that are there twice, blanks, and names and dates that are written in different ways
- **Combine** files, and **prepare** tables step by step, like Power Query
- **Check** it against your own rules, and **compare** two files or two months
- **Go back** to an older version of a file at any time, also after a change in Excel

### 3. Find the answers

<table>
  <tr>
    <td width="50%" valign="top"><a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#pivot-tables"><img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/pivot.png" alt="A pivot table with categories and products, years and quarters"></a><br><b>Pivot tables:</b> drag columns around, and click on a number to see the rows behind it</td>
    <td width="50%" valign="top"><a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#forecasts-tests-and-customers"><img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/forecast.png" alt="The sales of the next six months, with the range in which they are expected"></a><br><b>Forecasts:</b> how it will probably go on, and how far off that was in the past</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#sql"><img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/sql.png" alt="A question in SQL with its answer"></a><br><b>SQL:</b> every file is a table, and every answer can become a chart</td>
    <td width="50%" valign="top"><a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#python"><img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/python.png" alt="Code in Python, and the chart that it has drawn"></a><br><b>Python:</b> your own code in cells, like in Jupyter</td>
  </tr>
</table>

- **Real or chance?** Find out whether two groups really differ, and what makes a number go up or down
- **Your customers:** who comes back, who the best ones are, and which good ones have gone silent
- **Key figures:** explain once what "margin" means in your company, and use the name everywhere

### 4. Show it

<img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/map.png" alt="A dashboard about a coffee shop: sales next to their targets, categories, a map of cities, and the best customers" width="100%">

- **Dashboards** with several pages, maps, comparisons with last year, forecasts and goals. Click a bar, and every other
  number follows
- **Change everything** without code, and give it the name, color and logo of your company
- **Finished reports** as PowerPoint, Word, PDF or Excel, with real charts and a sentence that says what is to be seen

### 5. Share it

<table>
  <tr>
    <td width="50%" valign="top"><a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#share-it-with-your-team"><img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/team.png" alt="Three colleagues, and which rows each of them sees"></a><br><b>Your team</b> opens a link. You decide for each person which rows they see, and which columns they don't, such as salaries</td>
    <td width="50%" valign="top"><a href="https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#alerts"><img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/alerts.png" alt="An alert for weekly sales, with the weeks in which it would have rung"></a><br><b>Alerts</b> tell you when a number gets too low, too high or unusual: on your computer, by mail or in a chat</td>
  </tr>
</table>

- **Mails** with the newest report, such as every Monday at 7:00
- **Comments** next to a dashboard, from you and your colleagues
- **Outside of your office** with files that only open with a password, or with an address on the internet

### Or just say it

<img src="https://raw.githubusercontent.com/JahirulAnik/pandexai/main/docs/chat.png" alt="A dashboard, and next to it a chat in which it was asked for" width="100%">

*An example with made-up orders. The answers were written for this picture.*

Open **Ask** and write "clean this and show our best customers", in any language. The AI presses the same buttons as you
do, and you see every step. You choose who answers: Claude with your own key, or a free model on your computer.
[More about the chat](https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#the-chat)

## Your data stays with you

- **Nothing is sent anywhere,** unless you connect the chat to Claude, send mails or messages, or share a dashboard outside
  of your network.
- **The originals are never changed.** Results are new files, and older versions are kept.
- **The AI never calculates.** It picks the right step and explains the result. If it writes a number that nobody has
  calculated, the app marks it.
- **Colleagues only get what you share.** Their pages hold the columns that the charts need, and nothing hidden that somebody
  could find.

How the numbers are checked, and what hasn't been tried with the real services yet, is in
[Why the numbers are right](https://github.com/JahirulAnik/pandexai/blob/main/docs/trust.md).

## In the Claude app

1. Download [`pandexai-for-claude.zip`](https://github.com/JahirulAnik/pandexai/releases/latest/download/pandexai-for-claude.zip).
2. In Claude, turn on **Settings > Capabilities > Code execution and file creation**.
3. Open **Plugins**, choose **Add**, then **Upload plugin**, and pick the file.

Then add a spreadsheet to a chat and write, for example, "make a dashboard with revenue per month and our ten best
customers". The file goes to Claude like everything else you add to a chat. If it must not leave your computer, use the app.

## For developers

```bash
npx pandexai@latest init
```

adds the `/pandex` commands to your project. Say what you want, and the AI picks the options:

```
/pandex clean sales.csv, fill age with the average
/pandex dashboard orders.csv with customers.csv, revenue per month and our best customers, in our green
/pandex forecast orders.csv what will we sell in the next quarter?
```

| | Commands |
|---|---|
| **Get data** | `fetch` |
| **Put it in order** | `clean` · `gather` · `prepare` · `validate` · `compare` · `anomalies` |
| **Find the answers** | `profile` · `analyze` · `calculate` · `pivot` · `sql` · `forecast` · `difference` · `influences` · `customers` |
| **Show it** | `dashboard` · `report` · `app` |

Each one is explained in [the commands](https://github.com/JahirulAnik/pandexai/blob/main/docs/commands.md). Every script prints one JSON report, so they work in your own
programs too:

```bash
python scripts/calculate.py orders.csv --what "total amount" --by customer --top 10
```

## Questions

<details>
<summary><b>What does it cost?</b></summary>
<br>

Nothing. PandexAI is free, also for companies, and the code is open. Only if you connect the chat to Claude, you pay
Anthropic for the answers, roughly 10 cents a question with the best model. The free model costs nothing.
</details>

<details>
<summary><b>Do I have to know how to program?</b></summary>
<br>

No. Only the first start needs one line in a terminal. Everything after that is buttons. SQL and Python are there for those
who like them.
</details>

<details>
<summary><b>Is there a website where I can sign in?</b></summary>
<br>

No, and that is on purpose. The app looks like a website, but it runs on your computer, so your files don't have to leave it.
Your colleagues reach the dashboards over your own network, or in the ways
[outside of it](https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#share-it-with-your-team).
</details>

<details>
<summary><b>Does it work without the internet?</b></summary>
<br>

Yes, after the first start. The internet is only needed for data from the web, for the chat with Claude, for mails, and when
something is used for the first time that needs one more package.
</details>

<details>
<summary><b>How big can my files be?</b></summary>
<br>

Files with hundreds of thousands of rows are fine on a usual computer. Cleaning 100,000 rows takes about 15 seconds. Tables
with many millions of rows can stay in their database, which adds them up, so that every total is still exact. [More about big tables](https://github.com/JahirulAnik/pandexai/blob/main/docs/app.md#tables-that-are-too-big)
</details>

<details>
<summary><b>How do I get a newer version?</b></summary>
<br>

Run `npx pandexai@latest app` in the same folder again. Your files, dashboards and settings stay as they are. What changed is
in the [changelog](https://github.com/JahirulAnik/pandexai/blob/main/CHANGELOG.md).
</details>

<details>
<summary><b>How do I get rid of it?</b></summary>
<br>

Turn off "Keep PandexAI running" in the settings if you use it, and close the app. Then delete the folder `.pandex` and "Start
PandexAI" next to your files, and the folder `.pandexai` in your user folder, where it keeps its keys. Everything else that it
made are normal files, which you can keep.
</details>

## What comes next

An installer that needs neither a terminal nor Python or Node. After that: signing in with the account of your company, and
working on the same dashboard with several people.

Something doesn't work, or is missing? [Tell us](https://github.com/JahirulAnik/pandexai/issues). A small file in which it
happens helps more than any description.

## Contributing

[CONTRIBUTING.md](https://github.com/JahirulAnik/pandexai/blob/main/CONTRIBUTING.md) explains how the project is put together. The short version:

```bash
git clone https://github.com/JahirulAnik/pandexai && cd pandexai
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest            # about 1,300 tests. With pytest-xdist, "pytest -n 4" is much faster
ruff check scripts tests tools
```

Good first contributions: a public dataset that breaks a rule, added to `real_data/` with a failing test, or another way to
write "missing" that you have met in the wild.

## License

[MIT](https://github.com/JahirulAnik/pandexai/blob/main/LICENSE). The maps are made from [Natural Earth](https://www.naturalearthdata.com) (public domain), and the names and
positions of towns from [GeoNames](https://www.geonames.org) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
