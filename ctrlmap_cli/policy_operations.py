from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Dict
from urllib.parse import unquote

from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.exceptions import (
    ApiError, AuthenticationError, CtrlMapError, ItemNotFoundError, RequestRejectedError,
)
from ctrlmap_cli.lookup import find_by_code


def integer(value: Any, label: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ApiError(f"Invalid or missing {label} in API response.")
    if isinstance(value, str) and not value.isascii():
        raise ApiError(f"Invalid {label} in API response.")
    try:
        result = int(value)
    except ValueError as exc:
        raise ApiError(f"Invalid {label} in API response.") from exc
    if result < minimum:
        raise ApiError(f"Invalid {label} in API response.")
    return result


def flag(detail: Dict[str, Any], camel: str, snake: str) -> bool:
    values = [detail[key] for key in (camel, snake) if key in detail]
    parsed = []
    for value in values:
        if isinstance(value, str):
            value = value.lower().strip()
        if value is True or type(value) is int and value == 1 or value in ("true", "1"):
            parsed.append(True)
        elif value is False or type(value) is int and value == 0 or value in ("false", "0"):
            parsed.append(False)
        else:
            raise ApiError(f"Cannot establish policy state: invalid {camel}.")
    if not parsed or len(set(parsed)) != 1:
        raise ApiError(f"Cannot establish policy state: missing or conflicting {camel}.")
    return parsed[0]


def require_draft(detail: Dict[str, Any]) -> None:
    if not flag(detail, "isCurrent", "is_current") or flag(detail, "isPublished", "is_published"):
        raise ApiError("Policy is not an editable current draft. Create or select a current unpublished version.")
    status = detail.get("status")
    status = status if isinstance(status, dict) else {}
    ids = [status.get("id"), detail.get("statusId"), detail.get("statusid")]
    raw_names = [status.get("name"), detail.get("statusName")]
    names = [value.strip().lower() for value in raw_names if isinstance(value, str) and value.strip()]
    ids = [value for value in ids if value is not None]
    if any(str(value) == "4" for value in ids) or "approved" in names:
        raise ApiError("Policy is approved. Create a new version before updating section text.")
    known = {"draft": 1, "in progress": 2, "in review": 3, "ready for approval": 5}
    numeric_ids = [integer(value, "status ID", 1) for value in ids]
    signals = numeric_ids + [known.get(name, -1) for name in names]
    if not signals or any(value not in known.values() for value in signals) or len(set(signals)) != 1:
        raise ApiError("Cannot establish an unapproved policy status. Fetch the policy and inspect its status.")


def decode_html(value: str) -> str:
    """Decode transport encoding only; preserve HTML entities and whitespace."""
    return unquote(unquote(value, errors="strict"), errors="strict")


def decoded_policy(detail: Dict[str, Any]) -> Dict[str, Any]:
    result = deepcopy(detail)
    sections = result.get("sections", [])
    if not isinstance(sections, list):
        raise ApiError("Policy section list is invalid.")
    for section in sections:
        if isinstance(section, dict) and isinstance(section.get("description"), str):
            try:
                section["description"] = decode_html(section["description"])
            except UnicodeError as exc:
                raise ApiError("Policy contains invalid UTF-8 encoded section HTML.") from exc
    return result


def check_acknowledgement(response: Any, operation: str) -> None:
    if response is False:
        raise ApiError(f"{operation} rejected by ControlMap.")
    if response is True:
        return
    if isinstance(response, dict):
        code = response.get("code")
        if response.get("status") is False or code is not None and (type(code) is not int or code != 1):
            raise ApiError(f"{operation} rejected by ControlMap.")
        if code == 1 or response.get("status") is True:
            return
        if type(response.get("id")) is int and response["id"] > 0:
            return
    raise ApiError(f"{operation} outcome unconfirmed: unexpected API response. Inspect the policy before retrying.")


@dataclass(frozen=True)
class VersionResult:
    policy_id: int
    major: int
    minor: int
    section_ids: str


class PolicyOperations:
    def __init__(self, client: CtrlMapClient) -> None:
        self.client = client

    def get(self, code: str) -> Dict[str, Any]:
        items = self.client.list_policies()
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ApiError("Unexpected policy list response.")
        match = find_by_code(items, code, "policyCode")
        if match is None:
            raise ItemNotFoundError(f"Policy '{code}' not found. Check the policy code.")
        matches = [item for item in items if item.get("policyCode") == code]
        details = []
        for item in matches:
            policy_id = integer(item.get("id"), "policy ID", 1)
            detail = self.client.get_policy(policy_id)
            if not isinstance(detail, dict) or integer(detail.get("id"), "policy ID", 1) != policy_id:
                raise ApiError("Unexpected policy detail response.")
            if detail.get("policyCode") != code:
                raise ApiError("Policy code changed during lookup. Fetch the policy again.")
            details.append(detail)
        if len(details) == 1:
            return details[0]
        current = [detail for detail in details if flag(detail, "isCurrent", "is_current")]
        if len(current) != 1:
            raise ApiError("Cannot resolve a unique current policy. Inspect its versions before retrying.")
        return current[0]

    @staticmethod
    def section(detail: Dict[str, Any], section_id: int) -> Dict[str, Any]:
        sections = detail.get("sections")
        if not isinstance(sections, list):
            raise ApiError("Policy section list is missing or invalid.")
        matches = [section for section in sections if isinstance(section, dict)
                   and integer(section.get("id"), "section ID", 1) == section_id]
        if len(matches) != 1:
            raise ApiError("Section does not uniquely belong to this policy. Fetch its current section IDs.")
        return matches[0]

    def update(self, code: str, section_id: int, html: str) -> None:
        detail = self.get(code)
        require_draft(detail)
        self.section(detail, section_id)
        policy_id = integer(detail["id"], "policy ID", 1)
        try:
            response = self.client.update_policy_section_text(policy_id, section_id, html)
        except (AuthenticationError, RequestRejectedError):
            raise
        except ApiError as exc:
            raise ApiError("Update request failed; outcome unconfirmed. Inspect the policy before retrying.") from exc
        check_acknowledgement(response, "Update")
        try:
            fresh = self.get(code)
            require_draft(fresh)
            if integer(fresh["id"], "policy ID", 1) != policy_id:
                raise ApiError("Current policy changed.")
            content = self.section(fresh, section_id).get("description")
            if not isinstance(content, str) or decode_html(content) != html:
                raise ApiError("Section HTML differs.")
        except (CtrlMapError, UnicodeError) as exc:
            raise ApiError(
                "Update submitted; verification failed. The write may have succeeded. Fetch the policy."
            ) from exc

    def create_version(self, code: str, major: bool, notes: str = "") -> VersionResult:
        detail = self.get(code)
        if not flag(detail, "isCurrent", "is_current") or not flag(detail, "isPublished", "is_published"):
            raise ApiError("Creating a version requires a current published policy. Use the existing draft otherwise.")
        old_major = integer(detail.get("majorVersion"), "major version")
        old_minor = integer(detail.get("minorVersion"), "minor version")
        new_major, new_minor = (old_major + 1, 0) if major else (old_major, old_minor + 1)
        try:
            response = self.client.create_policy_version(
                integer(detail["id"], "policy ID", 1), new_major, new_minor, notes,
            )
        except (AuthenticationError, RequestRejectedError):
            raise
        except ApiError as exc:
            raise ApiError(
                "Version creation request failed; outcome unconfirmed. Inspect versions before retrying."
            ) from exc
        check_acknowledgement(response, "Version creation")
        try:
            fresh = self.get(code)
            require_draft(fresh)
            if (integer(fresh.get("majorVersion"), "major version"),
                    integer(fresh.get("minorVersion"), "minor version")) != (new_major, new_minor):
                raise ApiError("Unexpected current revision.")
            sections = fresh.get("sections")
            if not isinstance(sections, list):
                raise ApiError("Missing section list.")
            section_ids = ", ".join(str(integer(section.get("id"), "section ID", 1)) for section in sections
                                    if isinstance(section, dict))
            return VersionResult(integer(fresh["id"], "policy ID", 1), new_major, new_minor, section_ids)
        except CtrlMapError as exc:
            raise ApiError(
                "Version creation submitted; verification failed. Inspect current versions before retrying."
            ) from exc
