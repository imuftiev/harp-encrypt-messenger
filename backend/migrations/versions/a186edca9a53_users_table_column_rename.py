"""users table column rename

Revision ID: a186edca9a53
Revises: d631e4471acf
Create Date: 2026-11-19 13:29:39.106372

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a186edca9a53'
down_revision: Union[str, Sequence[str], None] = 'd631e4471acf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("users", "password", new_column_name="password_hash")


def downgrade() -> None:
    op.alter_column("users", "password_hash", new_column_name="password")
