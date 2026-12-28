# app

Opens PandexAI as an app in the browser: the same work with buttons instead of commands,
for people who would rather click than type. It runs only on this computer, and only the
person who started it can use it.

In the app, the user can:
- add files by dropping them into the window, and see the rows and what is missing
- add data from elsewhere ("Add data"): a web address, a table on a web page, Google Sheets, a
  link from OneDrive, SharePoint or Dropbox, a whole folder, something they copied, or a
  database (Snowflake, SQL Server, PostgreSQL, MySQL, others through ODBC). It can be fetched
  again with one click or by itself. Never ask for the password of a database here: the user
  types it into the app.
- clean, combine, check, compare, analyze and calculate, with the options as simple choices,
  and read the result in plain words
- prepare a table step by step ("Prepare"), with a menu on every column and formulas like in
  Excel. The steps are done again by themselves when the file changes.
- ask questions in SQL ("SQL"), about the files or a connected database, with worksheets, a
  history, and answers that can be saved as files
- say what they want in a chat ("Ask") instead. The AI in it is chosen there: Claude with the
  user's own key, or a free model on this computer. Never ask for that key here, and never
  type it in for them: the user pastes it into the app.
- make dashboards, change them, and share them with colleagues in the same network through
  one address and a password. Shared dashboards show new numbers by themselves when a file
  changes.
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
4. It closes by itself when nobody has used it for an hour, unless dashboards are shared.

## Example

user runs: /pandex app
-> python scripts/app.py
-> "PandexAI is open in your browser. Drop a file into the window, or pick one of the files
   from this folder on the left."
