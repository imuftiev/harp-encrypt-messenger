"""Store signed PDF exports and their owners."""

from alembic import op
import sqlalchemy as sa

revision = "2c97edf19b41"
down_revision = "8d21f7bc47af"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "export_documents",
        sa.Column("document_id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("message_count", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_export_documents_owner_created", "export_documents",
                    ["owner_id", "created_at", "document_id"])
    op.create_index("ix_export_documents_created", "export_documents", ["created_at", "document_id"])


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM export_documents) THEN
                RAISE EXCEPTION 'Cannot downgrade a database containing signed PDF exports';
            END IF;
        END $$;
    """)
    op.drop_table("export_documents")
