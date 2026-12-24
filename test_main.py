import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import database
import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(main.pytesseract, "image_to_string",
                        lambda image: "SHOP NAME\n24/12/2026\nTotal 16.5")
    database.init_db()
    return TestClient(main.app)


def login(client, name):
    account = {"username": name, "password": "password123"}
    client.post("/register", json=account)
    token = client.post("/login", json=account).json()["token"]
    return {"Authorization": "Bearer " + token}


def upload(client, headers, kind="PNG", mime="image/png"):
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(buffer, kind)
    return client.post("/invoices", headers=headers,
                       files={"file": ("bill", buffer.getvalue(), mime)})


def test_login_required(client):
    assert client.get("/invoices").status_code in (401, 403)


def test_upload_search_report_export(client):
    ali = login(client, "ali")
    assert upload(client, ali).status_code == 200
    assert upload(client, ali).status_code == 409
    assert len(client.get("/invoices?vendor=shop&month=2026-12", headers=ali).json()) == 1
    assert client.get("/report", headers=ali).json()[0]["total"] == 16.5
    assert client.get("/export", headers=ali).status_code == 200


def test_pdf(client):
    assert upload(client, login(client, "ali"), "PDF", "application/pdf").status_code == 200


def test_users_are_separate(client):
    ali, sara = login(client, "ali"), login(client, "sara")
    upload(client, ali)
    assert client.get("/invoices", headers=sara).json() == []
    assert client.delete("/invoices/1", headers=sara).status_code == 404


def test_huge_pdf_page_is_capped():
    pdf = main.pypdfium2.PdfDocument.new()
    pdf.new_page(14400, 14400)
    assert max(main.render_page(pdf[0]).size) <= main.MAX_SIDE + 1


def test_logout_and_expiry(client, monkeypatch):
    ali = login(client, "ali")
    client.post("/logout", headers=ali)
    assert client.get("/invoices", headers=ali).status_code == 401
    ali = login(client, "ali")
    monkeypatch.setattr(main, "TOKEN_LIFE", -1)
    assert client.get("/invoices", headers=ali).status_code == 401