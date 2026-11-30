from __future__ import annotations

import getpass
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Type

import click
import typer

from ctrlmap_cli import __version__
from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.config import read_config, write_config
from ctrlmap_cli.exceptions import ConfigError
from ctrlmap_cli.exporters.base import BaseExporter
from ctrlmap_cli.exporters.governance import GovernanceExporter
from ctrlmap_cli.exporters.policies import PoliciesExporter
from ctrlmap_cli.exporters.procedures import ProceduresExporter
from ctrlmap_cli.exporters.risks import RisksExporter
from ctrlmap_cli.exporters.vendors import VendorsExporter
from ctrlmap_cli.models.config import AppConfig

_SUBDIRS = ("govs", "pols", "pros", "risks", "vendors")
_HELP_OPTIONS = {"help_option_names": ["-h", "--help"]}


app = typer.Typer(
    help="Unofficial command-line client for ControlMap data export.",
    context_settings=_HELP_OPTIONS,
    pretty_exceptions_enable=False,
)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"ctrlmap-cli {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", callback=_version, is_eager=True, help="Show version and exit."),
) -> None:
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


@app.command("init", context_settings=_HELP_OPTIONS)
def _run_init(api_url: str = typer.Argument(..., help="ControlMap HTTPS API base URL.")) -> None:
    """Initialize configuration and export directories in the current folder."""
    if not api_url.startswith("https://"):
        raise ConfigError("API URL must start with https://")

    bearer_token = getpass.getpass("Enter your bearer token: ")
    if not bearer_token.strip():
        raise ConfigError("Bearer token cannot be empty.")

    tenant_uri = input(
        "Enter your tenant ID "
        "(the subdomain before .app.eu.ctrlmap.com, e.g. 'example'): "
    )
    if not tenant_uri.strip():
        raise ConfigError("Tenant ID cannot be empty.")

    config = AppConfig(
        api_url=api_url,
        bearer_token=bearer_token.strip(),
        tenant_uri=tenant_uri.strip(),
    )

    cwd = Path.cwd()
    write_config(cwd, config)

    for subdir in _SUBDIRS:
        (cwd / subdir).mkdir(exist_ok=True)

    print("Configuration saved to .ctrlmap-cli.ini")
    print("Created directories: " + ", ".join(f"{d}/" for d in _SUBDIRS))


@dataclass(frozen=True)
class ExportDomain:
    name: str
    subdir: str
    prefix: str
    exporter: Type[BaseExporter]


def _domains() -> List[ExportDomain]:
    return [
        ExportDomain("governance", "govs", "GOV", GovernanceExporter),
        ExportDomain("policies", "pols", "POL", PoliciesExporter),
        ExportDomain("procedures", "pros", "PRO", ProceduresExporter),
        ExportDomain("risks", "risks", "RSK", RisksExporter),
        ExportDomain("vendors", "vendors", "VND", VendorsExporter),
    ]


@app.command("export-all", context_settings=_HELP_OPTIONS)
def export_all(
    force: bool = typer.Option(False, "--force", help="Overwrite existing files without confirmation."),
    keep_raw_json: bool = typer.Option(False, "--keep-raw-json", help="Also write raw JSON alongside Markdown."),
) -> None:
    """Export all five domains into the current folder."""
    cwd = Path.cwd()
    client = CtrlMapClient(read_config(cwd))
    for domain in _domains():
        domain.exporter(client, cwd / domain.subdir, force=force, keep_raw_json=keep_raw_json).export()


def _domain_app(name: str) -> typer.Typer:
    """Build a command group with room for future domain-specific operations."""
    group = typer.Typer(help=f"Manage {name}.", context_settings=_HELP_OPTIONS)

    @group.callback(invoke_without_command=True)
    def show_help(ctx: typer.Context) -> None:
        if ctx.invoked_subcommand is None:
            typer.echo(ctx.get_help())

    @group.command("export", context_settings=_HELP_OPTIONS)
    def export(
        code: Optional[str] = typer.Argument(None, help="Item code or number; omit to export all items."),
        force: bool = typer.Option(False, "--force", help="Overwrite existing files without confirmation."),
        keep_raw_json: bool = typer.Option(False, "--keep-raw-json", help="Also write raw JSON alongside Markdown."),
    ) -> None:
        """Export all items, or one item by CODE, and update the index."""
        domain = next(item for item in _domains() if item.name == name)
        if code is not None:
            try:
                code, _ = BaseExporter._parse_item_code(code, domain.prefix)
            except ValueError as exc:
                raise typer.BadParameter(str(exc), param_hint="CODE") from exc
        cwd = Path.cwd()
        client = CtrlMapClient(read_config(cwd))
        exporter = domain.exporter(client, cwd / domain.subdir, force=force, keep_raw_json=keep_raw_json)
        if code is None:
            exporter.export()
        else:
            exporter.export_single(code)

    return group


for _domain in _domains():
    app.add_typer(_domain_app(_domain.name), name=_domain.name)


def main() -> None:
    try:
        exit_code = app(prog_name="ctrlmap-cli", standalone_mode=False)
        if exit_code == 130:
            raise KeyboardInterrupt
        if exit_code:
            raise SystemExit(exit_code)
    except click.ClickException as exc:
        exc.show()
        raise SystemExit(exc.exit_code) from exc
    except click.Abort as exc:
        raise KeyboardInterrupt from exc
