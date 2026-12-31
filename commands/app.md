# app

Opens PandexAI as an app in the browser: the same work with buttons instead of commands,
for people who would rather click than type. It runs only on this computer, and only the
person who started it can use it.

In the app, the user can:
- add files by dropping them into the window, and see the rows and what is missing
- add data from elsewhere ("Add data"): a web address, a table on a web page, Google Sheets, a
  link from OneDrive, SharePoint or Dropbox, a table in a PDF, a whole folder, something they
  copied, a program (Shopify, WooCommerce, Google Analytics, Salesforce, HubSpot, Stripe, Airtable,
  and others that give out JSON), or a database (Snowflake, SQL Server, PostgreSQL, MySQL, others
  through ODBC). It can be fetched again with one click or by itself. A table that is too big to
  fetch is added up in the database, and only the sums come here. Never ask for a password or a key
  here: the user types it into the app.
- put a table into a connected database, also Snowflake, for other programs ("Put it in a
  database"), and let it follow the file. This is the only place where PandexAI writes to one.
- clean, combine, check, compare, analyze and calculate, look ahead ("Forecast"), test a
  difference ("Real or chance"), find out what influences a number, and look at the customers, with
  the options as simple choices, and read the result in plain words
- drag columns into a pivot table ("Pivot tables"), and see the rows behind each number
- explain a key figure such as the margin once ("Key figures"), and what each column means
  ("Columns"). Both stand in text files of the folder: pandex-figures.txt and pandex-columns.txt
- go back to an older version of a file ("Versions"), also after a change in Excel, or bring back one
  that was removed
- prepare a table step by step ("Prepare"), with a menu on every column and formulas like in
  Excel. The steps are done again by themselves when the file changes.
- ask questions in SQL ("SQL"), about the files or a connected database, with worksheets, a
  history, and answers that can be saved as files, or shown as a chart and put on a dashboard
- write their own code ("Python"), in cells like in Jupyter. You can't run anything there, and
  shouldn't tell the user to run code that they don't understand.
- link tables that belong together ("Linked tables"), so that a dashboard about the orders
  can also use the customers and the products
- be told when a number gets too high, too low or unusual ("Alerts"): on the computer, by mail,
  or in a chat such as Slack or Teams
- say what they want in a chat ("Ask") instead. The AI in it is chosen there: Claude with the
  user's own key, or a free model on this computer. Never ask for that key here, and never
  type it in for them: the user pastes it into the app.
- make dashboards, also with maps, change them, and share them with colleagues ("Team"):
  with one password for everybody, or with an invitation for each person, who then may only
  see their own rows, and not the columns that are hidden from them. Shared dashboards show new
  numbers by themselves when a file changes. Everybody can write comments next to them.
- save a dashboard as PowerPoint, Word, PDF or Excel ("Save as"), or have it sent by mail at a fixed
  time ("Scheduled mails")
- reach colleagues outside of the network: with locked files in a shared folder or on the
  company's web space, or with an address on the internet that leads to this computer
- set the company's name, color and logo once, for every new dashboard

It works in one folder: the project folder, unless another one is given. Everything the
commands made there shows up in the app, and the other way round. The original files are
NEVER modified.

## How to run this command

1. Run: python scripts/app.py
   or, for another folder: python scripts/app.py <folder>
   (SKILL.md says which Python to use)
   The app opens in the browser and keeps running in the background, the command itself is
   done after a second or two.
   Options:
   - --no-browser: start it without opening the browser
   - --port <number>: another port than 8720, if the user asks for one
   - --stop: close the app for this folder
   - --serve is used by the app itself. Don't run it.
2. The script prints a JSON report:
   - address: where the app is. Give it to the user in case the browser didn't open. It
     contains a key, so it is only for them, not for sharing.
   - already_open: true if it was open before, and is now shown again
   - folder: the folder it works in
   - closed: only with --stop. false means that it wasn't open.
3. Tell the user in one or two sentences that it is open, and what they can do there. If
   they want colleagues to see a dashboard, point them to "Team" in the app.
4. It closes by itself when nobody has used it for an hour, unless dashboards are shared or
   the user has turned on "Keep PandexAI running" in the settings. Then it also starts
   together with the computer, and goes on fetching data, watching the alerts and sending the mails.

## Example

user runs: /pandex app
-> python scripts/app.py
-> "PandexAI is open in your browser. Drop a file into the window, or pick one of the files
   from this folder on the left."
