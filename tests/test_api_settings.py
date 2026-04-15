from __future__ import annotations

import unittest
from pathlib import Path

from deltaeval.api.settings import DEFAULT_DB_PATH, load_api_settings


ROOT = Path(__file__).resolve().parents[1]


class ApiSettingsTests(unittest.TestCase):
    def test_settings_defaults_are_local_compatible(self) -> None:
        settings = load_api_settings({})
        self.assertEqual(settings.db_path, DEFAULT_DB_PATH)
        self.assertFalse(settings.auth_enabled)
        self.assertEqual(settings.api_keys, {})
        self.assertFalse(settings.api_key_store_enabled)
        self.assertFalse(settings.bootstrap_mutations_enabled)
        self.assertFalse(settings.demo_mutations_enabled)
        self.assertEqual(settings.cors_origins, ())

    def test_settings_parse_api_keys_and_cors(self) -> None:
        settings = load_api_settings(
            {
                "DELTAEVAL_DB_PATH": "/tmp/deltaeval.db",
                "DELTAEVAL_AUTH_ENABLED": "true",
                "DELTAEVAL_API_KEY_STORE_ENABLED": "true",
                "DELTAEVAL_BOOTSTRAP_MUTATIONS": "1",
                "DELTAEVAL_DEMO_MUTATIONS": "true",
                "DELTAEVAL_CORS_ORIGINS": "https://app.example.com, http://localhost:5173 ",
                "DELTAEVAL_API_KEYS_JSON": '{"secret": {"actor": "alice", "roles": ["admin", "runner"], "tenant_id": "tenant-a", "project_ids": ["project-1"]}}',
            }
        )
        self.assertEqual(settings.db_path, "/tmp/deltaeval.db")
        self.assertTrue(settings.auth_enabled)
        self.assertTrue(settings.api_key_store_enabled)
        self.assertTrue(settings.bootstrap_mutations_enabled)
        self.assertTrue(settings.demo_mutations_enabled)
        self.assertEqual(settings.cors_origins, ("https://app.example.com", "http://localhost:5173"))
        self.assertEqual(settings.api_keys["secret"].actor, "alice")
        self.assertEqual(settings.api_keys["secret"].roles, ("admin", "runner"))
        self.assertEqual(settings.api_keys["secret"].tenant_id, "tenant-a")
        self.assertEqual(settings.api_keys["secret"].project_ids, ("project-1",))

    def test_env_example_is_valid_for_self_hosted_settings(self) -> None:
        env = {}
        for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            key, value = stripped.split("=", 1)
            env[key] = value

        settings = load_api_settings(env)
        self.assertEqual(settings.db_path, "/data/deltaeval.db")
        self.assertTrue(settings.auth_enabled)
        self.assertFalse(settings.bootstrap_mutations_enabled)
        self.assertFalse(settings.demo_mutations_enabled)
        self.assertIn("local-admin", settings.api_keys)
        self.assertEqual(settings.api_keys["local-admin"].roles, ("admin",))

    def test_settings_reject_invalid_values(self) -> None:
        with self.assertRaises(ValueError):
            load_api_settings({"DELTAEVAL_AUTH_ENABLED": "maybe"})
        with self.assertRaises(ValueError):
            load_api_settings({"DELTAEVAL_API_KEYS_JSON": "not-json"})
        with self.assertRaises(ValueError):
            load_api_settings({"DELTAEVAL_API_KEYS_JSON": '{"secret": {"roles": ["admin"]}}'})


if __name__ == "__main__":
    unittest.main()
