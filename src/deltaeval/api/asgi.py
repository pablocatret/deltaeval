"""ASGI entrypoint for self-hosted DeltaEval API deployments."""

from __future__ import annotations

from pathlib import Path

from deltaeval.api.app import create_app
from deltaeval.api.settings import ApiSettings, load_api_settings
from deltaeval.adapters.sqlite import SQLiteApiKeyStore
from deltaeval.demo import seed_demo_framework
from deltaeval.sdk import DeltaEval


def create_asgi_app(settings: ApiSettings | None = None):
    resolved = settings or load_api_settings()
    db_path = Path(resolved.db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    framework = DeltaEval.create_sqlite(db_path)
    auth_config = resolved.to_auth_config()
    if resolved.api_key_store_enabled:
        auth_config.api_key_store = SQLiteApiKeyStore(db_path)
    return create_app(
        framework.app,
        bootstrap_mutations_enabled=resolved.bootstrap_mutations_enabled,
        api_auth_config=auth_config,
        cors_origins=resolved.cors_origins,
        demo_mutations_enabled=resolved.demo_mutations_enabled,
        demo_seed_callback=lambda: seed_demo_framework(framework, db_path=str(db_path)),
        llm_judge_settings=resolved.llm_judge,
    )


app = create_asgi_app()
