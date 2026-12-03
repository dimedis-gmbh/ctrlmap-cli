from __future__ import annotations

import getpass
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import List, Optional, Type

import click
import typer

from ctrlmap_cli import __version__
from ctrlmap_cli.client import CtrlMapClient
from ctrlmap_cli.config import CONFIG_FILENAME, read_config, write_config
from ctrlmap_cli.exceptions import AuthenticationError, ConfigError, CtrlMapError
from ctrlmap_cli.exporters.base import BaseExporter
from ctrlmap_cli.exporters.governance import GovernanceExporter
from ctrlmap_cli.exporters.policies import PoliciesExporter
from ctrlmap_cli.exporters.procedures import ProceduresExporter
from ctrlmap_cli.exporters.risks import RisksExporter
from ctrlmap_cli.exporters.vendors import VendorsExporter
from ctrlmap_cli.models.config import AppConfig
from ctrlmap_cli.policy_operations import PolicyChanges, PolicyOperations, decoded_policy
from ctrlmap_cli.session import fetch_session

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


@app.command("version", context_settings=_HELP_OPTIONS)
def show_version() -> None:
    """Show the version."""
    typer.echo(f"ctrlmap-cli {__version__}")


session_app = typer.Typer(
    help="Test the connection, or renew the bearer token with 'session renew'.",
    context_settings=_HELP_OPTIONS,
)


@session_app.callback(invoke_without_command=True)
def session_status(ctx: typer.Context) -> None:
    """Test the connection and show organization and tenant."""
    if ctx.invoked_subcommand is None:
        info = fetch_session(CtrlMapClient(read_config(Path.cwd())))
        for line in info.lines():
            typer.echo(line)


@session_app.command("renew", context_settings=_HELP_OPTIONS)
def session_renew() -> None:
    """Ask for a new bearer token, test it, and save it in the configuration."""
    cwd = Path.cwd()
    current = read_config(cwd)
    bearer_token = re.sub(r"^bearer\s+", "", getpass.getpass("Enter your new bearer token: ").strip(), flags=re.I)
    if not bearer_token:
        raise ConfigError("Bearer token cannot be empty. The configuration was not changed.")
    config = AppConfig(api_url=current.api_url, bearer_token=bearer_token, tenant_uri=current.tenant_uri)
    try:
        info = fetch_session(CtrlMapClient(config))
    except AuthenticationError as exc:
        raise AuthenticationError(
            "ControlMap rejected the new token. The configuration was not changed. "
            "Copy a current bearer token and run ctrlmap-cli session renew again."
        ) from exc
    except CtrlMapError as exc:
        raise type(exc)(
            "The new token was not saved; the configuration was not changed. "
            "Check that you copied the complete token: ControlMap answers malformed tokens with a server error. "
            f"Details: {exc}"
        ) from exc
    write_config(cwd, config)
    typer.echo(f"Bearer token updated in {CONFIG_FILENAME}.")
    for line in info.lines():
        typer.echo(line)


app.add_typer(session_app, name="session")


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


def _stdin_is_terminal() -> bool:
    return sys.stdin.isatty()


def _read_html(from_file: Optional[Path]) -> str:
    try:
        if from_file is not None:
            html = from_file.read_bytes().decode("utf-8")
        else:
            if _stdin_is_terminal():
                raise typer.BadParameter("Provide --from-file PATH or pipe UTF-8 HTML into stdin.")
            html = sys.stdin.buffer.read().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise CtrlMapError("Cannot read UTF-8 HTML input. Check the file, encoding, or stdin stream.") from exc
    if not html.strip():
        raise typer.BadParameter("HTML input must not be empty or whitespace-only.")
    return html


_LINE_BREAKING = ("Cc", "Zl", "Zp")


def _single_line(value: str, hint: str) -> str:
    value = value.strip()
    if not value or any(unicodedata.category(char) in _LINE_BREAKING for char in value):
        raise typer.BadParameter("Provide nonblank single-line text without control characters.", param_hint=hint)
    return value


def _printable(value: str) -> str:
    """Neutralize control characters in API-provided text before showing it in the terminal."""
    return "".join("?" if unicodedata.category(char) in _LINE_BREAKING else char for char in value)


def _progress(message: str) -> None:
    typer.echo(message, err=True)


def _new_policy_code(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    try:
        code, number = BaseExporter._parse_item_code(value, "POL")
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--code") from exc
    if number < 1:
        raise typer.BadParameter("Policy numbers start at 1.", param_hint="--code")
    return code


def _review_date(value: Optional[str]) -> Optional[date]:
    if value is None:
        return None
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        result = date.fromisoformat(value)
    except ValueError as exc:
        raise typer.BadParameter("Use a valid date in YYYY-MM-DD format.", param_hint="--review-date") from exc
    if result < date.today():
        raise typer.BadParameter("The review date must not be in the past.", param_hint="--review-date")
    return result


def _register_section_commands(group: typer.Typer) -> None:
    sections = typer.Typer(
        help="Create, rename, delete, and reorder sections of a current draft policy.",
        context_settings=_HELP_OPTIONS,
    )

    @sections.callback(invoke_without_command=True)
    def sections_help(ctx: typer.Context) -> None:
        if ctx.invoked_subcommand is None:
            typer.echo(ctx.get_help())

    @sections.command("create", context_settings=_HELP_OPTIONS)
    def create_section(
        code: str = typer.Argument(..., help="Policy code or number."),
        title: str = typer.Option(..., "--title", help="Title of the new section."),
        from_file: Optional[Path] = typer.Option(None, "--from-file", help="Optional UTF-8 HTML content file."),
    ) -> None:
        """Append a section to a current draft, set its title and content, and verify it."""
        full_code = _policy_code(code)
        clean_title = _single_line(title, "--title")
        html = _read_html(from_file) if from_file is not None else None
        section_id = _policy_operations().create_section(full_code, clean_title, html, progress=_progress)
        typer.echo(f"Created {full_code} section {section_id} at the end; verified.")

    @sections.command("rename", context_settings=_HELP_OPTIONS)
    def rename_section(
        code: str = typer.Argument(..., help="Policy code or number."),
        section_id: int = typer.Option(..., "--section-id", min=1, help="Existing section ID in the current draft."),
        title: str = typer.Option(..., "--title", help="New section title."),
    ) -> None:
        """Rename one section of a current draft and verify it."""
        full_code = _policy_code(code)
        clean_title = _single_line(title, "--title")
        _policy_operations().rename_section(full_code, section_id, clean_title)
        typer.echo(f"Renamed {full_code} section {section_id}; verified.")

    @sections.command("delete", context_settings=_HELP_OPTIONS)
    def delete_section(
        code: str = typer.Argument(..., help="Policy code or number."),
        section_id: int = typer.Option(..., "--section-id", min=1, help="Existing section ID in the current draft."),
        yes: bool = typer.Option(False, "--yes", "-y", help="Delete without prompting."),
    ) -> None:
        """Delete one section of a current draft. Deletion may be irreversible."""
        full_code = _policy_code(code)
        if not yes and not _stdin_is_terminal():
            raise typer.BadParameter("Confirm deletion interactively or pass --yes.")
        operations = _policy_operations()
        section = operations.editable_section(full_code, section_id)
        if not yes:
            title = _printable(str(section.get("title") or "(untitled)"))
            prompt = f"Delete {full_code} section {section_id} '{title}'? This may be irreversible."
            if not typer.confirm(prompt, default=False):
                typer.echo("Deletion cancelled; nothing was deleted.", err=True)
                raise typer.Exit(1)
        operations.delete_section(full_code, section_id)
        typer.echo(f"Deleted {full_code} section {section_id}; verified.")

    @sections.command("swap", context_settings=_HELP_OPTIONS)
    def swap_sections(
        code: str = typer.Argument(..., help="Policy code or number."),
        first_id: int = typer.Option(..., "--first-id", min=1, help="First section ID."),
        second_id: int = typer.Option(..., "--second-id", min=1, help="Second section ID."),
    ) -> None:
        """Swap the positions of two sections in a current draft and verify it."""
        full_code = _policy_code(code)
        if first_id == second_id:
            raise typer.BadParameter("Choose two different section IDs.")
        _policy_operations().swap_sections(full_code, first_id, second_id)
        typer.echo(f"Swapped {full_code} sections {first_id} and {second_id}; verified.")

    group.add_typer(sections, name="sections")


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
    _register_section_commands(group)

    @group.command("set", context_settings=_HELP_OPTIONS)
    def set_policy(
        code: str = typer.Argument(..., help="Policy code or number."),
        name: Optional[str] = typer.Option(None, "--name", help="New policy name."),
        new_code: Optional[str] = typer.Option(None, "--code", help="New unused policy code, e.g. POL-12."),
        review_date: Optional[str] = typer.Option(
            None, "--review-date", help="Next review date (YYYY-MM-DD), today or later.",
        ),
    ) -> None:
        """Update properties of a current draft policy and verify them."""
        full_code = _policy_code(code)
        if name is None and new_code is None and review_date is None:
            raise typer.BadParameter("Provide at least one of --name, --code, or --review-date.")
        changes = PolicyChanges(
            name=_single_line(name, "--name") if name is not None else None,
            code=_new_policy_code(new_code),
            review_date=_review_date(review_date),
        )
        final_code = _policy_operations().set_metadata(full_code, changes, progress=_progress)
        labels = [label for label, value in (
            ("name", changes.name), ("review date", changes.review_date), ("code", changes.code),
        ) if value is not None]
        typer.echo(f"Updated {final_code} {', '.join(labels)}; verified.")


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
