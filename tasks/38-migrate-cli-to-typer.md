---
status: done
---

# 38 — Migrate CLI to Typer and domain-based subcommands

## User story

As a user, I want discoverable, domain-based CLI commands so that exports, policy
updates, and version management remain easy to use as the CLI grows.

## Motivation

The current argparse interface represents operations as mutually exclusive flags
such as `--copy-pols` and `--copy-pol`. Policy updates and version management would
significantly expand this interface. Migrate existing functionality to Typer before
implementing [task 37](37-update-pols.md).

## Proposed command structure

```bash
ctrlmap-cli init https://api.example.com
ctrlmap-cli export-all
ctrlmap-cli policies export
ctrlmap-cli policies export POL-3
ctrlmap-cli governance export GOV-1
ctrlmap-cli procedures export PRO-3
ctrlmap-cli risks export RSK-1
ctrlmap-cli vendors export VND-2 --force
ctrlmap-cli policies export --keep-raw-json
ctrlmap-cli --version
```

Each domain's `export` command accepts an optional code: omitting it exports all
items in that domain. Preserve the current code parsing behavior, including numeric
short forms. Keep `--force` and `--keep-raw-json` on export commands and `export-all`.
Preserve existing output directories and configuration discovery.

Reserve the following command structure for task 37; these operations are not
implemented by this migration:

```bash
ctrlmap-cli policies update POL-3 --from policy.md --dry-run
ctrlmap-cli policies update POL-3 --from policy.md
ctrlmap-cli policies versions list POL-3
ctrlmap-cli policies versions create POL-3 --minor --notes "Clarify scope"
```

## Decisions before implementation

- Confirm command names and option placement.
- Determine whether existing scripts require the old flags. Prefer a clean switch
  if they do not; otherwise define a temporary compatibility layer and its removal
  policy. Do not silently drop required script compatibility.
- Select a Typer release and compatible dependencies that support Python 3.9 and
  the existing zipapp distribution. Any Python minimum-version change requires an
  explicit decision.

## Implementation

### Selected decisions

- Use the proposed command names with export options after the command.
- Make a clean switch; no maintained repository scripts depend on legacy flags.
  Document the migration for external scripts in the README.
- Use Typer 0.21.2 and Click 8.1.8 to retain Python 3.9 support. Resolve zipapp
  dependencies for Python 3.9 even when building with a newer interpreter.

### Steps

1. Add Typer and compatible dependency constraints to the build requirements.
2. Define a root application and domain command groups using `add_typer()`.
3. Replace argparse parsing and dispatch with typed command functions. Keep CLI
   orchestration separate from exporters, formatters, configuration, and HTTP code.
4. Preserve initialization prompts, configuration validation, export behavior,
   overwrite handling, error messages, and process exit behavior.
5. Show useful help when invoked without a command or with a bare domain group.
   Help and version commands must work without configuration or network access.
6. Update CLI tests and any tests coupled to argparse internals. Exercise the new
   interface using Typer's `CliRunner` and retain behavioral coverage.
7. Update README examples, CLI-related repository guidance, and maintained scripts
   to match the chosen interface and compatibility policy.
8. Build and smoke-test the zipapp, including help, version, and dependency loading.
   Check bundle size and startup behavior and verify shell-completion support.

## Acceptance criteria

- Initialization, bulk export, single-item export, and export-all are available
  through the agreed commands for all five domains.
- Existing output paths, file contents, and export options retain their behavior.
- Invalid commands and arguments produce helpful errors and nonzero exit codes.
- Domain and command help clearly describe arguments and supported options.
- Legacy-flag behavior matches the documented compatibility decision.
- Python compatibility and the bundled executable are verified.
- Examples, documentation, and planning artifacts contain no PII.
- `./run-all-tests.sh` passes, meeting the coverage requirements in
  [the definition of done](../.claude/rules/dod.md).
- Code review is documented before marking the task done.

## Verification results

- `./run-all-tests.sh`: passed lint, type checking, all 543 tests, and core coverage gates.
  Overall coverage: 96.74%; CLI coverage: 99%.
- Python 3.9.25: all 543 tests passed using an isolated uv environment.
- `PYTHON="$(uv python find 3.9)" bash build.sh`: passed.
- Built zipapp smoke-tested on Python 3.9 and 3.11 with `-I -S` to exclude installed
  dependencies: root/domain `-h`, command `-h`, version, initialization, missing
  configuration, invalid arguments, legacy flag rejection, and Bash completion passed.
- Review follow-up restored `-h` at every command level, tested export-all option forwarding,
  and added minimum-runtime artifact checks to CI and release workflows.
- Bundle size: 9.10 MiB (previous local artifact approximately 6.4 MiB).
  Help startup was approximately 0.55–0.63 seconds; version startup 0.38–0.42 seconds.
- CI and release workflows now fail on zipapp smoke-test errors.
- Code review and follow-up fixes are documented in
  [the review record](38-migrate-cli-to-typer.codereview.md); no must-fix findings remain.

## References

- [Typer documentation](https://typer.tiangolo.com/)
- [Typer command groups](https://typer.tiangolo.com/tutorial/subcommands/add-typer/)
- [Repository rules](../.claude/rules/)
