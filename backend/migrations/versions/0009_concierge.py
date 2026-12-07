"""M4 WhatsApp concierge: settings, knowledge base with pgvector, conversations and messages.

Revision ID: 0009_concierge
Revises: 0008_user_profiles
Create Date: 2026-12-07

M4, M5 and M6 were built in parallel, so each of their migrations revises 0008 and the app runs
`alembic upgrade heads`.

* concierge_settings: one row per company (WhatsApp number, tokens, switches).
* kb_entries / kb_passages: the company's menus, packages and terms, split into passages with a
  1,024-dimension pgvector embedding for similarity search.
* conversations / conversation_messages: one conversation per client number, every message with
  its AI annotations (language, intent, passages used).

All five are tenant tables (TENANT TABLE PATTERN from 0001). The public webhook has no signed-in
user, so `concierge_find_webhook()` (SECURITY DEFINER) returns the one company whose secret webhook
key matches, and only if that company is approved; the webhook then sets that company for its
transaction as every other request does.
"""

from alembic import op

revision = "0009_concierge"
down_revision = "0008_user_profiles"
branch_labels = None
depends_on = None

APP_ROLE = "pulse_app"
DIMENSIONS = 1024


def tenant(table: str) -> list[str]:
    return [
        f"CREATE INDEX {table}_company_id_idx ON {table} (company_id)",
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"""CREATE POLICY company_isolation ON {table}
            USING (company_id = app_current_company())
            WITH CHECK (company_id = app_current_company())""",
    ]


UPGRADE = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    """
    CREATE TABLE concierge_settings (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL UNIQUE REFERENCES companies(id) ON DELETE CASCADE,
        enabled boolean NOT NULL DEFAULT true,
        auto_reply boolean NOT NULL DEFAULT true,
        webhook_key text NOT NULL UNIQUE,
        verify_token text NOT NULL,
        phone_number_id text,
        display_phone text,
        access_token text,
        app_secret text,
        welcome_note text,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    *tenant("concierge_settings"),
    "CREATE UNIQUE INDEX concierge_settings_phone_unique ON concierge_settings (phone_number_id) WHERE phone_number_id IS NOT NULL",
    """
    CREATE TABLE kb_entries (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        kind text NOT NULL CHECK (kind IN ('menu', 'package', 'terms', 'faq', 'other')),
        title text NOT NULL CHECK (length(trim(title)) > 0),
        body text NOT NULL CHECK (length(trim(body)) > 0),
        is_active boolean NOT NULL DEFAULT true,
        created_by uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id),
        FOREIGN KEY (created_by, company_id) REFERENCES users (id, company_id)
    )
    """,
    *tenant("kb_entries"),
    f"""
    CREATE TABLE kb_passages (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        entry_id uuid NOT NULL,
        position integer NOT NULL,
        text text NOT NULL,
        embedding vector({DIMENSIONS}) NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (entry_id, company_id) REFERENCES kb_entries (id, company_id) ON DELETE CASCADE
    )
    """,
    *tenant("kb_passages"),
    "CREATE INDEX kb_passages_entry_idx ON kb_passages (entry_id)",
    "CREATE INDEX kb_passages_embedding_idx ON kb_passages USING hnsw (embedding vector_cosine_ops)",
    """
    CREATE TABLE conversations (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        channel text NOT NULL DEFAULT 'whatsapp' CHECK (channel IN ('whatsapp', 'simulator')),
        client_phone text NOT NULL,
        client_name text,
        client_id uuid,
        status text NOT NULL DEFAULT 'bot' CHECK (status IN ('bot', 'waiting', 'staff', 'closed')),
        handoff_reason text,
        assigned_to uuid,
        language text CHECK (language IN ('en', 'ur', 'roman_ur')),
        details jsonb NOT NULL DEFAULT '{}'::jsonb,
        opted_out boolean NOT NULL DEFAULT false,
        unread integer NOT NULL DEFAULT 0,
        booking_id uuid,
        last_message_at timestamptz NOT NULL DEFAULT now(),
        last_client_message_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (id, company_id),
        UNIQUE (company_id, channel, client_phone),
        FOREIGN KEY (client_id, company_id) REFERENCES clients (id, company_id) ON DELETE SET NULL (client_id),
        FOREIGN KEY (assigned_to, company_id) REFERENCES users (id, company_id) ON DELETE SET NULL (assigned_to),
        FOREIGN KEY (booking_id, company_id) REFERENCES bookings (id, company_id) ON DELETE SET NULL (booking_id)
    )
    """,
    *tenant("conversations"),
    "CREATE INDEX conversations_recent_idx ON conversations (company_id, last_message_at DESC)",
    """
    CREATE TABLE conversation_messages (
        id uuid PRIMARY KEY,
        company_id uuid NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
        conversation_id uuid NOT NULL,
        direction text NOT NULL CHECK (direction IN ('in', 'out')),
        sender text NOT NULL CHECK (sender IN ('client', 'assistant', 'staff')),
        staff_id uuid,
        text text NOT NULL,
        language text,
        intent text,
        intent_confidence real,
        analysis jsonb,
        wa_message_id text,
        delivery text NOT NULL DEFAULT 'received'
            CHECK (delivery IN ('received', 'sent', 'failed', 'simulated', 'not_sent')),
        delivery_error text,
        created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (conversation_id, company_id) REFERENCES conversations (id, company_id) ON DELETE CASCADE,
        FOREIGN KEY (staff_id, company_id) REFERENCES users (id, company_id) ON DELETE SET NULL (staff_id)
    )
    """,
    *tenant("conversation_messages"),
    "CREATE INDEX conversation_messages_conv_idx ON conversation_messages (conversation_id, created_at)",
    "CREATE UNIQUE INDEX conversation_messages_wa_unique ON conversation_messages (company_id, wa_message_id) WHERE wa_message_id IS NOT NULL",
    """
    CREATE FUNCTION concierge_find_webhook(p_key text)
    RETURNS TABLE (company_id uuid, verify_token text, app_secret text, phone_number_id text,
                   enabled boolean, auto_reply boolean)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
        SELECT s.company_id, s.verify_token, s.app_secret, s.phone_number_id, s.enabled, s.auto_reply
        FROM concierge_settings s
        JOIN companies c ON c.id = s.company_id
        WHERE s.webhook_key = p_key AND c.status = 'active'
    $$
    """,
    "REVOKE ALL ON FUNCTION concierge_find_webhook(text) FROM PUBLIC",
    f"GRANT EXECUTE ON FUNCTION concierge_find_webhook(text) TO {APP_ROLE}",
    f"GRANT SELECT, INSERT, UPDATE, DELETE ON concierge_settings, kb_entries, kb_passages, conversations, conversation_messages TO {APP_ROLE}",
]

DOWNGRADE = [
    "DROP FUNCTION IF EXISTS concierge_find_webhook(text)",
    "DROP TABLE IF EXISTS conversation_messages",
    "DROP TABLE IF EXISTS conversations",
    "DROP TABLE IF EXISTS kb_passages",
    "DROP TABLE IF EXISTS kb_entries",
    "DROP TABLE IF EXISTS concierge_settings",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
