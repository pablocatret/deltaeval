# Security Policy

DeltaEval is a self-hosted technical beta. It includes API-key authentication, static RBAC, durable hashed API keys, scoped reads, audit events, and local deployment defaults.

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.1.x-beta` | Security reports reviewed |
| Older snapshots | Not supported |

## Reporting Security Issues

Use GitHub Security Advisories when available. If advisories are not available yet, open a minimal GitHub issue that does not disclose exploit details and ask for a private security contact.

Do not publish working exploit payloads in public issues.

## Expected Deployment Posture

- Replace all demo API keys before exposing the API.
- Keep `DELTAEVAL_DEMO_MUTATIONS=false` outside local demos.
- Keep `DELTAEVAL_BOOTSTRAP_MUTATIONS=false` unless intentionally registering bootstrap capabilities.
- Use HTTPS and an external reverse proxy when serving outside localhost.
- Treat SQLite mode as suitable for small self-hosted deployments, not multi-tenant enterprise scale.
- Review external LLM judge endpoints, data-sharing terms, and provider controls before enabling `DELTAEVAL_LLM_JUDGE_ENABLED=true`.
- Run your own security review before exposing DeltaEval to untrusted networks or sensitive data.
- Review `PRIVACY.md` before ingesting personal data, secrets, customer content, production traces, employee data, or regulated data.

No service-level agreement, support obligation, bug bounty, incident response commitment, or remediation timeline is offered for the beta unless separately agreed in writing.

## Beta Coverage

- API-key authentication and static RBAC.
- Durable hashed API keys for small self-hosted deployments.
- Tenant/project scoped reads and writes for supported API resources.
- Audit events for authentication, authorization, and domain actions.
