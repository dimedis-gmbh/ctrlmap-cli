# Code review — task 39

## 2026-12-03T08:57:49Z

### Summary

- Task: 39 — Manage policy sections and metadata.
- Scope: all uncommitted changes, including untracked files. Focus on the task 39 additions in
  `ctrlmap_cli/client.py`, `ctrlmap_cli/policy_operations.py`, `ctrlmap_cli/cli.py`, the related tests,
  `README.md`, `CLAUDE.md`, and the task file. Task 37 code paths reused by task 39 (`get`, `update`,
  `require_draft`, acknowledgement handling) were rechecked for regressions.
- Outcome: changes requested. One medium-severity and two low-severity must-fix findings.

### Checks Run

- `flake8 .`: passed.
- `mypy .`: passed; no issues found in 46 source files.
- `python -m pytest tests/ --cov=ctrlmap_cli --cov-report=term-missing`: passed; 787 tests.
- `git diff --check`: passed.

### Findings

#### Medium

1. **Interrupted multi-step operations leave unreported partial changes — must-fix (before merge)**
   - Files/lines: `ctrlmap_cli/policy_operations.py:279-302` (`create_section`) and
     `ctrlmap_cli/policy_operations.py:357-365` (`set_metadata`); CLI callers in
     `ctrlmap_cli/cli.py:225-236` and `ctrlmap_cli/cli.py:340-361`.
   - Impact: `sections create` performs up to three writes (create, title, text) and `set` up to three
     PATCH requests. Errors name the partial state, but Ctrl+C between writes exits 130 without any
     information. After an interrupted create, the user has an empty, untitled section and does not
     know its ID. The acceptance criteria require tested behavior for interrupted operations; only the
     delete prompt interrupt is tested.
   - Fix: add an optional progress callback to `create_section` and `set_metadata`, called after the
     section is created (with its ID) and after each submitted field. The CLI writes these progress
     lines to stderr, so the state is visible even after an interrupt. Add tests that raise
     `KeyboardInterrupt` after creation and after the first PATCH, asserting exit code 130 and that
     the section ID or submitted field appears on stderr.

#### Low

1. **Delete prompt prints the server-provided title unsanitized — must-fix (before merge)**
   - File/line: `ctrlmap_cli/cli.py:263-264`.
   - Impact: section titles come from the API and may contain control characters such as ESC. These
     are printed into the terminal prompt, which can garble the confirmation text or inject terminal
     escape sequences into the decision the user is asked to make.
   - Fix: replace control and line-separator characters in the displayed title (for example with
     `?`) before building the prompt. Add a test with a title containing `\x1b` and a newline.

2. **"Single-line" validation accepts Unicode line separators — must-fix (before merge)**
   - File/line: `ctrlmap_cli/cli.py:181-185` (`_single_line`).
   - Impact: only category `Cc` is rejected. U+2028 (`Zl`) and U+2029 (`Zp`) pass, contradicting the
     error text and the task's "no control characters" rule for titles and names.
   - Fix: also reject categories `Zl` and `Zp`, and add both characters to
     `test_invalid_structure_args`.

### Coverage

- Required: at least 75% overall; `config.py`, `client.py`, and `exporters/*` above 90%.
- Measured: 97% overall; `config.py` 100%, `client.py` 100%, exporters 95–99%.
- Assessment: passed all coverage targets. `policy_operations.py` 98%, `cli.py` 99%; the remaining
  misses are in pre-existing code.

### Residual Risks

- No live mutation has been performed. The following assumptions come from the web frontend and
  are unconfirmed: `PUT /policy/section/title` with only `policyId`, `id`, and `title` leaves section
  text intact; swap exchanges `sectionOrder` values; created sections receive a numeric
  `sectionOrder`; empty or object response bodies for the new endpoints; review-date storage.
- Renaming the code of a draft that has historical versions may behave differently on the server
  (only current version vs. all versions). Verification handles both, but the effect on history is
  unknown.
- Time between the code-uniqueness check and the PATCH allows a race; the server's `status: false`
  response is the final safeguard.

### Testing Gaps

- No test interrupts `sections create` or `set` between writes (see medium finding).
- No test for control characters in server-provided titles shown in the delete prompt.
- Live API acceptance test on a designated draft is still pending.

### Recommendation

Do not merge yet. Add progress reporting for multi-step operations with interrupt tests, sanitize
the delete prompt title, and reject Unicode line separators in titles and names. Then rerun
`./run-all-tests.sh`. After merge-readiness, a manual acceptance test on a designated draft is
recommended before marking the task done.

Would you like all recommendations implemented?

## 2026-12-03T08:59:28Z

### Summary

- Task: 39 — follow-up review after implementing the three findings of the previous review.
- Scope: progress reporting in `create_section` and `set_metadata`, CLI wiring, title sanitizing in
  the delete prompt, single-line validation, new tests, and the README note.
- Outcome: no findings. All three previous must-fix findings are resolved.

### Checks Run

- `./run-all-tests.sh` (flake8, mypy, pytest with coverage, core-module gates): passed; 794 tests.
- `uv run --no-project --python 3.9 --with-requirements requirements.txt --with pytest --with pytest-cov
  python -m pytest tests/`: passed; 794 tests.
- `git diff --check`: passed.

### Findings

No findings.

- Medium 1 resolved: both operations accept an optional `progress` callback. The CLI prints each
  completed step to stderr, including the new section ID and every submitted field. Operation and
  CLI tests interrupt after creation and after the first PATCH and assert exit code 130 plus the
  reported progress.
- Low 1 resolved: `_printable` replaces control and line-separator characters in the server title
  before prompting; covered by a test with ESC and a newline.
- Low 2 resolved: `_single_line` rejects categories `Cc`, `Zl`, and `Zp`; U+2028 and U+2029 are
  covered by the invalid-argument tests.

### Coverage

- Required: at least 75% overall; `config.py`, `client.py`, and `exporters/*` above 90%.
- Measured: 97% overall; `config.py` 100%, `client.py` 100%, exporters 95–99%.
- Assessment: passed. `policy_operations.py` 98%, `cli.py` 99%; remaining misses are pre-existing.

### Residual Risks

- Unchanged from the previous entry: no live mutation has been performed, so the frontend-derived
  assumptions about title updates, swap semantics, `sectionOrder` of new sections, response bodies,
  review-date storage, and code changes across versions remain unconfirmed.

### Testing Gaps

- Live API acceptance test on a designated draft is still pending.

### Recommendation

Ready to merge from a code-review perspective. Run the manual acceptance test on a designated draft
before marking the task done.

Would you like any additional changes beyond the completed recommendations?

## 2026-12-03T09:09:54Z

### Summary

- Task: 39 — follow-up review after the live acceptance test on draft POL-11.
- Scope: deletion handling in `PolicyOperations._submit` and `delete_section`, related tests, and the
  task documentation of live findings.
- Outcome: no findings.

### Checks Run

- `./run-all-tests.sh` (flake8, mypy, pytest with coverage, core-module gates): passed; 796 tests.
- Python 3.9 test run via uv: passed; 796 tests.
- `git diff --check`: passed.
- Live acceptance test on POL-11 (section commands): passed after the fix; policy restored.

### Findings

No findings. The live test showed that successful deletions return `code: 1, status: false`.
`delete_section` now submits without the generic failure check and decides by the fresh policy:
absent section means success; a remaining section is reported as rejected if the response signals
failure, otherwise as unverified. The fake client mirrors the live response, and tests cover the
success shape and both remaining-section outcomes.

### Coverage

- Required: at least 75% overall; `config.py`, `client.py`, and `exporters/*` above 90%.
- Measured: 97% overall; `config.py` 100%, `client.py` 100%, exporters 95–99%.
- Assessment: passed. `policy_operations.py` 98%.

### Residual Risks

- `policies set` was not live-tested by agreement; review-date storage and code changes across
  versions remain unconfirmed.
- ControlMap resets section timestamps on deletion; harmless, documented in the task.

### Testing Gaps

- No live test for `policies set`.

### Recommendation

Ready to merge. No open must-fix findings.
