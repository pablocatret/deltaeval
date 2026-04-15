# Enterprise Security Track

DeltaEval now supports two API authentication modes:

- Static API keys from `DELTAEVAL_API_KEYS_JSON`, intended for local/self-hosted bootstrap.
- Durable hashed API keys via `SQLiteApiKeyStore`, intended for small self-hosted deployments that need revocation, rotation, tenant/project metadata, and auth audit events.

This is not a full enterprise identity plane yet. OIDC, SCIM, external policy engines, and durable tenant/project resource isolation remain future work.

## Durable API Keys

`SQLiteApiKeyStore` stores only SHA-256 hashes of API keys. The plaintext key is returned once when issued.

```python
from deltaeval.adapters.sqlite import SQLiteApiKeyStore

store = SQLiteApiKeyStore(".testdata/deltaeval_api.db")
api_key, record = store.issue_key(
    actor="ci-runner",
    roles=("runner",),
    tenant_id="tenant-a",
    project_ids=("project-1",),
    metadata={"purpose": "ci"},
)
```

Use the key with either supported header:

```bash
curl -H "Authorization: Bearer $DELTAEVAL_API_KEY" http://localhost:8000/v1/runs
```

## Revocation And Rotation

```python
store.revoke_key(record.key_id)
new_api_key, new_record = store.rotate_key(record.key_id)
```

Revoked keys remain in the database for audit/history, but `ApiAuthConfig` rejects them because they are no longer active.

## ASGI Configuration

Enable auth and durable key lookup for the ASGI entrypoint:

```bash
DELTAEVAL_AUTH_ENABLED=true \
DELTAEVAL_API_KEY_STORE_ENABLED=true \
DELTAEVAL_DB_PATH=.testdata/deltaeval_api.db \
uvicorn deltaeval.api.asgi:app --host 0.0.0.0 --port 8000
```

Static JSON keys and durable keys can coexist during migration. Durable key principals carry `key_id`, `tenant_id`, and `project_ids` into auth audit metadata.

## Tenant And Project Scope

Durable or static principals can carry:

- `tenant_id`: the tenant boundary associated with the credential.
- `project_ids`: the projects the credential can access.

Clients may send:

```bash
X-DeltaEval-Tenant: tenant-a
X-DeltaEval-Project: project-1
```

When auth is enabled:

- If a credential has `tenant_id`, requests for a different tenant are rejected with `tenant_forbidden`.
- If a credential has one allowed project and no project header is sent, DeltaEval uses that project as the default scope.
- If a credential has multiple allowed projects, clients must send `X-DeltaEval-Project`.
- Requests outside the allowed project set are rejected with `project_forbidden`.

The selected `tenant_id` and `project_id` are included in auth audit metadata.

Resources created through authenticated API writes are tagged with `metadata.security_scope`, and the API filters or blocks scoped reads for runs, run jobs, datasets, run detail subresources, feedback, failures, comparisons, and release-control views.

SQLite now also stores `tenant_id` and `project_id` columns with indexes for runs, datasets, run jobs, trace spans, retrieval hits, tool calls, span usage, judge decisions, comparison reports, and comparison deltas, so the main ledger and evidence queries can push scope filters into SQL. Some legacy artifact and feedback paths still derive scope through their parent run in this iteration.

## Audit Events

When API auth is enabled, the HTTP boundary emits:

- `auth.allowed` for authenticated and authorized requests.
- `auth.failed` for missing, invalid, expired, or revoked credentials.
- `auth.scope_denied` for tenant/project scope violations.
- `authz.denied` for authenticated principals without the required action.

Downstream domain actions still emit their domain-specific audit events, such as `run_job.enqueued`, `trace.ingested`, or `release_decision.created`.

## Remaining Enterprise Work

- OIDC/JWT validation and identity-provider group mapping.
- Durable policy objects beyond static role/action maps.
- Physical tenant/project columns and query pushdown for remaining artifact/feedback tables and any future non-SQL adapters.
- Secret-management integration and operational key issuance CLI.
- Auth audit export and SIEM-friendly event schemas.
