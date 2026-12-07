"""M5 Financial Ledger with OCR & Anomaly Detection."""

import base64
import io
from datetime import date, timedelta

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import text

from app.core.platform_admin import owner_engine
from app.modules.finance.ai.anomaly import Rec, features, rule_hits
from app.modules.finance.ai.receipt import Row, amounts_in, find_date, find_vendor, train
from tests.test_attendance import _staff
from tests.test_bookings import _booking

TODAY = date.today().isoformat()


def _entry(client, headers, **overrides):
    body = {"entry_date": TODAY, "kind": "supplier_bill", "amount": "12000", "party_name": "Al-Rehman Meat Shop"}
    body.update(overrides)
    return client.post("/api/v1/finance/entries", headers=headers, json=body)


def _ok(response, code=201):
    assert response.status_code == code, response.text
    return response.json()


def test_entries_need_a_party_and_payments_link_to_the_booking_client(client, new_company):
    owner, _ = new_company()
    booking = _booking(client, owner, quoted_amount="500000")
    # A supplier bill needs someone to be about.
    assert _entry(client, owner, party_name=None).status_code == 422
    # A client payment must name the booking; the client is filled in from it.
    assert _entry(client, owner, kind="client_payment", party_name=None).status_code == 422
    paid = _ok(_entry(client, owner, kind="client_payment", party_name=None, booking_id=booking["id"], amount="200000"))
    assert paid["direction"] == "in" and paid["client_id"] == booking["client"]["id"] and paid["party"] == "Sara Ahmed"
    # Wages must name a staff member.
    assert _entry(client, owner, kind="wage", party_name=None).status_code == 422
    worker = _staff(client, owner)
    wage = _ok(_entry(client, owner, kind="wage", party_name=None, staff_id=worker["id"], amount="2500"))
    assert wage["party"] == "Bilal Ahmed"
    # Future dates and zero amounts are refused.
    assert _entry(client, owner, entry_date=(date.today() + timedelta(days=5)).isoformat()).status_code == 422
    assert _entry(client, owner, amount="0").status_code == 422



def test_bank_transfer_keeps_bank_name_and_charges(client, new_company):
    owner, _ = new_company()
    e = _ok(_entry(client, owner, method="bank_transfer", bank_name="Meezan Bank", bank_charges="25"))
    assert e["bank_name"] == "Meezan Bank" and float(e["bank_charges"]) == 25
    assert _entry(client, owner, bank_charges="-5").status_code == 422

def test_balances_statement_and_reminder(client, new_company):
    owner, _ = new_company()
    past = _booking(client, owner, quoted_amount="300000", guest_count=200, event_date=(date.today() - timedelta(days=3)).isoformat())
    _ok(_entry(client, owner, kind="client_payment", party_name=None, booking_id=past["id"], amount="100000"))
    _ok(_entry(client, owner, booking_id=past["id"], amount="60000"))
    _ok(_entry(client, owner, kind="fuel", booking_id=past["id"], amount="5000", party_name="Driver"))

    bal = {b["booking_id"]: b for b in client.get("/api/v1/finance/balances", headers=owner).json()}[past["id"]]
    assert bal["state"] == "part_paid" and float(bal["due"]) == 200000 and bal["overdue"] is True
    assert "200,000.00" in bal["reminder"] and bal["whatsapp_url"].startswith("https://wa.me/92")

    st = client.get(f"/api/v1/finance/bookings/{past['id']}/statement", headers=owner).json()
    assert float(st["income"]) == 100000 and float(st["expenses"]) == 65000 and float(st["profit"]) == 35000
    assert float(st["cost_per_guest"]) == 325

    summary = client.get("/api/v1/finance/summary", headers=owner, params={"date_from": TODAY, "date_to": TODAY}).json()
    assert float(summary["money_in"]) == 100000 and float(summary["money_out"]) == 65000 and float(summary["net"]) == 35000


def test_void_keeps_the_entry_and_history_is_append_only(client, new_company, member):
    owner, _ = new_company()
    bill = _ok(_entry(client, owner, amount="9000"))
    manager = member(owner, "manager")
    # Managers cannot void; owners can, with a reason.
    assert client.post(f"/api/v1/finance/entries/{bill['id']}/void", headers=manager, json={"reason": "typo"}).status_code == 403
    edited = _ok(client.patch(f"/api/v1/finance/entries/{bill['id']}", headers=manager, json={"amount": "9500"}), 200)
    assert float(edited["amount"]) == 9500
    voided = _ok(client.post(f"/api/v1/finance/entries/{bill['id']}/void", headers=owner, json={"reason": "Entered twice"}), 200)
    assert voided["status"] == "void"
    detail = client.get(f"/api/v1/finance/entries/{bill['id']}", headers=owner).json()
    assert [h["action"] for h in detail["history"]] == ["created", "edited", "voided"]
    assert "9000" in detail["history"][1]["detail"] and "9500" in detail["history"][1]["detail"]
    # Voided entries no longer count.
    summary = client.get("/api/v1/finance/summary", headers=owner, params={"date_from": TODAY, "date_to": TODAY}).json()
    assert float(summary["money_out"]) == 0

    # The API's database role cannot delete entries or rewrite history.
    from app.db.session import SessionLocal, set_current_company

    with SessionLocal() as s, s.begin():
        set_current_company(s, voided_company(bill["id"]))
        for sql in ("DELETE FROM ledger_entries WHERE id = :id", "UPDATE ledger_history SET detail = 'x' WHERE entry_id = :id"):
            try:
                with s.begin_nested():
                    s.execute(text(sql), {"id": bill["id"]})
                raise AssertionError(f"{sql} should be refused")
            except Exception as error:  # noqa: BLE001
                assert "permission denied" in str(error)


def voided_company(entry_id: str) -> str:
    with owner_engine().connect() as conn:
        return str(conn.execute(text("SELECT company_id FROM ledger_entries WHERE id = :id"), {"id": entry_id}).scalar())


def test_staff_claims_need_someone_else_to_approve(client, new_company, member):
    owner, _ = new_company()
    driver = member(owner, "driver")
    accounts = member(owner, "accounts")
    claim = _ok(client.post("/api/v1/finance/claims", headers=driver, json={"entry_date": TODAY, "kind": "fuel", "amount": "4500"}))
    assert claim["status"] == "pending" and claim["party"] == "Test Driver"
    # Drivers see only their own claims, not the ledger.
    assert client.get("/api/v1/finance/entries", headers=driver).status_code == 403
    assert [c["id"] for c in client.get("/api/v1/finance/claims/mine", headers=driver).json()] == [claim["id"]]
    # Pending claims do not count yet.
    summary = client.get("/api/v1/finance/summary", headers=owner, params={"date_from": TODAY, "date_to": TODAY}).json()
    assert float(summary["money_out"]) == 0 and summary["pending_claims"] == 1
    # Rejecting needs a reason; nobody approves their own claim.
    assert client.post(f"/api/v1/finance/entries/{claim['id']}/review", headers=accounts, json={"approve": False}).status_code == 422
    own = _ok(client.post("/api/v1/finance/claims", headers=accounts, json={"entry_date": TODAY, "kind": "petty_cash", "amount": "300"}))
    assert client.post(f"/api/v1/finance/entries/{own['id']}/review", headers=accounts, json={"approve": True}).status_code == 403
    approved = _ok(client.post(f"/api/v1/finance/entries/{claim['id']}/review", headers=accounts, json={"approve": True}), 200)
    assert approved["status"] == "posted" and approved["reviewed_by_name"] == "Test Accounts"


def test_unusual_entries_are_flagged_with_reasons(client, new_company):
    owner, _ = new_company()
    driver = _staff(client, owner, "Imran Driver")
    for amount in ("5000", "5400", "4800", "5200", "5100", "4900", "5300"):
        e = _ok(_entry(client, owner, kind="fuel", party_name=None, staff_id=driver["id"], amount=amount))
        assert e["anomaly_status"] == "none", e
    big = _ok(_entry(client, owner, kind="fuel", party_name=None, staff_id=driver["id"], amount="26000"))
    assert big["anomaly_status"] == "flagged"
    assert any("times the company's usual fuel claim" in r for r in big["anomaly_reasons"])
    dup = _ok(_entry(client, owner, kind="fuel", party_name=None, staff_id=driver["id"], amount="5000"))
    assert dup["anomaly_status"] == "flagged" and any("duplicate" in r for r in dup["anomaly_reasons"])

    flagged = client.get("/api/v1/finance/entries", headers=owner, params={"flagged": True}).json()
    assert {f["id"] for f in flagged} == {big["id"], dup["id"]}
    cleared = _ok(client.post(f"/api/v1/finance/entries/{big['id']}/anomaly", headers=owner,
                              json={"status": "cleared", "note": "Long trip to Murree"}), 200)
    assert cleared["anomaly_status"] == "cleared"


def test_anomaly_features_ignore_the_currency():
    history = [Rec("fuel", a, date(2026, 5, d)) for d, a in enumerate((50, 52, 48, 51, 49, 53, 50), start=1)]
    scaled = [Rec(r.kind, r.amount * 280, r.entry_date) for r in history]
    a, _ = features(Rec("fuel", 200, date(2026, 5, 20)), history, [])
    b, _ = features(Rec("fuel", 200 * 280, date(2026, 5, 20)), scaled, [])
    assert np.allclose(a, b) and a[0] > 3
    late, _ = features(Rec("wage", 100, date(2026, 6, 30), event_date=date(2026, 5, 1)), [], [])
    assert rule_hits(late)[0]


def test_receipt_text_rules():
    assert amounts_in("TOTAL Rs. 58,012/-") == [58012]
    assert amounts_in("Date: 03/12/2026 9:16 PM") == []
    assert amounts_in("Bill Total 3,8O1.80") == [3801.8]
    assert find_date([Row(["Date:03/12/2026Inv#4471"], 0, 1)]) == date(2026, 12, 3)
    assert find_date([Row(["18-May-26 7:36 PM"], 0, 1)]) == date(2026, 5, 18)


def test_transfer_slip_amount_is_not_the_reference_number():
    """A Raast transfer slip as the OCR model read it (names changed). The reference number
    497618 is not money; the amount is the PKR 500 under "Amount sent", sent to the payee."""
    lines = [["TransactionSuccessful"], ["Amountsent"], ["PKR500"], ["27Nov202611:08PM"], ["Sending from"],
             ["ALIRAZA"], ["ALI-ASAANACCOUNT"], ["PK*******5001"], ["Sendingto"], ["SaraMalik"], ["Raast"], ["NayaPay"],
             ["Purpose", "OTHERS"], ["Transaction Fee", "PKRO"], ["Transaction Ref No.", "497618"]]
    rows = [Row(t, i / (len(lines) - 1), 1.5 if i == 2 else 1.0) for i, t in enumerate(lines)]
    fields = train(n_train=600, n_test=10).extract(rows)
    assert fields.total == 500 and fields.confidence > 0.6
    assert fields.date == date(2026, 11, 27) and fields.currency == "PKR"
    assert find_vendor(rows) == "Sara Malik"  # the payee, not "Transaction Successful"
    assert amounts_in("PK*******5001") == [] and amounts_in("27 Nov 2026 11:08 PM") == []
    assert fields.payee == "Sara Malik" and fields.payer == "Aliraza Ali"  # money out vs money in
    assert fields.method == "bank_transfer" and fields.reference == "497618"
    assert (fields.payer_bank, fields.payee_bank, fields.bank_charges) == (None, "NayaPay", 0.0)
    assert (fields.payer_account, fields.payee_account) == ("5001", None)  # the payee's account line was not in this OCR



def test_transfer_direction_follows_who_sent_it():
    from app.modules.finance.ai.receipt import transfer_direction

    us = ["Royal Caterers", "Sana Malik"]
    assert transfer_direction("ROYALCATERERS", "Hassan Masood", None, None, us, set())[0] == "out"
    assert transfer_direction("Sana  Malik", "Hassan Masood", None, None, us, set())[0] == "out"
    assert transfer_direction("Hassan Masood", "Royal Caterers Pvt Ltd", None, None, us, set())[0] == "in"
    assert transfer_direction("Hassan Masood", "Bilal Traders", None, None, us, set())[0] == "in"  # not us: money in
    assert transfer_direction("Ali Raza", "Bilal", "5001", None, us, {"5001"})[0] == "out"  # our account
    assert transfer_direction(None, None, None, None, us, set()) == (None, None)  # shop bill: unchanged

def _receipt_photo() -> str:
    font = ImageFont.load_default(size=24)
    img = Image.new("RGB", (560, 640), "white")
    draw = ImageDraw.Draw(img)
    lines = [("AL-REHMAN MEAT SHOP", ""), (f"Date: {date.today():%d/%m/%Y}", ""), ("Mutton 20kg", "36,000"),
             ("Chicken 35kg", "19,250"), ("Subtotal", "55,250"), ("GST 5%", "2,762"), ("TOTAL", "Rs. 58,012"),
             ("Cash", "60,000"), ("Change", "1,988")]
    for i, (left, right) in enumerate(lines):
        draw.text((20, 30 + i * 62), left, fill="black", font=font)
        if right:
            draw.text((540 - draw.textlength(right, font=font), 30 + i * 62), right, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def test_receipt_scan_fills_the_form(client, new_company, member):
    owner, _ = new_company()
    staff = member(owner, "staff")
    scan = _ok(client.post("/api/v1/finance/receipts/scan", headers=staff, json={"image": _receipt_photo()}), 200)
    if "not installed" in " ".join(scan["text"]):
        return  # OCR is optional; the form still works by hand
    assert float(scan["total"]) == 58012  # not the 60,000 cash handed over
    assert scan["date"] == TODAY and scan["kind"] == "supplier_bill" and scan["currency"] == "PKR"
    assert "REHMAN" in scan["vendor"].upper().replace(" ", "")
    claim = _ok(client.post("/api/v1/finance/claims", headers=staff, json={
        "entry_date": TODAY, "kind": "other_expense", "amount": scan["total"], "receipt_id": scan["receipt_id"], "ocr_used": True}))
    assert claim["receipt_id"] == scan["receipt_id"] and claim["ocr_used"] is True
    image = client.get(f"/api/v1/finance/receipts/{scan['receipt_id']}/image", headers=owner)
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    # A receipt cannot be attached to two entries.
    assert _entry(client, owner, receipt_id=scan["receipt_id"]).status_code == 409


def test_ledger_is_private_to_each_company(client, new_company):
    owner_a, _ = new_company("Company A")
    owner_b, _ = new_company("Company B")
    bill = _ok(_entry(client, owner_a))
    assert client.get("/api/v1/finance/entries", headers=owner_b).json() == []
    assert client.get(f"/api/v1/finance/entries/{bill['id']}", headers=owner_b).status_code == 404
    assert client.post(f"/api/v1/finance/entries/{bill['id']}/void", headers=owner_b, json={"reason": "spite"}).status_code == 404


def test_currency_setting_and_csv_export(client, new_company):
    owner, _ = new_company()
    settings = client.get("/api/v1/finance/settings", headers=owner).json()
    assert settings["currency"] == "PKR" and settings["is_set"] is False  # suggested from Asia/Karachi
    assert client.put("/api/v1/finance/settings", headers=owner, json={"currency": "aed"}).json()["currency"] == "AED"
    _ok(_entry(client, owner, amount="1234.5", description="Lamb, 10 kg"))
    csv_text = client.get("/api/v1/finance/export", headers=owner, params={"date_from": TODAY, "date_to": TODAY}).text
    assert "Amount (AED)" in csv_text and "1234.5" in csv_text and "Lamb, 10 kg" in csv_text
