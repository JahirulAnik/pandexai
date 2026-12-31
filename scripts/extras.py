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
    "pptx": ("python-pptx>=1.0", "Making files for PowerPoint and Word"),
    "docx": ("python-docx>=1.1", "Making files for Word"),
    "pdfplumber": ("pdfplumber>=0.11", "Reading tables from PDF files"),
    "python_calamine": ("python-calamine>=0.2", "Reading old Excel files (.xls) and binary ones (.xlsb)"),
    "psycopg": ("psycopg[binary]>=3.1", "Reading from PostgreSQL"),
    "pymysql": ("PyMySQL>=1.1", "Reading from MySQL and MariaDB"),
    "mssql_python": ("mssql-python>=1", "Reading from SQL Server"),
    "pyodbc": ("pyodbc>=5", "Reading through ODBC"),
    "snowflake.connector": ("snowflake-connector-python>=3.12", "Reading from Snowflake"),
}

# What the cells of a Python page may ask for: what is imported, and what pip calls it. Only these are
# installed with a click, because a
# name with a typing mistake may belong to a package that somebody has put there to do harm.
WELL_KNOWN = {
    "matplotlib": "matplotlib>=3.8", "seaborn": "seaborn", "scipy": "scipy", "sklearn": "scikit-learn", "statsmodels": "statsmodels", "requests": "requests", "bs4": "beautifulsoup4", "lxml": "lxml", "PIL": "pillow",
    "polars": "polars", "pyarrow": "pyarrow", "duckdb": EXTRAS["duckdb"][0], "networkx": "networkx", "sympy": "sympy", "xlsxwriter": "xlsxwriter", "tabulate": "tabulate", "tqdm": "tqdm", "geopandas": "geopandas",
    "xgboost": "xgboost", "lightgbm": "lightgbm", "nltk": "nltk", "wordcloud": "wordcloud", "rapidfuzz": "rapidfuzz", "holidays": "holidays", "jinja2": "jinja2", "cryptography": EXTRAS["cryptography.hazmat.primitives.ciphers.aead"][0],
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
    install_package(*EXTRAS[module])


def install_package(package, purpose):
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
