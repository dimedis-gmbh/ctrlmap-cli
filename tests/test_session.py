from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from ctrlmap_cli.exceptions import ApiError
from ctrlmap_cli.session import SessionInfo, fetch_session


def client_returning(settings: Any) -> MagicMock:
    client = MagicMock()
    client.get_settings.return_value = settings
    return client


@pytest.mark.parametrize("settings", [
    [{"organizationName": " Example Org ", "tenantId": "example", "logo": "ignored"}, {"organizationName": "Other"}],
    {"organizationName": "Example Org", "tenantId": "example"},
])
def test_fetch_session(settings: Any) -> None:
    assert fetch_session(client_returning(settings)) == SessionInfo("Example Org", "example")


@pytest.mark.parametrize("settings", [[{}], [{"organizationName": None, "tenantId": {"nested": 1}}]])
def test_missing_values_are_shown_as_dash(settings: Any) -> None:
    assert fetch_session(client_returning(settings)).lines() == [
        "status: connected", "organizationName: -", "tenantId: -",
    ]


def test_numeric_tenant_id() -> None:
    assert fetch_session(client_returning([{"tenantId": 42}])).tenant_id == "42"


@pytest.mark.parametrize("settings", [[], None, "ok", [None], True])
def test_unexpected_settings(settings: Any) -> None:
    with pytest.raises(ApiError, match="Unexpected settings response"):
        fetch_session(client_returning(settings))
