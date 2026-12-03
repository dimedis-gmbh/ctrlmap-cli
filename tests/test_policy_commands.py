from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Dict
from unittest.mock import ANY, MagicMock, patch

import click
import pytest
from typer.testing import CliRunner

from ctrlmap_cli.cli import app, main
from ctrlmap_cli.exceptions import ApiError, CtrlMapError
from ctrlmap_cli.policy_operations import PolicyChanges, VersionResult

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


@pytest.mark.parametrize("args", [
    ["sections"], ["sections", "-h"], ["sections", "create", "-h"], ["sections", "rename", "-h"],
    ["sections", "delete", "-h"], ["sections", "swap", "-h"], ["set", "-h"],
])
def test_structure_help_without_config(args: list) -> None:
    with patch("ctrlmap_cli.cli.read_config") as config:
        result = runner.invoke(app, ["policies", *args])
    assert result.exit_code == 0, result.exception
    assert "Usage:" in result.output
    config.assert_not_called()


@pytest.mark.parametrize("use_file", [False, True])
def test_sections_create(use_file: bool, tmp_path: Path) -> None:
    html = "<p>Annex</p>\r\n"
    args = ["policies", "sections", "create", "5", "--title", "  Annex  "]
    if use_file:
        path = tmp_path / "annex.html"
        path.write_bytes(html.encode("utf-8"))
        args.extend(["--from-file", str(path)])
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        factory.return_value.create_section.return_value = 269
        result = runner.invoke(app, args)
    assert result.exit_code == 0, result.exception
    factory.return_value.create_section.assert_called_once_with(
        "POL-5", "Annex", html if use_file else None, progress=ANY,
    )
    assert "Created POL-5 section 269 at the end; verified." in result.output


def test_sections_rename() -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", "sections", "rename", "5", "--section-id", "267", "--title", "Intent"])
    assert result.exit_code == 0, result.exception
    factory.return_value.rename_section.assert_called_once_with("POL-5", 267, "Intent")
    assert "verified" in result.output


def test_sections_swap() -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", "sections", "swap", "5", "--first-id", "267", "--second-id", "268"])
    assert result.exit_code == 0, result.exception
    factory.return_value.swap_sections.assert_called_once_with("POL-5", 267, 268)


@pytest.mark.parametrize("args", [
    ["sections", "create", "5"], ["sections", "create", "5", "--title", " "],
    ["sections", "create", "5", "--title", "A\nB"], ["sections", "create", "5", "--title", "A\u2028B"],
    ["set", "5", "--name", "A\u2029B"], ["sections", "rename", "5", "--title", "Intent"],
    ["sections", "rename", "5", "--section-id", "267", "--title", "\t"],
    ["sections", "delete", "5"], ["sections", "delete", "5", "--section-id", "0", "--yes"],
    ["sections", "swap", "5", "--first-id", "267"],
    ["sections", "swap", "5", "--first-id", "267", "--second-id", "267"],
    ["set", "5"], ["set", "5", "--name", " "], ["set", "5", "--code", "abc"], ["set", "5", "--code", "0"],
    ["set", "5", "--code", "POL-1-2"], ["set", "5", "--review-date", "2099-13-01"],
    ["set", "5", "--review-date", "20990126"], ["set", "5", "--review-date", "2000-01-01"],
    ["set", "bad", "--name", "Renamed"],
])
def test_invalid_structure_args(args: list) -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", *args])
    assert result.exit_code == 2, result.output
    factory.assert_not_called()


def test_delete_with_yes() -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        result = runner.invoke(app, ["policies", "sections", "delete", "5", "--section-id", "267", "--yes"])
    assert result.exit_code == 0, result.exception
    factory.return_value.editable_section.assert_called_once_with("POL-5", 267)
    factory.return_value.delete_section.assert_called_once_with("POL-5", 267)
    assert "Deleted POL-5 section 267; verified." in result.output


@pytest.mark.parametrize("answer,exit_code", [("y\n", 0), ("n\n", 1), ("\n", 1)])
def test_delete_prompt(answer: str, exit_code: int) -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory, patch(
        "ctrlmap_cli.cli._stdin_is_terminal", return_value=True,
    ):
        factory.return_value.editable_section.return_value = {"id": 267, "title": "Purpose"}
        result = runner.invoke(app, ["policies", "sections", "delete", "5", "--section-id", "267"], input=answer)
    assert result.exit_code == exit_code, result.output
    assert "Delete POL-5 section 267 'Purpose'? This may be irreversible." in result.output
    assert factory.return_value.delete_section.called is (exit_code == 0)
    if exit_code:
        assert "nothing was deleted" in result.output


def test_delete_prompt_interrupt_exits_130() -> None:
    from ctrlmap_cli.__main__ import main as entrypoint
    with patch("sys.argv", ["ctrlmap-cli", "policies", "sections", "delete", "5", "--section-id", "267"]), \
            patch("ctrlmap_cli.cli._policy_operations") as factory, \
            patch("ctrlmap_cli.cli._stdin_is_terminal", return_value=True), \
            patch("ctrlmap_cli.cli.typer.confirm", side_effect=click.Abort):
        with pytest.raises(SystemExit) as error:
            entrypoint()
    assert error.value.code == 130
    factory.return_value.delete_section.assert_not_called()


def test_set_policy() -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory:
        factory.return_value.set_metadata.return_value = "POL-6"
        result = runner.invoke(app, [
            "policies", "set", "5", "--name", " Renamed ", "--code", "pol-06", "--review-date", "2099-01-26",
        ])
    assert result.exit_code == 0, result.exception
    factory.return_value.set_metadata.assert_called_once_with(
        "POL-5", PolicyChanges(name="Renamed", code="POL-6", review_date=date(2099, 1, 26)), progress=ANY,
    )
    assert "Updated POL-6 name, review date, code; verified." in result.output


def test_set_policy_operational_failure(capsys: pytest.CaptureFixture[str]) -> None:
    from ctrlmap_cli.__main__ import main as entrypoint
    with patch("sys.argv", ["ctrlmap-cli", "policies", "set", "5", "--name", "Renamed"]), \
            patch("ctrlmap_cli.cli._policy_operations") as factory:
        factory.return_value.set_metadata.side_effect = ApiError("Policy update submitted; verification failed")
        with pytest.raises(SystemExit) as error:
            entrypoint()
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "verification failed" in captured.err


def test_delete_without_terminal_requires_yes(capsys: pytest.CaptureFixture[str]) -> None:
    with patch("sys.argv", ["ctrlmap-cli", "policies", "sections", "delete", "5", "--section-id", "267"]), \
            patch("ctrlmap_cli.cli._stdin_is_terminal", return_value=False), \
            patch("ctrlmap_cli.cli._policy_operations") as factory, pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "Confirm deletion interactively or pass --yes." in capsys.readouterr().err
    factory.assert_not_called()


def test_delete_prompt_neutralizes_control_characters() -> None:
    with patch("ctrlmap_cli.cli._policy_operations") as factory, patch(
        "ctrlmap_cli.cli._stdin_is_terminal", return_value=True,
    ):
        factory.return_value.editable_section.return_value = {"id": 267, "title": "Pur\x1b[2Jpose\nX"}
        result = runner.invoke(app, ["policies", "sections", "delete", "5", "--section-id", "267"], input="n\n")
    assert result.exit_code == 1
    assert "'Pur?[2Jpose?X'" in result.output
    assert "\x1b" not in result.output


@pytest.mark.parametrize("command,method,message", [
    (["sections", "create", "5", "--title", "Annex"], "create_section", "Created section 269"),
    (["set", "5", "--name", "Renamed", "--code", "6"], "set_metadata", "Submitted name change."),
])
def test_interrupted_multi_step_reports_progress(
    command: list, method: str, message: str, capsys: pytest.CaptureFixture[str],
) -> None:
    from ctrlmap_cli.__main__ import main as entrypoint

    def interrupted(*args: Any, progress: Any) -> None:
        progress(message)
        raise KeyboardInterrupt

    with patch("sys.argv", ["ctrlmap-cli", "policies", *command]), \
            patch("ctrlmap_cli.cli._policy_operations") as factory:
        getattr(factory.return_value, method).side_effect = interrupted
        with pytest.raises(SystemExit) as error:
            entrypoint()
    assert error.value.code == 130
    assert message in capsys.readouterr().err
