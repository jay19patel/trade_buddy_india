"""The PDF reports: the list, each file, and sending one by email. The worker makes them."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from fastapi.responses import Response

from app import reports

router = APIRouter(prefix="/reports", tags=["reports"])
Kind = Literal["daily", "weekly"]


@router.get("")
def listing() -> dict[str, Any]:
    return reports.listing()


@router.get("/{kind}/{day}.pdf")
def pdf(kind: Kind, day: date) -> Response:
    r = reports.get(kind, day)
    return Response(r.pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{reports.name(r)}"', "Cache-Control": "no-store"})


@router.post("/{kind}/{day}/email")
def email(kind: Kind, day: date) -> dict[str, Any]:
    reports.mail(kind, day)
    return reports.listing()
