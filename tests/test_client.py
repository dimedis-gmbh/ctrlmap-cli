from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import requests

from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.exceptions import ApiError, AuthenticationError, CtrlMapError
from ctrlmap_cli.models.config import AppConfig


def _make_client() -> CtrlMapClient:
    config = AppConfig(
        api_url="https://api.eu.ctrlmap.com/",
        bearer_token="test-token",
        tenant_uri="dime2",
    )
    return CtrlMapClient(config)


def _mock_response(status_code: int = 200, json_data: object = None) -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.json.return_value = json_data if json_data is not None else {}
    resp.raise_for_status = MagicMock()
    return resp


class TestClientHeaders:
    def test_session_headers(self) -> None:
        client = _make_client()
        headers = client._session.headers
        assert headers["Authorization"] == "Bearer test-token"
        assert headers["x-authprovider"] == "cmapjwt"
        assert headers["x-tenanturi"] == "dime2"
        assert "ctrlmap-cli/" in headers["User-Agent"]


class TestGet:
    def test_get_success(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"id": 1, "name": "test"})
        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get("procedure/37")
        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/procedure/37", params=None,
        )
        assert result == {"id": 1, "name": "test"}

    def test_get_with_params(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [])
        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            client.get("procedure/versions", params={"procedureid": "37"})
        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/procedure/versions",
            params={"procedureid": "37"},
        )

    def test_get_strips_leading_slash(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {})
        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            client.get("/procedure/37")
        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/procedure/37", params=None,
        )


class TestPost:
    def test_post_success(self) -> None:
        client = _make_client()
        body = {"startpos": 0, "pagesize": 500, "rules": []}
        mock_resp = _mock_response(200, [{"id": 1}])
        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.post("procedures", json=body)
        mock_req.assert_called_once_with(
            "POST", "https://api.eu.ctrlmap.com/procedures", json=body,
        )
        assert result == [{"id": 1}]


class TestPolicyHelpers:
    def test_list_policies_endpoint(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 4}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.list_policies()

        expected_body = {
            "startpos": 0,
            "pagesize": 1000,
            "sortby": None,
            "rules": [{"field": "type", "operator": "=", "value": "policy"}],
        }
        mock_req.assert_called_once_with(
            "POST", "https://api.eu.ctrlmap.com/policies", json=expected_body,
        )
        assert result == [{"id": 4}]

    def test_get_policy_detail(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"id": 4, "policyCode": "POL-4"})

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_policy(4)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/policy/4", params=None,
        )
        assert result["policyCode"] == "POL-4"


class TestProcedureHelpers:
    def test_list_procedures_endpoint(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 28}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.list_procedures()

        expected_body = {
            "startpos": 0,
            "pagesize": 500,
            "sortby": None,
            "rules": [{"field": "type", "operator": "=", "value": "procedure"}],
        }
        mock_req.assert_called_once_with(
            "POST", "https://api.eu.ctrlmap.com/procedures", json=expected_body,
        )
        assert result == [{"id": 28}]

    def test_get_procedure_detail(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"id": 28, "procedureCode": "PRO-3"})

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_procedure(28)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/procedure/28", params=None,
        )
        assert result["procedureCode"] == "PRO-3"

    def test_get_procedure_controls(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"controlCode": "A.5.1"}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_procedure_controls(28)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/procedure/28/controls", params=None,
        )
        assert result == [{"controlCode": "A.5.1"}]

    def test_get_procedure_requirements(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"requirementCode": "ISO-1"}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_procedure_requirements(28)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/procedure/28/requirements", params=None,
        )
        assert result == [{"requirementCode": "ISO-1"}]


class TestRiskHelpers:
    def test_list_risks_endpoint(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"riskDTOS": [{"id": 32}]})

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.list_risks()

        expected_body = {
            "startpos": 0,
            "pagesize": 500,
            "rules": [],
        }
        mock_req.assert_called_once_with(
            "POST", "https://api.eu.ctrlmap.com/risks", json=expected_body,
        )
        assert result == {"riskDTOS": [{"id": 32}]}

    def test_get_risk_detail(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"id": 32, "riskid": "RSK-1"})

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_risk(32)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/risks/32", params=None,
        )
        assert result["riskid"] == "RSK-1"

    def test_get_risk_areas(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 1, "title": "Health & Safety"}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_risk_areas(32)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/riskarea",
            params={"riskId": "32"},
        )
        assert result == [{"id": 1, "title": "Health & Safety"}]


def test_get_settings() -> None:
    client = _make_client()
    mock_resp = _mock_response(200, [{"organizationName": "Example Org", "tenantId": "example"}])
    with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
        assert client.get_settings() == [{"organizationName": "Example Org", "tenantId": "example"}]
    mock_req.assert_called_once_with("GET", "https://api.eu.ctrlmap.com/settings", params=None)


class TestErrorHandling:
    def test_401_raises_authentication_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(401)
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(AuthenticationError, match="session renew"):
                client.get("procedure/1")

    def test_403_raises_authentication_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(403)
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(AuthenticationError, match="bearer token may have expired"):
                client.get("procedure/1")

    def test_404_raises_api_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(404)
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(ApiError, match="Resource not found: procedure/999"):
                client.get("procedure/999")

    def test_500_raises_api_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(500)
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(ApiError, match="server error \\(500\\)"):
                client.get("procedure/1")

    def test_502_raises_api_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(502)
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(ApiError, match="server error \\(502\\)"):
                client.get("procedure/1")

    def test_connection_error_raises_api_error(self) -> None:
        client = _make_client()
        with patch.object(
            client._session, "request", side_effect=requests.ConnectionError("refused"),
        ):
            with pytest.raises(ApiError, match="Cannot connect to"):
                client.get("procedure/1")

    def test_request_exception_raises_api_error(self) -> None:
        client = _make_client()
        with patch.object(
            client._session, "request", side_effect=requests.RequestException("timeout"),
        ):
            with pytest.raises(ApiError, match="Cannot connect to"):
                client.get("procedure/1")

    def test_unmapped_4xx_raises_api_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(400)
        mock_resp.raise_for_status.side_effect = requests.HTTPError("400 bad request")
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(ApiError, match="request failed \\(400\\) for procedure/1"):
                client.get("procedure/1")

    def test_invalid_json_raises_api_error(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200)
        mock_resp.json.side_effect = ValueError("invalid json")
        with patch.object(client._session, "request", return_value=mock_resp):
            with pytest.raises(ApiError, match="Invalid response from ControlMap API for procedure/1"):
                client.get("procedure/1")

    def test_error_types_are_ctrlmap_errors(self) -> None:
        assert issubclass(ApiError, CtrlMapError)
        assert issubclass(AuthenticationError, ApiError)


class TestVendorHelpers:
    def test_list_vendors_endpoint(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 41}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.list_vendors()

        expected_body = {
            "startpos": 0,
            "pagesize": 500,
            "rules": [],
        }
        mock_req.assert_called_once_with(
            "POST", "https://api.eu.ctrlmap.com/vendors", json=expected_body,
        )
        assert result == [{"id": 41}]

    def test_get_vendor_detail(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"id": 41, "code": "VND-17"})

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_vendor(41)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/vendor/41", params=None,
        )
        assert result["code"] == "VND-17"

    def test_get_vendor_risks(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 33}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_vendor_risks(41)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/vendor/risks",
            params={"vendorId": "41"},
        )
        assert result == [{"id": 33}]

    def test_get_vendor_hyperlinks(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 56}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_vendor_hyperlinks(41)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/vendor/hyperlinks",
            params={"vendorId": "41"},
        )
        assert result == [{"id": 56}]

    def test_get_vendor_contacts(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, [{"id": 1}])

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_vendor_contacts(41)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/vendor/contacts",
            params={"vendorId": "41"},
        )
        assert result == [{"id": 1}]

    def test_get_vendor_quick_assessment(self) -> None:
        client = _make_client()
        mock_resp = _mock_response(200, {"totalQuestions": 10})

        with patch.object(client._session, "request", return_value=mock_resp) as mock_req:
            result = client.get_vendor_quick_assessment(42, 42)

        mock_req.assert_called_once_with(
            "GET", "https://api.eu.ctrlmap.com/vendor/question/checklist",
            params={"vendorAssessmentId": "42", "assessmentLinkId": "42"},
        )
        assert result == {"totalQuestions": 10}


class TestFileMd5:
    @pytest.mark.parametrize("status", [200, 206])
    def test_range_probe(self, status: int) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = status
        response.headers = {"ETag": '"' + "AB" * 16 + '"'}
        with patch("ctrlmap_cli.client.requests.get", return_value=response) as get:
            assert _make_client().get_file_md5("https://s3.example.com/file") == "ab" * 16
        get.assert_called_once_with(
            "https://s3.example.com/file", headers={"Range": "bytes=0-0"},
            stream=True, timeout=120,
        )
        response.__exit__.assert_called_once()

    @pytest.mark.parametrize("etag", ["", '"abc-2"', 'W/"' + "a" * 32 + '"', "opaque"])
    def test_non_md5_etags(self, etag: str) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 206
        response.headers = {"ETag": etag}
        with patch("ctrlmap_cli.client.requests.get", return_value=response):
            assert _make_client().get_file_md5("https://s3.example.com/file") is None

    def test_failed_probe(self) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.status_code = 403
        with patch("ctrlmap_cli.client.requests.get", return_value=response):
            assert _make_client().get_file_md5("https://s3.example.com/file") is None
        response.__exit__.assert_called_once()
        with patch("ctrlmap_cli.client.requests.get", side_effect=requests.Timeout):
            assert _make_client().get_file_md5("https://s3.example.com/file") is None


class TestDownloadFile:
    def test_download_success(self) -> None:
        client = _make_client()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = b"PDF content"

        with patch("ctrlmap_cli.client.requests.get", return_value=mock_resp) as mock_get:
            result = client.download_file("https://s3.example.com/file.pdf")

        mock_get.assert_called_once_with("https://s3.example.com/file.pdf", timeout=120)
        assert result == b"PDF content"

    def test_download_connection_error(self) -> None:
        client = _make_client()
        with patch(
            "ctrlmap_cli.client.requests.get",
            side_effect=requests.ConnectionError("refused"),
        ):
            with pytest.raises(ApiError, match="Cannot download file"):
                client.download_file("https://s3.example.com/file.pdf")

    def test_download_request_exception(self) -> None:
        client = _make_client()
        with patch(
            "ctrlmap_cli.client.requests.get",
            side_effect=requests.RequestException("timeout"),
        ):
            with pytest.raises(ApiError, match="Failed to download file"):
                client.download_file("https://s3.example.com/file.pdf")

    def test_download_http_error(self) -> None:
        client = _make_client()
        mock_resp = MagicMock()
        mock_resp.status_code = 403

        with patch("ctrlmap_cli.client.requests.get", return_value=mock_resp):
            with pytest.raises(ApiError, match="Failed to download file \\(403\\)"):
                client.download_file("https://s3.example.com/file.pdf")


class TestPolicyStructureMutations:
    @staticmethod
    def _client() -> CtrlMapClient:
        return CtrlMapClient(AppConfig("https://api.example.com/", "example-token", "example"))

    @pytest.mark.parametrize("call_method,expected", [
        (lambda c: c.update_policy_section_title(19, 267, "Purpose"), (
            "PUT", "https://api.example.com/policy/section/title",
            {"json": {"policyId": 19, "id": 267, "title": "Purpose"}},
        )),
        (lambda c: c.create_policy_section(19), (
            "POST", "https://api.example.com/policies/sections", {"json": {"policyId": 19}},
        )),
        (lambda c: c.delete_policy_section(19, 267), (
            "DELETE", "https://api.example.com/policies/19/sections/267", {},
        )),
        (lambda c: c.swap_policy_sections(19, 267, 268), (
            "PUT", "https://api.example.com/policy/section/swap",
            {"json": {}, "params": {"policyId": "19", "sectionId1": "267", "sectionId2": "268"}},
        )),
        (lambda c: c.patch_policy(19, "review_date", "2099-01-26T12:00:00.000Z"), (
            "PATCH", "https://api.example.com/policy/",
            {"json": {"id": 19, "fieldName": "review_date", "fieldValue": "2099-01-26T12:00:00.000Z"}},
        )),
    ])
    def test_payloads_and_empty_bodies(self, call_method: Any, expected: Any) -> None:
        client = self._client()
        response = MagicMock(status_code=200, content=b" ")
        with patch.object(client._session, "request", return_value=response) as request:
            assert call_method(client) is None
        method, url, kwargs = expected
        request.assert_called_once_with(method, url, **kwargs)
        response.json.assert_not_called()

    def test_json_body_is_returned(self) -> None:
        client = self._client()
        response = MagicMock(status_code=200, content=b'{"id": 300}')
        response.json.return_value = {"id": 300}
        with patch.object(client._session, "request", return_value=response):
            assert client.create_policy_section(19) == {"id": 300}

    def test_empty_body_still_invalid_for_reads(self) -> None:
        client = self._client()
        response = MagicMock(status_code=200, content=b"")
        response.json.side_effect = ValueError("empty")
        with patch.object(client._session, "request", return_value=response):
            with pytest.raises(ApiError, match="Expected JSON"):
                client.get_policy(19)
