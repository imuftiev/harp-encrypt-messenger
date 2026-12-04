"""Add encrypted message envelopes without modifying legacy messages."""

import sqlalchemy as sa
from alembic import op

revision = "8d21f7bc47af"
down_revision = "57f92d2e099b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("ciphertext", sa.Text()))
    op.add_column("messages", sa.Column("crypto_key_id", sa.String(64)))
    op.alter_column("messages", "message", existing_type=sa.String(255), nullable=True)
    op.execute("ALTER TABLE messages DROP CONSTRAINT IF EXISTS encrypt_type")
    op.create_check_constraint(
        "encrypt_type", "messages", "encrypt_type IN ('PLAIN', 'RSA_ENCRYPT', 'STREEBOG', 'KUZNYECHIK')",
    )
    op.create_check_constraint(
        "ck_messages_payload", "messages",
        "(message IS NOT NULL AND ciphertext IS NULL AND crypto_key_id IS NULL) OR "
        "(message IS NULL AND ciphertext IS NOT NULL AND crypto_key_id IS NOT NULL AND client_message_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM messages WHERE ciphertext IS NOT NULL) THEN
                RAISE EXCEPTION 'Cannot downgrade a database containing encrypted messages';
            END IF;
        END $$;
    """)
    op.drop_constraint("ck_messages_payload", "messages", type_="check")
    op.drop_constraint("encrypt_type", "messages", type_="check")
    op.alter_column("messages", "message", existing_type=sa.String(255), nullable=False)
    op.drop_column("messages", "crypto_key_id")
    op.drop_column("messages", "ciphertext")
