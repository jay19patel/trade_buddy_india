"""The trading calendar, with NSE's holidays of 2027 (circular NSE/CMTR/78111 of 22 December 2026)."""

from __future__ import annotations

from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Weekdays only. Later years come with NSE's own list, which is read every day.
HOLIDAYS = [
    (date(2027, 1, 26), "Republic Day", "closed"), (date(2027, 3, 10), "Id-Ul-Fitr (Ramadan Eid)", "closed"), (date(2027, 3, 22), "Holi", "closed"),
    (date(2027, 3, 26), "Good Friday", "closed"), (date(2027, 4, 14), "Dr. Baba Saheb Ambedkar Jayanti", "closed"),
    (date(2027, 4, 15), "Shri Ram Navami", "closed"), (date(2027, 4, 19), "Shri Mahavir Jayanti", "closed"), (date(2027, 5, 17), "Bakri Id", "closed"),
    (date(2027, 6, 16), "Muharram", "closed"), (date(2027, 10, 29), "Diwali Laxmi Pujan", "special"),
]


def upgrade() -> None:
    table = op.create_table(
        "calendarday",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("opens", sa.String(), nullable=True),
        sa.Column("closes", sa.String(), nullable=True),
        sa.Column("nse", sa.Boolean(), nullable=False),
        sa.Column("by_hand", sa.Boolean(), nullable=False),
    )
    op.bulk_insert(table, [{"day": d, "name": n, "kind": k, "nse": True, "by_hand": False} for d, n, k in HOLIDAYS])


def downgrade() -> None:
    op.drop_table("calendarday")
