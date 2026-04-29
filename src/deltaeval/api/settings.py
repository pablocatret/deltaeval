"""Environment-backed API settings for self-hosted deployments."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from typing import Mapping

from deltaeval.api.security import ApiAuthConfig, ApiKeyPrincipal
from deltaeval.capabilities.judges import LLMJudgeSettings


DEFAULT_DB_PATH = ".testdata/deltaeval_api.db"


@dataclass(frozen=True, slots=True)
class ApiSettings:
    db_path: str = DEFAULT_DB_PATH
    auth_enabled: bool = False
    api_keys: dict[str, ApiKeyPrincipal] = field(default_factory=dict)
    api_key_store_enabled: bool = False
    bootstrap_mutations_enabled: bool = False
    demo_mutations_enabled: bool = False
    cors_origins: tuple[str, ...] = ()
    llm_judge: LLMJudgeSettings = field(default_factory=LLMJudgeSettings)

    def to_auth_config(self) -> ApiAuthConfig:
        return ApiAuthConfig(enabled=self.auth_enabled, api_keys=self.api_keys)


def load_api_settings(env: Mapping[str, str] | None = None) -> ApiSettings:
    values = env or os.environ
    return ApiSettings(
        db_path=_get_string(values, "DELTAEVAL_DB_PATH", DEFAULT_DB_PATH),
        auth_enabled=_get_bool(values, "DELTAEVAL_AUTH_ENABLED", False),
        api_keys=_parse_api_keys(values.get("DELTAEVAL_API_KEYS_JSON", "")),
        api_key_store_enabled=_get_bool(values, "DELTAEVAL_API_KEY_STORE_ENABLED", False),
        bootstrap_mutations_enabled=_get_bool(values, "DELTAEVAL_BOOTSTRAP_MUTATIONS", False),
        demo_mutations_enabled=_get_bool(values, "DELTAEVAL_DEMO_MUTATIONS", False),
        cors_origins=_parse_csv(values.get("DELTAEVAL_CORS_ORIGINS", "")),
        llm_judge=LLMJudgeSettings.from_env(values),
    )


def _get_string(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name, "").strip()
    return value or default


def _get_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    value = env.get(name)
    if value is None or not value.strip():
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value.")


def _parse_csv(value: str) -> tuple[str, ...]:
    if not value.strip():
        return ()
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _parse_api_keys(value: str) -> dict[str, ApiKeyPrincipal]:
    if not value.strip():
        return {}
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("DELTAEVAL_API_KEYS_JSON must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise ValueError("DELTAEVAL_API_KEYS_JSON must be an object keyed by API key.")

    api_keys: dict[str, ApiKeyPrincipal] = {}
    for api_key, principal in payload.items():
        key = str(api_key).strip()
        if not key:
            raise ValueError("DELTAEVAL_API_KEYS_JSON cannot contain empty API keys.")
        if not isinstance(principal, dict):
            raise ValueError("DELTAEVAL_API_KEYS_JSON principal values must be objects.")
        actor = str(principal.get("actor", "")).strip()
        if not actor:
            raise ValueError("DELTAEVAL_API_KEYS_JSON principals require an actor.")
        roles_payload = principal.get("roles", ("viewer",))
        if isinstance(roles_payload, str):
            roles = (roles_payload.strip(),)
        else:
            roles = tuple(str(role).strip() for role in roles_payload if str(role).strip())
        project_ids_payload = principal.get("project_ids", ())
        if isinstance(project_ids_payload, str):
            project_ids = (project_ids_payload.strip(),)
        else:
            project_ids = tuple(str(project).strip() for project in project_ids_payload if str(project).strip())
        tenant_id = str(principal.get("tenant_id", "")).strip() or None
        key_id = str(principal.get("key_id", "")).strip() or None
        api_keys[key] = ApiKeyPrincipal(
            actor=actor,
            roles=roles or ("viewer",),
            key_id=key_id,
            tenant_id=tenant_id,
            project_ids=project_ids,
        )
    return api_keys
