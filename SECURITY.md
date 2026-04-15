# Security Policy

DeltaEval is currently a self-hosted technical beta. It includes API-key authentication, static RBAC, durable hashed API keys, scoped reads, audit events, and local deployment defaults, but it is not a complete enterprise identity plane.

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.1.x-beta` | Security fixes considered |
| Older snapshots | Not supported |

## Reporting Security Issues

Use GitHub Security Advisories if enabled on the public repository. If advisories are not available yet, open a minimal GitHub issue that does not disclose exploit details and request a non-public maintainer contact.

Do not publish working exploit payloads in public issues.

## Expected Deployment Posture

- Replace all demo API keys before exposing the API.
- Keep `DELTAEVAL_DEMO_MUTATIONS=false` outside local demos.
- Keep `DELTAEVAL_BOOTSTRAP_MUTATIONS=false` unless intentionally registering bootstrap capabilities.
- Use HTTPS and an external reverse proxy when serving outside localhost.
- Treat SQLite mode as suitable for small self-hosted deployments, not multi-tenant enterprise scale.

## Out Of Scope For The Current Beta

- OIDC/JWT identity provider integration.
- SCIM, SSO, or centralized user lifecycle management.
- External policy engines.
- Enterprise secret-management integration.
- Formal compliance attestations.
