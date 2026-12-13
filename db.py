import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal

from dotenv import load_dotenv
from flask import flash

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.abspath(os.getenv("DB_PATH") or os.path.join(BASE_DIR, "resq.db"))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


class BusinessError(Exception):
    """A business-rule violation (replaces THROW 5xxxx in the old stored procedures)."""


# ---- type handling: UTC datetimes stored as 'YYYY-MM-DD HH:MM:SS', quantities as REAL ----
sqlite3.register_adapter(datetime, lambda d: d.strftime("%Y-%m-%d %H:%M:%S"))
sqlite3.register_adapter(Decimal, float)
sqlite3.register_converter("TIMESTAMP", lambda b: datetime.fromisoformat(b.decode()))


class Row(tuple):
    """Tuple that also supports row.Column and row["Column"] (like pyodbc rows)."""

    def __new__(cls, values, names):
        self = super().__new__(cls, values)
        self._names = {n: i for i, n in enumerate(names)}
        return self

    def __getattr__(self, name):
        try:
            return self[self._names[name]]
        except KeyError:
            raise AttributeError(name) from None

    def __getitem__(self, key):
        if isinstance(key, str):
            return super().__getitem__(self._names[key])
        return super().__getitem__(key)


def _row_factory(cur, row):
    return Row(row, [c[0] for c in cur.description])


class Cursor(sqlite3.Cursor):
    def execute(self, sql, *params):
        if len(params) == 1 and isinstance(params[0], (tuple, list)):
            params = tuple(params[0])
        return super().execute(sql, params)

    def fetchval(self):
        row = self.fetchone()
        return row[0] if row else None

    @property
    def new_id(self):
        return self.lastrowid


class Connection(sqlite3.Connection):
    def cursor(self, factory=Cursor):
        return super().cursor(factory)


_schema_ready = False


def _ensure_schema():
    global _schema_ready
    if _schema_ready:
        return
    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            conn.executescript(f.read())
        conn.execute("PRAGMA journal_mode=WAL")
    finally:
        conn.close()
    _schema_ready = True


def get_connection():
    _ensure_schema()
    conn = sqlite3.connect(DB_PATH, timeout=30, factory=Connection, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = _row_factory
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def cursor():
    conn = get_connection()
    try:
        yield conn.cursor()
    finally:
        conn.close()


def friendly(e):
    text = str(e.args[0]) if e.args else str(e)
    if isinstance(e, BusinessError):
        return text
    if "unable to open" in text or "locked" in text or "no such table" in text:
        return "Could not reach the database. Check DB_PATH in .env."
    if "Users.Email" in text or "UQ_Users_Email" in text:
        return "This email is already used."
    if "UNIQUE constraint" in text:
        return "This value already exists."
    if "FOREIGN KEY" in text:
        return "This record is linked to other data."
    if "CHECK constraint" in text:
        return "One of the values is not valid."
    return text or "Database error."


def act(work, ok):
    conn = None
    try:
        conn = get_connection()
        conn.execute("BEGIN IMMEDIATE")
        work(conn.cursor())
        conn.commit()
        flash(ok, "success")
        return True
    except (sqlite3.Error, BusinessError) as e:
        if conn:
            conn.rollback()
        flash(friendly(e), "error")
    except (ValueError, ArithmeticError, KeyError):
        if conn:
            conn.rollback()
        flash("Please check the entered values.", "error")
    finally:
        if conn:
            conn.close()
    return False


def call(cur, proc, **params):
    """Run a ported stored procedure from procs.py; returns the new id where the procedure has one."""
    import procs
    return getattr(procs, proc)(cur, **params)


def proc_out(cur, proc, out, **params):
    return call(cur, proc, **params)


def one_dict(cur, sql, *params):
    row = cur.execute(sql, *params).fetchone()
    return dict(zip([c[0] for c in cur.description], row))


def lookups(cur):
    cats = cur.execute("SELECT FoodCategoryID, CategoryName FROM FoodCategories ORDER BY CategoryName").fetchall()
    units = cur.execute("SELECT UnitID, UnitSymbol FROM UnitsOfMeasure ORDER BY UnitID").fetchall()
    return cats, units


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_utc(local_str):
    return datetime.fromisoformat(local_str).astimezone(timezone.utc).replace(tzinfo=None)


def series(rows):
    return {"labels": [str(r[0]) for r in rows], "data": [float(r[1] or 0) for r in rows]}


def last_months(rows, n=6):
    got = {r[0]: float(r[1] or 0) for r in rows}
    y, m = date.today().year, date.today().month
    keys = []
    for _ in range(n):
        keys.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    return {"labels": keys, "data": [got.get(k, 0) for k in keys]}
