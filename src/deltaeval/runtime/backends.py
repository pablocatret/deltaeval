"""Execution backends for API-triggered workflows."""

from __future__ import annotations

from typing import Any, Callable

from deltaeval.domain.ports import ExecutionBackendPort, RegistryPort


class LocalPresetExecutionBackend(ExecutionBackendPort):
    """Builds synchronous executors from registry-backed runtime presets."""

    def create_executor(self, runtime_name: str, registry: RegistryPort) -> Callable[[dict[str, Any]], dict[str, Any]]:
        try:
            preset = registry.get("runtime_preset", runtime_name)
        except KeyError as exc:
            raise KeyError(f"Unknown runtime preset: {runtime_name}") from exc

        mode = preset.get("mode", "static")
        if mode == "static":
            payload = preset.get("payload", {})
            return lambda _: dict(payload)
        if mode == "echo_expected":
            template = preset.get("payload", {})
            answer_key = preset.get("answer_key", "answer")

            def executor(example_payload: dict[str, Any]) -> dict[str, Any]:
                payload = dict(template)
                if answer_key in example_payload:
                    payload["answer"] = example_payload[answer_key]
                return payload

            return executor
        if mode == "keyword_map":
            mappings = preset.get("mappings", [])
            fallback = preset.get("fallback", {})
            input_key = preset.get("input_key", "question")

            def executor(example_payload: dict[str, Any]) -> dict[str, Any]:
                value = str(example_payload.get(input_key, "")).lower()
                for item in mappings:
                    if item.get("contains", "").lower() in value:
                        return dict(item.get("payload", {}))
                return dict(fallback)

            return executor
        raise ValueError(f"Unsupported runtime preset mode: {mode}")
