"""Add multi factor authentication and password recovery."""

from alembic import op
import sqlalchemy as sa

revision = "71e2a8c94d10"
down_revision = "2c97edf19b41"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mfa_factors",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("totp_secret", sa.String(256), nullable=False),
        sa.Column("credential_id", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("last_totp_step", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "auth_flows",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("challenge", sa.LargeBinary(), nullable=False),
        sa.Column("totp_secret", sa.String(256)),
        sa.Column("expires", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.create_index("ix_auth_flows_user_id", "auth_flows", ["user_id"])
    op.create_index("ix_auth_flows_expires", "auth_flows", ["expires"])
    op.create_table(
        "password_resets",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("expires", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_password_resets_expires", "password_resets", ["expires"])
    op.create_table(
        "auth_rate_limits",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("expires", sa.BigInteger(), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
    )
    op.create_index("ix_auth_rate_limits_expires", "auth_rate_limits", ["expires"])
    # Existing sessions were issued without MFA.
    op.execute("DELETE FROM auth_sessions")


def downgrade() -> None:
    op.execute("DELETE FROM auth_sessions")
    op.drop_table("auth_rate_limits")
    op.drop_table("password_resets")
    op.drop_table("auth_flows")
    op.drop_table("mfa_factors")
