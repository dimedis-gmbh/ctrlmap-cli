---
status: done
---

# 37 — Inspect policies, update section text, and create versions

## User story

As a user, I want to inspect policy JSON, update individual policy sections from HTML,
and create draft versions through the CLI.

## Scope

This task includes only:

- Raw or HTML-decoded policy JSON output.
- Updating text in an existing policy section.
- Creating a new major or minor policy version.

Section titles, section creation/deletion/reordering, and policy metadata are covered by
[task 39](39-manage-policy-sections-and-metadata.md). Do not update exported Markdown.

## Commands

```bash
ctrlmap-cli policies get POL-5 --json
ctrlmap-cli policies get POL-5 --json --decode-html
ctrlmap-cli policies update POL-5 --section-id 267 < update.html
ctrlmap-cli policies update POL-5 --section-id 267 --from-file update.html
ctrlmap-cli policies versions create POL-5 --minor
ctrlmap-cli policies versions create POL-5 --major --notes "Clarify requirements"
```

There are no generic top-level `get` or `update` commands. Use `--section-id`, not the
ambiguous `--id`.

### JSON output

`policies get POL-5 --json` returns the raw API response as JSON, preserving fields and
double-encoded descriptions. `--decode-html` returns the same structure with section
descriptions decoded to HTML. Output goes to stdout; diagnostics go to stderr.
JSON is the default even without `--json`; the flag is an explicit alias. `--decode-html`
works with either form and decodes only string section descriptions, preserving other fields.

### HTML input

Read UTF-8 HTML from `--from-file`, or from stdin when that option is omitted. If stdin is
an interactive terminal and no file is supplied, fail immediately with actionable usage
instructions. Do not wait for interactive HTML input.
Reject empty or whitespace-only input. Preserve all other input exactly, including line endings.
Unreadable files, invalid UTF-8, and input errors must produce actionable errors before any write.

Treat input as HTML: do not convert Markdown, sanitize, normalize, or otherwise rewrite it.
The CLI handles input and orchestration only. `CtrlMapClient` owns API payload construction
and double-URL-encoding with `quote(quote(html, safe=""), safe="")`.

## Section update API

Resolve the code to the internal policy ID, then update an individual section with:

```http
PUT /policy/section/text
Content-Type: application/json
```

```json
{
  "description": "<double-encoded HTML>",
  "id": 267,
  "policyId": 19
}
```

Before sending the update:

1. Fetch the policy and verify that the section ID belongs to it.
2. Require the policy to be current, unpublished, and unapproved.
3. For an approved, published, or historical policy, stop and direct the user to create or
   select an appropriate current draft. Never create a version implicitly during an update.
4. Leave permission enforcement to the API after these CLI state and relationship checks.

Use `isCurrent` / `is_current` and `isPublished` / `is_published` as the state flags.
Accept explicit booleans, 0/1, and their string equivalents; missing or unrecognized values
block mutations. Approval is status ID `4` or status name `Approved` (case-insensitive), from
`status.id` / `status.name`, or `statusId` / `statusid` / `statusName`. Require a usable
status ID or name. Confirmed frontend states are Draft (1), In Progress (2), In Review (3),
Approved (4), and Ready For Approval (5). Unknown states or contradictory ID/name signals
block updates. The client never invents a permissive default for missing state.

Treat HTTP 200 responses containing `false`, `status: false`, or `code != 1` as failures.
After a successful response, re-fetch the policy and compare the decoded section text with
the submitted HTML. Report a mismatch without automatic retries or rollback.
Only test `code != 1` when a non-null code is present. Explicit false flags always fail.
Accept a true boolean, `code: 1`, `status: true`, or a positive numeric `id` object as a
mutation acknowledgement; reject unknown shapes. Do not print server-provided messages that
could echo submitted HTML. Distinguish rejected requests from ambiguous transport/response
failures, where the write might have succeeded.

Re-fetch or comparison failures exit 1 with "Update submitted; verification failed" and
explain that the write may already have succeeded. No success message is printed first.
Usage errors exit 2; operational errors exit 1; interrupts retain exit 130.

## Version creation API

Create a version only through the explicit `versions create` command:

```http
POST /policy/version/new
Content-Type: application/json
```

```json
{
  "entityid": 19,
  "notes": "",
  "majorVersion": 1,
  "minorVersion": 2
}
```

Require exactly one of `--major` or `--minor` and calculate both numbers from the current
version: `1.1` becomes `1.2` for a minor update or `2.0` for a major update. Notes are
optional because the API does not require them.

Version creation never updates section content. Re-fetch the resulting current policy and
use its current IDs; do not reuse section IDs captured before version creation. Report the
new version and any changed internal policy ID.
Version creation requires a current, published policy (the frontend's version-creation rule),
not an editable draft. Both existing version numbers must be nonnegative integers; do not
default missing numbers to zero. After creation, re-list policies by code, resolve a unique
current entry, and fetch its detail. Do not assume a response `id` is the new policy ID or
re-fetch only the old ID. Verify the requested revision and editable draft state; report the
fresh policy ID and section IDs. Ambiguous lookup or failed verification exits 1 with
"Version creation submitted; verification failed"; never retry creation automatically.

## Authentication

Retain the existing `x-authprovider: cmapjwt` configuration initially. Do not add provider
configuration unless a real draft operation demonstrates that it is required. Existing
permission and authentication errors must remain user-friendly without exposing tokens or
submitted document content.

## Implementation

1. Add focused client methods for raw policy retrieval, section-text update, and version
   creation. Reuse policy-code resolution rather than duplicating lookup logic.
2. Add `get`, `update`, and `versions create` to the policy Typer command group.
3. Validate input, policy state, section ownership, version numbering, and API responses.
4. Keep JSON output and HTML decoding independent from the Markdown exporter.
5. Add mocked tests for command parsing, stdin/file input, raw and decoded JSON, encoding,
   invalid states and IDs, HTTP/application failures, version calculations, and verification.
6. Perform a reversible manual acceptance test on a designated draft only, after confirming
   permission. Restore the original content afterward. Do not test mutations on an approved
   production policy.

## Acceptance criteria

- All commands above work without generic top-level mutation commands.
- Existing export behavior and configuration remain unchanged.
- Updates are limited to existing section text on current, unpublished, unapproved drafts.
- The client accepts plain HTML and performs encoding internally.
- Version creation is explicit, supports optional notes, and never triggers a section update.
- Successful updates are verified from a fresh policy response.
- Examples, documentation, and planning artifacts contain no PII.
- `./run-all-tests.sh` passes and coverage requirements remain satisfied.
- Code review is documented before marking this task done.

## Verification

- `./run-all-tests.sh`: passed lint, type checking, all 656 tests, and coverage gates.
  Overall coverage: 96.91%; policy operations: 98%; CLI: 99%; client: 100%.
- Python 3.9.25: all 656 tests passed in an isolated uv environment.
- `PYTHON=.venv/bin/python bash build.sh`: passed.
- Built zipapp verified on Python 3.9 and 3.11 with `-I -S`: new command help,
  missing-configuration errors, mutually exclusive version flags, and empty-input rejection.
- Live mutation acceptance test explicitly deferred by the user. No remote policy changes
  were performed; server response shapes, version ID changes, and actual mutation authentication
  remain subject to that acceptance test.
- [Code review](37-update-pols.codereview.md) documented one HTTP error-classification finding.
  The finding was fixed, six regression tests were added, and follow-up review reported no findings.
