# gather

Combines two or more files (CSV, Excel, or JSON) into one organized file, in
whichever of three ways fits:

- joined: a column genuinely connects the files (customers and their orders), so
  their rows are matched on it. The column's VALUES have to overlap, not just its
  name. The name may be written differently: customer_id, customerID, cust_id and
  customer_no all match, and so does a plain "id" in customers.csv.
  - If no single column identifies a row, several together can: date and store.
  - With three or more files, each can be linked through a different column:
    orders with customers by customer, and with products by product. Files with the
    same columns (orders_january, orders_february) are put together first.
- stacked: the files have the same columns (January, February, ...), so their rows
  are put under each other. A source_file column says where each row came from.
- linked_sheets: nothing reliably connects them, so each file is kept as its own
  sheet inside one workbook instead of forcing an incorrect join.

A column is never joined on if its values repeat in more than one file (a status, a
region), because that would pair every match with every other and multiply the rows.
Neither is a plain id or row-number column that just counts 1, 2, 3 in each file.

A single workbook with several sheets works too: its sheets are then combined as
if they were files. With other files, write book.xlsx::* for all of its sheets, or
book.xlsx::February for one. Without that, only the first sheet is used.

The original files are NEVER modified. A new results folder is created
named "<first-file-name>_gathered_results", containing "gathered.xlsx"
(with Excel AutoFilter on every sheet), or "gathered.csv" if there are more rows
than Excel can hold (1,048,575).

If no filenames are given at all, it auto-discovers every data file
(CSV/Excel/JSON) sitting directly in the current project folder (not
inside subfolders, and not hidden or settings files such as package.json) and
combines those instead. It also remembers its own output: after a successful
gather, the other commands run with no filename automatically use whatever
gather just produced, so they can be chained.

## How to run this command

1. Run: python scripts/gather.py <file1> <file2> [file3 ...]
   or, with no filenames, to auto-combine everything in the project:
   python scripts/gather.py
   (SKILL.md says which Python to use)
   Option, when the user says which column belongs together:
   - --on <column>, or --on <column in file 1>=<column in file 2> if the names
     differ, e.g. --on id=customer_id
   - several columns together: --on date,store or --on date=day,store
   - with three or more files linked through different columns, one --on per link:
     --on customer_id --on article=product_id. Links that aren't named are still
     detected automatically.
2. The script prints a JSON report. Fields to look for:
   - mode: "joined", "stacked" or "linked_sheets" (see above), with a reason for
     the last two
   - row_counts_per_file: how many rows each input file had
   - final_row_count: rows in the combined result (not for linked_sheets)
   - gathered_file: path to the output file (in a folder next to the first input file)
   - too_long_for_excel: present only if it had to be a .csv file. Tell the user.
   - auto_discovered_files: present only when no filenames were given -
     the list of files gather found and used on its own. Always tell the
     user which files these were, they didn't type them themselves.
   - file_notes: present only if a file needed special handling. Per file it
     may contain any of the notes listed in SKILL.md, such as
     malformed_rows_skipped with malformed_row_numbers. Tell the user about
     these; they affect the combined result.
   Only when joined through one column that all files share:
   - join_column / join_column_overlap_score: which column was used to
     join ("date + store" for two together), and how strong the match was from
     0 to 1
   - join_columns_per_file: present if the column has a different name per file.
     Mention it, so the user can confirm that these are the same thing.
   - rows_without_a_match_per_file: rows with no partner in the other file. They
     are kept, with blanks in the other file's columns. Tell the user if there are any.
   - values_repeated_in_several_files: present if some join values appear more than
     once in both files, which duplicated those rows. Suggest cleaning the files first.
   Only when joined through different columns:
   - joined_starting_from: the file the others were added to. The result has one
     row for each of its rows, plus the rows that matched nothing.
   - join_steps: one entry per added file, with the file it was joined_to, the
     columns used, and rows_without_a_match for both. If values_repeated_in_file is
     present, some IDs appear more than once in the added file, which duplicated
     rows. Suggest cleaning that file first.
   - files_kept_separate: files that are on their own sheet next to "gathered", and
     why. Always tell the user. Usually it is a second list about the same thing
     (orders and payments of the same customers): in one table every order would be
     paired with every payment, and all totals would be wrong.
   Only when stacked, or in stacked_first if parts were stacked before joining:
   - ids_in_more_than_one_file: present if the same ID appears in several files.
     They may be two versions of the same data rather than two parts of it. Then
     suggest "/pandex compare", or joining with --on.
   Only for linked_sheets:
   - columns_considered: columns that looked promising, and why_not. If one of them
     does belong together, offer to run it again with --on.
3. Do NOT recompute, estimate, or guess any of these numbers yourself.
   Present a clear summary: which files were combined (including which
   ones were auto-discovered, if any), how (joined on which column, stacked,
   or kept as separate sheets and why), and where the result was saved.
4. Always make clear the original files were left untouched.
5. If the error mentions finding fewer than 2 data files in the folder,
   tell the user plainly and suggest either adding more files or listing
   filenames explicitly.

## Example

user runs: /pandex gather sales.xlsx cost.xlsx
-> python scripts/gather.py sales.xlsx cost.xlsx
-> if both files share a real "date" column with overlapping values:
   creates sales_gathered_results/gathered.xlsx, one sheet, joined on date
-> if no reliable shared column exists:
   creates sales_gathered_results/gathered.xlsx with two separate sheets
   (sales, cost), each with AutoFilter
-> present the JSON report as a readable summary

user runs: /pandex gather orders.csv customers.csv products.csv
-> python scripts/gather.py orders.csv customers.csv products.csv
-> "Every order now has its customer and its product next to it. 2 orders have a
   customer that isn't in customers.csv, and 1 customer has no orders. They are kept,
   with blanks."

user runs: /pandex gather (no filenames)
-> python scripts/gather.py
-> auto-discovers every CSV/Excel/JSON file in the project folder and
   combines them the same way
-> tell the user exactly which files were found and used
