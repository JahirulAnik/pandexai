import csv
import datetime
import decimal
import fnmatch
import gzip
import json
import os
import re
import shutil
import ssl
import tempfile
import urllib.error
import urllib.request
import zipfile
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import pandas as pd
from clean import json_safe, open_table
from discovery import DATA_EXTENSIONS, is_data_file
from extras import need
from loaders import load_dataframe, sheets_with_data
from readers import find_records, flatten, html_tables, read_xml

# Where data can come from besides a file that is already there: an address on the web, a folder that
# gets new files, and databases. Whatever it is, it becomes a file, so that everything else works with
# it as usual. Nothing is ever written to a source.

MAX_DOWNLOAD = 1_000_000_000
MAX_ROWS = 1_000_000
PATIENCE = 60
SAMPLE_ROWS = 20
# Showing the first rows of every sheet is only quick for a small workbook.
SMALL_BOOK, FEW_SHEETS = 4_000_000, 12

ENGINES = {
    "postgresql": {"name": "PostgreSQL", "package": "psycopg", "port": 5432, "quote": '""'},
    "mysql": {"name": "MySQL or MariaDB", "package": "pymysql", "port": 3306, "quote": "``"},
    "sqlserver": {"name": "SQL Server", "package": "mssql_python", "port": 1433, "quote": "[]"},
    "snowflake": {"name": "Snowflake", "package": "snowflake.connector", "port": None, "quote": '""'},
    "odbc": {"name": "Another database (ODBC)", "package": "pyodbc", "port": None, "quote": '""'},
}
READING = {"select", "with", "values", "table", "show", "describe", "desc", "explain"}


# ---------------------------------------------------------------- the web


def direct_address(address):
    """The address of the file itself. Google Sheets, GitHub, Dropbox and OneDrive give people links
    that open a page with the file in it."""
    address = address.strip()
    parts = urlsplit(address if "://" in address else f"https://{address}")
    host, path = (parts.hostname or "").lower(), parts.path
    if parts.scheme not in ("http", "https") or "." not in host and host != "localhost" and ":" not in host:
        raise ValueError(f"'{address}' isn't a web address. It has to look like https://example.com/prices.csv")
    if host == "docs.google.com" and (sheet := re.match(r"/spreadsheets/(?:u/\d+/)?d/(e/)?([\w-]+)", path)):
        return f"https://docs.google.com/spreadsheets/d/{'e/' if sheet[1] else ''}{sheet[2]}/{'pub?output=xlsx' if sheet[1] else 'export?format=xlsx'}"
    if host in ("github.com", "www.github.com") and (file := re.match(r"/([^/]+)/([^/]+)/(?:blob|raw)/(.+)", path)):
        return f"https://raw.githubusercontent.com/{file[1]}/{file[2]}/{file[3]}"
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if host.endswith("dropbox.com"):
        query["dl"] = "1"
    elif host in ("1drv.ms", "onedrive.live.com") or host.endswith(".sharepoint.com"):
        query["download"] = "1"
    else:
        return urlunsplit(parts)
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query), ""))


def _in_words(e, address):
    """Why an address didn't work, and what helps."""
    host = urlsplit(address).hostname
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return f"{host} doesn't give this out without signing in ({e.code}). Share it with everybody who has the link, or download it yourself and add the file."
        if e.code in (404, 410):
            return f"There is nothing at this address any more ({e.code}). Check the link."
        return f"{host} answered with an error ({e.code}). Try again later."
    reason = getattr(e, "reason", e)
    if isinstance(reason, ssl.SSLError):
        return f"The connection to {host} isn't safe, because its certificate can't be checked."
    if isinstance(reason, TimeoutError):
        return f"{host} took too long to answer. Try again later."
    return f"{host} can't be reached. Check the address and the internet connection."


def _download(address, folder):
    """Returns (path of the raw file, the name its owner gave it)."""
    request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0 (compatible; table reader)", "Accept": "*/*", "Accept-Encoding": "identity"})
    path = os.path.join(folder, "download")
    try:
        with urllib.request.urlopen(request, timeout=PATIENCE) as answer, open(path, "wb") as f:
            name, size = answer.headers.get_filename() or "", 0
            while part := answer.read(1 << 20):
                size += len(part)
                if size > MAX_DOWNLOAD:
                    raise ValueError(f"This is bigger than {MAX_DOWNLOAD // 10**9} GB, which is too much to download.")
                f.write(part)
            address = answer.geturl()
    except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError) as e:
        raise ValueError(_in_words(e, address)) from e
    if size == 0:
        raise ValueError("There is nothing in this file (0 bytes).")
    return path, os.path.basename(name) or unquote(os.path.basename(urlsplit(address).path))


def kind_of(path):
    """What a file is, going by its first bytes. Its name or what a server says about it can be wrong."""
    with open(path, "rb") as f:
        start = f.read(4096)
    if start.startswith(b"PK\x03\x04"):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
        return "xlsb" if "xl/workbook.bin" in names else "xlsx" if any(n.startswith("xl/") for n in names) else "ods" if "content.xml" in names else "zip"
    for beginning, kind in ((b"\xd0\xcf\x11\xe0", "xls"), (b"PAR1", "parquet"), (b"SQLite format 3\0", "db"), (b"\x1f\x8b", "gz")):
        if start.startswith(beginning):
            return kind
    if start.startswith(b"%PDF"):
        raise ValueError("This is a PDF. Tables in a PDF can't be read reliably. Ask for the numbers as Excel or CSV.")
    text = start.decode("utf-8", "replace").lstrip("\ufeff \t\r\n").lower()
    if text[:1] in "{[" and text:
        return "json"
    if text.startswith("<"):
        return "html" if re.search(r"<!doctype html|<html|<head|<body|<table", text) else "xml"
    if "\0" in text:
        raise ValueError("This isn't a kind of file that PandexAI can read.")
    return "csv"


def _copy(packed, f):
    """A small archive can hold an endless file, so what comes out of it is counted."""
    size = 0
    while part := packed.read(1 << 20):
        size += len(part)
        if size > MAX_DOWNLOAD:
            raise ValueError("The file in this archive is too big.")
        f.write(part)


def _unpacked(path, name, folder):
    """A file inside a ZIP or GZ archive."""
    if kind_of(path) == "gz":
        with gzip.open(path) as packed, open(os.path.join(folder, "unpacked"), "wb") as f:
            _copy(packed, f)
        return os.path.join(folder, "unpacked"), re.sub(r"\.gz$", "", name, flags=re.IGNORECASE)
    with zipfile.ZipFile(path) as archive:
        inside = [i for i in archive.infolist() if is_data_file(os.path.basename(i.filename)) and "__MACOSX" not in i.filename]
        if not inside:
            raise ValueError("There is no data file in this ZIP archive.")
        biggest = max(inside, key=lambda i: i.file_size)
        with archive.open(biggest) as packed, open(os.path.join(folder, "unpacked"), "wb") as f:
            _copy(packed, f)
    return os.path.join(folder, "unpacked"), os.path.basename(biggest.filename)


def read_web(source, folder, for_look=False):
    """Fetches an address. Returns {"name", "kind", "tables"}, and with the table that was chosen "path"
    (a file that can be kept as it is) or "data"."""
    address = direct_address(source["address"])
    path, name = _download(address, folder)
    kind = kind_of(path)
    if kind in ("zip", "gz"):
        path, name = _unpacked(path, name, folder)
        kind = kind_of(path)
    result = {"name": os.path.splitext(name)[0], "kind": kind, "tables": []}
    if kind == "html":
        with open(path, encoding="utf-8", errors="replace") as f:
            page = f.read()
        if "docs.google.com" in address:
            raise ValueError('This sheet is private. In Google Sheets choose "Share", then "Anyone with the link", and try again.')
        tables = html_tables(page)
        if not tables:
            raise ValueError("This is a web page without a table. Look for a link to a CSV or Excel file on it, and use the address of that.")
        title = re.search(r"<title[^>]*>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
        result["name"] = re.split(r"\s[-|–]\s", " ".join(title[1].split()))[0] if title else result["name"]
        result["tables"] = [_describe(f"Table {i}", df) for i, df in enumerate(tables, start=1)]
        return {**result, "data": tables[_which_table(source, tables)]}
    if kind in ("json", "xml"):
        return {**result, "data": _records(path, kind)}
    named = f"{path}.{kind}"
    os.replace(path, named)
    if kind in ("xlsx", "xls", "xlsb", "ods", "db"):
        result["tables"] = _describe_sheets(named) if for_look else []
    return {**result, "path": named}


def _which_table(source, tables):
    """The number of the wanted table. If the page has changed, the one with the same columns is meant,
    and without a wish the biggest."""
    wanted = source.get("columns")
    if source.get("table"):
        number = int(re.sub(r"\D", "", str(source["table"])) or 0) - 1
        if 0 <= number < len(tables) and (not wanted or list(tables[number].columns) == wanted):
            return number
        same = [i for i, df in enumerate(tables) if list(df.columns) == wanted]
        if not same:
            raise ValueError(f"The page has {len(tables)} tables, and table {source['table']} isn't there any more, or it has other columns now.")
        return same[0]
    return max(range(len(tables)), key=lambda i: tables[i].size)


def _records(path, kind):
    if kind == "xml":
        return read_xml(path)
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    try:
        document = json.loads(text)
    except ValueError:
        document = [json.loads(line) for line in text.splitlines() if line.strip()]  # one record per line
    records, _place = find_records(document)
    if not records:
        raise ValueError("There is no list of records in this JSON document.")
    return flatten(records)


def _describe(name, df):
    rows = json_safe(df.head(SAMPLE_ROWS).astype(object).to_numpy().tolist())
    return {"name": name, "columns": [str(c) for c in df.columns], "row_count": len(df), "rows": rows}


def _describe_sheets(path):
    """The sheets of a workbook or the tables of a SQLite file, with their first rows if that is quick."""
    names = sheets_with_data(path)
    if os.path.getsize(path) > SMALL_BOOK or len(names) > FEW_SHEETS:
        return [{"name": name} for name in names]
    found = []
    for name in names:
        try:
            found.append(_describe(name, load_dataframe(f"{path}::{name}")[0]))
        except (ValueError, OSError):  # a sheet with a picture, for example
            found.append({"name": name})
    return found


# ---------------------------------------------------------------- a folder


def folder_files(source):
    """The data files in a folder whose names fit a pattern such as *.csv or sales*.xlsx."""
    path = os.path.expanduser(str(source["path"]).strip().strip('"'))
    if not os.path.isdir(path):
        raise ValueError(f"There is no folder '{path}'.")
    pattern = (source.get("files") or "*").strip().lower()
    names = sorted(n for n in os.listdir(path) if is_data_file(n) and fnmatch.fnmatch(n.lower(), pattern) and os.path.isfile(os.path.join(path, n)))
    if not names:
        raise ValueError(f"There is no data file in '{path}'" + (f" whose name fits '{pattern}'." if pattern != "*" else "."))
    return path, names


def read_folder(source):
    """All files under each other, with the name of the file in a column. A column that some of them
    don't have is blank there, and is mentioned."""
    path, names = folder_files(source)
    frames, columns = [], {}
    for name in names:
        try:
            df = open_table(os.path.join(path, name))[0]
        except ValueError as e:
            raise ValueError(f"'{name}' can't be read. {str(e).replace(path + os.sep, '')}") from e
        for column in df.columns:
            columns.setdefault(column, []).append(name)
        frames.append(df.assign(source_file=name))
    result = {"name": os.path.basename(os.path.normpath(path)), "kind": "folder", "tables": [], "files": names, "data": pd.concat(frames, ignore_index=True)}
    odd = {str(c): len(found) for c, found in columns.items() if len(found) < len(names)}
    if odd:
        result["columns_not_in_every_file"] = odd
    return result


# ---------------------------------------------------------------- databases


def connect(connection, secret):
    """Opens a connection that can only read, as far as the database knows such a thing."""
    engine = connection.get("engine")
    if engine not in ENGINES:
        raise ValueError(f"PandexAI doesn't know the database '{engine}'. It knows: {', '.join(ENGINES)}.")
    driver = need(ENGINES[engine]["package"])
    try:
        return CONNECT[engine](driver, connection, secret)
    except Exception as e:  # every driver has its own kinds of errors
        raise ValueError(_refused(engine, connection, str(e))) from e


def _postgresql(driver, c, secret):
    opened = driver.connect(
        host=c.get("host"), port=int(c.get("port") or 5432), dbname=c.get("database"), user=c.get("user"), password=secret or None, connect_timeout=15,
        application_name="PandexAI")
    opened.read_only = True
    return opened


def _mysql(driver, c, secret):
    return driver.connect(
        host=c.get("host"), port=int(c.get("port") or 3306), user=c.get("user"), password=secret or "", database=c.get("database") or None, charset="utf8mb4",
        connect_timeout=15, init_command="SET SESSION TRANSACTION READ ONLY", cursorclass=driver.cursors.SSCursor)


def _in_braces(value):
    """A value in a connection string, in which ; and } have a meaning."""
    return "{" + str(value or "").replace("}", "}}") + "}"


def _sqlserver(driver, c, secret):
    who = "Trusted_Connection=yes" if c.get("sign_in") == "windows" else f"UID={_in_braces(c.get('user'))};PWD={_in_braces(secret)}"
    server = c.get("host") if "\\" in str(c.get("host")) else f"{c.get('host')},{int(c.get('port') or 1433)}"
    return driver.connect(
        f"Server={_in_braces(server)};Database={_in_braces(c.get('database') or 'master')};{who};Encrypt=yes;"
        f"TrustServerCertificate={'yes' if c.get('trust') else 'no'};ApplicationIntent=ReadOnly")


def _snowflake(driver, c, secret):
    host = str(c.get("host")).strip()
    in_address = re.search(r"app\.snowflake\.com/([^/]+)/([^/#?]+)", host)
    account = f"{in_address[1]}-{in_address[2]}" if in_address else re.sub(r"^https?://|\.snowflakecomputing\.com.*$", "", host)
    options = {"account": account, "user": c.get("user"), "application": "PandexAI", "login_timeout": 120}
    options.update({k: c[k] for k in ("warehouse", "database", "schema", "role") if c.get(k)})
    options.update({"authenticator": "externalbrowser"} if c.get("sign_in") == "browser" else {"password": secret})
    return driver.connect(**options)


def _odbc(driver, c, secret):
    return driver.connect(f"{str(c.get('host')).rstrip(';')}{f';PWD={_in_braces(secret)}' if secret else ''}", readonly=True, timeout=15)


CONNECT = {"postgresql": _postgresql, "mysql": _mysql, "sqlserver": _sqlserver, "snowflake": _snowflake, "odbc": _odbc}


# A helper of the app keeps its connections for the next question. Everybody else closes them.
KEPT = None


def ask_database(connection, secret, work):
    """Lets work(connection) do something with a database."""
    key = json.dumps([{k: v for k, v in connection.items() if k != "name"}, secret], sort_keys=True)
    for kept in (KEPT.pop(key, None) if KEPT is not None else None, None):
        opened = kept or connect(connection, secret)
        try:
            result = work(opened)
            opened.rollback()  # nothing was changed, but the server would wait for the end of it
        except Exception:
            _close(opened)
            if kept is None:
                raise
            continue  # it may only have been too old. A real mistake happens again with a new one
        if KEPT is None:
            _close(opened)
        else:
            KEPT[key] = opened
        return result


def _close(opened):
    try:
        opened.close()
    except Exception:  # noqa: BLE001 - it was closed from the other side already
        pass


def _refused(engine, c, text):
    """What a person can do about it. The driver's own words are at the end, for whoever helps them."""
    name, lower = ENGINES[engine]["name"], text.lower()
    own = f" ({' '.join(text.split())[:300]})"
    if re.search(r"password|authentication|login failed|access denied|incorrect username|role \"|28000|390100", lower):
        return f"{name} doesn't accept this user and password.{own}"
    if engine == "snowflake" and re.search(r"404|not found", lower):
        return f"There is no Snowflake account '{c.get('host')}'. It looks like myorg-account1. In Snowflake it is in the account menu, under “View account details”.{own}"
    if re.search(r"certificate", lower):
        return f'The certificate of the server can\'t be checked. If it is a server of your own company, turn on "The server has a certificate of its own".{own}'
    if re.search(r"does not exist|unknown database|cannot open database", lower):
        return f"There is no database '{c.get('database')}' there.{own}"
    if re.search(r"timed? ?out|refused|could not translate|getaddrinfo|network|unreachable|no such host|can't connect|not found|10060|10061|11001", lower):
        return f"The server '{c.get('host')}' can't be reached. Check its name and port, and whether you need a VPN.{own}"
    return f"{name} refused the connection.{own}"


def list_tables(opened, engine, c):
    """[{"schema", "name", "is_view"}] of everything that can be read."""
    if engine == "odbc":
        rows = [(r.table_schem or r.table_cat or "", r.table_name, r.table_type) for r in opened.cursor().tables()]
        return [_table(schema, name, "VIEW" in kind) for schema, name, kind in rows if kind in ("TABLE", "VIEW")]
    cursor = opened.cursor()
    if engine == "snowflake":
        found = []
        where = f"in database {quoted(engine, c['database'])}" if c.get("database") else "in account"
        for kind in ("tables", "views"):
            cursor.execute(f"show {kind} {where}")
            names = [d[0].lower() for d in cursor.description]
            rows = [dict(zip(names, row)) for row in cursor.fetchall()]
            found += [_table(f"{r['database_name']}.{r['schema_name']}", r["name"], kind == "views") for r in rows if r["schema_name"] != "INFORMATION_SCHEMA"]
        return sorted(found, key=lambda t: (t["schema"], t["name"]))
    cursor.execute(
        "select TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE from INFORMATION_SCHEMA.TABLES where TABLE_SCHEMA not in "
        "('information_schema', 'INFORMATION_SCHEMA', 'pg_catalog', 'mysql', 'performance_schema', 'sys') order by 1, 2")
    return [_table(*(v.decode() if isinstance(v, bytes) else v for v in row[:2]), "VIEW" in str(row[2])) for row in cursor.fetchall()]


def _table(schema, name, is_view):
    return {"schema": schema, "name": name, "is_view": bool(is_view)}


def quoted(engine, name):
    begin, end = ENGINES[engine]["quote"]
    return f"{begin}{str(name).replace(end, end * 2)}{end}"


def table_query(engine, schema, name, limit):
    """Reads one table. One row more than wanted shows whether there would be more."""
    where = ".".join(quoted(engine, part) for part in [*(schema.split(".") if engine == "snowflake" else [schema] if schema else []), name])
    if engine == "sqlserver":
        return f"select top ({limit + 1}) * from {where}"
    return f"select * from {where}" + ("" if engine == "odbc" else f" limit {limit + 1}")


def only_reading(sql, also=()):
    """The query without the semicolon at its end. Refuses everything that isn't one single question,
    so that a slip can't change or delete something in a database."""
    bare = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.DOTALL)
    bare = re.sub(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`[^`]*`|\$(\w*)\$.*?\$\1\$", "''", bare, flags=re.DOTALL).strip().rstrip("; \n\t")
    first = re.match(r"\W*(\w+)", bare)
    if not first or first[1].lower() not in READING.union(also):
        raise ValueError("Only questions are allowed here. The query has to start with select or with.")
    if ";" in bare:
        raise ValueError("Only one query at a time. Remove the semicolon in the middle.")
    return sql.strip().rstrip("; \n\t")


def plain(value):
    """A value from a database as it is written in a CSV file."""
    if value is None:
        return ""
    if isinstance(value, (datetime.datetime, pd.Timestamp)):
        return value.replace(tzinfo=None).isoformat(" ").removesuffix(" 00:00:00")
    if isinstance(value, decimal.Decimal):
        return format(value, "f")
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"({len(value)} bytes)"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value


def column_names(cursor):
    """The names of the columns of an answer, each one only once."""
    names, seen = [], {}
    for i, column in enumerate(cursor.description, start=1):
        name = column[0].decode() if isinstance(column[0], bytes) else column[0] or f"column {i}"
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name}.{seen[name] - 1}")
    return names


def write_rows(cursor, path, limit):
    """Returns (number of rows, number of columns, whether there would have been more)."""
    names, count = column_names(cursor), 0
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(names)
        while rows := cursor.fetchmany(5000):
            for row in rows:
                if count == limit:
                    return count, len(names), True
                writer.writerow([plain(v) for v in row])
                count += 1
    return count, len(names), False


def read_database(source, connection, secret, path):
    """Writes a table, or the answer to a query, into a CSV file."""
    limit = int(source.get("limit") or MAX_ROWS)
    count, width, is_cut = run_query(source, connection, secret, limit, lambda cursor: write_rows(cursor, path, limit))
    return {"row_count": count, "column_count": width, **({"limited_to": limit} if is_cut else {})}


def run_query(source, connection, secret, limit, use):
    """Asks for a table, or the answer to a query, and lets use(cursor) take the rows."""
    engine = connection["engine"]
    sql = only_reading(source["query"]) if source.get("query") else table_query(engine, source.get("schema") or "", source["table"], limit)

    def work(opened):
        # Without a name PostgreSQL would send everything at once.
        cursor = opened.cursor(name="pandexai") if engine == "postgresql" else opened.cursor()
        try:
            cursor.execute(sql)
            if cursor.description is None:
                raise ValueError("This query gives no rows back.")
            return use(cursor)
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"{ENGINES[engine]['name']} couldn't answer this. {' '.join(str(e).split())[:500]}") from e
        finally:
            _close(cursor)

    return ask_database(connection, secret, work)


def _first_rows(cursor):
    rows = [[None if v is None else float(v) if isinstance(v, decimal.Decimal) else plain(v) for v in row] for row in cursor.fetchmany(SAMPLE_ROWS)]
    return {"columns": column_names(cursor), "rows": json_safe(rows)}


# ---------------------------------------------------------------- one door for all of them


def look(source, connection=None, secret=None):
    """What there is to choose from, before anything is kept. For a table of a database its first rows."""
    if source["kind"] == "database":
        engine = connection["engine"]
        if source.get("table") or source.get("query"):
            return {"kind": engine, "tables": [{"name": source.get("table"), **run_query(source, connection, secret, SAMPLE_ROWS, _first_rows)}]}
        return {"kind": engine, "tables": ask_database(connection, secret, lambda opened: list_tables(opened, engine, connection))}
    if source["kind"] == "folder":
        path, names = folder_files(source)
        first = open_table(os.path.join(path, names[0]))[0]
        return {"kind": "folder", "name": os.path.basename(os.path.normpath(path)), "files": names, "tables": [_describe(names[0], first)]}
    with tempfile.TemporaryDirectory() as folder:
        found = read_web(source, folder, for_look=True)
        if "data" in found and not found["tables"]:
            found["tables"] = [_describe("Table 1", found["data"])]
        elif "path" in found and not found["tables"]:
            found["tables"] = [_describe("Table 1", load_dataframe(found["path"])[0])]
        return {k: found[k] for k in ("kind", "name", "tables")}


def fetch(source, stem, connection=None, secret=None):
    """Brings the data here as <stem>.csv, or with the ending the file has where it comes from. Returns
    a report with the "path"."""
    if source["kind"] == "database":
        path = f"{stem}.csv"
        return {"path": path, **read_database(source, connection, secret, path)}
    with tempfile.TemporaryDirectory() as folder:
        found = read_folder(source) if source["kind"] == "folder" else read_web(source, folder)
        if "data" in found:
            path, df = f"{stem}.csv", found["data"]
            df.to_csv(path, index=False, encoding="utf-8")
        else:
            path = f"{stem}.{found['kind']}"
            shutil.copyfile(found["path"], path)
            sheet = source.get("table")
            df = load_dataframe(f"{path}::{sheet}" if sheet else path)[0]
    report = {"path": path, "kind": found["kind"], "row_count": len(df), "column_count": len(df.columns)}
    if found["kind"] == "html":
        report["columns"] = [str(c) for c in df.columns]
    return {**report, **{k: found[k] for k in ("files", "columns_not_in_every_file") if k in found}}


assert {f".{kind}" for kind in ("csv", "xlsx", "xlsb", "xls", "ods", "parquet", "db")} <= DATA_EXTENSIONS
