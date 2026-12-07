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
