"""M5: bank or wallet name and bank charges on ledger entries.

Revision ID: 0011_finance_bank
Revises: 0010_finance
Create Date: 2026-12-07

For bank transfers and wallet payments the ledger keeps which bank or wallet the company's
side used (e.g. Meezan Bank, NayaPay) and any fee the bank charged.
"""

from alembic import op

revision = "0011_finance_bank"
down_revision = "0010_finance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ledger_entries ADD COLUMN bank_name text")
    op.execute("ALTER TABLE ledger_entries ADD COLUMN bank_charges numeric(16, 3) "
               "CONSTRAINT ledger_entries_bank_charges_check CHECK (bank_charges >= 0)")


def downgrade() -> None:
    op.execute("ALTER TABLE ledger_entries DROP COLUMN IF EXISTS bank_charges")
    op.execute("ALTER TABLE ledger_entries DROP COLUMN IF EXISTS bank_name")
