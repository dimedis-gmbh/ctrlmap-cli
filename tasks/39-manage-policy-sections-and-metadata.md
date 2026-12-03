---
status: done
---

# 39 — Manage policy sections and metadata

## User story

As a user, I want to manage policy structure and metadata through the CLI so that
I can maintain policies beyond editing existing section text.

## Context

[Task 37](37-update-pols.md) covers raw/decoded policy JSON, existing-section text updates,
and major/minor draft creation. This task covers the remaining operations without changing
the exported Markdown workflow.

## API findings

Confirmed from the ControlMap web frontend:

- `PUT /policy/section/title` with `policyId`, section `id`, and `title`.
- `POST /policies/sections` with `{"policyId": ID}` creates an empty section. The frontend
  appends the response object as the last section.
- `DELETE /policies/{policyId}/sections/{sectionId}`; the frontend ignores the response body.
  Live test: a successful deletion returns `{"id": ..., "code": 1, "status": false}`, so the
  generic `status: false` rule does not apply here. Deletion is judged by the fresh policy only;
  the response is evaluated only if the section still exists. The server also resets
  `createdate`/`updatedate` of all remaining sections on deletion.
- `PUT /policy/section/swap?policyId=&sectionId1=&sectionId2=` with an empty body. Sections are
  displayed by ascending `sectionOrder`; the frontend only swaps adjacent sections.
- `PATCH /policy/` with `id`, `fieldName`, and `fieldValue`. Known field names: `name`, `code`,
  `ownerid`, `approver`, `team`, `statusid` (with `isResetAck`), `review_date`, `frequency`,
  `data_classification`, and `source`. A conflicting `code` returns `status: false`.
- The frontend disables name and code editing unless the policy is unpublished and unapproved.
- Contributors use `PUT`/`DELETE /policy/contributor` with query parameters; tags use a separate
  label component. Both are out of scope.

## Decisions

- Metadata scope: policy name, code, and review date only. Owner, approver, team, classification,
  frequency, status, contributors, and tags are deferred to a follow-up task. Because status
  changes are out of scope, `isResetAck` is never sent and acknowledgements are never reset.
- All mutations, including metadata, require a current, unpublished, unapproved draft.
- `sections create` requires `--title`, optionally sets HTML content from `--from-file`, and
  always appends the section at the end. Reorder with `sections swap`.
- `sections delete` prompts for confirmation showing the section title. `--yes` skips the
  prompt; without a terminal and without `--yes` the command fails with exit code 2.

## Commands

```bash
ctrlmap-cli policies sections create POL-5 --title "Scope" [--from-file scope.html]
ctrlmap-cli policies sections rename POL-5 --section-id 267 --title "Purpose"
ctrlmap-cli policies sections delete POL-5 --section-id 267 [--yes]
ctrlmap-cli policies sections swap POL-5 --first-id 267 --second-id 268
ctrlmap-cli policies set POL-5 [--name TEXT] [--code POL-N] [--review-date YYYY-MM-DD]
```

### Validation

- Titles and names are trimmed, must be nonblank, and must not contain control characters.
- `--code` accepts `POL-N` or `N` with a positive number and must not be used by another policy.
- `--review-date` must be an ISO date that is not in the past. It is sent as
  `YYYY-MM-DDT12:00:00.000Z` so the calendar date stays stable across time zones, and verified
  by the date prefix of `reviewDate`.
- `sections swap` requires two different section IDs that both belong to the policy and have
  numeric `sectionOrder` values.
- `set` requires at least one option. Fields are submitted in the order name, review date, code.
  If a later field fails, the error names the fields that were already submitted.

### Verification

- Create: the new section is the single section ID that did not exist before; a positive
  response `id` must match it. Title and content are then applied and verified. If that fails,
  the error names the created section ID so the user can fix or delete it.
- Rename: title matches and section text is unchanged.
- Delete: section is absent.
- Swap: the two sections exchanged their `sectionOrder` values.
- Set: the policy is re-fetched by its final code, keeps its internal ID, and has the
  requested values.

## Shared rules

- Enforce the same current, unpublished, unapproved draft check as task 37.
- Resolve policy codes to internal IDs and verify section ownership before mutations.
- Never reuse section IDs after creating a new policy version; re-fetch first.
- Keep HTTP details in `CtrlMapClient`; the CLI handles input and orchestration.
- Do not use or rewrite exported Markdown as update input.
- Treat HTTP 200 responses containing `false`, `status: false`, or `code != 1` as failures, except
  for section deletion (see API findings). Empty response bodies are accepted for these endpoints;
  verification decides the outcome.
- Re-fetch after mutations and verify the requested result without automatic retries or rollback.
- Preserve existing authentication configuration unless a real operation proves it insufficient.

## Acceptance criteria

- Agreed section and metadata operations are exposed through discoverable Typer commands.
- Invalid IDs, cross-policy section IDs, unsupported fields, and invalid values fail safely.
- Destructive operations require deliberate confirmation.
- Successful mutations are verified against a fresh policy response.
- Help, success, failure, and interrupted operations have tested behavior and exit codes.
- Tests mock all HTTP requests and cover transport and application-level failures.
- Examples, documentation, and planning artifacts contain no PII.
- `./run-all-tests.sh` passes and coverage requirements remain satisfied.
- Code review is documented before marking this task done.

## Verification

- `./run-all-tests.sh`: passed lint, type checking, all 796 tests, and coverage gates.
  Overall coverage: 97%; policy operations: 98%; CLI: 99%; client: 100%.
- Python 3.9: all 796 tests passed in an isolated uv environment.
- `PYTHON=.venv/bin/python bash build.sh`: passed. The built zipapp rejects deletion without a
  terminal or `--yes` and past review dates with exit code 2.
- Live acceptance test on draft POL-11 (2026-12-03, section commands only, as agreed): create
  with title and content, rename, swap and swap back, delete without terminal (exit 2), and
  delete with `--yes`. Confirmed response shapes: create returns the new section with `id`;
  title returns `code: 1, status: true`; swap exchanges `sectionOrder` and keeps text intact;
  new sections get the next `sectionOrder`. Found that successful deletion returns
  `status: false`; fixed and re-tested end to end. All test sections were removed; titles,
  content, order, and IDs of POL-11 match the pre-test snapshot. Only section timestamps changed.
- Not live-tested by agreement: `policies set` (name, code, review date). Review-date storage and
  code changes across versions remain unconfirmed.
- [Code review](39-manage-policy-sections-and-metadata.codereview.md) found one medium and two low
  findings (interrupt progress, prompt sanitizing, Unicode line separators). All were fixed with
  regression tests; the follow-up review reported no findings.
