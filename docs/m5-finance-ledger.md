# M5 Financial Ledger with OCR and Anomaly Detection

Owner: Amna Arslan (23108156). Increment 3 (FYP-I final).

This file holds the detailed requirements, the design and the evaluation of Module 5. It expands FR45 of Chapter 3, which said that Modules 4 to 12 would be specified in detail when their increment starts. Chapters 1 to 3 are the source of truth: PULSE is used by companies in any country, so every amount is kept in the company's own currency and every date in the company's own time zone.

## 1. Scope

FR45 in Chapter 3 reads: "The system shall record client payments, supplier bills, wages, fuel and petty cash against an event and a person, read amounts from photos of receipts, and flag unusual entries (M5)."

The module therefore has three parts:

1. A ledger of money received and paid, tied to events and people, with an audit trail.
2. Receipt reading: a photo of a bill or receipt fills in the entry form.
3. Anomaly detection: unusual entries are flagged for the accounts team to check.

Boundaries, taken from Section 1.3 of Chapter 1: PULSE records payments but does not move money through banks or cards, and the ledger does not replace approved tax or payroll software.

## 2. Detailed functional requirements

The numbering keeps FR45 from Chapter 3 and adds sub-requirements under it.

### 2.1 Ledger entries

| ID | Requirement |
|---|---|
| FR45.1 | The system shall let owners, managers and accounts staff record a ledger entry with a date, a type, an amount, a payment method, an optional reference number and a description. |
| FR45.2 | The entry types shall be: client payment and client refund (money in and out for a booking), supplier bill, wage, salary, staff advance, fuel, petty cash, other income and other expense. Each type is either money in or money out. |
| FR45.3 | Every entry shall name at least one person or party: the client, a staff member from the workforce registry (M3), or a supplier name. Client payments and refunds shall be linked to a booking, and the booking's client is filled in automatically. Wages, salaries and staff advances shall name a staff member. |
| FR45.4 | An entry may be linked to an event (a booking from M1), so the cost and income of each event can be added up. |
| FR45.5 | Amounts shall be positive and are stored with up to three decimal places, so currencies such as the Kuwaiti dinar can be recorded. Each company shall choose its currency once (ISO 4217 code, for example PKR, AED, GBP or USD); the system suggests one from the company's time zone. |
| FR45.6 | Entries shall never be deleted. A wrong entry is voided with a written reason; it stays visible and is left out of totals. |
| FR45.7 | Every change to an entry (created, edited, approved, rejected, voided, anomaly cleared or confirmed) shall be stored in the entry's history with the user, the time and what changed. The application's database role shall not be able to delete entries or change their history. |

### 2.2 Expense claims from staff and drivers

| ID | Requirement |
|---|---|
| FR45.8 | Staff and drivers shall be able to submit their own claims for fuel, petty cash and other expenses, with a photo of the receipt and an optional event. A claim starts as pending and does not count in totals. |
| FR45.9 | Owners, managers and accounts staff shall approve or reject pending claims, with a note when rejecting. Nobody may approve their own claim. |
| FR45.10 | Staff and drivers shall see the status of their own claims and no other ledger data. |

### 2.3 Receipt reading (OCR)

| ID | Requirement |
|---|---|
| FR45.11 | The user shall be able to take or upload a photo of a receipt or bill. The system shall read the text and suggest the total amount, the date, the supplier name, the currency (when printed) and the entry type. |
| FR45.12 | The suggestions shall only fill in the form. The user checks and corrects them before saving, and the entry records that the receipt reader was used. |
| FR45.13 | The receipt image shall be stored with the entry, re-encoded so that no location or camera data is kept, and shall be viewable by those who can see the entry. |
| FR45.14 | If the receipt reader is not installed or cannot read the photo, the user shall still be able to enter the amounts by hand. |

### 2.4 Anomaly detection

| ID | Requirement |
|---|---|
| FR45.15 | Each new or edited entry shall get an anomaly score that compares it with the company's own past entries of the same type and the same person or party. |
| FR45.16 | An entry shall be flagged when its score passes the threshold or when it looks like a duplicate (same type, party and amount within seven days). Each flag shall carry plain reasons, for example "Fuel claim is 4.2 times this company's usual fuel claim". |
| FR45.17 | Accounts staff shall review flagged entries and mark each one as cleared (normal) or confirmed (a real problem), with a note. Flags never block or change an entry by themselves. |
| FR45.18 | The scores shall not depend on the currency: a company in Dubai and a company in Lahore are judged by the same model. |

### 2.5 Balances, reminders and reports

| ID | Requirement |
|---|---|
| FR45.19 | The system shall show, for every booking with a quoted amount, the amount received, the balance due and whether it is paid, part paid, unpaid or overpaid. Balances for past events are marked overdue. |
| FR45.20 | For a balance that is due, the system shall prepare a reminder message to the client, which a user can copy or open in WhatsApp. The system shall not send it by itself. |
| FR45.21 | The system shall show an event statement: income, expenses by type and the profit of one booking. |
| FR45.22 | The system shall show totals for a date range: money in, money out, net, totals by type, pending claims and open flags. |
| FR45.23 | The system shall work out wages due for a date range from M3 attendance (days present times daily wage) minus wages already paid, so accounts can post them. |
| FR45.24 | Owners, managers and accounts staff shall be able to export the ledger for a date range of up to one year as a CSV file. |

### 2.6 Access

| Role | Access |
|---|---|
| Owner, accounts | Everything in this module, including currency setting and voiding |
| Manager | Record, edit, approve claims, review flags, reports; cannot void or change the currency |
| Staff, driver | Submit and view their own claims only |

All ledger tables use row-level security, so one company can never read or change another company's entries.

## 3. Non-functional targets for M5

- Recording an entry, including its anomaly score, shall take under 1 second for a company with 10,000 entries.
- Reading a receipt photo shall take under 5 seconds on the Codespace CPU.
- Receipt images are limited to 6 MB on upload and stored at most 1,600 pixels wide.

## 4. Design

### 4.1 Tables

Migration `0010_finance` (after M4's `0009_concierge`) adds four tables. Each has a `company_id` column and a row-level security policy, like every other company table in PULSE.

| Table | What it holds |
|---|---|
| `finance_settings` | One row per company: its currency (ISO 4217 code). |
| `ledger_entries` | One row per payment in or out: date, type, direction, amount (numeric 16,3), method, reference, description; links to a booking, client, staff member or a supplier name; the receipt; status (pending, posted, rejected, void) with who reviewed it; the anomaly score, reasons and review. |
| `ledger_history` | Who did what to each entry and when (created, claimed, edited with old and new values, approved, rejected, voided, flag cleared or confirmed). |
| `ledger_receipts` | The receipt photo as a re-encoded JPEG (at most 1,600 px, no EXIF data) and what the receipt reader found. |

The application's database role has no DELETE right on `ledger_entries` and no UPDATE or DELETE right on `ledger_history`. A bug in the API therefore cannot remove an entry or rewrite its history (FR45.6, FR45.7). A test checks this.

### 4.2 API

All routes are under `/api/v1/finance`.

| Method and path | Who | Purpose | FR |
|---|---|---|---|
| `GET /settings`, `PUT /settings` | all / owner, accounts | Currency (suggested from the time zone until set) | 45.5 |
| `GET /entries` | owner, manager, accounts | List with filters: dates, type, status, event, flagged, search | 45.1 |
| `POST /entries` | owner, manager, accounts | Record an entry; it is scored at once | 45.1-45.5, 45.15 |
| `GET /entries/{id}` | finance roles, or the claimant | Entry with its history | 45.7 |
| `PATCH /entries/{id}` | owner, manager, accounts | Edit; the change is logged and the entry is scored again | 45.7 |
| `POST /entries/{id}/void` | owner, accounts | Void with a reason | 45.6 |
| `POST /entries/{id}/review` | owner, manager, accounts | Approve or reject a claim (never one's own) | 45.9 |
| `POST /entries/{id}/anomaly` | owner, manager, accounts | Mark a flag as cleared or confirmed | 45.17 |
| `POST /claims`, `GET /claims/mine` | everyone | Submit and follow one's own expense claims | 45.8, 45.10 |
| `POST /receipts/scan` | everyone | Read a receipt photo and return suggested fields | 45.11-45.14 |
| `GET /receipts/{id}/image` | finance roles, or the uploader | The stored receipt photo | 45.13 |
| `GET /balances` | owner, manager, accounts | Paid, due and overdue per booking, with a reminder message and WhatsApp link | 45.19, 45.20 |
| `GET /bookings/{id}/statement` | owner, manager, accounts | Income, costs, profit and cost per guest of one event | 45.21 |
| `GET /summary` | owner, manager, accounts | Totals for a date range, pending claims, open flags | 45.22 |
| `GET /wages-due` | owner, manager, accounts | Days present (M3) times daily wage, minus wages paid | 45.23 |
| `GET /export` | owner, manager, accounts | CSV for up to one year | 45.24 |
| `GET /bookings` | owner, manager, accounts | Events to link entries to | 45.4 |
| `GET /ai-metrics` | owner, manager, accounts | Test results of both AI parts | |

### 4.3 Screens

The Finance & Ledger page (`/finance`) has six tabs for owners, managers and accounts staff: Ledger, Claims, Flags, Client balances, Wages due, and AI & settings. Staff and drivers see one tab, My claims, where they photograph a receipt and submit it.

## 5. AI components

### 5.1 Receipt reader

The proposal named PaddleOCR and TrOCR with an LLM to pick out the fields. What was built:

- **Text reading.** PaddleOCR's PP-OCRv4 detection and recognition models, run through RapidOCR on ONNX Runtime. This uses the same models without installing the Paddle framework, and runs on a CPU in about half a second per receipt.
- **Finding the total.** Every number on the receipt is a candidate. A logistic-regression ranker scores each one from 14 features: whether the line says "total" (or "grand total", "amount due" and so on), whether it says subtotal, tax, cash, change or quantity, where the line sits on the receipt, how large the number is next to the others, whether a currency sign is on the line, and whether the line above is a "total" label. It was trained on 3,000 generated receipts with OCR-style noise (lost spaces, the letter O read for zero, labels and amounts split into separate boxes).
- **Date, supplier, currency and type** come from rules: date patterns (day first unless that is impossible), the first line that looks like a business name, currency codes and signs, and keyword lists for fuel, supplier bills and petty cash.

An LLM was not used. The reader works offline, needs no paid API key, and receipts (which can carry names and phone numbers) never leave the company's server.

Results:

| Test | Total | Date | Supplier |
|---|---|---|---|
| 1,000 generated receipts, text only | 100% | 99.8% | 100% |
| Same, taking the largest number as the total | 16.8% | | |
| Same, taking the last number on a line with "total" | 67.4% | | |
| 100 generated receipt photos (rotated, blurred, darkened, JPEG-compressed), full pipeline | 83% | 94% | 92% |

The largest number on a receipt is often the cash handed over, which is why the simple rule does so badly. The photo test is the fairer number. It is still made-up data, so the final report should add a test on real receipts: put photos and a `labels.csv` in a folder and run `python -m scripts.eval_receipts --real <folder>`.

Known limits: the recognition model reads English letters and digits, not Urdu script; it sometimes drops spaces in shop names ("AL-REHMANMEATSHOP"), which the user corrects in the form.

### 5.2 Anomaly detection

Each entry is turned into eight numbers that compare it with the same company's own earlier entries, so the model never sees a raw amount and works in any currency:

1. how far the amount is above the company's usual amount for that type (robust z-score of the log amount, using median and median absolute deviation);
2. the same against entries for the same person or supplier;
3. the same for cost per guest, for event expenses;
4. whether the same type, party and amount was recorded within seven days (for wages and salaries, which repeat exactly, only on the same day or for the same event);
5. how many days after its event the entry was recorded;
6. whether it was recorded between midnight and 6 am;
7. whether an above-usual expense has no receipt;
8. how far the client's payments now exceed the quoted amount.

An Isolation Forest (300 trees) scores these. Three rules flag an entry whatever its score: a likely duplicate, an entry more than 21 days after its event, and a client paying more than 5% over the quote. The forest isolates an entry by random splits, so one extreme feature on its own does not raise the score much; the rules cover those clear single-feature cases. Each flag carries plain reasons, for example "This fuel claim is 5.4 times the company's usual fuel claim."

Training and testing used simulated ledgers: a year of entries for each of 110 companies (60 to train, 20 to choose the score threshold, 30 to test), with currency scales up to 1,000 times apart and about 3% injected anomalies of six kinds. The forest is fitted without the labels.

| Method (test set: 16,841 entries, 337 anomalies) | Precision | Recall | F1 |
|---|---|---|---|
| Isolation Forest + three rules (used) | 0.80 | 0.80 | 0.80 |
| Isolation Forest alone | 0.71 | 0.47 | 0.56 |
| Rule of thumb: flag amounts 3 times the type's median | 0.13 | 0.42 | 0.20 |

Recall by kind of anomaly: duplicates 100%, entries long after the event 100%, overpayments 100%, inflated amounts 71%, night-time entries 60%, inflated cost per guest 23%. Cost per guest is the weak spot, because a company's normal bills already vary a lot with the size of the event.

A flag never blocks or changes an entry. Accounts staff open it, read the reasons and mark it as fine or as a real problem.

## 6. Running and testing in a Codespace

1. Pull the branch into the Codespace and rebuild the backend image, which installs the receipt reader:

   ```bash
   git pull
   docker compose up --build
   ```

2. In a second terminal, load the demo data. On a database that is already seeded, run only the finance part:

   ```bash
   docker compose exec backend python -m scripts.seed_finance_demo
   ```

3. Open the app (port 5173) and sign in as `accounts@royal-demo.pk` with the demo password `Pulse@Demo2026`. Go to **Finance & Ledger**:
   - **Flags** shows two entries: a fuel claim 5.4 times the usual, and a supplier bill entered twice.
   - **Claims** has a pending fuel claim from the driver. Approve it.
   - **Client balances** shows what each client still owes, with a ready reminder.
   - **Wages due** works out a week of wages from attendance.
   - **Ledger → New entry → Scan receipt**: photograph or upload a receipt and check the filled-in fields.
4. Sign in as `driver@royal-demo.pk` to see the driver's side: only **My claims**.
5. Run the tests and the AI evaluations:

   ```bash
   docker compose exec backend pytest tests/test_finance.py
   docker compose exec backend python -m app.modules.finance.ai.anomaly
   docker compose exec backend python -m app.modules.finance.ai.receipt
   docker compose exec backend python -m scripts.eval_receipts
   ```
