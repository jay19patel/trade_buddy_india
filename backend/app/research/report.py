"""The evening message: the day in a few lines and what each screen puts first."""

from __future__ import annotations

from app.research import views
from app.research.screens import SCREENS


def build() -> str:
    m = views.market()
    b = m["breadth"]
    lines = [f"NSE, {m['day']:%d %b %Y}", ""]
    lines += [f"{i['name']}: {i['close']:,.2f} ({i['change_pct'] or 0:+.2f}%)" for i in m["indices"]]
    lines += ["", f"{b['advances']} up, {b['declines']} down; {b['above_200d_pct']}% above their 200-day average"]
    if m["cash_flows"]:
        latest = m["cash_flows"][0]["day"]
        lines.append(f"Cash on {latest:%d %b}: " + ", ".join(f"{f['who']} {f['net_cr']:+,.0f} cr" for f in m["cash_flows"] if f["day"] == latest))
    lines.append("")
    for s in SCREENS:
        lines.append(f"{s.label}: " + (", ".join(r["symbol"] for r in views.stocks(screen=s.name, size=5)["rows"]) or "nothing passed"))
    return "\n".join([*lines, "", "Screens to research from, not advice. None is backtested yet."])
