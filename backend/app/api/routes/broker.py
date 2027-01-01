"""The FYERS account: logging in to it, and what it says. Nothing here can place an order."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from kombu.exceptions import OperationalError
from pydantic import BaseModel, Field

from app import worker
from app.brokers import account, demo, fyers
from app.core.events import publish

router = APIRouter(prefix="/broker", tags=["broker"])


class Address(BaseModel):
    address: str = Field(min_length=1, max_length=8000)


@router.get("")
def overview() -> dict[str, Any]:
    error = account.refresh()
    return account.status() | {"error": error}


@router.get("/ip")
def ip() -> dict[str, str]:
    return {"ip": fyers.public_ip()}


@router.post("/login")
def login() -> dict[str, str]:
    return {"url": account.login_url()}


@router.post("/connect")
def connect(body: Address) -> dict[str, Any]:
    account.connect(body.address)
    publish("BrokerConnected", "FYERS is connected until 6:30 in the morning")
    result = overview()
    try:
        worker.celery.send_task("broker.history")
    except (OperationalError, OSError):
        result["error"] = result["error"] or "The past is not being read: Redis is not reachable"
    return result


@router.delete("/connect")
def disconnect() -> dict[str, Any]:
    account.disconnect()
    return overview()


@router.delete("/demo")
def remove_demo() -> dict[str, Any]:
    demo.clear()
    return overview()


@router.get("/orders")
def orders(
    status: Literal["", "filled", "pending", "transit", "cancelled", "rejected", "expired"] = "", page: int = 1, size: int = 20,
) -> dict[str, Any]:
    return account.orders(status, page, min(max(size, 1), 100))


@router.get("/trades")
def trades() -> dict[str, Any]:
    return account.trades()
