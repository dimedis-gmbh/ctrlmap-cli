from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List

from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.exceptions import ApiError


@dataclass(frozen=True)
class SessionInfo:
    organization_name: str
    tenant_id: str

    def lines(self) -> List[str]:
        return [
            "status: connected",
            f"organizationName: {self.organization_name or '-'}",
            f"tenantId: {self.tenant_id or '-'}",
        ]


def _text(value: Any) -> str:
    return "" if value is None or isinstance(value, (dict, list)) else str(value).strip()


def fetch_session(client: CtrlMapClient) -> SessionInfo:
    """Test the connection; ControlMap returns organization settings as the first list entry."""
    settings = client.get_settings()
    if isinstance(settings, list):
        settings = settings[0] if settings else None
    if not isinstance(settings, dict):
        raise ApiError("Unexpected settings response from ControlMap. Check the API URL.")
    return SessionInfo(_text(settings.get("organizationName")), _text(settings.get("tenantId")))
