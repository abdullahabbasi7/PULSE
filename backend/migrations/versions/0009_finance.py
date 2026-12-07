"""M5 Financial Ledger with OCR & Anomaly Detection.

Revision ID: 0009_finance
Revises: 0008_user_profiles
Create Date: 2026-12-07

* finance_settings: one row per company with its currency (ISO 4217 code).
* ledger_receipts: receipt photos (re-encoded JPEG) and what the receipt reader found.
* ledger_entries: money in and out, tied to a booking and a person or party. Entries are
  never deleted: a wrong one is voided with a reason. Staff claims start as 'pending'.
* ledger_history: who did what to each entry, and when.

The app role may not DELETE entries or history, and may not UPDATE history, so the
audit trail cannot be rewritten even through a bug in the API.

M4, M5 and M6 each add a migration after 0008, so the tree has several heads until
they are merged; run `alembic upgrade heads`.
"""

from alembic import op

revision = "0009_finance"
down_revision = "0008_user_profiles"
branch_labels = None
depends_on = None

APP_ROLE = "pulse_app"

KINDS = ("'client_payment','client_refund','supplier_bill','wage','salary','staff_advance','fuel','petty_cash',"
         "'other_income','other_expense'")
METHODS = "'cash','bank_transfer','card','cheque','mobile_wallet','other'"


def tenant(table: str) -> list[str]:
    return [
        f"CREATE INDEX {table}_company_id_idx ON {table} (company_id)",
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"""CREATE POLICY company_isolation ON {table}
            USING (company_id = app_current_company())
            WITH CHECK (company_id = app_current_company())""",
    ]


UPGRADE = [
    """
    CREATE TABLE finance_settings (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL UNIQUE REFERENCES companies(id) ON DELETE CASCADE,
        currency text NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    *tenant("finance_settings"),
    """
    CREATE TABLE ledger_receipts (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        image bytea NOT NULL CHECK (length(image) <= 3000000),
        ocr jsonb,
        uploaded_by uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id),
        FOREIGN KEY (uploaded_by, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("ledger_receipts"),
    f"""
    CREATE TABLE ledger_entries (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        entry_date date NOT NULL,
        kind text NOT NULL CHECK (kind IN ({KINDS})),
        direction text NOT NULL CHECK (direction IN ('in', 'out')),
        amount numeric(16, 3) NOT NULL CHECK (amount > 0),
        method text NOT NULL DEFAULT 'cash' CHECK (method IN ({METHODS})),
        reference text CHECK (reference IS NULL OR length(reference) <= 80),
        description text CHECK (description IS NULL OR length(description) <= 500),
        booking_id uuid,
        client_id uuid,
        staff_id uuid,
        party_name text CHECK (party_name IS NULL OR length(trim(party_name)) BETWEEN 2 AND 120),
        receipt_id uuid,
        ocr_used boolean NOT NULL DEFAULT false,
        status text NOT NULL DEFAULT 'posted' CHECK (status IN ('pending', 'posted', 'rejected', 'void')),
        submitted_by uuid NOT NULL,
        reviewed_by uuid,
        reviewed_at timestamptz,
        review_note text,
        void_reason text,
        anomaly_score double precision,
        anomaly_reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
        anomaly_status text NOT NULL DEFAULT 'none' CHECK (anomaly_status IN ('none', 'flagged', 'cleared', 'confirmed')),
        anomaly_reviewed_by uuid,
        anomaly_reviewed_at timestamptz,
        anomaly_note text,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id),
        CHECK (booking_id IS NOT NULL OR client_id IS NOT NULL OR staff_id IS NOT NULL OR party_name IS NOT NULL),
        CHECK (status <> 'void' OR void_reason IS NOT NULL),
        FOREIGN KEY (booking_id, company_id) REFERENCES bookings (id, company_id),
        FOREIGN KEY (client_id, company_id) REFERENCES clients (id, company_id),
        FOREIGN KEY (staff_id, company_id) REFERENCES staff_members (id, company_id),
        FOREIGN KEY (receipt_id, company_id) REFERENCES ledger_receipts (id, company_id),
        FOREIGN KEY (submitted_by, company_id) REFERENCES users (id, company_id),
        FOREIGN KEY (reviewed_by, company_id) REFERENCES users (id, company_id),
        FOREIGN KEY (anomaly_reviewed_by, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("ledger_entries"),
    "CREATE INDEX ledger_entries_date_idx ON ledger_entries (company_id, entry_date)",
    "CREATE INDEX ledger_entries_booking_idx ON ledger_entries (booking_id)",
    "CREATE INDEX ledger_entries_kind_idx ON ledger_entries (company_id, kind)",
    """
    CREATE TABLE ledger_history (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        entry_id uuid NOT NULL,
        actor_id uuid,
        action text NOT NULL,
        detail text,
        created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (entry_id, company_id) REFERENCES ledger_entries (id, company_id),
        FOREIGN KEY (actor_id, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("ledger_history"),
    "CREATE INDEX ledger_history_entry_idx ON ledger_history (entry_id)",
    # The audit trail is append-only for the app.
    f"REVOKE DELETE ON ledger_entries FROM {APP_ROLE}",
    f"REVOKE UPDATE, DELETE ON ledger_history FROM {APP_ROLE}",
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS ledger_history",
    "DROP TABLE IF EXISTS ledger_entries",
    "DROP TABLE IF EXISTS ledger_receipts",
    "DROP TABLE IF EXISTS finance_settings",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
