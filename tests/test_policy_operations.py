from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import pytest
import requests

from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.exceptions import ApiError, AuthenticationError, RequestRejectedError
from ctrlmap_cli.models.config import AppConfig
from ctrlmap_cli.policy_operations import (
    PolicyOperations, check_acknowledgement, decoded_policy, flag, integer, require_draft,
)


def policy(**changes: Any) -> Dict[str, Any]:
    result = {
        "id": 19, "policyCode": "POL-5", "isCurrent": True, "isPublished": False,
        "status": {"id": 1, "name": "Draft"}, "majorVersion": 1, "minorVersion": 2,
        "sections": [{"id": 267, "title": "Purpose", "description": "%253Cp%253Eold%253C%252Fp%253E"}],
    }
    result.update(changes)
    return result


def client_for(detail: Dict[str, Any]) -> MagicMock:
    client = MagicMock()
    client.list_policies.return_value = [{"id": detail["id"], "policyCode": "POL-5"}]
    client.get_policy.return_value = detail
    client.update_policy_section_text.return_value = {"id": 267}
    client.create_policy_version.return_value = {"code": 1}
    return client


@pytest.mark.parametrize("value", [True, 1, "1", "true", "TRUE"])
def test_true_flags(value: Any) -> None:
    assert flag({"isCurrent": value}, "isCurrent", "is_current") is True


@pytest.mark.parametrize("value", [False, 0, "0", "false", "FALSE"])
def test_false_flags(value: Any) -> None:
    assert flag({"is_current": value}, "isCurrent", "is_current") is False


@pytest.mark.parametrize("detail", [
    {}, {"isCurrent": None}, {"isCurrent": "yes"}, {"isCurrent": 2}, {"isCurrent": True, "is_current": False},
])
def test_invalid_flags(detail: Dict[str, Any]) -> None:
    with pytest.raises(ApiError):
        flag(detail, "isCurrent", "is_current")


@pytest.mark.parametrize("changes", [
    {"isCurrent": False}, {"isPublished": True}, {"isPublished": None},
    {"status": {"id": 4}}, {"status": {"name": "APPROVED"}}, {"status": None},
    {"status": {"id": 99}}, {"status": {"name": "future-status"}},
    {"statusId": 4}, {"statusName": "Approved"}, {"status": {"id": 3, "name": "Draft"}},
])
def test_update_blocks_invalid_state(changes: Dict[str, Any]) -> None:
    client = client_for(policy(**changes))
    with pytest.raises(ApiError):
        PolicyOperations(client).update("POL-5", 267, "new")
    client.update_policy_section_text.assert_not_called()


@pytest.mark.parametrize("status", [
    {"id": "1"}, {"id": 2}, {"name": "In Review"}, {"id": 5, "name": "Ready For Approval"},
])
def test_known_draft_states(status: Dict[str, Any]) -> None:
    require_draft(policy(status=status))


@pytest.mark.parametrize("value", [None, True, 1.5, "bad", "-1", "١"])
def test_invalid_integers(value: Any) -> None:
    with pytest.raises(ApiError):
        integer(value, "revision")


def test_decoded_output_preserves_structure_and_input() -> None:
    original = policy()
    original["sections"].extend([{"id": 268, "description": None}, {"id": 269}])
    expected = deepcopy(original)
    expected["sections"][0]["description"] = "<p>old</p>"
    assert decoded_policy(original) == expected
    assert original["sections"][0]["description"].startswith("%25")


@pytest.mark.parametrize("detail", [policy(sections=None), policy(sections=[{"description": "%25FF"}])])
def test_invalid_decoding(detail: Dict[str, Any]) -> None:
    with pytest.raises(ApiError):
        decoded_policy(detail)


@pytest.mark.parametrize("response", [True, {"code": 1}, {"status": True}, {"id": 267}])
def test_success_ack(response: Any) -> None:
    check_acknowledgement(response, "Update")


@pytest.mark.parametrize("response", [
    False, {"code": 0}, {"code": 2}, {"status": False},
    {"code": 1, "status": False}, {"code": True}, {}, None, [], "ok",
])
def test_failure_ack(response: Any) -> None:
    with pytest.raises(ApiError):
        check_acknowledgement(response, "Update")


def test_get_resolves_current_when_historical_versions_share_code() -> None:
    client = client_for(policy())
    client.list_policies.return_value = [{"id": 18, "policyCode": "POL-5"}, {"id": 19, "policyCode": "POL-5"}]
    client.get_policy.side_effect = [policy(id=18, isCurrent=False), policy()]
    assert PolicyOperations(client).get("POL-5")["id"] == 19


@pytest.mark.parametrize("items", [None, [None], [], [{"id": 19, "policyCode": "POL-6"}]])
def test_invalid_policy_lookup(items: Any) -> None:
    client = client_for(policy())
    client.list_policies.return_value = items
    with pytest.raises(ApiError):
        PolicyOperations(client).get("POL-5")


@pytest.mark.parametrize("detail", [None, policy(id=20), policy(policyCode="POL-6")])
def test_invalid_detail(detail: Any) -> None:
    client = client_for(policy())
    client.get_policy.return_value = detail
    with pytest.raises(ApiError):
        PolicyOperations(client).get("POL-5")


def test_ambiguous_current() -> None:
    client = client_for(policy())
    client.list_policies.return_value *= 2
    with pytest.raises(ApiError, match="unique current"):
        PolicyOperations(client).get("POL-5")


@pytest.mark.parametrize("sections", [[], None, [{"id": 268}], [{"id": 267}, {"id": 267}]])
def test_invalid_section_blocks_update(sections: Any) -> None:
    client = client_for(policy(sections=sections))
    with pytest.raises(ApiError):
        PolicyOperations(client).update("POL-5", 267, "new")
    client.update_policy_section_text.assert_not_called()


def test_update_verifies_exact_html_without_normalization() -> None:
    html = "<p>Grüße &amp; 50% &nbsp;</p>\r\n"
    fresh = policy(sections=[{"id": 267, "description": quote(quote(html, safe=""), safe="")}])
    client = client_for(policy())
    client.get_policy.side_effect = [policy(), fresh]
    PolicyOperations(client).update("POL-5", 267, html)
    client.update_policy_section_text.assert_called_once_with(19, 267, html)
    assert client.list_policies.call_count == 2


@pytest.mark.parametrize("fresh", [
    policy(), ApiError("network"), policy(isCurrent=False),
    policy(sections=[{"id": 267, "description": None}]),
])
def test_verification_error_never_retries(fresh: Any) -> None:
    client = client_for(policy())
    client.get_policy.side_effect = [policy(), fresh]
    with pytest.raises(ApiError, match="Update submitted; verification failed"):
        PolicyOperations(client).update("POL-5", 267, "new")
    client.update_policy_section_text.assert_called_once()


@pytest.mark.parametrize("error", [ApiError("timeout"), AuthenticationError("Authentication failed")])
def test_update_transport_error(error: ApiError) -> None:
    client = client_for(policy())
    client.update_policy_section_text.side_effect = error
    with pytest.raises(ApiError, match="outcome unconfirmed|Authentication failed"):
        PolicyOperations(client).update("POL-5", 267, "new")
    client.update_policy_section_text.assert_called_once()


@pytest.mark.parametrize("major,expected", [(True, (2, 0)), (False, (1, 3))])
def test_create_version_re_resolves_ids(major: bool, expected: Any) -> None:
    client = client_for(policy(isPublished=True, status={"id": 4}))
    client.list_policies.side_effect = [
        [{"id": 19, "policyCode": "POL-5"}], [{"id": 25, "policyCode": "POL-5"}],
    ]
    client.get_policy.side_effect = [
        policy(isPublished=True, status={"id": 4}),
        policy(id=25, majorVersion=expected[0], minorVersion=expected[1], sections=[{"id": 900}]),
    ]
    result = PolicyOperations(client).create_version("POL-5", major)
    client.create_policy_version.assert_called_once_with(19, *expected, "")
    assert result.policy_id == 25
    assert result.section_ids == "900"
    client.update_policy_section_text.assert_not_called()


@pytest.mark.parametrize("changes", [{}, {"isCurrent": False, "isPublished": True},
                                     {"isPublished": True, "majorVersion": None}])
def test_invalid_version_source(changes: Dict[str, Any]) -> None:
    client = client_for(policy(**changes))
    with pytest.raises(ApiError):
        PolicyOperations(client).create_version("POL-5", False)
    client.create_policy_version.assert_not_called()


def test_version_verification_failure() -> None:
    client = client_for(policy(isPublished=True))
    with pytest.raises(ApiError, match="Version creation submitted; verification failed"):
        PolicyOperations(client).create_version("POL-5", False)
    client.create_policy_version.assert_called_once()


@pytest.mark.parametrize("error", [ApiError("timeout"), AuthenticationError("Authentication failed")])
def test_version_request_failure(error: ApiError) -> None:
    client = client_for(policy(isPublished=True))
    client.create_policy_version.side_effect = error
    with pytest.raises(ApiError, match="outcome unconfirmed|Authentication failed"):
        PolicyOperations(client).create_version("POL-5", True)


@pytest.mark.parametrize("operation", ["update", "version"])
@pytest.mark.parametrize("status_code", [400, 404, 409])
def test_definite_http_rejection_is_not_ambiguous(operation: str, status_code: int) -> None:
    published = operation == "version"
    detail = policy(
        isPublished=published,
        status={"id": 4, "name": "Approved"} if published else {"id": 1, "name": "Draft"},
    )
    client = CtrlMapClient(AppConfig("https://api.example.com/", "example-token", "example"))
    response = MagicMock(status_code=status_code)
    response.raise_for_status.side_effect = requests.HTTPError(str(status_code))

    with patch.object(client._session, "request", return_value=response), patch.object(
        client, "list_policies", return_value=[{"id": 19, "policyCode": "POL-5"}],
    ), patch.object(client, "get_policy", return_value=detail):
        with pytest.raises(RequestRejectedError) as error:
            if operation == "update":
                PolicyOperations(client).update("POL-5", 267, "<p>Example</p>")
            else:
                PolicyOperations(client).create_version("POL-5", True)

    message = str(error.value)
    assert "outcome unconfirmed" not in message
    if status_code == 404:
        assert "Resource not found: policy/" in message
    else:
        assert f"({status_code})" in message
