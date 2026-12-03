from __future__ import annotations

import re
from urllib.parse import quote
from typing import Any, Dict, Optional

import requests

from ctrlmap_cli import __version__
from ctrlmap_cli.exceptions import ApiError, AuthenticationError, RequestRejectedError
from ctrlmap_cli.models.config import AppConfig


class CtrlMapClient:
    _POLICIES_LIST_BODY: Dict[str, Any] = {
        "startpos": 0,
        "pagesize": 1000,
        "sortby": None,
        "rules": [
            {"field": "type", "operator": "=", "value": "policy"},
        ],
    }

    def __init__(self, config: AppConfig) -> None:
        self._base_url = config.api_url
        self._session = requests.Session()
        self._session.headers.update({
            "Authorization": f"Bearer {config.bearer_token}",
            "x-authprovider": "cmapjwt",
            "x-tenanturi": config.tenant_uri,
            "User-Agent": f"ctrlmap-cli/{__version__}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

    def get(self, path: str, params: Optional[Dict[str, str]] = None) -> Any:
        return self._request("GET", path, params=params)

    def post(self, path: str, json: Optional[Dict[str, Any]] = None) -> Any:
        return self._request("POST", path, json=json)

    def get_settings(self) -> Any:
        return self.get("/settings")

    def list_policies(self) -> Any:
        return self.post("/policies", json=self._POLICIES_LIST_BODY)

    def get_policy(self, policy_id: int) -> Any:
        return self.get(f"/policy/{policy_id}")

    def update_policy_section_text(self, policy_id: int, section_id: int, html: str) -> Any:
        """Accept plain HTML; ControlMap requires double URL encoding on the wire."""
        return self._request("PUT", "/policy/section/text", json={
            "policyId": policy_id, "id": section_id,
            "description": quote(quote(html, safe=""), safe=""),
        })

    def create_policy_version(
        self, policy_id: int, major_version: int, minor_version: int, notes: str = "",
    ) -> Any:
        return self._request("POST", "/policy/version/new", json={
            "entityid": policy_id, "majorVersion": major_version,
            "minorVersion": minor_version, "notes": notes,
        })

    def update_policy_section_title(self, policy_id: int, section_id: int, title: str) -> Any:
        return self._request("PUT", "/policy/section/title", allow_empty=True, json={
            "policyId": policy_id, "id": section_id, "title": title,
        })

    def create_policy_section(self, policy_id: int) -> Any:
        return self._request("POST", "/policies/sections", allow_empty=True, json={"policyId": policy_id})

    def delete_policy_section(self, policy_id: int, section_id: int) -> Any:
        return self._request("DELETE", f"/policies/{policy_id}/sections/{section_id}", allow_empty=True)

    def swap_policy_sections(self, policy_id: int, first_id: int, second_id: int) -> Any:
        return self._request("PUT", "/policy/section/swap", allow_empty=True, json={}, params={
            "policyId": str(policy_id), "sectionId1": str(first_id), "sectionId2": str(second_id),
        })

    def patch_policy(self, policy_id: int, field_name: str, field_value: Any) -> Any:
        return self._request("PATCH", "/policy/", allow_empty=True, json={
            "id": policy_id, "fieldName": field_name, "fieldValue": field_value,
        })

    _PROCEDURES_LIST_BODY: Dict[str, Any] = {
        "startpos": 0,
        "pagesize": 500,
        "sortby": None,
        "rules": [
            {"field": "type", "operator": "=", "value": "procedure"},
        ],
    }

    def list_procedures(self) -> Any:
        return self.post("/procedures", json=self._PROCEDURES_LIST_BODY)

    def get_procedure(self, procedure_id: int) -> Any:
        return self.get(f"/procedure/{procedure_id}")

    def get_procedure_controls(self, procedure_id: int) -> Any:
        return self.get(f"/procedure/{procedure_id}/controls")

    def get_procedure_requirements(self, procedure_id: int) -> Any:
        return self.get(f"/procedure/{procedure_id}/requirements")

    _RISKS_LIST_BODY: Dict[str, Any] = {
        "startpos": 0,
        "pagesize": 500,
        "rules": [],
    }

    def list_risks(self) -> Any:
        return self.post("/risks", json=self._RISKS_LIST_BODY)

    def get_risk(self, risk_id: int) -> Any:
        return self.get(f"/risks/{risk_id}")

    def get_risk_areas(self, risk_id: int) -> Any:
        return self.get("/riskarea", params={"riskId": str(risk_id)})

    _VENDORS_LIST_BODY: Dict[str, Any] = {
        "startpos": 0,
        "pagesize": 500,
        "rules": [],
    }

    def list_vendors(self) -> Any:
        return self.post("/vendors", json=self._VENDORS_LIST_BODY)

    def get_vendor(self, vendor_id: int) -> Any:
        return self.get(f"/vendor/{vendor_id}")

    def get_vendor_risks(self, vendor_id: int) -> Any:
        return self.get("/vendor/risks", params={"vendorId": str(vendor_id)})

    def get_vendor_hyperlinks(self, vendor_id: int) -> Any:
        return self.get("/vendor/hyperlinks", params={"vendorId": str(vendor_id)})

    def get_vendor_contacts(self, vendor_id: int) -> Any:
        return self.get("/vendor/contacts", params={"vendorId": str(vendor_id)})

    def get_activities(self, entity_id: int, entity_type: str) -> Any:
        return self.get("/audittrail", params={
            "entityId": str(entity_id),
            "entityType": entity_type,
        })

    def get_vendor_quick_assessment(self, assessment_id: int, link_id: int) -> Any:
        return self.get(
            "/vendor/question/checklist",
            params={
                "vendorAssessmentId": str(assessment_id),
                "assessmentLinkId": str(link_id),
            },
        )

    def get_file_md5(self, url: str) -> Optional[str]:
        """Probe an attachment's ETag without downloading its body.

        Multipart and other non-MD5 ETags cannot be compared to local MD5s.
        An unsuccessful probe falls back to the normal download flow.
        """
        try:
            with requests.get(
                url, headers={"Range": "bytes=0-0"}, stream=True, timeout=120,
            ) as response:
                if response.status_code not in (200, 206):
                    return None
                etag = response.headers.get("ETag", "").strip().strip('"')
                if re.fullmatch(r"[0-9a-fA-F]{32}", etag):
                    return etag.lower()
        except requests.RequestException:
            pass
        return None

    def download_file(self, url: str) -> bytes:
        """Download a file from a URL (e.g. pre-signed S3 URL).

        Uses a plain GET request without authentication headers.
        """
        try:
            response = requests.get(url, timeout=120)
        except requests.ConnectionError as exc:
            raise ApiError(
                f"Cannot download file from {url}. "
                "Check your network connection."
            ) from exc
        except requests.RequestException as exc:
            raise ApiError(
                f"Failed to download file from {url}."
            ) from exc

        if response.status_code >= 400:
            raise ApiError(
                f"Failed to download file ({response.status_code}) from {url}."
            )

        return response.content

    def _request(self, method: str, path: str, allow_empty: bool = False, **kwargs: Any) -> Any:
        normalized_path = path.lstrip("/")
        url = self._base_url + normalized_path
        try:
            response = self._session.request(method, url, **kwargs)
        except requests.ConnectionError as exc:
            raise ApiError(
                f"Cannot connect to {self._base_url}. "
                "Check your network connection and API URL."
            ) from exc
        except requests.RequestException as exc:
            raise ApiError(
                f"Cannot connect to {self._base_url}. "
                "Check your network connection and API URL."
            ) from exc

        if response.status_code in (401, 403):
            raise AuthenticationError(
                "Authentication failed. Your bearer token may have expired. "
                "Run ctrlmap-cli session renew to set a new token."
            )
        if response.status_code == 404:
            raise RequestRejectedError(
                f"Resource not found: {normalized_path}. "
                "The ControlMap API may have changed."
            )
        if response.status_code >= 500:
            raise ApiError(
                f"ControlMap server error ({response.status_code}). "
                "Please try again later."
            )

        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            raise RequestRejectedError(
                f"ControlMap API request failed ({response.status_code}) for {normalized_path}. "
                "Please verify the request and try again."
            ) from exc

        if allow_empty and not response.content.strip():
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(
                f"Invalid response from ControlMap API for {normalized_path}. Expected JSON data."
            ) from exc
