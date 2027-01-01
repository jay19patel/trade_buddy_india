"""The reports as PDFs, kept in the database: the day's, made with the evening's data, and the week's review."""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace
from sqlmodel import col, select

from app import journal, news, plans, settings, watch
from app.core.db import kv_get, session
from app.core.events import publish
from app.core.models import Report, TradePlan
from app.errors import NotFound, Unavailable
from app.market.calendar import IST
from app.notify import notifier
from app.notify.notifier import NotifyError
from app.research import views

FOOT = "Ye rules par bani research hai, salah nahi. Loss ho sakta hai."
PLAIN = str.maketrans({"₹": "Rs ", "–": "-", "—": "-", "−": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "•": "-"})
BLUE, GREY = (0, 92, 200), (110, 110, 115)


def _clean(v: Any) -> str:
    """The PDF's built-in fonts know Latin letters only, and no rupee sign."""
    return str(v).translate(PLAIN).encode("latin-1", "replace").decode("latin-1")


class Page(FPDF):
    def __init__(self, title: str, under: str) -> None:
        super().__init__()
        self.set_auto_page_break(True, 16)
        self.set_title(_clean(title))
        self.add_page()
        self._line(f"TradeBuddy - {title}", 17, "B")
        self._line(under, 9, color=GREY)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("helvetica", size=7.5)
        self.set_text_color(*GREY)
        self.cell(0, 5, f"{FOOT}   Page {self.page_no()}", align="C")

    def _line(self, text: str, size: float = 9.5, style: str = "", color: tuple[int, int, int] = (0, 0, 0), link: str = "") -> None:
        self.set_font("helvetica", style, size)
        self.set_text_color(*color)
        self.multi_cell(0, size * 0.5, _clean(text), new_x="LMARGIN", new_y="NEXT", link=link, align="L")
        self.ln(1)

    def head(self, text: str) -> None:
        if self.will_page_break(25):  # not alone at the foot of a page
            self.add_page()
        self.ln(3)
        self._line(text, 12, "B", BLUE)

    def lines(self, rows: Sequence[str]) -> None:
        for r in rows:
            self._line(f"- {r}")

    def grid(self, heads: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[int], left: int = 1) -> None:
        """A table: the first `left` columns are words, the rest numbers."""
        self.set_font("helvetica", size=8.5)
        self.set_text_color(0, 0, 0)
        with self.table(col_widths=tuple(widths), text_align=tuple("LEFT" if i < left else "RIGHT" for i in range(len(heads))), line_height=5, borders_layout="HORIZONTAL_LINES",
                        headings_style=FontFace(emphasis="BOLD", fill_color=(236, 240, 248))) as t:
            for r in (heads, *rows):
                row = t.row()
                for v in r:
                    row.cell(_clean(v))
        self.ln(2)


def _n(v: float | None, form: str = ",.2f") -> str:
    return "-" if v is None else format(v, form)


def _news(doc: Page, since: float) -> None:
    own = news.find(since, news.mine(), 1, limit=12)
    doc.head("Meri companies ki news")
    if not own:
        doc._line("Tumhari watchlist, plan aur holdings ki kisi company ki koi khaas news nahi.")
    for n in own:
        doc._line(f"{n.symbol}: {n.subject} ({datetime.fromtimestamp(n.at, IST):%d %b %H:%M})", 9.5, "B", link=n.url)
        doc._line(n.text[:350] + ("..." if len(n.text) > 350 else ""), 8.5)


def daily(day: date) -> str:
    """The day: the market, the sectors, tomorrow's plan, the watchlist and the news."""
    m, about = views.market(), kv_get("ideas") or {}
    if m["day"] != day:
        raise RuntimeError(f"the research is of {m['day']}, not of {day}")
    b = m["breadth"]
    doc = Page("Aaj Ka Report", f"NSE data: {day:%a %d %b %Y}")
    doc.head("Market")
    if about.get("day") == day.isoformat():
        doc._line(f"Mood: {about['mood']['mood'].upper()}. {about['mood']['advice']}", 10.5, "B")
        doc.lines([p["text"] for p in about["mood"]["parts"]])
    doc.grid(["Index", "Close", "1 din %", "1 mahina %"], [[i["name"], _n(i["close"]), _n(i["change_pct"], "+.2f"), _n(i["ret_1m"], "+.2f")] for i in m["indices"]], [40, 20, 20, 20])
    doc._line(f"{b['advances']} stocks badhe, {b['declines']} gire. {_n(b['above_200d_pct'], '.0f')}% apne 200 DMA ke upar.")
    top = sorted((s for s in views.sectors()["rows"] if s["score"] is not None), key=lambda s: -s["score"])[:5]
    if top:
        doc.head("Top sectors")
        doc.grid(["Sector", "Haal", "Score", "1 mahina %"], [[s["name"], s["phase"] or "-", _n(s["score"], ".0f"), _n(s["ret_1m"], "+.1f")] for s in top], [40, 24, 16, 20], 2)
    if about.get("day") == day.isoformat():
        for_day = date.fromisoformat(about["for_day"])
        rows = plans._views(TradePlan.day == for_day, TradePlan.status != "CANCELLED", col(TradePlan.paper_id).is_(None))
        doc.head(f"Trade plan: {for_day:%a %d %b}")
        if rows:
            doc.grid(["Stock", "Status", "Max entry", "Stop", "Target", "Qty", "Risk Rs", "Expected Rs"], [
                [p["symbol"], p["status"], _n(p["high"]), _n(p["stop"]), _n(p["target"]), p["qty"], _n(p["risk_rupees"], ",.0f"), "not proven" if p["expected"] is None else _n(p["expected"], "+,.0f")]
                for p in rows], [22, 18, 14, 14, 14, 9, 12, 16], 2)
            doc._line("Jo plan APPROVED nahi hai wo nahi chalega.")
        else:
            doc._line("Koi trade plan nahi hai.")
    if watched := watch.rows():
        doc.head("Watchlist")
        doc.grid(["Stock", "Close", "1 din %", "1 mahina %", "RSI", "Alert upar", "Alert neeche"], [
            [w["symbol"], _n(w["close"]), _n(w["change_1d"], "+.2f"), _n(w["ret_1m"], "+.1f"), _n(w["rsi"], ".0f"), _n(w["above"]), _n(w["below"])] for w in watched], [24, 15, 12, 14, 9, 14, 14])
    _news(doc, datetime.combine(day, datetime.min.time(), IST).timestamp())
    return _keep("daily", day, f"Aaj Ka Report, {day:%d %b %Y}", doc)


def weekly(day: date) -> str:
    """The week this day is in: what the trades made, which rules earned it, and the mistakes."""
    r = journal.review(day)
    doc = Page("Weekly Review", f"{r['week']:%d %b} - {r['until']:%d %b %Y}")
    for kind, title in (("paper", "Paper trades"), ("real", "Real money")):
        k = r[kind]
        if kind == "real" and not k["rules"]:
            continue
        doc.head(title)
        doc._line(f"Net P&L: Rs {k['pnl']:+,.0f} charges ke baad. {sum(s['won'] for s in k['strategies'])} / {k['trades']} jeete. Average {_n(k['avg_r'], '+.2f')} R.", 10.5, "B")
        doc.lines(k["lessons"])
        if k["rows"]:
            doc.grid(["Stock", "Kyun band hua", "Galti", "Entry", "Exit", "P&L Rs", "R"], [
                [p["symbol"], p["reason"].partition(":")[0], journal.LABELS.get(p["mistake"], "-"), _n(p["entry_price"]), _n(p["exit_price"]), _n(p["pnl"], "+,.0f"), _n(p["r"], "+.2f")]
                for p in k["rows"]], [20, 22, 26, 14, 14, 14, 9], 3)
            doc.lines([f"{p['symbol']}: {p['note']}" for p in k["rows"] if p["note"]])
        if k["rules"]:
            doc._line("Kaunsa rule kaam kar raha hai (ab tak ke saare trades)", 10.5, "B")
            doc.grid(["Rule", "Nateeja", "Trades", "Jeete", "P&L Rs", "Avg R", "Backtest win %"], [
                [x["label"], {"few": "trades kam hain", "works": "profit me", "loses": "loss me"}[x["verdict"]], x["trades"], x["won"], _n(x["pnl"], "+,.0f"), _n(x["avg_r"], "+.2f"), _n(x["backtest_win_rate"], ".0f")]
                for x in k["rules"]], [30, 22, 11, 11, 15, 11, 18], 2)
    if r["missed"]:
        doc._line("Jo plans trade nahi bane: " + ", ".join(f"{n} {status}" for status, n in r["missed"].items()) + ".")
    return _keep("weekly", r["week"], f"Weekly Review, {r['week']:%d %b} - {r['until']:%d %b %Y}", doc)


def _keep(kind: str, day: date, title: str, doc: Page) -> str:
    with session() as s:
        s.merge(Report(kind=kind, day=day, title=title, made_at=time.time(), pdf=bytes(doc.output())))
        s.commit()
    publish("ReportReady", f"PDF ready: {title}")
    return f"{title}: {doc.page_no()} pages"


def listing() -> dict[str, Any]:
    """Every report, newest first, without the files themselves."""
    columns = (Report.kind, Report.day, Report.title, Report.made_at, Report.mailed_at, Report.mailed_to)
    with session() as s:
        found = s.exec(select(*columns).order_by(col(Report.day).desc(), col(Report.made_at).desc())).all()  # type: ignore[call-overload]
    s_ = settings.load()
    return {"rows": [dict(r._mapping) for r in found], "to": s_.email_recipients if s_.email_smtp_host else []}


def get(kind: str, day: date) -> Report:
    with session() as s:
        r = s.get(Report, (kind, day))
    if r is None:
        raise NotFound("no such report")
    return r


def name(r: Report) -> str:
    return f"tradebuddy-{r.kind}-{r.day}.pdf"


def mail(kind: str, day: date) -> None:
    r, s_ = get(kind, day), settings.load()
    try:
        notifier.email_pdf(s_, r.title, f"{r.title}\n\nPDF attached hai.\n{FOOT}", name(r), r.pdf)
    except NotifyError as exc:
        raise Unavailable(str(exc)) from exc
    with session() as s:
        if row := s.get(Report, (kind, day)):
            row.mailed_at, row.mailed_to = time.time(), ", ".join(s_.email_recipients)
            s.add(row)
            s.commit()
