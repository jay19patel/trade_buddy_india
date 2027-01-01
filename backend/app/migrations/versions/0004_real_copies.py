"""a real trade names the paper trade it copies"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tradeplan", sa.Column("paper_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("tradeplan", "paper_id")
