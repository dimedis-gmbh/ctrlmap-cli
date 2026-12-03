from __future__ import annotations

import getpass
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Type

import click
import typer

from ctrlmap_cli import __version__
from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.config import read_config, write_config
from ctrlmap_cli.exceptions import ConfigError, CtrlMapError
from ctrlmap_cli.exporters.base import BaseExporter
from ctrlmap_cli.exporters.governance import GovernanceExporter
from ctrlmap_cli.exporters.policies import PoliciesExporter
from ctrlmap_cli.exporters.procedures import ProceduresExporter
from ctrlmap_cli.exporters.risks import RisksExporter
from ctrlmap_cli.exporters.vendors import VendorsExporter
from ctrlmap_cli.models.config import AppConfig
from ctrlmap_cli.policy_operations import PolicyOperations, decoded_policy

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


def _policy_code(code: str) -> str:
    try:
        return BaseExporter._parse_item_code(code, "POL")[0]
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="CODE") from exc


def _policy_operations() -> PolicyOperations:
    return PolicyOperations(CtrlMapClient(read_config(Path.cwd())))


def _read_html(from_file: Optional[Path]) -> str:
    try:
        if from_file is not None:
            html = from_file.read_bytes().decode("utf-8")
        else:
            if sys.stdin.isatty():
                raise typer.BadParameter("Provide --from-file PATH or pipe UTF-8 HTML into stdin.")
            html = sys.stdin.buffer.read().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise CtrlMapError("Cannot read UTF-8 HTML input. Check the file, encoding, or stdin stream.") from exc
    if not html.strip():
        raise typer.BadParameter("HTML input must not be empty or whitespace-only.")
    return html


def _register_policy_commands(group: typer.Typer) -> None:
    @group.command("get", context_settings=_HELP_OPTIONS)
    def get_policy(
        code: str = typer.Argument(..., help="Policy code or number."),
        json_output: bool = typer.Option(False, "--json", help="Return JSON (the default)."),
        decode_html: bool = typer.Option(False, "--decode-html", help="Decode section descriptions to HTML."),
    ) -> None:
        """Fetch policy JSON without writing export files."""
        full_code = _policy_code(code)
        detail = _policy_operations().get(full_code)
        if decode_html:
            detail = decoded_policy(detail)
        typer.echo(json.dumps(detail, ensure_ascii=False, indent=2))

    @group.command("update", context_settings=_HELP_OPTIONS)
    def update_policy(
        code: str = typer.Argument(..., help="Policy code or number."),
        section_id: int = typer.Option(..., "--section-id", min=1, help="Existing section ID in the current draft."),
        from_file: Optional[Path] = typer.Option(None, "--from-file", help="UTF-8 HTML file; omit to read stdin."),
    ) -> None:
        """Replace one current draft section's text with HTML and verify it."""
        full_code = _policy_code(code)
        html = _read_html(from_file)
        _policy_operations().update(full_code, section_id, html)
        typer.echo(f"Updated {full_code} section {section_id}; verified.")

    versions = typer.Typer(help="Create policy draft versions.", context_settings=_HELP_OPTIONS)

    @versions.callback(invoke_without_command=True)
    def versions_help(ctx: typer.Context) -> None:
        if ctx.invoked_subcommand is None:
            typer.echo(ctx.get_help())

    @versions.command("create", context_settings=_HELP_OPTIONS)
    def create_version(
        code: str = typer.Argument(..., help="Policy code or number."),
        major: bool = typer.Option(False, "--major", help="Increment major revision and reset minor to zero."),
        minor: bool = typer.Option(False, "--minor", help="Increment minor revision."),
        notes: str = typer.Option("", "--notes", help="Optional revision notes."),
    ) -> None:
        """Create a draft from a current published policy; never update section text."""
        full_code = _policy_code(code)
        if major == minor:
            raise typer.BadParameter("Choose exactly one of --major or --minor.")
        result = _policy_operations().create_version(full_code, major, notes)
        typer.echo(
            f"Created {full_code} version {result.major}.{result.minor}; policy ID {result.policy_id}; verified."
        )
        typer.echo(f"Current section IDs: {result.section_ids or '(none)'}. Use these IDs for subsequent updates.")

    group.add_typer(versions, name="versions")


for _domain in _domains():
    _group = _domain_app(_domain.name)
    if _domain.name == "policies":
        _register_policy_commands(_group)
    app.add_typer(_group, name=_domain.name)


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
