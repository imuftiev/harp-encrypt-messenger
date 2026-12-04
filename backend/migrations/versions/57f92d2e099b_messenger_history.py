"""Add sessions, receipts and ordered conversation indexes."""

from alembic import op
import sqlalchemy as sa

revision = "57f92d2e099b"
down_revision = "16c7a224891f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_sessions",
        sa.Column("session_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_auth_sessions_user_expires", "auth_sessions", ["user_id", "expires_at"])
    op.add_column("messages", sa.Column("client_message_id", sa.Uuid()))
    op.add_column("messages", sa.Column("delivered_at", sa.DateTime()))
    op.add_column("messages", sa.Column("read_at", sa.DateTime()))
    op.create_unique_constraint("uq_messages_sender_client_id", "messages", ["sender_id", "client_message_id"])
    op.create_index(
        "ix_messages_sender_receiver_created", "messages",
        ["sender_id", "receiver_id", "created_at", "message_id"],
    )
    op.create_index("ix_messages_receiver_created", "messages", ["receiver_id", "created_at", "message_id"])


def downgrade() -> None:
    op.drop_index("ix_messages_receiver_created", table_name="messages")
    op.drop_index("ix_messages_sender_receiver_created", table_name="messages")
    op.drop_constraint("uq_messages_sender_client_id", "messages", type_="unique")
    op.drop_column("messages", "read_at")
    op.drop_column("messages", "delivered_at")
    op.drop_column("messages", "client_message_id")
    op.drop_table("auth_sessions")
