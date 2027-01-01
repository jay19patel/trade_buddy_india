"""The tables as they were before revisions were kept."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Frozen: never edit it with the models. A later change is a later revision.
OLD = sa.MetaData()

sa.Table(
    "boardmeeting", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("purpose", sa.String(), primary_key=True),
)
sa.Table(
    "brokercharge", OLD,
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("total", sa.Float(), nullable=False),
)
sa.Table(
    "brokerorder", OLD,
    sa.Column("id", sa.String(), primary_key=True),
    sa.Column("exchange_id", sa.String(), nullable=False, index=True, default=''),
    sa.Column("at", sa.Float(), nullable=False, index=True),
    sa.Column("symbol", sa.String(), nullable=False),
    sa.Column("side", sa.String(), nullable=False),
    sa.Column("qty", sa.Float(), nullable=False),
    sa.Column("filled", sa.Float(), nullable=False),
    sa.Column("status", sa.String(), nullable=False, index=True),
    sa.Column("type", sa.String(), nullable=False, default=''),
    sa.Column("product", sa.String(), nullable=False, default=''),
    sa.Column("limit_price", sa.Float(), nullable=True),
    sa.Column("stop_price", sa.Float(), nullable=True),
    sa.Column("price", sa.Float(), nullable=True),
    sa.Column("tag", sa.String(), nullable=False, default=''),
    sa.Column("message", sa.String(), nullable=False, default=''),
)
sa.Table(
    "brokertrade", OLD,
    sa.Column("id", sa.String(), primary_key=True),
    sa.Column("at", sa.Float(), nullable=False, index=True),
    sa.Column("order_id", sa.String(), nullable=False),
    sa.Column("symbol", sa.String(), nullable=False),
    sa.Column("side", sa.String(), nullable=False),
    sa.Column("qty", sa.Float(), nullable=False),
    sa.Column("price", sa.Float(), nullable=False),
    sa.Column("value", sa.Float(), nullable=False),
    sa.Column("segment", sa.Integer(), nullable=False),
    sa.Column("product", sa.String(), nullable=False, default=''),
    sa.Column("tag", sa.String(), nullable=False, default=''),
)
sa.Table(
    "cashflow", OLD,
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("who", sa.String(), primary_key=True),
    sa.Column("buy_cr", sa.Float(), nullable=False),
    sa.Column("sell_cr", sa.Float(), nullable=False),
    sa.Column("net_cr", sa.Float(), nullable=False),
)
sa.Table(
    "corporateaction", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("ex_date", sa.Date(), primary_key=True),
    sa.Column("subject", sa.String(), primary_key=True),
)
sa.Table(
    "deal", OLD,
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("kind", sa.String(), primary_key=True),
    sa.Column("idx", sa.Integer(), primary_key=True),
    sa.Column("symbol", sa.String(), nullable=False, index=True),
    sa.Column("client", sa.String(), nullable=False),
    sa.Column("side", sa.String(), nullable=False),
    sa.Column("qty", sa.Integer(), nullable=False),
    sa.Column("price", sa.Float(), nullable=False),
)
sa.Table(
    "deposit", OLD,
    sa.Column("id", sa.Integer(), primary_key=True),
    sa.Column("day", sa.Date(), nullable=False),
    sa.Column("amount", sa.Float(), nullable=False),
    sa.Column("split", sa.JSON(), nullable=True),
)
sa.Table(
    "equityday", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True, index=True),
    sa.Column("series", sa.String(), nullable=False),
    sa.Column("prev_close", sa.Float(), nullable=False),
    sa.Column("open", sa.Float(), nullable=False),
    sa.Column("high", sa.Float(), nullable=False),
    sa.Column("low", sa.Float(), nullable=False),
    sa.Column("close", sa.Float(), nullable=False),
    sa.Column("volume", sa.Integer(), nullable=False),
    sa.Column("turnover_cr", sa.Float(), nullable=False),
    sa.Column("trades", sa.Integer(), nullable=False, default=0),
    sa.Column("deliv_pct", sa.Float(), nullable=True),
    sa.Column("adj_prev_close", sa.Float(), nullable=True),
)
sa.Table(
    "etfnav", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True, index=True),
    sa.Column("nav", sa.Float(), nullable=False),
)
sa.Table(
    "eventlog", OLD,
    sa.Column("id", sa.Integer(), primary_key=True),
    sa.Column("ts", sa.Float(), nullable=False, index=True),
    sa.Column("type", sa.String(), nullable=False, index=True),
    sa.Column("level", sa.String(), nullable=False),
    sa.Column("message", sa.String(), nullable=False),
    sa.Column("data", sa.JSON(), nullable=True),
    sa.Column("read_at", sa.Float(), nullable=True),
)
sa.Table(
    "fetch", OLD,
    sa.Column("dataset", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("status", sa.String(), nullable=False),
    sa.Column("rows", sa.Integer(), nullable=False, default=0),
    sa.Column("at", sa.Float(), nullable=False),
    sa.Column("error", sa.String(), nullable=False, default=''),
)
sa.Table(
    "fnoday", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True, index=True),
    sa.Column("spot", sa.Float(), nullable=False),
    sa.Column("lot", sa.Integer(), nullable=False),
    sa.Column("fut_close", sa.Float(), nullable=True),
    sa.Column("fut_change_pct", sa.Float(), nullable=True),
    sa.Column("fut_oi", sa.Integer(), nullable=False, default=0),
    sa.Column("fut_oi_change_pct", sa.Float(), nullable=True),
    sa.Column("call_oi", sa.Integer(), nullable=False, default=0),
    sa.Column("put_oi", sa.Integer(), nullable=False, default=0),
    sa.Column("pcr", sa.Float(), nullable=True),
    sa.Column("expiry", sa.Date(), nullable=True),
    sa.Column("max_pain", sa.Float(), nullable=True),
    sa.Column("atm_iv", sa.Float(), nullable=True),
)
sa.Table(
    "holding", OLD,
    sa.Column("id", sa.Integer(), primary_key=True),
    sa.Column("bucket", sa.String(), nullable=False, index=True),
    sa.Column("kind", sa.String(), nullable=False),
    sa.Column("symbol", sa.String(), nullable=False),
    sa.Column("expiry", sa.Date(), nullable=True),
    sa.Column("strike", sa.Float(), nullable=True),
    sa.Column("side", sa.String(), nullable=False),
    sa.Column("qty", sa.Float(), nullable=False),
    sa.Column("price", sa.Float(), nullable=False),
    sa.Column("day", sa.Date(), nullable=False),
    sa.Column("stop", sa.Float(), nullable=True),
    sa.Column("target", sa.Float(), nullable=True),
    sa.Column("margin", sa.Float(), nullable=True),
    sa.Column("exit_price", sa.Float(), nullable=True),
    sa.Column("exit_day", sa.Date(), nullable=True),
    sa.Column("charges", sa.Float(), nullable=False, default=0),
)
sa.Table(
    "indexday", OLD,
    sa.Column("name", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True, index=True),
    sa.Column("open", sa.Float(), nullable=True),
    sa.Column("high", sa.Float(), nullable=True),
    sa.Column("low", sa.Float(), nullable=True),
    sa.Column("close", sa.Float(), nullable=False),
    sa.Column("change_pct", sa.Float(), nullable=True),
    sa.Column("pe", sa.Float(), nullable=True),
    sa.Column("pb", sa.Float(), nullable=True),
    sa.Column("div_yield", sa.Float(), nullable=True),
)
sa.Table(
    "indexmember", OLD,
    sa.Column("index_name", sa.String(), primary_key=True),
    sa.Column("symbol", sa.String(), primary_key=True, index=True),
)
sa.Table(
    "jobrun", OLD,
    sa.Column("id", sa.Integer(), primary_key=True),
    sa.Column("job", sa.String(), nullable=False, index=True),
    sa.Column("started_at", sa.Float(), nullable=False, index=True),
    sa.Column("ms", sa.Float(), nullable=True),
    sa.Column("result", sa.String(), nullable=False, default=''),
    sa.Column("error", sa.String(), nullable=False, default=''),
)
sa.Table(
    "kv", OLD,
    sa.Column("key", sa.String(), primary_key=True),
    sa.Column("value", sa.JSON(), nullable=True),
)
sa.Table(
    "metric", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), nullable=False),
    sa.Column("kind", sa.String(), nullable=False, index=True),
    sa.Column("name", sa.String(), nullable=False),
    sa.Column("industry", sa.String(), nullable=False, default=''),
    sa.Column("underlying", sa.String(), nullable=False, default=''),
    sa.Column("asset_class", sa.String(), nullable=False, default=''),
    sa.Column("close", sa.Float(), nullable=False),
    sa.Column("change_1d", sa.Float(), nullable=True),
    sa.Column("ret_1w", sa.Float(), nullable=True),
    sa.Column("ret_1m", sa.Float(), nullable=True),
    sa.Column("ret_3m", sa.Float(), nullable=True),
    sa.Column("ret_6m", sa.Float(), nullable=True),
    sa.Column("ret_1y", sa.Float(), nullable=True),
    sa.Column("sma20", sa.Float(), nullable=True),
    sa.Column("sma50", sa.Float(), nullable=True),
    sa.Column("sma200", sa.Float(), nullable=True),
    sa.Column("rsi", sa.Float(), nullable=True),
    sa.Column("atr_pct", sa.Float(), nullable=True),
    sa.Column("vol_1y", sa.Float(), nullable=True),
    sa.Column("max_dd", sa.Float(), nullable=True),
    sa.Column("beta", sa.Float(), nullable=True),
    sa.Column("from_high", sa.Float(), nullable=True),
    sa.Column("from_high_20d", sa.Float(), nullable=True),
    sa.Column("rs", sa.Float(), nullable=True),
    sa.Column("volume_ratio", sa.Float(), nullable=True),
    sa.Column("deliv_pct", sa.Float(), nullable=True),
    sa.Column("deliv_ratio", sa.Float(), nullable=True),
    sa.Column("turnover_cr", sa.Float(), nullable=True),
    sa.Column("pe", sa.Float(), nullable=True),
    sa.Column("pe_rel", sa.Float(), nullable=True),
    sa.Column("mcap_cr", sa.Float(), nullable=True),
    sa.Column("surveillance", sa.String(), nullable=False, default=''),
    sa.Column("fno", sa.Boolean(), nullable=False, default=False),
    sa.Column("intraday", sa.Float(), nullable=True),
    sa.Column("swing", sa.Float(), nullable=True),
    sa.Column("short_term", sa.Float(), nullable=True),
    sa.Column("long_term", sa.Float(), nullable=True),
)
sa.Table(
    "participantday", OLD,
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("who", sa.String(), primary_key=True),
    sa.Column("fut_index_long", sa.Integer(), nullable=False),
    sa.Column("fut_index_short", sa.Integer(), nullable=False),
    sa.Column("fut_stock_long", sa.Integer(), nullable=False),
    sa.Column("fut_stock_short", sa.Integer(), nullable=False),
    sa.Column("call_index_long", sa.Integer(), nullable=False),
    sa.Column("call_index_short", sa.Integer(), nullable=False),
    sa.Column("put_index_long", sa.Integer(), nullable=False),
    sa.Column("put_index_short", sa.Integer(), nullable=False),
)
sa.Table(
    "preopen", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True, index=True),
    sa.Column("price", sa.Float(), nullable=False),
    sa.Column("change_pct", sa.Float(), nullable=False),
    sa.Column("qty", sa.Integer(), nullable=False),
    sa.Column("turnover_cr", sa.Float(), nullable=False),
)
sa.Table(
    "security", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("name", sa.String(), nullable=False, default=''),
    sa.Column("kind", sa.String(), nullable=False, default='stock'),
    sa.Column("isin", sa.String(), nullable=False, default=''),
    sa.Column("industry", sa.String(), nullable=False, default=''),
    sa.Column("underlying", sa.String(), nullable=False, default=''),
    sa.Column("asset_class", sa.String(), nullable=False, default=''),
    sa.Column("pe", sa.Float(), nullable=True),
    sa.Column("mcap_cr", sa.Float(), nullable=True),
    sa.Column("surveillance", sa.String(), nullable=False, default=''),
    sa.Column("fno_ban", sa.Boolean(), nullable=False, default=False),
)
sa.Table(
    "shortsale", OLD,
    sa.Column("symbol", sa.String(), primary_key=True),
    sa.Column("day", sa.Date(), primary_key=True),
    sa.Column("qty", sa.Integer(), nullable=False),
)


def upgrade() -> None:
    """A new database gets every table; one from before revisions gets the tables and columns it lacks."""
    conn = op.get_bind()
    OLD.create_all(conn)
    have = sa.inspect(conn)
    for table in OLD.sorted_tables:
        names = {c["name"] for c in have.get_columns(table.name)}
        for column in table.columns:
            if column.name not in names:
                value = column.default.arg if column.default is not None else None
                literal = None if value is None else sa.text(repr(int(value) if isinstance(value, bool) else value))
                op.add_column(table.name, sa.Column(column.name, column.type, server_default=literal))


def downgrade() -> None:
    raise NotImplementedError("there is nothing before this")
