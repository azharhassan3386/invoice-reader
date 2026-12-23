import hashlib
import io
import re

import pytesseract
from fastapi import FastAPI, HTTPException, UploadFile
from PIL import Image
from pydantic import BaseModel

from database import (
    delete_invoice,
    find_invoice,
    init_db,
    list_invoices,
    save_invoice,
    update_invoice,
)

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

app = FastAPI(title="Invoice Reader")
ALLOWED = {"image/jpeg", "image/png"}
init_db()


class InvoiceUpdate(BaseModel):
    vendor: str | None = None
    date: str | None = None
    total: float | None = None


def parse_invoice(text: str):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    total = re.search(
        r"^\s*(?:grand\s+)?total\b[^\d\n]*(\d[\d,]*(?:\.\d{1,2})?)",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    date = re.search(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})\b", text)
    return {
        "vendor": lines[0] if lines else None,
        "date": date.group(1) if date else None,
        "total": float(total.group(1).replace(",", "")) if total else None,
    }


@app.post("/invoices")
def upload_invoice(file: UploadFile):
    if file.content_type not in ALLOWED:
        raise HTTPException(400, "Sirf JPG ya PNG bhejein")
    content = file.file.read()
    file_hash = hashlib.sha256(content).hexdigest()
    old_id = find_invoice(file_hash)
    if old_id:
        raise HTTPException(409, f"Yeh bill pehle se saved hai (id {old_id})")
    image = Image.open(io.BytesIO(content))
    data = parse_invoice(pytesseract.image_to_string(image))
    invoice_id = save_invoice(file_hash, file.filename, data)
    return {"id": invoice_id, "filename": file.filename, **data}


@app.get("/invoices")
def get_invoices():
    return list_invoices()


@app.patch("/invoices/{invoice_id}")
def edit_invoice(invoice_id: int, update: InvoiceUpdate):
    changes = update.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "Koi tabdeeli nahi bheji")
    if not update_invoice(invoice_id, changes):
        raise HTTPException(404, "Bill nahi mila")
    return {"message": "Bill update ho gaya"}


@app.delete("/invoices/{invoice_id}")
def remove_invoice(invoice_id: int):
    if not delete_invoice(invoice_id):
        raise HTTPException(404, "Bill nahi mila")
    return {"message": "Bill delete ho gaya"}