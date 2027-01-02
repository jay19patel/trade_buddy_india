"""The only code that talks to FYERS (API v3, https://fyers.in/api-docs/v3/), with `fyers_orders.py`. This
file reads and nothing else: there is no call here that places, changes or cancels an order.

One request at a time with a pause, well under FYERS' 10 a second and 200 a minute: going over the
minute's limit more than three times in a day blocks the account for the rest of it.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from ipaddress import IPv4Address
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from app.errors import BrokerError, BrokerTimeout, Unavailable

BASE = "https://api-t1.fyers.in/api/v3"
DATA = "https://api-t1.fyers.in/data"
IST = ZoneInfo("Asia/Kolkata")
PAUSE_SECONDS = 0.35
DATA_PAUSE_SECONDS = 1.3  # the free plan allows 50 a minute for prices
QUOTES = 50  # symbols a request
PAGE = 100  # FYERS' own default
MAX_PAGES = 500

TOKEN_CODES = {-8, -15, -16, -17}
LIMIT_CODES = {-429, -360}

ORDER_STATUS = {1: "cancelled", 2: "filled", 4: "transit", 5: "rejected", 6: "pending", 7: "expired"}
ORDER_TYPE = {1: "Limit", 2: "Market", 3: "SL-M", 4: "SL-L"}
SEGMENTS = {10: "shares", 11: "F&O", 12: "currency", 20: "commodity"}


class NotConnected(BrokerError):
    """No login today, or FYERS no longer accepts it."""

    status = 409


class RateLimited(BrokerError):
    status = 429


class Paused(RateLimited):
    """This app is holding back after a `RateLimited`: FYERS was not asked."""


def login_url(app_id: str, redirect: str, state: str) -> str:
    return f"{BASE}/generate-authcode?" + urlencode({"client_id": app_id, "redirect_uri": redirect, "response_type": "code", "state": state})


def _ipv4() -> httpx.HTTPTransport:
    """FYERS takes orders only from the IP registered with it, and a computer's IPv6 address changes by itself."""
    return httpx.HTTPTransport(local_address="0.0.0.0")  # noqa: S104 - an outgoing connection, nothing listens


def public_ip() -> str:
    """The address FYERS sees this app come from: what is registered there as the static IP."""
    try:
        with httpx.Client(timeout=5, transport=_ipv4()) as http:
            return str(IPv4Address(http.get("https://api.ipify.org").raise_for_status().text.strip()))
    except (httpx.HTTPError, ValueError) as exc:
        raise Unavailable(f"the IP address could not be read: {type(exc).__name__}") from exc


class Fyers:
    def __init__(self, app_id: str, token: str = "", transport: httpx.BaseTransport | None = None, pause: float = PAUSE_SECONDS) -> None:
        self._http = httpx.Client(timeout=20, transport=transport or _ipv4(), headers={"version": "3"})
        self._app_id, self._token, self._pause = app_id, token, pause

    def __enter__(self) -> Fyers:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def _send(self, method: str, path: str, base: str = BASE, **kwargs: Any) -> dict[str, Any]:
        time.sleep(self._pause)
        try:
            res = self._http.request(method, f"{base}{path}", **kwargs)
        except httpx.HTTPError as exc:
            raise BrokerTimeout(f"FYERS could not be reached: {type(exc).__name__}") from exc
        try:
            body = res.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            body = {"message": f"HTTP {res.status_code}, not in FYERS' format"}
        code, said = body.get("code"), str(body.get("message") or f"HTTP {res.status_code}")[:200]
        if res.status_code == 429 or code in LIMIT_CODES:
            raise RateLimited(f"FYERS says too many requests: {said}")
        if res.status_code == 401 or code in TOKEN_CODES:
            raise NotConnected(f"FYERS did not accept the login: {said}")
        if res.status_code >= 500 or code == 201:  # 201: made, not acknowledged
            raise BrokerTimeout(f"FYERS gave no clear answer: {said}")
        if res.status_code >= 400 or body.get("s") != "ok":
            raise BrokerError(f"FYERS refused {path}: {said}")
        return body

    def token(self, secret: str, code: str) -> str:
        """The day's access token for the code a login ended with."""
        digest = hashlib.sha256(f"{self._app_id}:{secret}".encode()).hexdigest()
        body = self._send("POST", "/validate-authcode", json={"grant_type": "authorization_code", "appIdHash": digest, "code": code})
        return str(need(body, "access_token"))

    def read(self, path: str, **params: str | int) -> dict[str, Any]:
        return self._send("GET", path, params=params, headers=self._auth)

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"{self._app_id}:{self._token}"}

    def quotes(self, symbols: list[str]) -> dict[str, dict[str, Any]]:
        """What each symbol trades at now; one FYERS does not know is left out."""
        out = {}
        for i in range(0, len(symbols), QUOTES):
            body = self._send("GET", "/quotes", DATA, params={"symbols": ",".join(symbols[i:i + QUOTES])}, headers=self._auth)
            out.update({r["n"]: r["v"] for r in need(body, "d") if r.get("s") == "ok"})
        return out

    def candles(self, symbol: str, minutes: int, since: date, until: date) -> list[list[float]]:
        """[start, open, high, low, close, volume] each, oldest first; the running one is the last. At most 100 days."""
        body = self._send("GET", "/history", DATA, headers=self._auth, params={
            "symbol": symbol, "resolution": str(minutes), "date_format": 1, "range_from": since.isoformat(), "range_to": until.isoformat(), "cont_flag": 1,
        })
        return need(body, "candles") or []

    def report(self, path: str, since: date, until: date) -> Iterator[dict[str, Any]]:
        for page in range(1, MAX_PAGES + 1):
            rows = need(self.read(path, from_date=since.isoformat(), to_date=until.isoformat(), page_no=page, page_size=PAGE), "data") or []
            yield from rows
            if len(rows) < PAGE:
                return
        raise BrokerError(f"{path} did not end after {MAX_PAGES} pages")


# -- reading its rows -----------------------------------------------------------------------------------


def need(row: dict[str, Any], *names: str) -> Any:
    """The first of `names` the row has. A field that is gone is an error, never a zero."""
    for name in names:
        if name in row:
            return row[name]
    raise BrokerError(f"FYERS changed its format: no {names[0]!r}")


def moment(value: Any) -> float:
    """A time as FYERS writes it: seconds or milliseconds since 1970, or Indian time in words."""
    if isinstance(value, int | float) and value > 0:
        return value / 1000 if value > 1e11 else float(value)
    for form in ("%d-%b-%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S"):
        try:
            return datetime.strptime(str(value), form).replace(tzinfo=IST).timestamp()
        except ValueError:
            continue
    raise BrokerError(f"FYERS changed its format: {value!r} is not a time")


def day_of(at: float) -> date:
    return datetime.fromtimestamp(at, IST).date()


def _side(value: Any) -> str:
    side = {"1": "buy", "-1": "sell", "BUY": "buy", "SELL": "sell"}.get(str(value).upper())
    if side is None:
        raise BrokerError(f"FYERS changed its format: {value!r} is not a side")
    return side


def _tag(value: Any) -> str:
    """The owner's own tag. "2:..." is one FYERS made, and "1:Untagged" is none."""
    text = str(value or "")
    return text[2:].strip()[:40] if text.startswith("1:") and text != "1:Untagged" else ""


def order(r: dict[str, Any]) -> dict[str, Any]:
    """A row of today's order book."""
    status = ORDER_STATUS.get(need(r, "status"))
    if status is None:
        raise BrokerError(f"FYERS changed its format: {r['status']!r} is not an order status")
    return {
        "id": str(need(r, "id")), "exchange_id": str(r.get("exchOrdId") or ""), "at": moment(need(r, "orderDateTime")), "symbol": need(r, "symbol"),
        "side": _side(need(r, "side")), "qty": need(r, "qty"), "filled": need(r, "filledQty"), "status": status,
        "type": ORDER_TYPE.get(need(r, "type"), ""), "product": need(r, "productType"), "limit_price": r.get("limitPrice") or None,
        "stop_price": r.get("stopPrice") or None, "price": r.get("tradedPrice") or None, "tag": _tag(r.get("orderTag")), "message": str(r.get("message") or "")[:300],
    }


def past_order(r: dict[str, Any]) -> dict[str, Any]:
    """A row of the order history, which names the same things differently."""
    text = str(need(r, "status")).lower()
    return {
        "id": str(need(r, "id_fyers")), "exchange_id": str(r.get("exchOrdId") or ""), "at": moment(need(r, "trade_date_time")), "symbol": need(r, "symbol"),
        "side": _side(need(r, "transaction_type")), "qty": need(r, "qty"), "filled": need(r, "tradedqty", "tradedQty"),
        "status": {"executed": "filled", "canceled": "cancelled"}.get(text, text), "type": str(r.get("ordertype") or ""), "product": str(need(r, "product_type")),
        "limit_price": r.get("limit_price") or None, "stop_price": None, "price": r.get("traded_price") or None, "tag": "",
        "message": str(r.get("rejection_reason") or "")[:300],
    }


def trade(r: dict[str, Any]) -> dict[str, Any]:
    """One fill, from today's trade book or from the history: the same number in both, so it is kept once."""
    at, side, symbol = moment(need(r, "orderDateTime")), _side(need(r, "side")), need(r, "symbol")
    qty, price = need(r, "tradedQty", "traded_qty"), need(r, "tradePrice", "trade_price")
    return {
        "id": f"{day_of(at)}:{symbol}:{side}:{need(r, 'tradeNumber')}", "at": at, "order_id": str(need(r, "orderNumber")), "symbol": symbol, "side": side,
        "qty": qty, "price": price, "value": need(r, "tradeValue", "trade_value") or qty * price, "segment": need(r, "segment"),
        "product": str(need(r, "productType", "product_type")), "tag": _tag(r.get("orderTag")),
    }


MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
FUTURE = re.compile(rf"^(.+?)(\d\d)({'|'.join(MONTHS)})FUT$")
MONTHLY = re.compile(rf"^(.+?)(\d\d)({'|'.join(MONTHS)})(\d+(?:\.\d+)?)(CE|PE)$")
WEEKLY = re.compile(r"^(.+?)(\d\d)([1-9OND])(\d\d)(\d+(?:\.\d+)?)(CE|PE)$")


@dataclass(frozen=True)
class Contract:
    exchange: str
    name: str  # the share, or what the contract is on
    kind: str = "share"  # share | future | call | put
    expiry: date | None = None  # a weekly option's; a monthly contract's symbol only names the month
    month: date | None = None  # its first day
    strike: float | None = None

    @property
    def label(self) -> str:
        if self.month is None:
            return self.name
        when = f"{self.expiry:%d %b %y}" if self.expiry else f"{self.month:%b %y}"
        return f"{self.name} {when}{'' if self.strike is None else f' {self.strike:g}'} {self.kind}"


def contract(symbol: str) -> Contract:
    """ "NSE:SBIN-EQ", "NSE:NIFTY26OCT25000CE", "NSE:NIFTY26O0825000PE", "MCX:GOLD26DECFUT" taken apart."""
    exchange, _, rest = symbol.partition(":")
    kinds = {"CE": "call", "PE": "put"}
    if m := FUTURE.match(rest):
        return Contract(exchange, m[1], "future", None, date(2000 + int(m[2]), MONTHS.index(m[3]) + 1, 1))
    if m := MONTHLY.match(rest):
        return Contract(exchange, m[1], kinds[m[5]], None, date(2000 + int(m[2]), MONTHS.index(m[3]) + 1, 1), float(m[4]))
    if m := WEEKLY.match(rest):
        month = "123456789OND".index(m[3]) + 1
        try:
            expiry = date(2000 + int(m[2]), month, int(m[4]))
        except ValueError as exc:
            raise BrokerError(f"cannot read the contract {symbol!r}") from exc
        return Contract(exchange, m[1], kinds[m[6]], expiry, expiry.replace(day=1), float(m[5]))
    return Contract(exchange, rest.rsplit("-", 1)[0] if "-" in rest else rest)
