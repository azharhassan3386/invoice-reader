import sqlite3
from contextlib import closing

DB = "invoices.db"


def init_db():
    with closing(sqlite3.connect(DB)) as con, con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS invoices "
            "(id INTEGER PRIMARY KEY, file_hash TEXT UNIQUE, filename TEXT, "
            "vendor TEXT, date TEXT, total REAL)"
        )


def find_invoice(file_hash):
    with closing(sqlite3.connect(DB)) as con:
        row = con.execute(
            "SELECT id FROM invoices WHERE file_hash = ?", (file_hash,)
        ).fetchone()
        return row[0] if row else None


def save_invoice(file_hash, filename, data):
    with closing(sqlite3.connect(DB)) as con, con:
        cur = con.execute(
            "INSERT INTO invoices (file_hash, filename, vendor, date, total) "
            "VALUES (?, ?, ?, ?, ?)",
            (file_hash, filename, data["vendor"], data["date"], data["total"]),
        )
        return cur.lastrowid


def list_invoices():
    with closing(sqlite3.connect(DB)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute("SELECT id, filename, vendor, date, total FROM invoices")
        return [dict(row) for row in rows]


def update_invoice(invoice_id, changes):
    # column ke naam sirf InvoiceUpdate model se aate hain
    columns = ", ".join(f"{name} = ?" for name in changes)
    with closing(sqlite3.connect(DB)) as con, con:
        cur = con.execute(
            f"UPDATE invoices SET {columns} WHERE id = ?",
            (*changes.values(), invoice_id),
        )
        return cur.rowcount > 0


def delete_invoice(invoice_id):
    with closing(sqlite3.connect(DB)) as con, con:
        cur = con.execute("DELETE FROM invoices WHERE id = ?", (invoice_id,))
        return cur.rowcount > 0