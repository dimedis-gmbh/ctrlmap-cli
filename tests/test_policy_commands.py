from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from ctrlmap_cli.cli import app, main
from ctrlmap_cli.exceptions import ApiError, CtrlMapError
from ctrlmap_cli.policy_operations import VersionResult

runner = CliRunner()


@pytest.mark.parametrize("args", [
    ["get", "-h"], ["update", "-h"], ["versions"], ["versions", "-h"], ["versions", "create", "-h"],
])
def test_policy_help_without_config(args: list) -> None:
    with patch("ctrlmap_cli.cli.read_config") as config:
        result = runner.invoke(app, ["policies", *args])
    assert result.exit_code == 0, result.exception
    assert "Usage:" in result.output
    config.assert_not_called()


@pytest.mark.parametrize("flags", [[], ["--json"], ["--decode-html"], ["--json", "--decode-html"]])
def test_get_json(flags: list) -> None:
    detail: Dict[str, Any] = {
        "id": 19, "sections": [{"id": 267, "description": "%253Cp%253EHello%253C%252Fp%253E"}],
    }
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        factory.return_value.get.return_value = detail
        result = runner.invoke(app, ["policies", "get", "5", *flags])
    assert result.exit_code == 0, result.exception
    data = json.loads(result.stdout)
    assert data["id"] == 19
    assert data["sections"][0]["description"] == (
        "<p>Hello</p>" if "--decode-html" in flags else detail["sections"][0]["description"]
    )
    factory.return_value.get.assert_called_once_with("POL-5")


@pytest.mark.parametrize("use_file", [True, False])
def test_update_preserves_utf8_html(use_file: bool, tmp_path: Path) -> None:
    html = "<p>Grüße &amp; &nbsp; 50%</p>\r\n"
    args = ["policies", "update", "5", "--section-id", "267"]
    if use_file:
        path = tmp_path / "update.html"
        path.write_bytes(html.encode("utf-8"))
        args.extend(["--from-file", str(path)])
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, args, input=html.encode("utf-8"))
    assert result.exit_code == 0, result.exception
    factory.return_value.update.assert_called_once_with("POL-5", 267, html)
    assert "verified" in result.output


@pytest.mark.parametrize("payload", [b"", b" \r\n", b"\xff"])
def test_invalid_input_prevents_api_calls(payload: bytes) -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", "update", "5", "--section-id", "267"], input=payload)
    assert result.exit_code != 0
    factory.assert_not_called()


def test_no_input_on_terminal() -> None:
    with patch("ctrlmap_cli.cli.sys.stdin") as stdin, patch("sys.argv", [
        "ctrlmap-cli", "policies", "update", "5", "--section-id", "267",
    ]), patch("ctrlmap_cli.cli._policy_operations") as factory:
        stdin.isatty.return_value = True
        with pytest.raises(SystemExit) as error:
            main()
    assert error.value.code == 2
    stdin.read.assert_not_called()
    factory.assert_not_called()


def test_missing_file(tmp_path: Path) -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", "update", "5", "--section-id", "267",
                                     "--from-file", str(tmp_path / "missing.html")])
    assert isinstance(result.exception, CtrlMapError)
    factory.assert_not_called()


@pytest.mark.parametrize("args", [
    ["get", "bad"], ["update", "5"], ["update", "5", "--section-id", "0"],
    ["versions", "create", "5"], ["versions", "create", "5", "--major", "--minor"],
])
def test_invalid_args(args: list) -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", *args])
    assert result.exit_code == 2, result.exception
    factory.assert_not_called()


@pytest.mark.parametrize("major,notes", [(True, ""), (False, "Clarify purpose")])
def test_create_version(major: bool, notes: str) -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        factory.return_value.create_version.return_value = VersionResult(25, 2, 0, "901, 902")
        args = ["policies", "versions", "create", "5", "--major" if major else "--minor"]
        if notes:
            args.extend(["--notes", notes])
        result = runner.invoke(app, args)
    assert result.exit_code == 0, result.exception
    factory.return_value.create_version.assert_called_once_with("POL-5", major, notes)
    assert "policy ID 25" in result.output
    assert "901, 902" in result.output
    factory.return_value.update.assert_not_called()


def test_verification_failure_exit_and_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from ctrlmap_cli.__main__ import main as entrypoint
    path = tmp_path / "input.html"
    path.write_text("<p>Example</p>", encoding="utf-8")
    with patch("sys.argv", ["ctrlmap-cli", "policies", "update", "5", "--section-id", "267",
                            "--from-file", str(path)]), patch("ctrlmap_cli.cli._policy_operations") as factory:
        factory.return_value.update.side_effect = ApiError("Update submitted; verification failed")
        with pytest.raises(SystemExit) as error:
            entrypoint()
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Update submitted; verification failed" in captured.err
    assert "<p>Example</p>" not in captured.err


def test_policy_client_configuration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with patch("ctrlmap_cli.cli.read_config") as config, patch("ctrlmap_cli.cli.CtrlMapClient") as cls:
        cls.return_value.list_policies.return_value = [{"id": 19, "policyCode": "POL-5"}]
        cls.return_value.get_policy.return_value = {"id": 19, "policyCode": "POL-5"}
        result = runner.invoke(app, ["policies", "get", "5"])
    assert result.exit_code == 0, result.exception
    config.assert_called_once_with(tmp_path)
    cls.assert_called_once_with(config.return_value)


def test_client_mutation_payloads() -> None:
    from ctrlmap_cli.client import CtrlMapClient
    from ctrlmap_cli.models.config import AppConfig
    from urllib.parse import quote
    client = CtrlMapClient(AppConfig("https://api.example.com/", "example-token", "example"))
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {"id": 267}
    html = "<p>Grüße &amp; 50%</p>\r\n"
    with patch.object(client._session, "request", return_value=response) as request:
        assert client.update_policy_section_text(19, 267, html) == {"id": 267}
        request.assert_called_once_with("PUT", "https://api.example.com/policy/section/text", json={
            "policyId": 19, "id": 267, "description": quote(quote(html, safe=""), safe=""),
        })
        request.reset_mock()
        client.create_policy_version(19, 2, 0)
        request.assert_called_once_with("POST", "https://api.example.com/policy/version/new", json={
            "entityid": 19, "majorVersion": 2, "minorVersion": 0, "notes": "",
        })
    assert client._session.headers["x-authprovider"] == "cmapjwt"
