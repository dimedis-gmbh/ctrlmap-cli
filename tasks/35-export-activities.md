---
status: done
---

# 35 — Export activities (audit trail) for all domains

Export the audit trail ("activities") for each entity alongside its existing export files.
Applies to all five domains: governance, policies, procedures, risks, and vendors.

## API

**Endpoint:** `GET /audittrail?entityId={id}&entityType={type}`

- `entityId` is the **internal database ID** (the `id` field from the API response), not
  the code number.
- `entityType` values (case-insensitive):
  - Governance: `governance`
  - Policies: `policy`
  - Procedures: `procedure`
  - Risks: `risk`
  - Vendors: `vendor`
- Response: JSON array of audit-trail entries (may be empty `[]`).

**Example request:**

```
GET /audittrail?entityId=3&entityType=policy
```

**Example response:**

```json
[
    {
        "id": "67fce1e8f7c83243f1380bee",
        "auditActionType": "UPDATED",
        "entityType": "POLICY",
        "entityId": 6,
        "attributeName": "section title",
        "createdate": "2025-04-14T10:22:32.854+00:00",
        "actiondetails": "Marlene Groffmann updated policy section title on 04-14-2025 10:22 AM",
        "tenantid": "dime2",
        "username": "Marlene Groffmann",
        "pageSize": 0,
        "startPos": 0,
        "parentEntityId": 0
    },
    {
        "id": "67ff7fa43b109909c90e4f76",
        "auditActionType": "UPDATED",
        "entityType": "POLICY",
        "entityId": 6,
        "attributeName": "code",
        "oldValue": "POL-6",
        "newValue": "POL-3",
        "createdate": "2025-04-16T10:00:04.431+00:00",
        "actiondetails": "Matthias Falter updated policy code from 'POL-6' to 'POL-3'",
        "tenantid": "dime2",
        "username": "Matthias Falter",
        "entitycode": "POL-6",
        "pageSize": 0,
        "startPos": 0,
        "parentEntityId": 0
    }
]
```

## Output

**File naming:** `{CODE}-activities.yaml` placed next to the entity's `.md` file.

Examples:

- `pols/POL-6-activities.yaml`
- `govs/GOV-1-activities.yaml`
- `pros/PRO-3-activities.yaml`
- `risks/RSK-1-activities.yaml`
- `vendors/VND-2-activities.yaml`

**YAML format:**

```yaml
- audit_action_type: "UPDATED"
  attribute_name: "section title"
  createdate: "2025-04-14T10:22:32.854+00:00"
  actiondetails: "Marlene Groffmann updated policy section title on 04-14-2025 10:22 AM"
  username: "Marlene Groffmann"

- audit_action_type: "UPDATED"
  attribute_name: "code"
  old_value: "POL-6"
  new_value: "POL-3"
  createdate: "2025-04-16T10:00:04.431+00:00"
  actiondetails: "Matthias Falter updated policy code from 'POL-6' to 'POL-3'"
  username: "Matthias Falter"
```

**Field mapping** (camelCase API -> snake_case YAML):

| API field        | YAML field          | Required |
|------------------|---------------------|----------|
| auditActionType  | audit_action_type   | yes      |
| attributeName    | attribute_name      | no       |
| oldValue         | old_value           | no       |
| newValue         | new_value           | no       |
| createdate       | createdate          | yes      |
| actiondetails    | actiondetails       | yes      |
| username         | username            | yes      |

**Excluded fields** (not written to YAML): `id`, `entityType`, `entityId`, `tenantid`,
`entitycode`, `pageSize`, `startPos`, `parentEntityId`.

**Rules:**

- Entries sorted by `createdate`, newest first.
- Optional fields (`attribute_name`, `old_value`, `new_value`) are **omitted** when absent
  from the API response (not set to `null`).
- If the audit trail is empty (0 entries), **skip** the file — do not create an empty YAML
  file.
- Include **all** entries returned by the API for that entity, even if the response contains
  mixed `entityType` values (observed for governance items).
- YAML only — no JSON variant, regardless of `--keep-raw-json`.
- The activities file follows the same overwrite-confirmation flow (`_should_write`) as
  other exported files.

**Value decoding and truncation:**

The API returns `oldValue`/`newValue` for `description` changes as double-URL-encoded HTML
blobs (up to 250KB each), making files enormous and unreadable. These must be cleaned
before writing:

1. **Detect** double-URL-encoded content (contains `%25`).
2. **Decode** twice with `urllib.parse.unquote()`.
3. **Strip HTML tags** to plain text (regex `<[^>]+>` → space).
4. **Normalize** whitespace (`&nbsp;` → space, soft hyphens stripped, collapse whitespace).
5. **Truncate** at 500 characters and append `...` if exceeded.

This applies to **all** `old_value`/`new_value` fields that contain `%25`, not just
`description` attributes. Values without `%25` are passed through unchanged.

Example — before (raw API value, 18,000+ chars):

```
%253Ch3%253EZweck%253C%252Fh3%253E%253Cp%253EZweck%2520dieses%2520Verfahrens...
```

Example — after (decoded + truncated, ~500 chars max):

```
Zweck Zweck dieses Verfahrens ist es, systematisch auf Abweichungen,
Nichtkonformitäten (NC), Beinahe-Vorfälle (nc) und Verbesserungspotenziale (OFI)
zu reagieren, um deren Ursachen zu identifizieren, Korrekturmaßnahmen umzusetzen
und deren Wirksamkeit sicherzustellen...
```

## Scope

Activities are fetched during **both** bulk export and single-item export:

- Bulk: `--copy-govs`, `--copy-pols`, `--copy-pros`, `--copy-risks`, `--copy-vendors`
- Single: `--copy-gov CODE`, `--copy-pol CODE`, `--copy-pro CODE`, `--copy-risk CODE`,
  `--copy-vendor CODE`

## Implementation steps

### 1. Add `get_activities` to `CtrlMapClient` (`client.py`)

Add a single method that calls the audittrail endpoint:

```python
def get_activities(self, entity_id: int, entity_type: str) -> Any:
    return self.get("/audittrail", params={
        "entityId": str(entity_id),
        "entityType": entity_type,
    })
```

### 2. Create `ActivityEntry` dataclass (`models/activities.py`)

```python
@dataclass
class ActivityEntry:
    audit_action_type: str
    createdate: str
    actiondetails: str
    username: str
    attribute_name: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
```

### 3. Add `_export_activities` helper to `BaseExporter` (`exporters/base.py`)

Add a shared helper method in `BaseExporter` so all five exporters can reuse it:

```python
def _export_activities(
    self, file_stem: str, entity_id: int, entity_type: str,
) -> None:
```

This method should:

1. Call `self.client.get_activities(entity_id, entity_type)`.
2. If the response is empty, return without writing a file.
3. Parse each entry into an `ActivityEntry` dataclass, omitting optional fields that are
   absent.
4. **Clean** `old_value`/`new_value` via `_clean_activity_value()` — decode double-URL-encoded
   HTML to plain text, truncate at 500 chars.
5. Sort entries by `createdate` descending (newest first).
6. Serialize as a YAML list of dicts (using `yaml.dump` with `default_flow_style=False`).
7. Write to `{output_dir}/{file_stem}-activities.yaml` via `_should_write`.

When converting `ActivityEntry` to dict for YAML serialization, exclude keys where the
value is `None` to achieve the "omit when absent" behavior.

Add a static helper for value cleaning:

```python
_MAX_ACTIVITY_VALUE_LENGTH = 500

@staticmethod
def _clean_activity_value(value: str) -> str:
    if "%25" not in value:
        return value
    decoded = unquote(unquote(value))
    plain = re.sub(r"<[^>]+>", " ", decoded)
    plain = plain.replace("\u00ad", "").replace("&nbsp;", " ")
    plain = re.sub(r"\s+", " ", plain).strip()
    if len(plain) > 500:
        plain = plain[:500] + "..."
    return plain
```

### 4. Call `_export_activities` from each exporter

In each exporter's `export()` and `export_single()` methods, call `_export_activities`
after the document has been exported. Pass the correct `entity_type` string.

**Policies** (`exporters/policies.py`):

- `entity_type = "policy"`
- `entity_id = doc.id`

**Governance** (`exporters/governance.py`):

- `entity_type = "governance"`
- `entity_id = doc.id`

**Procedures** (`exporters/procedures.py`):

- `entity_type = "procedure"`
- `entity_id = doc.id`

**Risks** (`exporters/risks.py`):

- `entity_type = "risk"`
- `entity_id` from the parsed risk document's `id` field

**Vendors** (`exporters/vendors.py`):

- `entity_type = "vendor"`
- `entity_id` from the parsed vendor document's `id` field

### 5. Tests

Add tests in `tests/test_activities.py`:

- Test `get_activities` client method (mock HTTP, verify URL and params).
- Test `_export_activities` helper:
  - Normal case: entries are written as YAML, sorted newest-first.
  - Empty response: no file created.
  - Optional fields omitted when absent from API response.
  - Overwrite-confirmation respected.
- Test `_clean_activity_value`:
  - Double-URL-encoded HTML → decoded plain text, truncated at 500 chars with `...`.
  - Short normal value (no `%25`) → passed through unchanged.
  - Empty string → returned as-is.
- Test at least one exporter end-to-end (e.g., `PoliciesExporter.export_single`) to verify
  activities file is created alongside the `.md` file.

### 6. Verify

- `python -m flake8 .`
- `python -m mypy .`
- `python -m pytest tests/ --cov=ctrlmap_cli --cov-report=term-missing --cov-fail-under=75`
