"""Minor changes Message columns

Revision ID: 16c7a224891f
Revises: 8320a48ac647
Create Date: 2026-11-23 10:05:55.037841

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '16c7a224891f'
down_revision: Union[str, Sequence[str], None] = '8320a48ac647'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("messages", "time_sent", new_column_name="created_at")
    op.alter_column("messages", "encrypt_type", type_=sa.String(11))


def downgrade() -> None:
    op.alter_column("messages", "encrypt_type", type_=sa.String())
    op.alter_column("messages", "created_at", new_column_name="time_sent")
