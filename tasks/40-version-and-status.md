---
status: done
---

# 40 — Version and session status

Originally created as `39-version-and-status.md`; renumbered because task 39 already exists.

## Version

- `./ctrlmap-cli version` shall print the version.
- `.github/workflows/release.yml` must bake in the version based on the release tag.
- `./build.sh` must bake in a semver-like version like `2026.12.3-1010src`. (Year, month, day, hour, minute)

## Status

- `./ctrlmap-cli session` shall test the connection via https://api.eu.ctrlmap.com/settings and print
  - status: connected
  - organizationName
  - tenantId

- `./ctrlmap-cli session renew` shall interactively ask for a new token and update it in the config

## Decisions

- `version` prints the same output as the existing `--version` flag (`ctrlmap-cli VERSION`); both remain.
- `build.sh` keeps the `VERSION` environment override used by the release workflow. Without it,
  the version is `YEAR.MONTH.DAY-HHMMsrc` in local build time, without leading zeros in month and day.
- The release workflow already passes the tag as `VERSION`; its smoke test now asserts that
  `ctrlmap-cli version` prints exactly that tag.
- `/settings` is requested relative to the configured `api_url`. The response is a list; the first
  entry holds the organization settings (as in the web frontend). A single object is accepted too.
- `session` output is three `key: value` lines. Missing values are printed as `-`.
- `session renew` strips a leading `Bearer ` prefix. ControlMap answers malformed tokens with HTTP 500,
  so non-authentication failures point to an incompletely copied token.
- `session renew` requires an existing configuration, reads the token hidden via `getpass`, and
  tests it against `/settings` before saving. A rejected or unverifiable token is not saved;
  `api_url` and `tenant_uri` stay unchanged.
- Authentication errors now point to `ctrlmap-cli session renew` instead of `init`.

## Acceptance criteria

- `version`, `session`, and `session renew` are discoverable in help and need no configuration for help.
- Failed connections and authentication errors exit 1 with actionable messages and never print the token.
- Renewal never overwrites the configuration with an empty or rejected token; interrupts exit 130.
- Tests mock all HTTP requests.
- `./run-all-tests.sh` passes and coverage requirements remain satisfied.

## Verification

- `./run-all-tests.sh`: passed lint, type checking, all 826 tests, and coverage gates.
  `session.py` and `client.py` 100%, `cli.py` 99%.
- Python 3.9: all 826 tests passed in an isolated uv environment.
- `build.sh` without `VERSION` baked `2026.12.3-1032src`, which matches the CI smoke-test regex.
  With `VERSION=1.2.3`, `ctrlmap-cli version` printed exactly `ctrlmap-cli 1.2.3` (release check).
- Built zipapp on Python 3.9 with `-I -S`: `version`, `session -h`, and missing-configuration error.
- Live: `session` with the expired token in the ISMS mirror exits 1 and points to `session renew`.
- Live (manual, by the user): `session renew` accepted a fresh token, saved it, and printed
  `status: connected` with organization name and tenant ID. A following `session` call printed
  the same values, confirming that the first `/settings` entry contains `organizationName` and `tenantId`.
- [Code review](40-version-and-status.codereview.md) found one medium and one low finding
  (misleading messages for malformed and rejected tokens). Both were fixed with tests; the follow-up
  review reported no findings.
