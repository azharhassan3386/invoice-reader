import hashlib
import hmac
import io
import re
import secrets
import sqlite3
from datetime import datetime
from pathlib import Path

import pypdfium2
import pytesseract
from fastapi import Depends, FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openpyxl import Workbook
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, field_validator

import database
from database import FIELDS, run

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

app = FastAPI(title="Invoice Reader")
bearer = HTTPBearer()
ALLOWED = {"image/jpeg", "image/png", "application/pdf"}
MAX_SIZE = 5 * 1024 * 1024
database.init_db()


def to_iso(value):
    """Har tareekh ko YYYY-MM-DD banata hai, taake search aur report sahi chalein."""
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


# ---------- login ----------
class Account(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=8, max_length=100)


def hash_password(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


@app.post("/register")
def register(account: Account):
    salt = secrets.token_bytes(16)
    try:
        run("INSERT INTO users (username, salt, password) VALUES (?, ?, ?)",
            (account.username, salt, hash_password(account.password, salt)))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Yeh username pehle se hai")
    return {"message": "Account ban gaya"}


@app.post("/login")
def login(account: Account):
    rows = run("SELECT * FROM users WHERE username = ?", (account.username,))[0]
    if not rows or not hmac.compare_digest(
        rows[0]["password"], hash_password(account.password, rows[0]["salt"])
    ):
        raise HTTPException(401, "Username ya password ghalat hai")
    token = secrets.token_urlsafe(32)
    run("INSERT INTO tokens VALUES (?, ?)", (token, rows[0]["id"]))
    return {"token": token}


def current_user(auth: HTTPAuthorizationCredentials = Depends(bearer)):
    rows = run("SELECT user_id FROM tokens WHERE token = ?", (auth.credentials,))[0]
    if not rows:
        raise HTTPException(401, "Dobara login karein")
    return rows[0]["user_id"]


# ---------- OCR ----------
def read_text(content, kind):
    try:
        if kind == "application/pdf":
            pdf = pypdfium2.PdfDocument(content)
            pages = [pdf[i].render(scale=2.5).to_pil() for i in range(min(len(pdf), 3))]
        else:
            image = Image.open(io.BytesIO(content))
            image.load()
            pages = [image]
    except (OSError, ValueError, pypdfium2.PdfiumError, Image.DecompressionBombError):
        raise HTTPException(400, "File kharab hai")
    texts = []
    for page in pages:
        page = ImageOps.exif_transpose(page).convert("L")
        if page.width < 1500:
            page = page.resize((page.width * 2, page.height * 2))
        texts.append(pytesseract.image_to_string(ImageOps.autocontrast(page)))
    return "\n".join(texts)


def parse_invoice(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    total = re.search(
        r"^\s*(?:grand\s+)?total\b[^\d\n]*(\d[\d,]*(?:\.\d{1,2})?)",
        text, re.IGNORECASE | re.MULTILINE)
    date = re.search(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})\b", text)
    return {
        "vendor": lines[0][:100] if lines else None,
        "date": to_iso(date.group(1)) if date else None,
        "total": float(total.group(1).replace(",", "")) if total else None,
    }


# ---------- bills ----------
@app.post("/invoices")
def upload_invoice(file: UploadFile, category: str = Form("Other", max_length=30),
                   user: int = Depends(current_user)):
    if file.content_type not in ALLOWED:
        raise HTTPException(400, "Sirf JPG, PNG ya PDF bhejein")
    content = file.file.read(MAX_SIZE + 1)
    if len(content) > MAX_SIZE:
        raise HTTPException(413, "File 5 MB se bari hai")
    file_hash = hashlib.sha256(content).hexdigest()
    if run("SELECT id FROM bills WHERE user_id = ? AND file_hash = ?", (user, file_hash))[0]:
        raise HTTPException(409, "Yeh bill pehle se saved hai")
    data = parse_invoice(read_text(content, file.content_type))
    new_id = run(
        "INSERT INTO bills (user_id, file_hash, filename, vendor, date, total, category) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user, file_hash, file.filename, data["vendor"], data["date"],
         data["total"], category))[2]
    return {"id": new_id, "category": category, **data}


@app.get("/invoices")
def search_invoices(vendor: str = "", category: str = "", month: str = "",
                    user: int = Depends(current_user)):
    sql, params = f"SELECT {FIELDS} FROM bills WHERE user_id = ?", [user]
    if vendor:
        sql += " AND vendor LIKE ?"
        params.append(f"%{vendor}%")
    if category:
        sql += " AND category = ?"
        params.append(category)
    if month:  # YYYY-MM
        sql += " AND substr(date, 1, 7) = ?"
        params.append(month)
    return run(sql + " ORDER BY id DESC", params)[0]


class InvoiceUpdate(BaseModel):
    vendor: str | None = Field(None, min_length=1, max_length=100)
    date: str | None = None
    total: float | None = Field(None, ge=0, allow_inf_nan=False)
    category: str | None = Field(None, min_length=1, max_length=30)

    @field_validator("date")
    @classmethod
    def check_date(cls, value):
        if value is None:
            return None
        if not to_iso(value):
            raise ValueError("Tareekh DD/MM/YYYY mein likhein")
        return to_iso(value)


@app.patch("/invoices/{invoice_id}")
def edit_invoice(invoice_id: int, update: InvoiceUpdate, user: int = Depends(current_user)):
    changes = update.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "Koi tabdeeli nahi bheji")
    # column ke naam sirf InvoiceUpdate model se aate hain
    columns = ", ".join(f"{name} = ?" for name in changes)
    count = run(f"UPDATE bills SET {columns} WHERE id = ? AND user_id = ?",
                (*changes.values(), invoice_id, user))[1]
    if not count:
        raise HTTPException(404, "Bill nahi mila")
    return {"message": "Bill update ho gaya"}


@app.delete("/invoices/{invoice_id}")
def remove_invoice(invoice_id: int, user: int = Depends(current_user)):
    if not run("DELETE FROM bills WHERE id = ? AND user_id = ?", (invoice_id, user))[1]:
        raise HTTPException(404, "Bill nahi mila")
    return {"message": "Bill delete ho gaya"}


@app.get("/report")
def monthly_report(user: int = Depends(current_user)):
    return run("SELECT substr(date, 1, 7) AS month, COUNT(*) AS bills, "
               "ROUND(SUM(total), 2) AS total FROM bills WHERE user_id = ? "
               "GROUP BY month ORDER BY month DESC", (user,))[0]


@app.get("/export")
def export_excel(user: int = Depends(current_user)):
    book = Workbook()
    sheet = book.active
    sheet.append(FIELDS.split(", "))
    for bill in run(f"SELECT {FIELDS} FROM bills WHERE user_id = ?", (user,))[0]:
        sheet.append(list(bill.values()))
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # "=" se shuru text formula na bane
    buffer = io.BytesIO()
    book.save(buffer)
    return Response(
        buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=bills.xlsx"})


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))
