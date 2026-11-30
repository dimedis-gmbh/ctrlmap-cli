from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from ctrlmap_cli import __version__
from ctrlmap_cli.cli import app, main, _SUBDIRS
from ctrlmap_cli.config import CONFIG_FILENAME, read_config
from ctrlmap_cli.exceptions import ConfigError

runner = CliRunner()
DOMAINS = ["governance", "policies", "procedures", "risks", "vendors"]


@pytest.mark.parametrize("args", [
    [], ["--help"], ["-h"], ["init", "-h"], ["export-all", "-h"],
] + [[name] for name in DOMAINS]
                         + [[name, alias] for name in DOMAINS for alias in ("-h", "--help")]
                         + [[name, "export", alias] for name in DOMAINS for alias in ("-h", "--help")])
def test_help_needs_no_config(args: List[str]) -> None:
    with patch("ctrlmap_cli.cli.read_config") as config:
        result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output
    config.assert_not_called()


def test_version() -> None:
    with patch("ctrlmap_cli.cli.read_config") as config:
        result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == f"ctrlmap-cli {__version__}"
    config.assert_not_called()


@pytest.mark.parametrize("args", [
    ["--copy-all"], ["--init", "https://api.example.com"], ["unknown"],
    ["policies", "export", "GOV-1"], ["policies", "export", "bad"],
    ["policies", "export", "POL-1", "POL-2"], ["--force", "export-all"],
    ["init"], ["export-all", "--unknown"],
])
def test_invalid_arguments(args: List[str]) -> None:
    with patch("ctrlmap_cli.cli.read_config") as config:
        result = runner.invoke(app, args)
    assert result.exit_code == 2
    config.assert_not_called()


@pytest.mark.parametrize("domain,prefix,exporter,subdir", [
    ("governance", "GOV", "GovernanceExporter", "govs"),
    ("policies", "POL", "PoliciesExporter", "pols"),
    ("procedures", "PRO", "ProceduresExporter", "pros"),
    ("risks", "RSK", "RisksExporter", "risks"),
    ("vendors", "VND", "VendorsExporter", "vendors"),
])
@pytest.mark.parametrize("code", [None, "3", "full"])
def test_export_routing(
    domain: str, prefix: str, exporter: str, subdir: str, code: str,
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    args = [domain, "export"]
    if code is not None:
        args.append(f"{prefix}-3" if code == "full" else code)
    args.extend(["--force", "--keep-raw-json"])
    with patch("ctrlmap_cli.cli.read_config"), patch("ctrlmap_cli.cli.CtrlMapClient") as client, \
            patch(f"ctrlmap_cli.cli.{exporter}") as cls:
        result = runner.invoke(app, args)
    assert result.exit_code == 0, result.exception
    cls.assert_called_once_with(client.return_value, tmp_path / subdir, force=True, keep_raw_json=True)
    if code is None:
        cls.return_value.export.assert_called_once_with()
    else:
        cls.return_value.export_single.assert_called_once_with(f"{prefix}-3")


@pytest.mark.parametrize("args", [["export-all"]] + [[name, "export"] for name in DOMAINS])
def test_export_requires_config(args: List[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, args)
    assert result.exit_code != 0
    assert isinstance(result.exception, ConfigError)


def test_init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "govs").mkdir()
    with patch("ctrlmap_cli.cli.getpass.getpass", return_value="example-token"), \
            patch("builtins.input", return_value="example"):
        result = runner.invoke(app, ["init", "https://api.example.com"])
    assert result.exit_code == 0, result.exception
    assert "Configuration saved" in result.output
    assert "Created directories" in result.output
    for subdir in _SUBDIRS:
        assert (tmp_path / subdir).is_dir()
    config = read_config(tmp_path)
    assert config.api_url == "https://api.example.com/"
    assert config.bearer_token == "example-token"
    assert config.tenant_uri == "example"


@pytest.mark.parametrize("url,token,tenant,message", [
    ("http://api.example.com", "token", "example", "must start with https://"),
    ("https://api.example.com", "", "example", "Bearer token cannot be empty"),
    ("https://api.example.com", "token", "", "Tenant ID cannot be empty"),
])
def test_init_errors(url: str, token: str, tenant: str, message: str) -> None:
    with patch("ctrlmap_cli.cli.getpass.getpass", return_value=token), \
            patch("builtins.input", return_value=tenant):
        result = runner.invoke(app, ["init", url])
    assert isinstance(result.exception, ConfigError)
    assert message in str(result.exception)


def test_main_usage_error() -> None:
    with patch("sys.argv", ["ctrlmap-cli", "unknown"]), pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


@pytest.mark.parametrize("exception", [KeyboardInterrupt, EOFError])
def test_main_interrupt(exception: type) -> None:
    with patch("sys.argv", ["ctrlmap-cli", "init", "https://api.example.com"]), \
            patch("ctrlmap_cli.cli.getpass.getpass", side_effect=exception), \
            pytest.raises(KeyboardInterrupt):
        main()


def test_shell_completion() -> None:
    with patch("shellingham.detect_shell", return_value=("bash", "/bin/bash")):
        result = runner.invoke(app, ["--show-completion"])
    assert result.exit_code == 0, result.exception
    assert "complete" in result.output


@pytest.mark.parametrize("operation", ["init", "missing-config"])
def test_subprocess(operation: str, tmp_path: Path) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    args = ["init", "https://api.example.com"] if operation == "init" else ["policies", "export"]
    completed = subprocess.run(
        [sys.executable, "-m", "ctrlmap_cli", *args], cwd=tmp_path, env=env,
        input="example-token\nexample\n", text=True, capture_output=True, check=False,
    )
    assert "Traceback" not in completed.stderr
    if operation == "init":
        assert completed.returncode == 0, completed.stderr
        assert (tmp_path / CONFIG_FILENAME).is_file()
    else:
        assert completed.returncode == 1
        assert "ctrlmap-cli init" in completed.stderr
