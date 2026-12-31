# PandexAI for Claude

Give Claude a spreadsheet and say what you want. PandexAI cleans it, combines it with
other files, checks it, compares it, analyzes it, or turns it into a dashboard you can
click through. Every number is calculated by real pandas code. Claude only picks the
right step and explains the result, so it never guesses a total or an average.

## Try it

Add a CSV, Excel or JSON file to the chat and write, for example:

- "Clean this file. Fill missing ages with the average and leave notes empty."
- "Combine these three files into one."
- "Split the name, add the city from customers.xlsx, and keep only this year."
- "What changed between January and February?"
- "Who are our ten best customers, and what did the north sell in March?"
- "Check that no amount is negative and every order has a customer."
- "Will we sell more next quarter? And who are the good customers that have stopped buying?"
- "Is the average order in the north really higher, or is that chance?"
- "Make PowerPoint slides about the sales for my boss."
- "Make a dashboard with revenue per month and our ten best customers. Our color is #0a7d5a."

You get the finished Excel files and dashboards as downloads. Your original file is never
changed.

## Setup

1. In Claude, open **Settings > Capabilities** and turn on **Code execution and file creation**.
2. Open **Plugins**, choose **Add**, then **Upload plugin**, and pick `pandexai-for-claude.zip`.

There is nothing else to install and no key to enter.

## Your data

The scripts run where Claude runs code for your chat and send nothing anywhere else. The
file you add to the chat is handled by Claude like every other file you give it. Claude
accepts files up to 30 MB. If your data can't leave your computer, use the PandexAI app
from https://github.com/jahirulanik/pandexai instead: it does the same work without Claude.

A dashboard is one HTML file. Everyone who has it can read the data inside, so ask for a
"locked" one before you share it: it holds only the columns the charts need.

## Credits

The maps are made from Natural Earth (public domain), and the names and positions of towns from
GeoNames (https://www.geonames.org, CC BY 4.0).
