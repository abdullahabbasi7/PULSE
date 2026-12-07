"""M2 + M5: item replacement prices, and charging a client for broken or lost items.

Revision ID: 0012_loss_charges
Revises: 0011_finance_bank
Create Date: 2026-12-07

* inventory_items.replacement_cost: what one piece costs to replace.
* bookings.loss_charge: the amount added to the client's bill for pieces broken or lost at
  their event. Finance -> Client balances counts it as owed, on top of the quote.
"""

from alembic import op

revision = "0012_loss_charges"
down_revision = "0011_finance_bank"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE inventory_items ADD COLUMN replacement_cost numeric(12, 2) "
               "CONSTRAINT inventory_items_replacement_cost_check CHECK (replacement_cost >= 0)")
    op.execute("ALTER TABLE bookings ADD COLUMN loss_charge numeric(14, 2) NOT NULL DEFAULT 0 "
               "CONSTRAINT bookings_loss_charge_check CHECK (loss_charge >= 0)")
    op.execute("ALTER TABLE bookings ADD COLUMN loss_charge_note text")


def downgrade() -> None:
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS loss_charge_note")
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS loss_charge")
    op.execute("ALTER TABLE inventory_items DROP COLUMN IF EXISTS replacement_cost")
