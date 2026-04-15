"""HTTP API authentication helpers.

This module stays at the API boundary so API-key details do not leak into the
domain schemas or ports.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class ApiPrincipal:
    actor: str
    roles: frozenset[str] = frozenset()
    key_id: str | None = None
    tenant_id: str | None = None
    project_ids: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ApiKeyPrincipal:
    actor: str
    roles: tuple[str, ...] = ("viewer",)
    key_id: str | None = None
    tenant_id: str | None = None
    project_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ApiKeyRecord:
    key_id: str
    key_hash: str
    actor: str
    roles: tuple[str, ...] = ("viewer",)
    tenant_id: str | None = None
    project_ids: tuple[str, ...] = ()
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def active(self) -> bool:
        now = datetime.now(UTC)
        return self.revoked_at is None and (self.expires_at is None or self.expires_at > now)


class ApiKeyStore(Protocol):
    def lookup_key(self, api_key: str) -> ApiKeyRecord | None: ...

    def mark_used(self, key_id: str, *, used_at: datetime | None = None) -> None: ...


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def generate_api_key(prefix: str = "de") -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


@dataclass(slots=True)
class ApiAuthConfig:
    enabled: bool = False
    api_keys: Mapping[str, ApiKeyPrincipal | Mapping[str, Any]] = field(default_factory=dict)
    api_key_store: ApiKeyStore | None = None
    allow_actor_header_when_disabled: bool = True

    def resolve_principal(self, headers: Mapping[str, str]) -> ApiPrincipal:
        if not self.enabled:
            actor = "system"
            if self.allow_actor_header_when_disabled:
                actor = self._clean_header(headers.get("X-DeltaEval-Actor")) or actor
            return ApiPrincipal(actor=actor)

        api_key = self._extract_api_key(headers)
        if api_key is None:
            raise ApiAuthError("auth_required", "Authentication is required.", status_code=401)

        principal = self.api_keys.get(api_key)
        if principal is None and self.api_key_store is not None:
            record = self.api_key_store.lookup_key(api_key)
            if record is not None and record.active:
                self.api_key_store.mark_used(record.key_id)
                return ApiPrincipal(
                    actor=record.actor,
                    roles=frozenset(record.roles),
                    key_id=record.key_id,
                    tenant_id=record.tenant_id,
                    project_ids=frozenset(record.project_ids),
                )
        if principal is None:
            raise ApiAuthError("invalid_api_key", "API key is invalid.", status_code=401)

        normalized = self._normalize_principal(principal)
        if not normalized.actor:
            raise ApiAuthError("invalid_api_key", "API key is invalid.", status_code=401)
        return ApiPrincipal(
            actor=normalized.actor,
            roles=frozenset(normalized.roles),
            key_id=normalized.key_id,
            tenant_id=normalized.tenant_id,
            project_ids=frozenset(normalized.project_ids),
        )

    def configured_principals(self) -> tuple[ApiPrincipal, ...]:
        principals = []
        for principal in self.api_keys.values():
            normalized = self._normalize_principal(principal)
            if normalized.actor:
                principals.append(
                    ApiPrincipal(
                        actor=normalized.actor,
                        roles=frozenset(normalized.roles),
                        key_id=normalized.key_id,
                        tenant_id=normalized.tenant_id,
                        project_ids=frozenset(normalized.project_ids),
                    )
                )
        return tuple(principals)

    def _extract_api_key(self, headers: Mapping[str, str]) -> str | None:
        bearer = self._clean_header(headers.get("Authorization"))
        if bearer:
            scheme, _, token = bearer.partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()

        return self._clean_header(headers.get("X-DeltaEval-API-Key"))

    def _normalize_principal(self, principal: ApiKeyPrincipal | Mapping[str, Any]) -> ApiKeyPrincipal:
        if isinstance(principal, ApiKeyPrincipal):
            return principal
        actor = str(principal.get("actor", "")).strip()
        roles = tuple(str(role).strip() for role in principal.get("roles", ("viewer",)) if str(role).strip())
        project_ids = tuple(str(project).strip() for project in principal.get("project_ids", ()) if str(project).strip())
        tenant_id = str(principal.get("tenant_id", "")).strip() or None
        key_id = str(principal.get("key_id", "")).strip() or None
        return ApiKeyPrincipal(actor=actor, roles=roles or ("viewer",), key_id=key_id, tenant_id=tenant_id, project_ids=project_ids)

    def _clean_header(self, value: str | None) -> str | None:
        if value and value.strip():
            return value.strip()
        return None


class ApiAuthError(Exception):
    def __init__(self, code: str, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def resolve_security_scope(principal: ApiPrincipal, headers: Mapping[str, str]) -> dict[str, Any]:
    tenant_id = _clean_scope_header(headers.get("X-DeltaEval-Tenant")) or principal.tenant_id
    if principal.tenant_id and tenant_id != principal.tenant_id:
        raise ApiAuthError("tenant_forbidden", "Actor is not authorized for this tenant.", status_code=403)

    requested_project = _clean_scope_header(headers.get("X-DeltaEval-Project"))
    if principal.project_ids:
        if requested_project is None and len(principal.project_ids) == 1:
            requested_project = next(iter(principal.project_ids))
        if requested_project is None:
            raise ApiAuthError("project_required", "A project scope is required for this actor.", status_code=403)
        if requested_project not in principal.project_ids:
            raise ApiAuthError("project_forbidden", "Actor is not authorized for this project.", status_code=403)

    return {"tenant_id": tenant_id, "project_id": requested_project}


def _clean_scope_header(value: str | None) -> str | None:
    if value and value.strip():
        return value.strip()
    return None
