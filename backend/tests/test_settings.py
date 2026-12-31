from __future__ import annotations

import pytest

from app.errors import SettingsError
from app.settings import Settings, apply_changes, from_stored


def test_secrets_are_masked_and_blank_keeps_them() -> None:
    s = apply_changes(Settings(), {"email_smtp_pass": "shh"})
    assert s.public()["email_smtp_pass"] == "set" and "shh" not in str(s.public())
    assert apply_changes(s, {"email_smtp_pass": ""}).email_smtp_pass == "shh"


def test_invalid_changes_are_refused_with_the_field_named() -> None:
    with pytest.raises(SettingsError, match="email_smtp_port"):
        apply_changes(Settings(), {"email_smtp_port": 0})
    with pytest.raises(SettingsError, match="email_to"):
        apply_changes(Settings(), {"email_to": "nobody"})
    with pytest.raises(SettingsError, match="unknown"):
        apply_changes(Settings(), {"nope": 1})


def test_a_stored_value_that_no_longer_validates_loses_only_itself() -> None:
    s = from_stored({"email_smtp_port": -1, "email_to": "a@b.in", "notify_telegram": True, "delta_active": True})
    assert s.email_smtp_port == 587 and s.email_to == "a@b.in"
