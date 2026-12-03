from __future__ import annotations

from copy import deepcopy
from datetime import date
from typing import Any, Dict, List
from unittest.mock import MagicMock, call, patch
from urllib.parse import quote

import pytest
import requests

from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.exceptions import ApiError, AuthenticationError, RequestRejectedError
from ctrlmap_cli.models.config import AppConfig
from ctrlmap_cli.policy_operations import (
    PolicyChanges, PolicyOperations, check_acknowledgement, decoded_policy, flag, integer, reject_failure,
    require_draft,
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


class FakeClient:
    """Stateful in-memory stand-in for the policy endpoints."""

    def __init__(self, detail: Dict[str, Any]) -> None:
        self.detail = detail

    def list_policies(self) -> Any:
        return [{"id": self.detail["id"], "policyCode": self.detail["policyCode"]}]

    def get_policy(self, policy_id: int) -> Any:
        return deepcopy(self.detail)

    def _section(self, section_id: int) -> Dict[str, Any]:
        return next(section for section in self.detail["sections"] if section["id"] == section_id)

    def update_policy_section_title(self, policy_id: int, section_id: int, title: str) -> Any:
        self._section(section_id)["title"] = title
        return {"id": section_id}

    def update_policy_section_text(self, policy_id: int, section_id: int, html: str) -> Any:
        self._section(section_id)["description"] = quote(quote(html, safe=""), safe="")
        return {"id": section_id}

    def create_policy_section(self, policy_id: int) -> Any:
        sections = self.detail["sections"]
        section = {"id": max(item["id"] for item in sections) + 1, "title": None, "description": None,
                   "sectionOrder": max(item["sectionOrder"] for item in sections) + 1}
        sections.append(section)
        return dict(section)

    def delete_policy_section(self, policy_id: int, section_id: int) -> Any:
        self.detail["sections"].remove(self._section(section_id))
        return {"id": section_id, "code": 1, "status": False}

    def swap_policy_sections(self, policy_id: int, first_id: int, second_id: int) -> Any:
        first, second = self._section(first_id), self._section(second_id)
        first["sectionOrder"], second["sectionOrder"] = second["sectionOrder"], first["sectionOrder"]
        return None

    def patch_policy(self, policy_id: int, field_name: str, field_value: Any) -> Any:
        key = {"name": "name", "code": "policyCode", "review_date": "reviewDate"}[field_name]
        self.detail[key] = field_value
        return {"status": True}


def structured_policy(**changes: Any) -> Dict[str, Any]:
    return policy(name="Example policy", reviewDate="2027-01-01T12:00:00.000Z", sections=[
        {"id": 267, "title": "Purpose", "description": "%253Cp%253Eold%253C%252Fp%253E", "sectionOrder": 1},
        {"id": 268, "title": "Scope", "description": None, "sectionOrder": 2},
    ], **changes)


def fake_client(**changes: Any) -> MagicMock:
    fake = FakeClient(structured_policy(**changes))
    client = MagicMock(wraps=fake)
    client.fake = fake
    return client


MUTATIONS = {
    "rename": (lambda ops: ops.rename_section("POL-5", 267, "Intent"), "update_policy_section_title"),
    "create": (lambda ops: ops.create_section("POL-5", "Annex"), "create_policy_section"),
    "delete": (lambda ops: ops.delete_section("POL-5", 267), "delete_policy_section"),
    "swap": (lambda ops: ops.swap_sections("POL-5", 267, 268), "swap_policy_sections"),
    "set": (lambda ops: ops.set_metadata("POL-5", PolicyChanges(name="Renamed")), "patch_policy"),
}


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("changes", [{"isPublished": True}, {"status": {"id": 4}}, {"isCurrent": False}])
def test_section_and_metadata_mutations_require_draft(operation: str, changes: Dict[str, Any]) -> None:
    run, method = MUTATIONS[operation]
    client = fake_client(**changes)
    with pytest.raises(ApiError):
        run(PolicyOperations(client))
    getattr(client, method).assert_not_called()


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("error,message", [
    (ApiError("timeout"), "outcome unconfirmed"),
    (AuthenticationError("Authentication failed"), "Authentication failed"),
    (RequestRejectedError("ControlMap API request failed (400)"), r"\(400\)"),
])
def test_mutation_request_errors(operation: str, error: ApiError, message: str) -> None:
    run, method = MUTATIONS[operation]
    client = fake_client()
    getattr(client, method).side_effect = error
    with pytest.raises(type(error), match=message):
        run(PolicyOperations(client))


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("response", [False, {"status": False}, {"code": 0}])
def test_mutation_application_failures(operation: str, response: Any) -> None:
    run, method = MUTATIONS[operation]
    client = fake_client()
    getattr(client, method).side_effect = None
    getattr(client, method).return_value = response
    with pytest.raises(ApiError, match="rejected by ControlMap"):
        run(PolicyOperations(client))


@pytest.mark.parametrize("operation", MUTATIONS)
def test_mutation_unverified_without_effect(operation: str) -> None:
    run, method = MUTATIONS[operation]
    client = fake_client()
    getattr(client, method).side_effect = None
    getattr(client, method).return_value = None
    with pytest.raises(ApiError, match="submitted; verification failed"):
        run(PolicyOperations(client))
    getattr(client, method).assert_called_once()


@pytest.mark.parametrize("operation", MUTATIONS)
@pytest.mark.parametrize("status_code", [400, 409])
def test_section_http_rejection_through_client(operation: str, status_code: int) -> None:
    run, _ = MUTATIONS[operation]
    client = CtrlMapClient(AppConfig("https://api.example.com/", "example-token", "example"))
    response = MagicMock(status_code=status_code)
    response.raise_for_status.side_effect = requests.HTTPError(str(status_code))
    with patch.object(client._session, "request", return_value=response), patch.object(
        client, "list_policies", return_value=[{"id": 19, "policyCode": "POL-5"}],
    ), patch.object(client, "get_policy", return_value=structured_policy()):
        with pytest.raises(RequestRejectedError, match=f"\\({status_code}\\)"):
            run(PolicyOperations(client))


@pytest.mark.parametrize("response", [None, {}, True, {"id": 267}, {"status": True}])
def test_reject_failure_accepts_non_failures(response: Any) -> None:
    reject_failure(response, "Swap")


def test_rename_section() -> None:
    client = fake_client()
    PolicyOperations(client).rename_section("POL-5", 267, "Intent")
    client.update_policy_section_title.assert_called_once_with(19, 267, "Intent")
    assert client.fake.detail["sections"][0]["title"] == "Intent"


def test_rename_detects_text_change() -> None:
    client = fake_client()

    def clear_text(policy_id: int, section_id: int, title: str) -> Any:
        client.fake.detail["sections"][0].update(title=title, description=None)
        return {"id": section_id}

    client.update_policy_section_title.side_effect = clear_text
    with pytest.raises(ApiError, match="Section rename submitted; verification failed"):
        PolicyOperations(client).rename_section("POL-5", 267, "Intent")


def test_rename_rejects_foreign_section() -> None:
    client = fake_client()
    with pytest.raises(ApiError, match="does not uniquely belong"):
        PolicyOperations(client).rename_section("POL-5", 999, "Intent")
    client.update_policy_section_title.assert_not_called()


@pytest.mark.parametrize("html", [None, "<p>Annex text</p>\r\n"])
def test_create_section(html: Any) -> None:
    client = fake_client()
    assert PolicyOperations(client).create_section("POL-5", "Annex", html) == 269
    created = client.fake.detail["sections"][-1]
    assert created["title"] == "Annex"
    assert created["sectionOrder"] == 3
    if html is None:
        client.update_policy_section_text.assert_not_called()
        assert created["description"] is None
    else:
        client.update_policy_section_text.assert_called_once_with(19, 269, html)
    client.create_policy_section.assert_called_once_with(19)


def test_create_section_response_id_mismatch() -> None:
    client = fake_client()

    def create(policy_id: int) -> Any:
        FakeClient.create_policy_section(client.fake, policy_id)
        return {"id": 500}

    client.create_policy_section.side_effect = create
    with pytest.raises(ApiError, match="Section creation submitted; verification failed"):
        PolicyOperations(client).create_section("POL-5", "Annex")
    client.update_policy_section_title.assert_not_called()


def test_create_section_reports_follow_up_failure() -> None:
    client = fake_client()
    client.update_policy_section_title.side_effect = RequestRejectedError("ControlMap API request failed (400)")
    with pytest.raises(ApiError, match="Section 269 was created.*delete section 269"):
        PolicyOperations(client).create_section("POL-5", "Annex")


def test_delete_section_accepts_live_response_shape() -> None:
    client = fake_client()
    PolicyOperations(client).delete_section("POL-5", 267)
    client.delete_policy_section.assert_called_once_with(19, 267)
    assert [section["id"] for section in client.fake.detail["sections"]] == [268]


def test_swap_sections() -> None:
    client = fake_client()
    PolicyOperations(client).swap_sections("POL-5", 268, 267)
    client.swap_policy_sections.assert_called_once_with(19, 268, 267)
    assert [section["sectionOrder"] for section in client.fake.detail["sections"]] == [2, 1]


@pytest.mark.parametrize("orders", [(None, 2), ("x", 2), (1, 1)])
def test_swap_requires_distinct_orders(orders: Any) -> None:
    client = fake_client()
    for section, order in zip(client.fake.detail["sections"], orders):
        section["sectionOrder"] = order
    with pytest.raises(ApiError):
        PolicyOperations(client).swap_sections("POL-5", 267, 268)
    client.swap_policy_sections.assert_not_called()


@pytest.mark.parametrize("first,second", [(267, 267), (267, 999)])
def test_swap_invalid_sections(first: int, second: int) -> None:
    client = fake_client()
    with pytest.raises(ApiError):
        PolicyOperations(client).swap_sections("POL-5", first, second)
    client.swap_policy_sections.assert_not_called()


def test_set_metadata_order_and_verification() -> None:
    client = fake_client()
    changes = PolicyChanges(name="Renamed", code="POL-6", review_date=date(2099, 1, 26))
    assert PolicyOperations(client).set_metadata("POL-5", changes) == "POL-6"
    assert client.patch_policy.call_args_list == [
        call(19, "name", "Renamed"),
        call(19, "review_date", "2099-01-26T12:00:00.000Z"),
        call(19, "code", "POL-6"),
    ]


def test_set_metadata_rejects_used_code() -> None:
    client = fake_client()
    client.list_policies.side_effect = None
    client.list_policies.return_value = [{"id": 19, "policyCode": "POL-5"}, {"id": 30, "policyCode": "POL-6"}]
    with pytest.raises(ApiError, match="already in use"):
        PolicyOperations(client).set_metadata("POL-5", PolicyChanges(code="POL-6"))
    client.patch_policy.assert_not_called()


@pytest.mark.parametrize("changes", [PolicyChanges(), PolicyChanges(code="POL-5")])
def test_set_metadata_requires_change(changes: PolicyChanges) -> None:
    client = fake_client()
    with pytest.raises(ApiError):
        PolicyOperations(client).set_metadata("POL-5", changes)
    client.patch_policy.assert_not_called()


def test_set_metadata_reports_submitted_fields() -> None:
    client = fake_client()
    client.patch_policy.side_effect = [{"status": True}, RequestRejectedError("Request failed (400).")]
    with pytest.raises(RequestRejectedError, match="Already submitted: name"):
        PolicyOperations(client).set_metadata(
            "POL-5", PolicyChanges(name="Renamed", review_date=date(2099, 1, 26)),
        )


def test_set_metadata_review_date_mismatch() -> None:
    client = fake_client()

    def shifted(policy_id: int, field_name: str, field_value: Any) -> Any:
        client.fake.detail["reviewDate"] = "2099-01-25T23:00:00.000Z"
        return {"status": True}

    client.patch_policy.side_effect = shifted
    with pytest.raises(ApiError, match="Policy update submitted; verification failed"):
        PolicyOperations(client).set_metadata("POL-5", PolicyChanges(review_date=date(2099, 1, 26)))


def test_set_metadata_rejects_invalid_policy_list() -> None:
    client = fake_client()
    client.list_policies.side_effect = [client.fake.list_policies(), [None]]
    with pytest.raises(ApiError, match="Unexpected policy list"):
        PolicyOperations(client).set_metadata("POL-5", PolicyChanges(code="POL-6"))
    client.patch_policy.assert_not_called()


def test_verification_detects_different_current_policy() -> None:
    client = fake_client()
    client.get_policy.side_effect = [structured_policy(), structured_policy(id=25)]
    client.list_policies.side_effect = [[{"id": 19, "policyCode": "POL-5"}], [{"id": 25, "policyCode": "POL-5"}]]
    with pytest.raises(ApiError, match="Section deletion submitted; verification failed"):
        PolicyOperations(client).delete_section("POL-5", 267)


def test_create_section_progress_survives_interrupt() -> None:
    client = fake_client()
    client.update_policy_section_title.side_effect = KeyboardInterrupt
    messages: List[str] = []
    with pytest.raises(KeyboardInterrupt):
        PolicyOperations(client).create_section("POL-5", "Annex", "<p>Text</p>", progress=messages.append)
    assert messages == [
        "Section creation submitted; identifying the new section.",
        "Created section 269; setting its title and content.",
    ]


def test_set_metadata_progress_survives_interrupt() -> None:
    client = fake_client()
    client.patch_policy.side_effect = [{"status": True}, KeyboardInterrupt]
    messages: List[str] = []
    with pytest.raises(KeyboardInterrupt):
        PolicyOperations(client).set_metadata(
            "POL-5", PolicyChanges(name="Renamed", code="POL-6"), progress=messages.append,
        )
    assert messages == ["Submitted name change."]


@pytest.mark.parametrize("response,message", [
    ({"id": 267, "code": 1, "status": False}, "rejected by ControlMap"),
    (None, "Section deletion submitted; verification failed"),
])
def test_delete_section_still_present(response: Any, message: str) -> None:
    client = fake_client()
    client.delete_policy_section.side_effect = None
    client.delete_policy_section.return_value = response
    with pytest.raises(ApiError, match=message):
        PolicyOperations(client).delete_section("POL-5", 267)
