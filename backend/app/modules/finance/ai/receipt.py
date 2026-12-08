"""M5 receipt reader: OCR a photo of a bill, then pick out the total, date, supplier,
currency and a suggested entry type.

OCR: PaddleOCR's PP-OCRv4 detection and recognition models, run through RapidOCR on
ONNX Runtime (no Paddle framework needed; the models ship inside the pip package).

Field extraction:
* Total amount: every number on the receipt is a candidate. A logistic-regression
  ranker scores each one from layout and wording features (is "total" on the same line,
  is it a subtotal, tax, cash or change line, how far down the receipt, how large
  compared with the other amounts...) and the best one wins. It is trained on
  generated receipts with OCR-style noise, because the largest number on a receipt is
  often the cash handed over, not the total.
* Date, currency, supplier and type: rules (regular expressions and keyword lists).

Run `python -m app.modules.finance.ai.receipt` to train and print the test results.
"""

from __future__ import annotations

import base64
import random
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

MODEL_FILE = "receipt_total_ranker.joblib"
MODEL_VERSION = 2  # 2: trained with bank/wallet transfer slips; bump to retrain saved models
MAX_UPLOAD_BYTES = 6 * 1024 * 1024
MAX_SIDE = 1600


class ReceiptError(ValueError):
    pass


class OcrUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------- image handling

_DATA_URL = re.compile(r"^data:image/(png|jpe?g|webp);base64,([A-Za-z0-9+/=\s]+)$")


def decode_receipt(data_url: str) -> tuple[bytes, np.ndarray]:
    """Decode an uploaded photo, shrink it to at most 1600 px and re-encode it as JPEG,
    so no EXIF data (location, camera) is stored. Returns (jpeg bytes, BGR image)."""
    import cv2

    match = _DATA_URL.match(data_url.strip())
    if not match:
        raise ReceiptError("Upload a JPEG, PNG or WebP photo of the receipt.")
    try:
        raw = base64.b64decode(match.group(2), validate=False)
    except ValueError:
        raise ReceiptError("The photo could not be read.") from None
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ReceiptError("The photo is too large (maximum 6 MB).")
    image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ReceiptError("The photo could not be read.")
    h, w = image.shape[:2]
    if min(h, w) < 120:
        raise ReceiptError("The photo is too small to read; take it closer to the receipt.")
    scale = MAX_SIDE / max(h, w)
    if scale < 1:
        image = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not ok:
        raise ReceiptError("The photo could not be processed.")
    return encoded.tobytes(), image


_engine = None


def ocr_engine():
    global _engine
    if _engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as error:  # optional dependency, see README
            raise OcrUnavailable("The receipt reader is not installed on this server.") from error
        _engine = RapidOCR()
    return _engine


@dataclass
class Row:
    tokens: list[str]
    y: float  # centre, 0 = top of receipt, 1 = bottom
    height: float  # relative to the median line height
    conf: float = 1.0

    @property
    def text(self) -> str:
        return " ".join(self.tokens)


def ocr_rows(image: np.ndarray) -> list[Row]:
    """Run OCR and group the text boxes into lines, top to bottom."""
    result, _ = ocr_engine()(image)
    boxes = []
    for box, text, conf in result or []:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        boxes.append((min(xs), (min(ys) + max(ys)) / 2, max(ys) - min(ys), text, float(conf)))
    if not boxes:
        return []
    median_h = float(np.median([b[2] for b in boxes])) or 1.0
    boxes.sort(key=lambda b: b[1])
    lines: list[list[tuple]] = []
    for b in boxes:
        if lines and abs(b[1] - np.mean([x[1] for x in lines[-1]])) < 0.55 * median_h:
            lines[-1].append(b)
        else:
            lines.append([b])
    top, bottom = boxes[0][1], boxes[-1][1]
    span = max(bottom - top, 1.0)
    rows = []
    for line in lines:
        line.sort(key=lambda b: b[0])
        rows.append(Row([b[3] for b in line], (np.mean([b[1] for b in line]) - top) / span,
                        float(np.mean([b[2] for b in line])) / median_h, float(min(b[4] for b in line))))
    return rows


# ---------------------------------------------------------------- wording

def _squash(text: str) -> str:
    """Lower case without spaces: the OCR model often drops spaces ("GrandTotal")."""
    return re.sub(r"[\s_:.\-]+", "", text.lower())


# Bank and wallet transfer slips (Raast, IBFT, JazzCash, Easypaisa) label the amount
# "Amount sent", "Amount transferred" or "You paid" instead of "Total".
TRANSFER_WORDS = ("amountsent", "amounttransferred", "transferamount", "transferredamount", "youpaid", "youhavepaid",
                  "amountpaid", "paidamount", "youreceived", "amountreceived", "youhavesent", "yousent")
TOTAL_WORDS = ("total", "amountdue", "balancedue", "payable", "netamount", "billamount", "topay", "amountpayable", "کل") + TRANSFER_WORDS
STRONG_TOTAL = ("grandtotal", "nettotal", "totaldue", "totalamount", "netpayable", "totalpayable", "billtotal",
                "amountdue") + TRANSFER_WORDS
NOT_TOTAL = ("subtotal", "sub-total", "beforetax", "itemstotal", "tax", "gst", "vat", "discount", "cash", "change",
             "tendered", "received", "paid", "card", "tip", "service", "qty", "quantity", "items", "rate", "tel",
             "phone", "ntn", "strn", "inv", "invoice", "bill#", "billno", "receipt", "token", "table", "cashier",
             "balance:", "saving", "rounding", "customer", "mob", "fbr", "pos", "fee", "commission", "charges")
CURRENCIES = (
    (("pkr", "rs", "rs.", "rupees"), "PKR"), (("aed", "dhs", "dh", "dirham"), "AED"), (("usd", "us$", "$"), "USD"),
    (("gbp", "£"), "GBP"), (("eur", "€"), "EUR"), (("inr", "₹"), "INR"), (("sar", "riyal"), "SAR"),
    (("qar",), "QAR"), (("bdt", "tk", "৳"), "BDT"), (("kwd",), "KWD"), (("omr",), "OMR"), (("cad",), "CAD"),
    (("aud",), "AUD"), (("myr", "rm"), "MYR"), (("try", "tl", "₺"), "TRY"),
)
KIND_WORDS = {
    "fuel": ("petrol", "diesel", "fuel", "pso", "shell", "hascol", "attock", "litre", "ltr", "octane", "cng", "gasoline",
             "adnoc", "enoc", "unleaded", "pump", "filling"),
    "supplier_bill": ("meat", "mutton", "chicken", "beef", "rice", "flour", "atta", "ghee", "oil", "vegetable", "sabzi",
                      "fruit", "spices", "masala", "wholesale", "traders", "supplies", "supplier", "dairy", "milk",
                      "yogurt", "dahi", "kg", "crockery", "decor", "tent", "flowers", "bakery", "sweets"),
    "petty_cash": ("tea", "chai", "taxi", "careem", "uber", "bykea", "stationery", "parking", "toll", "tape",
                   "batteries", "snacks", "water", "ice", "rickshaw"),
}

_NUMBER = re.compile(r"(?<![\w/])(\d{1,3}(?:[,\s]\d{3})+(?:\.\d{1,3})?|\d+(?:\.\d{1,3})?)(?![\w/%])")
_CURRENCY_TOKEN = re.compile(r"(rs\.?|pkr|aed|usd|gbp|eur|inr|sar|qar|kwd|[$£€₹])", re.I)


# Lines whose number is an identifier, never money: "Transaction Ref No. 497618",
# "Account 0123...", "IBAN PK..", "Txn ID", "Order # 5512", "Tel 051...", "CNIC ...".
_ID_LINE = re.compile(
    r"\b(ref|reference|txn|trx|tid|rrn|stan|iban|cnic|ntn|strn|auth|approval)\b|ref\.?\s*(no|#|num)|"
    r"(transaction|trans|txn|trx|order|invoice|receipt|bill|card|account|acc|a/c|customer|tracking|terminal|merchant|"
    r"voucher|token|consumer)\s*(id|no\b|no\.|#|number|num)|\baccount\b|\ba/c\b|\bmobile\b|\bphone\b|\btel\b|\bid\s*[:#]",
    re.I,
)
_ID_SQUASHED = ("refno", "transactionref", "transactionid", "txnid", "trxid", "referenceno", "accountno", "accountnumber",
                "iban", "cnic", "orderid", "orderno", "invoiceno", "receiptno", "billno", "trackingid", "rrn", "stan")


def is_id_line(text: str) -> bool:
    sq = _squash(text)
    return bool(_ID_LINE.search(text)) or any(w in sq for w in _ID_SQUASHED)


def fix_digits(text: str) -> str:
    """OCR often reads 0 as the letter O inside numbers ("3,8O1.80")."""
    # ...but not the O of a word right after a number: "19Oct2026" stays October.
    return re.sub(r"(?<=[\d,.])[Oo](?![A-Za-z]{2})|[Oo](?=[\d,.]\d)", "0", text)


def amounts_in(text: str) -> list[float]:
    """Money-looking numbers in a line: '58,012', 'Rs.1,250/-', '$12.99' (not dates or times)."""
    cleaned = re.sub(r"/-", "", fix_digits(text))
    cleaned = re.sub(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", " ", cleaned)  # dates
    cleaned = re.sub(r"\d{1,2}:\d{2}(:\d{2})?", " ", cleaned)  # times
    cleaned = re.sub(r"\d{1,2}\s?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s?\d{2,4}", " ", cleaned, flags=re.I)  # 27 Nov 2026
    cleaned = re.sub(r"\*+\s*\d+", " ", cleaned)  # masked account or card numbers: PK****5001
    cleaned = _CURRENCY_TOKEN.sub(" ", cleaned)
    values = []
    for m in _NUMBER.finditer(cleaned):
        raw = m.group(1)
        digits = re.sub(r"[,\s]", "", raw)
        try:
            value = float(digits)
        except ValueError:
            continue
        if value <= 0 or len(digits.split(".")[0]) > 9:
            continue
        values.append(value)
    return values


MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}


def _make_date(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    try:
        found = date(y, m, d)
    except ValueError:
        return None
    return found if 2000 <= found.year <= 2100 else None


def find_date(rows: list[Row]) -> date | None:
    """First readable date, preferring lines that say 'date'. Day-first (dd/mm/yyyy) unless
    that is impossible, as on most receipts outside the United States."""
    ordered = sorted(rows, key=lambda r: 0 if "date" in r.text.lower() else 1)
    for row in ordered:
        text = re.sub(r"\s*([/.,'-])\s*", r"\1", fix_digits(row.text).lower())
        for m in re.finditer(r"(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})", text):
            if d := _make_date(int(m[1]), int(m[2]), int(m[3])):
                return d
        for m in re.finditer(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2}(?!\d))", text):
            a, b, y = int(m[1]), int(m[2]), int(m[3])
            if d := _make_date(y, b, a) or _make_date(y, a, b):
                return d
        for m in re.finditer(r"(\d{1,2})[-,\s]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-,'\s]?(\d{4}|\d{2}(?!\d))", text):
            if d := _make_date(int(m[3]), MONTHS[m[2]], int(m[1])):
                return d
        for m in re.finditer(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-\s]?(\d{1,2}),?\s?(\d{4})", text):
            if d := _make_date(int(m[3]), MONTHS[m[1]], int(m[2])):
                return d
    return None


def find_currency(rows: list[Row]) -> str | None:
    text = " ".join(r.text for r in rows).lower()
    for words, code in CURRENCIES:
        for w in words:
            if (w.isalpha() and re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text)) or (not w.isalpha() and w in text):
                return code
    return None


_NOT_VENDOR = re.compile(r"(date|time|tel|phone|ph[:#]|mob|ntn|strn|invoice|receipt|bill|cash memo|welcome|www|@|address|"
                         r"successful|success|completed|transaction|transfer|amount\s*sent|\d{4,})", re.I)


_PAYEE_LABEL = re.compile(r"^(sending\s*to|sent\s*to|paid\s*to|transferred\s*to|transfer\s*to|to|beneficiary(\s*name)?|"
                          r"recipient(\s*name)?|payee(\s*name)?|receiver(\s*name)?|account\s*title|merchant(\s*name)?)\s*[:\-]?\s*", re.I)
_STATUS = re.compile(r"(successful|success|completed|complete|approved|transaction|transfer|amount\s*sent|payment\s*sent)", re.I)


def _spaced(text: str) -> str:
    """The OCR model drops spaces in names: "HassanMasood" -> "Hassan Masood"."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)


_PAYER_LABEL = re.compile(r"^(sending\s*from|sent\s*from|paid\s*from|transferred\s*from|from|sender(\s*name)?|"
                          r"remitter(\s*name)?|payer(\s*name)?|from\s*account)\s*[:\-]?\s*", re.I)
_ACCOUNT_SUFFIX = re.compile(r"[\s\-]*(asaan|current|savings?|basic|digital)?\s*(account|a/c)\s*$", re.I)


def find_party(rows: list[Row], label: re.Pattern) -> str | None:
    """The name after a label line such as "Sending to" or "Sending from". A long name the app
    wrapped over two lines ("ABDULLAH IFTIKHAR" / "ABBASI-ASAAN ACCOUNT") is joined back."""
    for i, row in enumerate(rows):
        spaced = _spaced(row.text).strip()
        m = label.match(spaced)
        if not m or (m.group(1).lower() in ("to", "from") and spaced[m.end(1):m.end(1) + 1] not in (":", "-")):
            continue
        rest = spaced[m.end():].strip()
        following = [r.text for r in rows[i + 1:i + 3]]
        for k, text in enumerate([rest] + following):
            text = _spaced(text).strip(" *-:")
            if len(re.findall(r"[^\W\d_]", text)) >= 3 and "*" not in text and not amounts_in(text) and not _STATUS.search(text):
                nxt = following[k] if k < len(following) else ""  # the line after this one
                if text.isupper() and nxt.isupper() and "*" not in nxt and not (_PAYEE_LABEL.match(nxt) or _PAYER_LABEL.match(nxt)):
                    text = f"{text} {nxt}"
                text = _ACCOUNT_SUFFIX.sub("", text).strip(" -")
                if text.isupper():
                    text = text.title()
                return re.sub(r"\s+", " ", text)[:120]
    return None


def find_payee(rows: list[Row]) -> str | None:
    """On a transfer slip the person paid is the line after "Sending to" / "Beneficiary"."""
    return find_party(rows, _PAYEE_LABEL)


def find_payer(rows: list[Row]) -> str | None:
    """...and the person who paid is the line after "Sending from" / "Sender"."""
    return find_party(rows, _PAYER_LABEL)


_METHOD_RULES = (
    ("bank_transfer", re.compile(r"raast|ibft|\bift\b|bank\s*transfer|funds?\s*transfer|online\s*transfer|\biban\b|interbank|\bpk\*{3,}\d|\bpk\d{2}[a-z]{4}", re.I)),
    ("mobile_wallet", re.compile(r"jazz\s*cash|easy\s*paisa|sada\s*pay|naya\s*pay|upaisa|wallet", re.I)),
    ("card", re.compile(r"\b(visa|master\s*card|unionpay|amex|debit\s*card|credit\s*card|card\s*no|paid\s*by\s*card)\b|\*{4}\s*\d{4}", re.I)),
    ("cheque", re.compile(r"\bcheque\b|\bchq\b", re.I)),
    ("cash", re.compile(r"\bcash\b|tendered|\bchange\b", re.I)),
)


def find_method(rows: list[Row]) -> str | None:
    """How it was paid, from the wording: a Raast/IBFT slip is a bank transfer even if the
    other side banks with a wallet such as NayaPay."""
    text = " ".join(_spaced(r.text) for r in rows)
    for method, pattern in _METHOD_RULES:
        if pattern.search(text):
            return method
    return None


# Banks and wallets in Pakistan (and a few in the Gulf), with the spellings slips use.
BANKS = (
    ("Meezan Bank", r"meezan"), ("HBL", r"\bhbl\b|habib\s*bank\s*limited|konnect"), ("UBL", r"\bubl\b|united\s*bank"),
    ("MCB Bank", r"\bmcb\b"), ("Allied Bank", r"allied\s*bank|\babl\b|myabl"), ("Bank Alfalah", r"alfalah"),
    ("Askari Bank", r"askari"), ("Faysal Bank", r"faysal"), ("Bank Al Habib", r"al\s*habib"),
    ("Standard Chartered", r"standard\s*chartered"), ("Dubai Islamic Bank", r"dubai\s*islamic|\bdib\b"),
    ("BankIslami", r"bank\s*islami"), ("JS Bank", r"\bjs\s*bank"), ("Soneri Bank", r"soneri"),
    ("National Bank", r"national\s*bank|\bnbp\b"), ("Bank of Punjab", r"bank\s*of\s*punjab|\bbop\b"),
    ("Sindh Bank", r"sindh\s*bank"), ("Al Baraka", r"al\s*baraka"), ("Habib Metro", r"habib\s*metro"),
    ("Samba Bank", r"samba"), ("Silkbank", r"silk\s*bank"), ("Summit Bank", r"summit\s*bank"),
    ("NayaPay", r"naya\s*pay"), ("SadaPay", r"sada\s*pay"), ("JazzCash", r"jazz\s*cash"), ("Easypaisa", r"easy\s*paisa"),
    ("UPaisa", r"u\s*paisa"), ("Mashreq", r"mashreq"), ("Emirates NBD", r"emirates\s*nbd"), ("ADCB", r"\badcb\b"),
)


def _bank_in(text: str) -> str | None:
    spaced = _spaced(text)
    for name, pattern in BANKS:
        if re.search(pattern, spaced, re.I):
            return name
    return None


def find_banks(rows: list[Row]) -> tuple[str | None, str | None]:
    """(sender's bank, receiver's bank) on a transfer slip: a bank or wallet named in the
    "Sending from" block belongs to the sender, one in the "Sending to" block to the receiver."""
    payer_bank = payee_bank = None
    side = None
    for row in rows:
        spaced = _spaced(row.text).strip()
        if _PAYER_LABEL.match(spaced) and not _PAYEE_LABEL.match(spaced):
            side = "payer"
        elif _PAYEE_LABEL.match(spaced) and spaced.lower() not in ("to",):
            side = "payee"
        elif re.search(r"purpose|fee|charges|ref|transaction\s*id", spaced, re.I):
            side = None
        bank = _bank_in(row.text)
        if bank and side == "payer" and not payer_bank:
            payer_bank = bank
        elif bank and side == "payee" and not payee_bank:
            payee_bank = bank
    return payer_bank, payee_bank


def find_account_tails(rows: list[Row]) -> tuple[str | None, str | None]:
    """Last digits of the masked accounts on a transfer slip, (sender's, receiver's):
    "PK*******5001" -> "5001". The same account always belongs to the same bank, so a bank
    the user typed once for an account can be filled in by itself next time."""
    payer = payee = None
    side = None
    for row in rows:
        spaced = _spaced(row.text).strip()
        if _PAYER_LABEL.match(spaced) and not _PAYEE_LABEL.match(spaced):
            side = "payer"
        elif _PAYEE_LABEL.match(spaced) and spaced.lower() != "to":
            side = "payee"
        m = re.search(r"\*{2,}\s*(\d{3,4})\b", row.text)
        if m and side == "payer" and not payer:
            payer = m.group(1)
        elif m and side == "payee" and not payee:
            payee = m.group(1)
    return payer, payee


def _name_key(text: str) -> str:
    """Letters and digits only, lower case: OCR often drops spaces ("ROYALCATERERS")."""
    text = _ACCOUNT_SUFFIX.sub("", text)
    return re.sub(r"[^a-z0-9]", "", text.lower())


def same_party(a: str | None, b: str | None) -> bool:
    """Fuzzy match of two names: equal or nearly equal, or one contains the other
    ("Royal Caterers" in "ROYAL CATERERS PVT LTD")."""
    from difflib import SequenceMatcher

    x, y = _name_key(a or ""), _name_key(b or "")
    if len(x) < 4 or len(y) < 4:
        return False
    if x in y or y in x:
        return min(len(x), len(y)) >= 6 or x == y
    return SequenceMatcher(None, x, y).ratio() >= 0.85


def transfer_direction(payer: str | None, payee: str | None, payer_account: str | None, payee_account: str | None,
                       our_names: list[str], our_accounts: set[str]) -> tuple[str | None, str | None]:
    """Money out if we sent it, money in otherwise (the user's rule for transfer slips).
    Returns (direction, reason); (None, None) when the receipt has no sender at all, such as a shop bill."""
    if not payer and not payee:
        return None, None
    ours = lambda name, account: (account and account in our_accounts) or any(same_party(name, n) for n in our_names)  # noqa: E731
    if payer and ours(payer, payer_account):
        return "out", f"Money out: the sender ({payer}) is your company."
    if payee and ours(payee, payee_account):
        return "in", f"Money in: it was sent to your company ({payee})."
    if payer:
        return "in", f"Money in: the sender ({payer}) is not your company."
    return "out", "Money out: no sender is shown on the receipt."


def find_bank_charges(rows: list[Row]) -> float | None:
    """The fee on a slip: "Transaction Fee PKR 0", "Charges Rs. 25", "IBFT charges 50"."""
    for row in rows:
        if re.search(r"fee|charges|commission", row.text, re.I) and not re.search(r"service\s*charge", row.text, re.I):
            text = re.sub(r"(pkr|rs\.?)\s*[oO]\b", r"\1 0", row.text, flags=re.I)  # "PKRO" is PKR 0
            values = amounts_in(text)
            if values:
                return values[-1]
            if re.search(r"(pkr|rs\.?)\s*0(\.0+)?\b|\bfree\b|\bnil\b", text, re.I):
                return 0.0
    return None


def find_reference(rows: list[Row]) -> str | None:
    """The transaction reference or ID, e.g. "Transaction Ref No. 497618" -> "497618"."""
    for row in rows:
        if is_id_line(row.text) and re.search(r"ref|transaction|txn|trx|rrn|stan|tid", _squash(row.text)):
            m = re.search(r"([A-Za-z0-9\-]*\d{4,}[A-Za-z0-9\-]*)\s*$", row.text.strip())
            if m:
                return m.group(1)[:60]
    return None


def find_vendor(rows: list[Row]) -> str | None:
    if payee := find_payee(rows):
        return payee
    for row in rows[:5]:
        text = row.text.strip(" *-=#")
        if len(re.findall(r"[^\W\d_]", text)) >= 3 and not _NOT_VENDOR.search(text) and not amounts_in(text):
            return re.sub(r"\s+", " ", text)[:120]
    return None


def suggest_kind(rows: list[Row]) -> str:
    text = _squash(" ".join(r.text for r in rows))
    scores = {kind: sum(text.count(w) for w in words) for kind, words in KIND_WORDS.items()}
    kind, best = max(scores.items(), key=lambda kv: kv[1])
    return kind if best > 0 else "other_expense"


# ---------------------------------------------------------------- total ranker

FEATURES = ("total_word", "strong_total", "not_total", "y", "from_bottom", "share_of_max", "is_max", "decimals",
            "height", "currency_on_line", "short_line", "label_above", "only_number", "big_count")


@dataclass
class Candidate:
    value: float
    row_index: int
    features: list[float] = field(default_factory=list)


def candidates(rows: list[Row]) -> list[Candidate]:
    found = [(i, v) for i, r in enumerate(rows) if not is_id_line(r.text) for v in amounts_in(r.text)]
    if not found:
        return []
    top = max(v for _, v in found)
    n = len(rows)
    out = []
    for i, value in found:
        row = rows[i]
        sq = _squash(row.text)
        above = _squash(rows[i - 1].text) if i > 0 else ""
        letters = re.sub(r"[^a-z]", "", _CURRENCY_TOKEN.sub("", sq))
        out.append(Candidate(value, i, [
            float(any(w in sq for w in TOTAL_WORDS)),
            float(any(w in sq for w in STRONG_TOTAL)),
            float(any(w in sq for w in NOT_TOTAL)),
            row.y,
            (n - 1 - i) / max(n - 1, 1),
            value / top,
            float(value == top),
            float(value != int(value)),
            min(row.height, 3.0),
            float(bool(_CURRENCY_TOKEN.search(row.text))),
            float(len(row.tokens) <= 3),
            float(any(w in above for w in TOTAL_WORDS) and not letters),
            float(not letters),
            float(value >= 10_000 and value == int(value) and len(str(int(value))) >= 7),
        ]))
    return out


@dataclass
class ReceiptFields:
    total: float | None
    date: date | None
    vendor: str | None
    currency: str | None
    kind: str
    confidence: float
    text: list[str]
    seconds: float = 0.0
    payer: str | None = None
    payee: str | None = None
    method: str | None = None
    reference: str | None = None
    payer_bank: str | None = None
    payee_bank: str | None = None
    bank_charges: float | None = None
    payer_account: str | None = None
    payee_account: str | None = None


class ReceiptReader:
    def __init__(self, model: LogisticRegression, metrics: dict):
        self.model = model
        self.metrics = metrics

    def pick_total(self, rows: list[Row]) -> tuple[float | None, float]:
        cands = candidates(rows)
        if not cands:
            return None, 0.0
        probs = self.model.predict_proba(np.array([c.features for c in cands]))[:, 1]
        best = int(np.argmax(probs))
        f = dict(zip(FEATURES, cands[best].features))
        confidence = float(probs[best])
        # Nothing on or above the line says this is the amount, and no currency is shown: be modest.
        if not (f["total_word"] or f["strong_total"] or f["label_above"] or f["currency_on_line"]):
            confidence = min(confidence, 0.5)
        return cands[best].value, confidence

    def extract(self, rows: list[Row]) -> ReceiptFields:
        total, confidence = self.pick_total(rows)
        return ReceiptFields(total, find_date(rows), find_vendor(rows), find_currency(rows), suggest_kind(rows),
                             round(confidence, 3), [r.text for r in rows], payer=find_payer(rows), payee=find_payee(rows),
                             method=find_method(rows), reference=find_reference(rows),
                             payer_bank=(banks := find_banks(rows))[0], payee_bank=banks[1],
                             bank_charges=find_bank_charges(rows),
                             payer_account=(tails := find_account_tails(rows))[0], payee_account=tails[1])

    def read(self, image: np.ndarray) -> ReceiptFields:
        start = time.perf_counter()
        fields = self.extract(ocr_rows(image))
        fields.seconds = round(time.perf_counter() - start, 2)
        return fields

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"version": MODEL_VERSION, "model": self.model, "metrics": self.metrics}, path)

    @classmethod
    def load(cls, path: Path) -> ReceiptReader | None:
        if not path.exists():
            return None
        try:
            data = joblib.load(path)
            if data.get("version") != MODEL_VERSION:
                return None  # trained on older data: retrain
            return cls(data["model"], data["metrics"])
        except Exception:
            return None


# ---------------------------------------------------------------- synthetic receipts

VENDORS = ("Al-Rehman Meat Shop", "Bismillah Traders", "Shell Petrol Station", "PSO Service Station", "Metro Cash & Carry",
           "Fresh Farm Dairy", "Karachi Spice House", "Gulf Catering Supplies LLC", "ADNOC Filling Station",
           "Green Valley Vegetables", "City Flowers & Decor", "Royal Bakers", "Hassan Tent Service", "Bin Dawood Wholesale",
           "Sunrise Stationers", "Al Madina Rice Mills", "The Crockery Store", "Northern Poultry", "Euro Foods Ltd",
           "Main Street Hardware", "Careem", "Chai Khana")
ITEMS = ("Mutton", "Chicken", "Beef", "Basmati rice", "Cooking oil", "Ghee", "Flour", "Tomatoes", "Onions", "Yogurt",
         "Milk", "Spices", "Petrol Super", "Diesel", "Hi-Octane", "Tea", "Sugar", "Ice", "Water bottles", "Flowers",
         "Napkins", "Foil trays", "Charcoal", "Gas cylinder", "Paper plates", "Disposable glasses", "Tape", "Batteries")
TOTAL_LABELS = ("TOTAL", "Total", "Grand Total", "GRAND TOTAL", "Net Total", "Total Amount", "Amount Due", "Net Payable",
                "Bill Total", "TOTAL DUE", "Balance Due", "Total Payable", "Amount Payable", "TOTAL (incl. tax)")
SUB_LABELS = ("Sub Total", "Subtotal", "SUBTOTAL", "Total before tax", "Items total", "Gross Amount")


def _money(value: float, style: dict, symbol: bool) -> str:
    text = f"{value:,.{style['dp']}f}" if style["commas"] else f"{value:.{style['dp']}f}"
    if symbol and style["symbol"]:
        text = f"{style['symbol']}{text}" if style["prefix"] else f"{text} {style['symbol']}"
    return text + ("/-" if style["slash"] else "")


PAYEES = ("Hassan Masood", "Ayesha Khan", "Bilal Traders", "Usman Ali", "Fresh Farm Dairy", "Zainab Catering Supplies",
          "Imran Tent Service", "Sana Flowers")


def generate_transfer(rng: random.Random) -> tuple[list[Row], dict]:
    """A bank or wallet transfer slip (Raast, IBFT, JazzCash): the amount sits under "Amount sent" and the
    slip is full of other numbers that are not money (reference, masked accounts, fee 0)."""
    amount = float(rng.choice([rng.randint(1, 99) * 10, rng.randint(1, 500) * 100, rng.randint(1000, 250000)]))
    payee = rng.choice(PAYEES)
    day = date(2026, rng.randint(1, 12), rng.randint(1, 28))
    money = rng.choice([f"PKR {amount:,.0f}", f"Rs. {amount:,.0f}", f"PKR{amount:,.0f}", f"Rs {amount:,.2f}"])
    lines = [[rng.choice(["Transaction Successful", "Payment Successful", "Transfer Successful", "Money sent"])],
             [rng.choice(["Amount sent", "Amount Transferred", "You paid", "Transfer Amount"])], [money],
             [f"{day:%d %b %Y} {rng.randint(1, 12)}:{rng.randint(10, 59)} PM"],
             [rng.choice(["Sending from", "From"])], ["MUHAMMAD ALI - ASAAN ACCOUNT"], [f"PK{'*' * rng.randint(6, 18)}{rng.randint(1000, 9999)}"],
             [rng.choice(["Sending to", "Beneficiary", "Paid to", "To:"])], [payee], [f"PK{'*' * rng.randint(6, 18)}{rng.randint(1000, 9999)}"],
             [rng.choice(["NayaPay", "JazzCash", "Easypaisa", "Meezan Bank", "HBL"])], ["Purpose", "OTHERS"],
             ["Transaction Fee", rng.choice(["PKR 0", "PKR 0.00", "Rs. 0"])],
             [rng.choice(["Transaction Ref No.", "Transaction ID", "Ref No", "RRN", "STAN"]), str(rng.randint(100000, 999999999))]]
    if rng.random() < 0.4:
        lines.append(["Account Number", str(rng.randint(10**9, 10**12))])
    rows = []
    n = len(lines)
    for i, tokens in enumerate(lines):
        if rng.random() < 0.6:
            tokens = [t.replace(" ", "") for t in tokens]
        height = 1.5 if i == 2 else 1.0
        rows.append(Row(tokens, i / (n - 1), height * rng.uniform(0.9, 1.1)))
    return rows, {"total": amount, "date": day, "vendor": payee}


def generate_receipt(rng: random.Random) -> tuple[list[Row], dict]:
    """One generated receipt as OCR lines, with its true total, date and vendor."""
    if rng.random() < 0.12:
        return generate_transfer(rng)
    dp = rng.choice([0, 0, 2, 2, 3])
    style = {"dp": dp, "commas": rng.random() < 0.8, "prefix": rng.random() < 0.7, "slash": dp == 0 and rng.random() < 0.15,
             "symbol": rng.choice(["Rs.", "Rs ", "PKR ", "AED ", "$", "£", "€", "SAR ", ""])}
    scale = 10 ** rng.uniform(0, 3.5)
    vendor = rng.choice(VENDORS)
    day = date(2026, rng.randint(1, 12), rng.randint(1, 28))
    date_text = rng.choice([f"{day:%d/%m/%Y}", f"{day:%d-%m-%Y}", f"{day:%Y-%m-%d}", f"{day:%d %b %Y}", f"{day:%d-%b-%y}",
                            f"{day:%b %d, %Y}", f"{day:%d.%m.%y}"])
    lines: list[list[str]] = [[vendor]]
    if rng.random() < 0.7:
        lines.append([rng.choice(["Shop 12, Main Bazaar", "Plot 4, Industrial Area", "Sheikh Zayed Road", "G-9 Markaz"])])
    if rng.random() < 0.6:
        lines.append([f"Tel: 0{rng.randint(300, 349)}-{rng.randint(1000000, 9999999)}"])
    lines.append(rng.choice([[f"Date: {date_text}"], [f"Date: {date_text}", f"Inv# {rng.randint(100, 99999)}"],
                             [date_text, f"{rng.randint(1, 12)}:{rng.randint(10, 59)} PM"]]))
    if rng.random() < 0.4:
        lines.append([f"Cashier: {rng.choice(['Ali', 'Sara', 'John', 'Bilal'])}", f"Table {rng.randint(1, 30)}"])
    subtotal = 0.0
    n_items = rng.randint(1, 8)
    for _ in range(n_items):
        qty = rng.randint(1, 40)
        price = round(rng.uniform(0.5, 60) * scale, dp)
        amount = round(qty * price, dp)
        subtotal += amount
        name = rng.choice(ITEMS)
        lines.append(rng.choice([[f"{name} x{qty}", _money(amount, style, False)],
                                 [name, str(qty), _money(price, style, False), _money(amount, style, False)],
                                 [f"{qty} {name}", _money(amount, style, False)]]))
    subtotal = round(subtotal, dp)
    total = subtotal
    if rng.random() < 0.5:
        lines.append([f"Total Qty: {rng.randint(n_items, 60)}"])
    extras = rng.random() < 0.65
    if extras:
        lines.append([rng.choice(SUB_LABELS), _money(subtotal, style, rng.random() < 0.3)])
        if rng.random() < 0.6:
            rate = rng.choice([5, 13, 16, 17, 18, 20])
            tax = round(subtotal * rate / 100, dp)
            total += tax
            lines.append([f"{rng.choice(['GST', 'VAT', 'Sales Tax', 'Tax'])} {rate}%", _money(tax, style, False)])
        if rng.random() < 0.3:
            disc = round(subtotal * rng.choice([5, 10]) / 100, dp)
            total -= disc
            lines.append(["Discount", "-" + _money(disc, style, False)])
        if rng.random() < 0.2:
            svc = round(subtotal * 0.1, dp)
            total += svc
            lines.append(["Service charge 10%", _money(svc, style, False)])
    total = round(total, dp)
    label = rng.choice(TOTAL_LABELS)
    if rng.random() < 0.12:
        lines.append([label])
        lines.append([_money(total, style, True)])
    else:
        lines.append([label, _money(total, style, rng.random() < 0.6)])
    paid = rng.random()
    if paid < 0.45:
        step = 10 ** max(len(str(int(total))) - 2, 0)
        cash = (int(total // step) + rng.randint(1, 5)) * step
        lines.append([rng.choice(["Cash", "CASH", "Cash Tendered", "Received"]), _money(cash, style, False)])
        lines.append([rng.choice(["Change", "CHANGE", "Balance"]), _money(round(cash - total, dp), style, False)])
    elif paid < 0.65:
        lines.append([rng.choice(["Card", "VISA ****1234", "Paid by card"]), _money(total, style, False)])
    lines.append([rng.choice(["Thank you!", "Thank you for shopping", "No return without receipt", "Software by XYZ"])])

    rows = []
    n = len(lines)
    for i, tokens in enumerate(lines):
        if rng.random() < 0.5:  # the OCR model often loses spaces inside a box
            tokens = [t.replace(" ", "") if not re.search(r"\d \w", t) else t for t in tokens]
        if rng.random() < 0.3 and len(tokens) > 1:
            tokens = [" ".join(tokens)]
        if rng.random() < 0.02:
            tokens = [t.replace("0", "O", 1) for t in tokens]
        height = 1.0 + (rng.uniform(0.2, 0.8) if tokens and any("total" in t.lower() for t in tokens) and rng.random() < 0.3 else 0)
        rows.append(Row(tokens, i / max(n - 1, 1), height * rng.uniform(0.9, 1.1)))
    return rows, {"total": total, "date": day, "vendor": vendor}


def train(seed: int = 11, n_train: int = 3000, n_test: int = 1000) -> ReceiptReader:
    rng = random.Random(seed)
    X, y = [], []
    for _ in range(n_train):
        rows, truth = generate_receipt(rng)
        for c in candidates(rows):
            X.append(c.features)
            y.append(int(abs(c.value - truth["total"]) < 0.005))
    model = LogisticRegression(max_iter=2000, C=3.0, class_weight="balanced")
    model.fit(np.array(X), np.array(y))
    reader = ReceiptReader(model, {})

    hits = {"total": 0, "baseline_largest": 0, "baseline_last_total_word": 0, "date": 0, "vendor": 0}
    for _ in range(n_test):
        rows, truth = generate_receipt(rng)
        fields = reader.extract(rows)
        hits["total"] += fields.total is not None and abs(fields.total - truth["total"]) < 0.005
        values = [v for r in rows for v in amounts_in(r.text)]
        hits["baseline_largest"] += bool(values) and abs(max(values) - truth["total"]) < 0.005
        word_rows = [v for r in rows if "total" in r.text.lower() for v in amounts_in(r.text)]
        hits["baseline_last_total_word"] += bool(word_rows) and abs(word_rows[-1] - truth["total"]) < 0.005
        hits["date"] += fields.date == truth["date"]
        hits["vendor"] += (fields.vendor or "").replace(" ", "").lower() == truth["vendor"].replace(" ", "").lower()
    reader.metrics = {
        "method": "Logistic-regression ranker over number candidates (14 layout and wording features); rules for date, "
                  "vendor, currency and type",
        "data": f"{n_train} generated receipts for training, {n_test} for testing (text level, with OCR-style noise)",
        "test_accuracy": {k: round(v / n_test, 3) for k, v in hits.items()},
        "features": list(FEATURES),
    }
    return reader


def train_and_save() -> ReceiptReader:
    from app.core.config import settings

    reader = train()
    reader.save(Path(settings.ai_model_dir) / MODEL_FILE)
    return reader


if __name__ == "__main__":
    import json

    print(json.dumps(train_and_save().metrics, indent=2))
