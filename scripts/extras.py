import importlib
import importlib.util
import os
import subprocess
import sys
import threading

# Packages that only some people need. pandas and openpyxl are always there. The others are added
# when somebody uses what needs them, so that everybody else has a small program that starts fast.

EXTRAS = {
    # what is imported: (what pip installs, what it is for)
    "anthropic": ("anthropic>=2,<3", "Talking to Claude"),
    "duckdb": ("duckdb>=1.1", "Working with SQL and Parquet files"),
    "cryptography.hazmat.primitives.ciphers.aead": ("cryptography>=42", "Locking dashboards that go online"),
    "python_calamine": ("python-calamine>=0.2", "Reading old Excel files (.xls) and binary ones (.xlsb)"),
    "psycopg": ("psycopg[binary]>=3.1", "Reading from PostgreSQL"),
    "pymysql": ("PyMySQL>=1.1", "Reading from MySQL and MariaDB"),
    "mssql_python": ("mssql-python>=1", "Reading from SQL Server"),
    "pyodbc": ("pyodbc>=5", "Reading through ODBC"),
    "snowflake.connector": ("snowflake-connector-python>=3.12", "Reading from Snowflake"),
}


class MissingExtra(ValueError):
    """The app installs it and tries again. On the command line the message says how to get it."""

    def __init__(self, module):
        self.module = module
        package, purpose = EXTRAS[module]
        super().__init__(f'{purpose} needs one more package. Install it with: "{sys.executable}" -m pip install "{package}"')


def need(module):
    importlib.invalidate_caches()  # it may have been installed a moment ago by the app
    try:
        return importlib.import_module(module)
    except ImportError as e:
        raise MissingExtra(module) from e


ONE_AT_A_TIME = threading.Lock()


def install(module):
    """Puts a package into PandexAI's own Python. Raises ValueError with the reason if that fails."""
    with ONE_AT_A_TIME:
        if not _is_there(module):  # two pages may have asked for it at the same time
            _install(module)


def _is_there(module):
    importlib.invalidate_caches()
    try:
        return importlib.util.find_spec(module) is not None
    except ImportError:  # the package that "snowflake.connector" is a part of
        return False


def _install(module):
    package, purpose = EXTRAS[module]
    settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    line = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", package]
    try:
        done = subprocess.run(line, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900, **settings)
    except subprocess.TimeoutExpired as e:
        raise ValueError(f"{purpose} needs a small addition, and downloading it took too long. Try again later.") from e
    importlib.invalidate_caches()
    if done.returncode:
        why = (done.stderr.strip().splitlines() or ["no reason was given"])[-1]
        raise ValueError(f"{purpose} needs a small addition that could not be downloaded. Check the internet connection. ({why[:200]})")
