import sqlite3
from contextlib import closing

DB = "invoices.db"
FIELDS = "id, filename, vendor, date, total, category"


def run(sql, params=()):
    """Query chalata hai. (rows, rowcount, lastrowid) wapas deta hai."""
    with closing(sqlite3.connect(DB)) as con, con:
        con.row_factory = sqlite3.Row
        cur = con.execute(sql, params)
        rows = [dict(row) for row in cur.fetchall()]
        return rows, cur.rowcount, cur.lastrowid


def init_db():
    run("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, "
        "username TEXT UNIQUE, salt BLOB, password BLOB)")
    run("CREATE TABLE IF NOT EXISTS sessions "
        "(token TEXT PRIMARY KEY, user_id INTEGER, created REAL)")
    run("CREATE TABLE IF NOT EXISTS bills (id INTEGER PRIMARY KEY, user_id INTEGER, "
        "file_hash TEXT, filename TEXT, vendor TEXT, date TEXT, total REAL, "
        "category TEXT, UNIQUE(user_id, file_hash))")