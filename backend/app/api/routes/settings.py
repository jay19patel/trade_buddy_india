"""Runtime settings. Secrets are masked on the way out and blank means "keep" on the way in."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app import settings
from app.core.events import publish
from app.notify import notifier

router = APIRouter(prefix="/settings", tags=["settings"])


class Update(BaseModel):
    changes: dict[str, Any]


def _limits() -> dict[str, dict[str, Any]]:
    """Each numeric field's bounds, so the form validates with the same numbers the server does."""
    props = settings.Settings.model_json_schema()["properties"]
    return {
        name: {k: p[k] for k in ("minimum", "maximum") if k in p}
        for name, p in props.items() if "minimum" in p or "maximum" in p
    }


@router.get("")
def get_settings() -> dict[str, Any]:
    return {"values": settings.load().public(), "limits": _limits()}


@router.patch("")
def update(body: Update) -> dict[str, Any]:
    old = settings.load()
    new = settings.apply_changes(old, body.changes)
    if changed := settings.changed_fields(old, new):
        settings.save(new)
        # Field names only: a value may be a secret.
        publish("SettingsChanged", f"settings changed: {', '.join(changed)}", fields=changed)
    return get_settings()


@router.post("/notify/test")
def test_notify() -> dict[str, Any]:
    results = notifier.send(settings.load(), "Test", "Notifications from TradeBuddy are working.")
    return {"results": results, "note": "" if results else "no channel is enabled and complete"}
