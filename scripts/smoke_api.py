from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

import httpx

from deltaeval.api.asgi import create_asgi_app
from deltaeval.api.settings import ApiSettings
from deltaeval.api.security import ApiKeyPrincipal


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "deltaeval.db")
        app = create_asgi_app(
            ApiSettings(
                db_path=db_path,
                auth_enabled=True,
                api_keys={"smoke-key": ApiKeyPrincipal(actor="smoke", roles=("viewer",))},
            )
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/ready")).status_code == 200
            assert (await client.get("/v1/runs")).status_code == 401

            authorized = await client.get("/v1/runs", headers={"Authorization": "Bearer smoke-key"})
            assert authorized.status_code == 200
            assert "items" in authorized.json()
            assert "page" in authorized.json()

            metrics = await client.get("/metrics")
            assert metrics.status_code == 200
            assert metrics.json()["status"] == "ok"


if __name__ == "__main__":
    asyncio.run(main())
