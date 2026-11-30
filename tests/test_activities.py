from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import yaml

from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.exporters.policies import PoliciesExporter
from ctrlmap_cli.models.activities import ActivityEntry
from ctrlmap_cli.models.config import AppConfig


def _make_client() -> CtrlMapClient:
    config = AppConfig(
        api_url="https://api.eu.ctrlmap.com/",
        bearer_token="test-token",
        tenant_uri="dime2",
    )
    return CtrlMapClient(config)


def _mock_response(status_code: int = 200, json_data: object = None) -> MagicMock:
    import requests
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data if json_data is not None else {}
    resp.raise_for_status = MagicMock()
    return resp


SAMPLE_ENTRIES: List[Dict[str, Any]] = [
    {
        "id": "abc123",
        "auditActionType": "UPDATED",
        "entityType": "POLICY",
        "entityId": 6,
        "attributeName": "section title",
        "createdate": "2025-04-14T10:22:32.854+00:00",
        "actiondetails": "User updated policy section title on 04-14-2025",
        "tenantid": "dime2",
        "username": "Alice",
        "pageSize": 0,
        "startPos": 0,
        "parentEntityId": 0,
    },
    {
        "id": "def456",
        "auditActionType": "UPDATED",
        "entityType": "POLICY",
        "entityId": 6,
        "attributeName": "code",
        "oldValue": "POL-6",
        "newValue": "POL-3",
        "createdate": "2025-04-16T10:00:04.431+00:00",
        "actiondetails": "Bob updated policy code from 'POL-6' to 'POL-3'",
        "tenantid": "dime2",
        "username": "Bob",
        "entitycode": "POL-6",
        "pageSize": 0,
        "startPos": 0,
        "parentEntityId": 0,
    },
]


class TestGetActivitiesClient:
    def test_calls_correct_endpoint(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [])
        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_activities(3, "policy")

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/audittrail",
            params={"entityId": "3", "entityType": "policy"},
        )
        assert result == []

    def test_returns_entries(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, SAMPLE_ENTRIES)
        with patch.object(client._session, "request", return_value=mock_resp):
            result = client.get_activities(6, "policy")

        assert len(result) == 2
        assert result[0]["auditActionType"] == "UPDATED"


class TestExportActivities:
    """Tests for BaseExporter._export_activities via PoliciesExporter."""

    @staticmethod
    def _setup_policy_client(
        activities: List[Dict[str, Any]],
    ) -> MagicMock:
        client = MagicMock()
        client.list_policies.return_value = [{"id": 10, "policyCode": "POL-4"}]
        client.get_policy.return_value = {
            "id": 10,
            "policyCode": "POL-4",
            "name": "Test",
            "status": {"name": "Approved"},
            "majorVersion": 1,
            "minorVersion": 0,
            "owner": {"fullname": "Owner"},
            "approver": {"fullname": "Approver"},
            "policyContributors": [],
            "dataClassification": "",
            "reviewDate": None,
            "updatedate": None,
            "sections": [{
                "id": 1,
                "title": "Section",
                "description": quote(quote("<p>Body.</p>", safe=""), safe=""),
            }],
            "controls": [],
            "requirements": [],
        }
        client.get_activities.return_value = activities
        return client

    def test_writes_yaml_file(self, tmp_path: Path) -> None:
        client = self._setup_policy_client(SAMPLE_ENTRIES)

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        assert yaml_path.exists()

        data = yaml.safe_load(yaml_path.read_text())
        assert isinstance(data, list)
        assert len(data) == 2

    def test_entries_sorted_newest_first(self, tmp_path: Path) -> None:
        client = self._setup_policy_client(SAMPLE_ENTRIES)

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        data = yaml.safe_load(yaml_path.read_text())
        assert data[0]["createdate"] > data[1]["createdate"]

    def test_field_mapping(self, tmp_path: Path) -> None:
        client = self._setup_policy_client(SAMPLE_ENTRIES)

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        data = yaml.safe_load(yaml_path.read_text())

        # The newer entry (with old_value/new_value) should be first
        entry = data[0]
        assert entry["audit_action_type"] == "UPDATED"
        assert entry["attribute_name"] == "code"
        assert entry["old_value"] == "POL-6"
        assert entry["new_value"] == "POL-3"
        assert entry["username"] == "Bob"
        assert entry["actiondetails"].startswith("Bob updated")
        assert "createdate" in entry

    def test_excluded_fields_not_in_yaml(self, tmp_path: Path) -> None:
        client = self._setup_policy_client(SAMPLE_ENTRIES)

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        data = yaml.safe_load(yaml_path.read_text())

        for entry in data:
            assert "id" not in entry
            assert "entityType" not in entry
            assert "entityId" not in entry
            assert "tenantid" not in entry
            assert "entitycode" not in entry
            assert "pageSize" not in entry
            assert "startPos" not in entry
            assert "parentEntityId" not in entry

    def test_optional_fields_omitted_when_absent(self, tmp_path: Path) -> None:
        entries = [{
            "id": "abc",
            "auditActionType": "CREATED",
            "entityType": "POLICY",
            "entityId": 6,
            "createdate": "2025-01-01T00:00:00.000+00:00",
            "actiondetails": "Policy created",
            "tenantid": "dime2",
            "username": "Admin",
            "pageSize": 0,
            "startPos": 0,
            "parentEntityId": 0,
        }]
        client = self._setup_policy_client(entries)

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        data = yaml.safe_load(yaml_path.read_text())

        entry = data[0]
        assert "attribute_name" not in entry
        assert "old_value" not in entry
        assert "new_value" not in entry

    def test_empty_response_skips_file(self, tmp_path: Path) -> None:
        client = self._setup_policy_client([])

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        assert not yaml_path.exists()

    def test_overwrite_confirmation_respected(self, tmp_path: Path) -> None:
        pols = tmp_path / "pols"
        pols.mkdir(parents=True)
        yaml_path = pols / "POL-4-activities.yaml"
        yaml_path.write_text("old content")

        client = self._setup_policy_client(SAMPLE_ENTRIES)

        with patch("builtins.input", return_value="n"):
            PoliciesExporter(client, pols).export()

        assert yaml_path.read_text() == "old content"

    def test_force_overwrites_yaml(self, tmp_path: Path) -> None:
        pols = tmp_path / "pols"
        pols.mkdir(parents=True)
        yaml_path = pols / "POL-4-activities.yaml"
        yaml_path.write_text("old content")

        client = self._setup_policy_client(SAMPLE_ENTRIES)

        PoliciesExporter(client, pols, force=True).export()

        content = yaml_path.read_text()
        assert content != "old content"
        assert "audit_action_type" in content


class TestExportActivitiesSingleItem:
    def test_single_export_writes_activities(self, tmp_path: Path) -> None:
        client = MagicMock()
        client.list_policies.return_value = [{"id": 10, "policyCode": "POL-4"}]
        client.get_policy.return_value = {
            "id": 10,
            "policyCode": "POL-4",
            "name": "Test",
            "status": {"name": "Approved"},
            "majorVersion": 1,
            "minorVersion": 0,
            "owner": {"fullname": "Owner"},
            "approver": {"fullname": "Approver"},
            "policyContributors": [],
            "dataClassification": "",
            "reviewDate": None,
            "updatedate": None,
            "sections": [{
                "id": 1,
                "title": "Section",
                "description": quote(quote("<p>Body.</p>", safe=""), safe=""),
            }],
            "controls": [],
            "requirements": [],
        }
        client.get_activities.return_value = SAMPLE_ENTRIES

        PoliciesExporter(client, tmp_path / "pols", force=True).export_single("POL-4")

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        assert yaml_path.exists()

        data = yaml.safe_load(yaml_path.read_text())
        assert len(data) == 2

    def test_single_export_calls_get_activities_with_correct_params(
        self, tmp_path: Path,
    ) -> None:
        client = MagicMock()
        client.list_policies.return_value = [{"id": 10, "policyCode": "POL-4"}]
        client.get_policy.return_value = {
            "id": 10,
            "policyCode": "POL-4",
            "name": "Test",
            "status": {"name": "Approved"},
            "majorVersion": 1,
            "minorVersion": 0,
            "owner": {"fullname": "Owner"},
            "approver": {"fullname": "Approver"},
            "policyContributors": [],
            "dataClassification": "",
            "reviewDate": None,
            "updatedate": None,
            "sections": [{
                "id": 1,
                "title": "Section",
                "description": quote(quote("<p>Body.</p>", safe=""), safe=""),
            }],
            "controls": [],
            "requirements": [],
        }
        client.get_activities.return_value = []

        PoliciesExporter(client, tmp_path / "pols", force=True).export_single("POL-4")

        client.get_activities.assert_called_once_with(10, "policy")


class TestCleanActivityValue:
    """Tests for BaseExporter._clean_activity_value."""

    def test_normal_value_passed_through(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        assert BaseExporter._clean_activity_value("POL-6") == "POL-6"

    def test_empty_string(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        assert BaseExporter._clean_activity_value("") == ""

    def test_double_encoded_html_decoded_to_plain_text(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        from urllib.parse import quote
        html = "<h3>Zweck</h3><p>Beschreibung des Verfahrens.</p>"
        encoded = quote(quote(html, safe=""), safe="")
        result = BaseExporter._clean_activity_value(encoded)
        assert "Zweck" in result
        assert "Beschreibung des Verfahrens." in result
        assert "<" not in result
        assert "%" not in result

    def test_truncation_at_500_chars(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        from urllib.parse import quote
        # Create HTML with >500 chars of plain text
        long_text = "A" * 600
        html = f"<p>{long_text}</p>"
        encoded = quote(quote(html, safe=""), safe="")
        result = BaseExporter._clean_activity_value(encoded)
        assert result.endswith("...")
        assert len(result) == 503  # 500 + "..."

    def test_no_truncation_under_limit(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        from urllib.parse import quote
        html = "<p>Short text.</p>"
        encoded = quote(quote(html, safe=""), safe="")
        result = BaseExporter._clean_activity_value(encoded)
        assert result == "Short text."
        assert "..." not in result

    def test_nbsp_and_soft_hyphens_normalized(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        from urllib.parse import quote
        html = "<p>word&nbsp;two\u00adthree</p>"
        encoded = quote(quote(html, safe=""), safe="")
        result = BaseExporter._clean_activity_value(encoded)
        assert "word two" in result
        assert "\u00ad" not in result
        assert "three" in result

    def test_value_without_percent25_not_decoded(self) -> None:
        from ctrlmap_cli.exporters.base import BaseExporter
        # A value with %20 but no %25 should not be decoded
        result = BaseExporter._clean_activity_value("hello%20world")
        assert result == "hello%20world"

    def test_encoded_value_in_exported_yaml(self, tmp_path: Path) -> None:
        """End-to-end: encoded description value is decoded in YAML output."""
        from urllib.parse import quote as url_quote
        html = "<h3>Purpose</h3><p>This procedure ensures compliance.</p>"
        encoded = url_quote(url_quote(html, safe=""), safe="")

        entries = [{
            "id": "xyz",
            "auditActionType": "UPDATED",
            "entityType": "POLICY",
            "entityId": 10,
            "attributeName": "description",
            "newValue": encoded,
            "createdate": "2025-06-01T00:00:00.000+00:00",
            "actiondetails": "Updated description",
            "tenantid": "t",
            "username": "Admin",
            "pageSize": 0,
            "startPos": 0,
            "parentEntityId": 0,
        }]
        client = MagicMock()
        client.list_policies.return_value = [{"id": 10, "policyCode": "POL-4"}]
        client.get_policy.return_value = {
            "id": 10,
            "policyCode": "POL-4",
            "name": "Test",
            "status": {"name": "Approved"},
            "majorVersion": 1,
            "minorVersion": 0,
            "owner": {"fullname": "Owner"},
            "approver": {"fullname": "Approver"},
            "policyContributors": [],
            "dataClassification": "",
            "reviewDate": None,
            "updatedate": None,
            "sections": [{
                "id": 1,
                "title": "Section",
                "description": quote(quote("<p>Body.</p>", safe=""), safe=""),
            }],
            "controls": [],
            "requirements": [],
        }
        client.get_activities.return_value = entries

        PoliciesExporter(client, tmp_path / "pols", force=True).export()

        yaml_path = tmp_path / "pols" / "POL-4-activities.yaml"
        data = yaml.safe_load(yaml_path.read_text())
        nv = data[0]["new_value"]
        assert "Purpose" in nv
        assert "compliance" in nv
        assert "<" not in nv
        assert "%" not in nv


class TestActivityEntryModel:
    def test_required_fields(self) -> None:
        entry = ActivityEntry(
            audit_action_type="UPDATED",
            createdate="2025-04-14T10:22:32.854+00:00",
            actiondetails="Updated",
            username="Alice",
        )
        assert entry.audit_action_type == "UPDATED"
        assert entry.attribute_name is None
        assert entry.old_value is None
        assert entry.new_value is None

    def test_optional_fields(self) -> None:
        entry = ActivityEntry(
            audit_action_type="UPDATED",
            createdate="2025-04-14T10:22:32.854+00:00",
            actiondetails="Updated code",
            username="Bob",
            attribute_name="code",
            old_value="POL-6",
            new_value="POL-3",
        )
        assert entry.attribute_name == "code"
        assert entry.old_value == "POL-6"
        assert entry.new_value == "POL-3"
