# Code review — task 37

## 2026-11-30T12:51:48Z

### Summary

- Task: 37 — Inspect policies, update section text, and create versions.
- Scope: all uncommitted implementation, tests, documentation, shared lookup changes, and the task plan.
- Outcome: changes requested. One medium-severity must-fix finding prevents merge.

### Checks Run

- `flake8 .`: passed.
- `mypy .`: passed; no issues found in 46 source files.
- `python -m pytest tests/ --cov=ctrlmap_cli --cov-report=term-missing`: passed; 650 tests.
- `git diff --check`: passed.
- Targeted HTTP 400 reproduction: confirmed that `CtrlMapClient` raises a definite request error, but
  `PolicyOperations.update()` replaces it with `Update request failed; outcome unconfirmed`.

### Findings

#### Medium

1. **Definite HTTP rejections are mislabeled as ambiguous mutations — must-fix (before merge)**
   - Files/lines: `ctrlmap_cli/policy_operations.py:149-155` and
     `ctrlmap_cli/policy_operations.py:176-186`; originating error mapping is in
     `ctrlmap_cli/client.py:199-216`.
   - Impact: both mutation methods wrap every `ApiError` except `AuthenticationError` as an
     unconfirmed outcome. The client uses that same exception type for definite HTTP 4xx rejections
     and ambiguous transport, server, or response failures. For example, an HTTP 400 payload
     validation failure or HTTP 409 version conflict is reported as a write that might have
     succeeded. This hides the actionable server rejection and violates the task's requirement to
     distinguish rejected requests from ambiguous failures.
   - Fix: introduce a distinct `ApiError` subclass for definite HTTP 4xx rejections and re-raise it
     unchanged in both operations. Reserve unconfirmed-outcome wrapping for connection failures,
     HTTP 5xx, and unreadable or otherwise ambiguous responses. Add update and version-creation
     tests using realistic client-level HTTP 400/404/409 responses, asserting that the original
     rejection remains visible and is not described as unconfirmed.

### Coverage

- Required: at least 75% overall; `config.py`, `client.py`, and `exporters/*` above 90%.
- Measured: 97% overall; `config.py` 100%, `client.py` 100%, and exporters 95–99%.
- Assessment: passed all coverage targets. `policy_operations.py` has 98% coverage.

### Residual Risks

- Live mutation acceptance testing was explicitly deferred. Actual server acknowledgement shapes,
  version ID behavior, mutation authorization, and post-write representation remain unverified.
- No remote policy content was read or modified during this review.

### Testing Gaps

- Mocked operation tests inject generic `ApiError` instances directly, so they cannot distinguish
  definite client-side HTTP rejections from ambiguous transport failures.
- There are no end-to-end mocked client tests for mutation HTTP 400/404/409 responses.
- Live API acceptance coverage remains pending by user decision.

### Recommendation

Do not merge yet. Fix the HTTP rejection classification, add regression tests for both mutation
paths, and rerun all mandatory checks. No other must-fix findings were identified.

Would you like all recommendations implemented?

## 2026-11-30T12:58:45Z

### Summary

- Task: 37 — follow-up review after implementing the prior review recommendation.
- Scope: HTTP rejection classification in the client and both mutation paths, plus regression tests.
- Outcome: no findings. The previous medium-severity must-fix finding is resolved.

### Checks Run

- `flake8 .`: passed.
- `mypy .`: passed; no issues found in 46 source files.
- `python -m pytest tests/ --cov=ctrlmap_cli --cov-report=term-missing`: passed; 656 tests.
- `./run-all-tests.sh`: passed all mandatory checks and core-module coverage gates.
- `uv run --no-project --python 3.9 --with-requirements requirements.txt --with pytest --with pytest-cov
  python -m pytest tests/`: passed; 656 tests on Python 3.9.25.
- `git diff --check`: passed.

### Findings

No findings. `RequestRejectedError` now distinguishes definite HTTP 4xx responses from ambiguous
failures. Both policy mutation operations preserve that error, and six regression cases cover HTTP
400, 404, and 409 through the real client request-mapping path. There are no open must-fix findings.

### Coverage

- Required: at least 75% overall; `config.py`, `client.py`, and `exporters/*` above 90%.
- Measured: 96.91% overall; `config.py` 100%, `client.py` 100%, and exporters 95–99%.
- Assessment: passed all coverage targets. `policy_operations.py` has 98% coverage.

### Residual Risks

- Live mutation acceptance testing remains explicitly deferred. Actual server acknowledgement
  shapes, version ID behavior, mutation authorization, and post-write representation remain
  unverified.
- No remote policy content was read or modified during the follow-up review.

### Testing Gaps

- HTTP 400/404/409 rejection handling is covered for both mutation paths; no known mocked-test gap
  remains for the resolved finding.
- Live API acceptance coverage remains pending by user decision.

### Recommendation

The review finding is resolved and all mandatory checks pass. The changes are ready to merge from a
code-review perspective, with the deferred live acceptance test remaining a documented product risk.

Would you like any additional changes beyond the completed recommendations?
