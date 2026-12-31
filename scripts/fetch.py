import os
import re

from clean import CommandLine, run_command
from programs import PROGRAMS
from sources import MAX_ROWS, fetch, look
from storage import Drawer, unlock

# Gets data from somewhere else and keeps it as a file in the project: from an address on the web, a
# folder, or a database.


def find_connection(name):
    """A database that was connected in the app, by its name. Returns (connection, its password)."""
    known = Drawer("connections.json").read()
    match = next((c for key, c in known.items() if name.lower() in (key, c["name"].lower())), None)
    if match is None:
        names = ", ".join(c["name"] for c in known.values())
        raise ValueError(
            f"There is no connection called '{name}'. " + (f"There are: {names}." if names else "Connect the database once in the app (Add data), so that its "
            "password stays out of the command line."))
    return match, unlock(match.get("secret"))


def file_stem(name):
    """A name for the new file that every system can store."""
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*]', " ", str(name))
    return re.sub(r"\s+", " ", name).strip(" .")[:80] or "data"


def main(argv):
    parser = CommandLine(
        "fetch.py",
        "<web address, folder or PDF file> [--table <name or number>] [--files <pattern>] [--as <name>] [--replace] [--look]\n"
        "or: python fetch.py --connection <name> [--table <schema.table> | --query <SQL>] [--limit <number>] [--days <number>] [--as <name>] [--replace] [--look]",
        files="files_or_address",
    )
    parser.add_argument("--connection")
    parser.add_argument("--table")
    parser.add_argument("--query")
    parser.add_argument("--files")
    parser.add_argument("--limit", type=int, default=MAX_ROWS)
    parser.add_argument("--days", type=int)
    parser.add_argument("--as", dest="name")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--look", action="store_true")
    args = parser.parse_args(argv)
    connection = secret = None
    if args.connection:
        connection, secret = find_connection(args.connection)
        schema, _dot, table = (args.table or "").rpartition(".")
        source = {"kind": "database", "schema": schema, "table": table, "query": args.query, "limit": args.limit}
        if connection["engine"] in PROGRAMS:
            table, source = args.table, {"kind": "program", "table": args.table, "days": args.days, "limit": args.limit}
        if not args.look and bool(args.table) == bool(args.query):
            parser.error("say what to read with --table or --query, or see what there is with --look")
    elif len(args.files_or_address) == 1:
        where = args.files_or_address[0]
        source = {"kind": "folder", "path": where, "files": args.files} if os.path.isdir(where) else {"kind": "file", "path": where, "table": args.table} if where.lower().endswith(".pdf") and os.path.isfile(where) else {"kind": "web", "address": where, "table": args.table}
    else:
        parser.error("one web address or folder is needed, or --connection")
    if args.look:
        return look(source, connection, secret)

    name = args.name or (table if connection and args.table else None) or look(source).get("name") if not args.query else args.name or "query"
    stem = file_stem(name)
    taken = [f for f in os.listdir() if os.path.splitext(f)[0].lower() == stem.lower()]
    if taken and not args.replace:
        raise ValueError(f"There already is a file called '{taken[0]}'. Choose another name with --as, or replace it with --replace.")
    report = fetch(source, stem, connection, secret)
    return {"source": args.connection or where, "fetched_file": report.pop("path"), **report}


if __name__ == "__main__":
    run_command(main)
