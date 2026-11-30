from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class ActivityEntry:
    """A single audit-trail entry for a ControlMap entity."""

    audit_action_type: str
    createdate: str
    actiondetails: str
    username: str
    attribute_name: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
