# Invoice Reader

A FastAPI app that reads bills from photos or PDFs, saves the vendor, date and total, and shows where the money goes.

## Features
- Account registration and login, with separate bills for each user
- Upload JPG, PNG or PDF (up to 5 MB, first 3 PDF pages)
- Text extraction with Tesseract OCR
- Duplicate file detection
- Search by vendor, category or month
- Edit (API) and delete
- Monthly report and Excel export
- Simple web page and interactive API docs

## Tech stack
Python, FastAPI, SQLite, Tesseract OCR, Pillow, pypdfium2, openpyxl, pytest

## Setup (Windows)
1. Install Tesseract: `winget install -e --id UB-Mannheim.TesseractOCR`
2. Run:

```powershell
git clone https://github.com/azharhassan3386/invoice-reader.git
cd invoice-reader
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
fastapi dev main.py
```

3. Open http://127.0.0.1:8000 for the app, or http://127.0.0.1:8000/docs for the API.

If Tesseract is installed elsewhere, change `tesseract_cmd` in `main.py`.

## Tests
```powershell
python -m pytest -q
```
The tests use a temporary database and replace OCR with sample text, so they do not measure OCR accuracy.

## How it works
1. The file is checked for type and size.
2. A SHA-256 hash of the file detects repeat uploads.
3. The image is converted to grayscale, enlarged if small, and read by Tesseract.
4. Pattern matching picks the vendor (first line), date and total.
5. The result is saved in SQLite under the logged-in user.

Passwords are stored as salted scrypt hashes.

## Limitations
- Extraction is rule based, so unusual layouts may give wrong or empty values. Please check saved bills.
- A new photo of the same bill is not detected as a duplicate.
- Login tokens do not expire, and there is no logout or login rate limit. Add these before deploying online.
