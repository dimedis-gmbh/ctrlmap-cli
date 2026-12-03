from __future__ import annotations

from typing import Any, Dict, List, Optional


def find_by_code(
    items: List[Dict[str, Any]], code: str, code_key: str,
) -> Optional[Dict[str, Any]]:
    """Find an item in an API list by its code field."""
    return next((item for item in items if item.get(code_key) == code), None)
