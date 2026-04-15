"""SQLite-backed persistence adapters for DeltaEval."""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Sequence

from deltaeval.adapters.serialization import json_dumps, json_loads
from deltaeval.api.security import ApiKeyRecord, generate_api_key, hash_api_key
from deltaeval.domain.base import serialize
from deltaeval.domain.ports import (
    AnalyticsStorePort,
    ArtifactStorePort,
    AuditPort,
    AuthzPort,
    DatasetStorePort,
    FeedbackPort,
    PolicyPort,
    RegistryPort,
    RunJobStorePort,
    RunStorePort,
    TraceStorePort,
)
from deltaeval.domain.rehydrate import (
    artifact_record_from_dict,
    comparison_report_from_dict,
    dataset_spec_from_dict,
    failure_mode_from_dict,
    feedback_record_from_dict,
    metric_result_from_dict,
    release_decision_record_from_dict,
    run_record_from_dict,
    run_job_record_from_dict,
    scorecard_from_dict,
    trace_span_from_dict,
)
from deltaeval.domain.schemas import ArtifactRecord, ComparisonReport, DatasetSpec, FailureMode, FeedbackRecord, JudgeDecision, MetricResult, ReleaseDecisionRecord, ReleaseGate, RunJobRecord, RunRecord, Scorecard, TraceSpan


SCHEMA_VERSION = 7

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS traces (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        parent_span_id TEXT,
        kind TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS datasets (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        tenant_id TEXT,
        project_id TEXT,
        dataset_kind TEXT NOT NULL,
        version_label TEXT,
        parent_dataset_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS artifacts (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS feedback (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        label TEXT NOT NULL,
        severity TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS registry (
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        payload TEXT NOT NULL,
        PRIMARY KEY(kind, name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS gate_evaluations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scorecard_id TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        resource TEXT NOT NULL,
        metadata TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_jobs (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        status TEXT NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        idempotency_key TEXT,
        created_at TEXT NOT NULL,
        claimed_at TEXT,
        heartbeat_at TEXT,
        lease_expires_at TEXT,
        cancel_requested_at TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS metric_results (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        scorecard_id TEXT NOT NULL,
        metric_name TEXT NOT NULL,
        severity TEXT NOT NULL,
        passed INTEGER NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS failure_modes (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        scorecard_id TEXT NOT NULL,
        metric_name TEXT,
        category TEXT,
        severity TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS release_decisions (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        scorecard_id TEXT,
        decision TEXT NOT NULL,
        created_at TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS api_keys (
        key_id TEXT PRIMARY KEY,
        key_hash TEXT NOT NULL UNIQUE,
        actor TEXT NOT NULL,
        tenant_id TEXT,
        roles TEXT NOT NULL,
        project_ids TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT,
        revoked_at TEXT,
        last_used_at TEXT,
        metadata TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS trace_spans (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        parent_span_id TEXT,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        status TEXT NOT NULL,
        started_at TEXT,
        ended_at TEXT,
        cost REAL NOT NULL,
        tokens INTEGER NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS retrieval_hits_readmodel (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        span_id TEXT NOT NULL,
        document_id TEXT,
        chunk_id TEXT,
        rank INTEGER,
        score REAL,
        attributed INTEGER NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tool_calls_readmodel (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        span_id TEXT NOT NULL,
        tool_name TEXT NOT NULL,
        latency_ms REAL NOT NULL,
        success INTEGER NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS span_usage (
        span_id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        cost REAL NOT NULL,
        tokens INTEGER NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS judge_decisions_readmodel (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL,
        scorecard_id TEXT,
        judge_name TEXT NOT NULL,
        score REAL NOT NULL,
        verdict TEXT NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS comparison_reports (
        id TEXT PRIMARY KEY,
        baseline_run_id TEXT NOT NULL,
        candidate_run_id TEXT NOT NULL,
        regression_count INTEGER NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS comparison_deltas (
        id TEXT PRIMARY KEY,
        comparison_id TEXT NOT NULL,
        metric_name TEXT NOT NULL,
        baseline_score REAL NOT NULL,
        candidate_score REAL NOT NULL,
        delta REAL NOT NULL,
        regression INTEGER NOT NULL,
        tenant_id TEXT,
        project_id TEXT,
        payload TEXT NOT NULL
    )
    """,
)

INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_traces_run_parent ON traces(run_id, parent_span_id)",
    "CREATE INDEX IF NOT EXISTS idx_traces_kind ON traces(kind)",
    "CREATE INDEX IF NOT EXISTS idx_datasets_kind_version ON datasets(dataset_kind, version_label)",
    "CREATE INDEX IF NOT EXISTS idx_artifacts_run_kind ON artifacts(run_id, kind)",
    "CREATE INDEX IF NOT EXISTS idx_feedback_run_severity ON feedback(run_id, severity)",
    "CREATE INDEX IF NOT EXISTS idx_gate_evaluations_scorecard ON gate_evaluations(scorecard_id)",
    "CREATE INDEX IF NOT EXISTS idx_audit_events_resource_action ON audit_events(resource, action)",
    "CREATE INDEX IF NOT EXISTS idx_audit_events_actor_created ON audit_events(actor, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_run_jobs_status_created ON run_jobs(status, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_run_jobs_status_lease ON run_jobs(status, lease_expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_run_jobs_run_id ON run_jobs(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_runs_scope ON runs(tenant_id, project_id)",
    "CREATE INDEX IF NOT EXISTS idx_datasets_scope ON datasets(tenant_id, project_id)",
    "CREATE INDEX IF NOT EXISTS idx_run_jobs_scope_status ON run_jobs(tenant_id, project_id, status)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_run_jobs_idempotency_key ON run_jobs(idempotency_key) WHERE idempotency_key IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_metric_results_run ON metric_results(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_metric_results_scorecard ON metric_results(scorecard_id)",
    "CREATE INDEX IF NOT EXISTS idx_metric_results_metric ON metric_results(metric_name)",
    "CREATE INDEX IF NOT EXISTS idx_failure_modes_run ON failure_modes(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_failure_modes_scorecard ON failure_modes(scorecard_id)",
    "CREATE INDEX IF NOT EXISTS idx_failure_modes_category_severity ON failure_modes(category, severity)",
    "CREATE INDEX IF NOT EXISTS idx_release_decisions_run ON release_decisions(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_release_decisions_decision_created ON release_decisions(decision, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_api_keys_actor ON api_keys(actor)",
    "CREATE INDEX IF NOT EXISTS idx_api_keys_tenant ON api_keys(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_api_keys_revoked ON api_keys(revoked_at)",
    "CREATE INDEX IF NOT EXISTS idx_trace_spans_run_kind ON trace_spans(run_id, kind, status)",
    "CREATE INDEX IF NOT EXISTS idx_trace_spans_scope ON trace_spans(tenant_id, project_id)",
    "CREATE INDEX IF NOT EXISTS idx_retrieval_hits_run_rank ON retrieval_hits_readmodel(run_id, rank)",
    "CREATE INDEX IF NOT EXISTS idx_retrieval_hits_scope ON retrieval_hits_readmodel(tenant_id, project_id)",
    "CREATE INDEX IF NOT EXISTS idx_tool_calls_run_tool ON tool_calls_readmodel(run_id, tool_name, success)",
    "CREATE INDEX IF NOT EXISTS idx_tool_calls_scope ON tool_calls_readmodel(tenant_id, project_id)",
    "CREATE INDEX IF NOT EXISTS idx_span_usage_run ON span_usage(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_judge_decisions_run ON judge_decisions_readmodel(run_id, judge_name)",
    "CREATE INDEX IF NOT EXISTS idx_comparison_reports_candidate ON comparison_reports(candidate_run_id)",
    "CREATE INDEX IF NOT EXISTS idx_comparison_reports_scope ON comparison_reports(tenant_id, project_id)",
    "CREATE INDEX IF NOT EXISTS idx_comparison_deltas_comparison_metric ON comparison_deltas(comparison_id, metric_name)",
)


class SQLiteStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        if self.path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def connection(self):
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self.connection() as conn:
            for statement in SCHEMA_STATEMENTS:
                conn.execute(statement)
            self._ensure_run_job_v3_columns(conn)
            self._ensure_scope_v6_columns(conn)
            for statement in INDEX_STATEMENTS:
                conn.execute(statement)
            for version in range(1, SCHEMA_VERSION + 1):
                conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, datetime.now(UTC).isoformat()),
                )
            conn.commit()

    def _ensure_run_job_v3_columns(self, conn: sqlite3.Connection) -> None:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(run_jobs)").fetchall()}
        for name in ("claimed_at", "heartbeat_at", "lease_expires_at", "cancel_requested_at"):
            if name not in columns:
                conn.execute(f"ALTER TABLE run_jobs ADD COLUMN {name} TEXT")

    def _ensure_scope_v6_columns(self, conn: sqlite3.Connection) -> None:
        for table in ("runs", "datasets", "run_jobs"):
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            for name in ("tenant_id", "project_id"):
                if name not in columns:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} TEXT")

    def applied_migrations(self) -> tuple[int, ...]:
        with self.connection() as conn:
            rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
        return tuple(row["version"] for row in rows)


def _scope_values(payload: dict[str, Any]) -> tuple[str | None, str | None]:
    scope = (payload.get("metadata") or {}).get("security_scope") or {}
    return scope.get("tenant_id"), scope.get("project_id")


def _scope_from_run(conn: sqlite3.Connection, run_id: str) -> tuple[str | None, str | None]:
    row = conn.execute("SELECT tenant_id, project_id FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is not None:
        return row["tenant_id"], row["project_id"]
    return None, None


class SQLiteTraceStore(SQLiteStore, TraceStorePort):
    def save_spans(self, spans: Sequence[TraceSpan]) -> None:
        with self.connection() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO traces (id, run_id, parent_span_id, kind, payload) VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        span.id,
                        span.run_id,
                        span.parent_span_id,
                        span.kind,
                        json_dumps(serialize(span)),
                    )
                    for span in spans
                ],
            )
            for span in spans:
                self._save_span_readmodels(conn, span)
            conn.commit()

    def get_spans(self, run_id: str) -> list[TraceSpan]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT payload FROM traces WHERE run_id = ? ORDER BY parent_span_id IS NOT NULL, id",
                (run_id,),
            ).fetchall()
        return [trace_span_from_dict(json_loads(row["payload"])) for row in rows]

    def list_span_rows(
        self,
        *,
        run_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        tenant_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses, params = self._where_scope(run_id=run_id, tenant_id=tenant_id, project_id=project_id)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM trace_spans{where} ORDER BY started_at, id", tuple(params)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def list_retrieval_hit_rows(self, *, run_id: str | None = None, tenant_id: str | None = None, project_id: str | None = None) -> list[dict[str, Any]]:
        clauses, params = self._where_scope(run_id=run_id, tenant_id=tenant_id, project_id=project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM retrieval_hits_readmodel{where} ORDER BY run_id, rank, id", tuple(params)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def list_tool_call_rows(
        self,
        *,
        run_id: str | None = None,
        tool_name: str | None = None,
        success: bool | None = None,
        tenant_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses, params = self._where_scope(run_id=run_id, tenant_id=tenant_id, project_id=project_id)
        if tool_name is not None:
            clauses.append("tool_name = ?")
            params.append(tool_name)
        if success is not None:
            clauses.append("success = ?")
            params.append(1 if success else 0)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM tool_calls_readmodel{where} ORDER BY run_id, tool_name, id", tuple(params)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def list_usage_rows(self, *, run_id: str | None = None, tenant_id: str | None = None, project_id: str | None = None) -> list[dict[str, Any]]:
        clauses, params = self._where_scope(run_id=run_id, tenant_id=tenant_id, project_id=project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM span_usage{where} ORDER BY run_id, span_id", tuple(params)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def _save_span_readmodels(self, conn: sqlite3.Connection, span: TraceSpan) -> None:
        payload = serialize(span)
        tenant_id, project_id = _scope_values(payload)
        if tenant_id is None and project_id is None:
            tenant_id, project_id = _scope_from_run(conn, span.run_id)
        conn.execute(
            """
            INSERT OR REPLACE INTO trace_spans (
                id, run_id, parent_span_id, name, kind, status, started_at, ended_at, cost, tokens, tenant_id, project_id, payload
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                span.id,
                span.run_id,
                span.parent_span_id,
                span.name,
                span.kind,
                span.status,
                span.started_at.isoformat() if span.started_at else None,
                span.ended_at.isoformat() if span.ended_at else None,
                span.cost,
                span.tokens,
                tenant_id,
                project_id,
                json_dumps(payload),
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO span_usage (span_id, run_id, kind, cost, tokens, tenant_id, project_id, payload)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                span.id,
                span.run_id,
                span.kind,
                span.cost,
                span.tokens,
                tenant_id,
                project_id,
                json_dumps({"span_id": span.id, "run_id": span.run_id, "kind": span.kind, "cost": span.cost, "tokens": span.tokens}),
            ),
        )
        for hit in span.retrieval_hits:
            hit_payload = {**serialize(hit), "run_id": span.run_id, "span_id": span.id}
            conn.execute(
                """
                INSERT OR REPLACE INTO retrieval_hits_readmodel (
                    id, run_id, span_id, document_id, chunk_id, rank, score, attributed, tenant_id, project_id, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (hit.id, span.run_id, span.id, hit.document_id, hit.chunk_id, hit.rank, hit.score, 1 if hit.attributed else 0, tenant_id, project_id, json_dumps(hit_payload)),
            )
        for tool in span.tool_calls:
            tool_payload = {**serialize(tool), "run_id": span.run_id, "span_id": span.id}
            conn.execute(
                """
                INSERT OR REPLACE INTO tool_calls_readmodel (
                    id, run_id, span_id, tool_name, latency_ms, success, tenant_id, project_id, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (tool.id, span.run_id, span.id, tool.tool_name, tool.latency_ms, 1 if tool.success else 0, tenant_id, project_id, json_dumps(tool_payload)),
            )

    def _where_scope(self, *, run_id: str | None = None, tenant_id: str | None = None, project_id: str | None = None) -> tuple[list[str], list[Any]]:
        clauses = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        return clauses, params


class SQLiteDatasetStore(SQLiteStore, DatasetStorePort):
    def save_dataset(self, dataset: DatasetSpec) -> None:
        payload = serialize(dataset)
        tenant_id, project_id = _scope_values(payload)
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO datasets (id, name, tenant_id, project_id, dataset_kind, version_label, parent_dataset_id, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset.id,
                    dataset.name,
                    tenant_id,
                    project_id,
                    dataset.dataset_kind,
                    dataset.version_label,
                    dataset.parent_dataset_id,
                    json_dumps(payload),
                ),
            )
            conn.commit()

    def get_dataset(self, name: str) -> DatasetSpec:
        with self.connection() as conn:
            row = conn.execute("SELECT payload FROM datasets WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise KeyError(name)
        return dataset_spec_from_dict(json_loads(row["payload"]))

    def list_datasets(self, *, tenant_id: str | None = None, project_id: str | None = None) -> list[DatasetSpec]:
        clauses = []
        params: list[Any] = []
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM datasets{where} ORDER BY name", tuple(params)).fetchall()
        return [dataset_spec_from_dict(json_loads(row["payload"])) for row in rows]


class SQLiteRunStore(SQLiteStore, RunStorePort):
    def create_run(self, run: RunRecord) -> RunRecord:
        self.update_run(run)
        return run

    def update_run(self, run: RunRecord) -> RunRecord:
        payload = serialize(run)
        tenant_id, project_id = _scope_values(payload)
        with self.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runs (id, tenant_id, project_id, payload) VALUES (?, ?, ?, ?)",
                (run.id, tenant_id, project_id, json_dumps(payload)),
            )
            conn.commit()
        return run

    def get_run(self, run_id: str) -> RunRecord:
        with self.connection() as conn:
            row = conn.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return run_record_from_dict(json_loads(row["payload"]))

    def list_runs(self, *, tenant_id: str | None = None, project_id: str | None = None) -> list[RunRecord]:
        clauses = []
        params: list[Any] = []
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM runs{where}", tuple(params)).fetchall()
        return [run_record_from_dict(json_loads(row["payload"])) for row in rows]


class SQLiteRunJobStore(SQLiteStore, RunJobStorePort):
    def create_job(self, job: RunJobRecord) -> RunJobRecord:
        self._ensure_idempotency_key_available(job)
        return self._save_job(job)

    def update_job(self, job: RunJobRecord) -> RunJobRecord:
        self._ensure_idempotency_key_available(job)
        return self._save_job(job)

    def _ensure_idempotency_key_available(self, job: RunJobRecord) -> None:
        if job.idempotency_key is None:
            return
        existing = self.get_job_by_idempotency_key(job.idempotency_key)
        if existing is not None and existing.id != job.id:
            raise ValueError(f"Run job idempotency key already exists: {job.idempotency_key}")

    def _save_job(self, job: RunJobRecord) -> RunJobRecord:
        payload = serialize(job)
        tenant_id, project_id = _scope_values(payload)
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO run_jobs (
                    id, run_id, status, tenant_id, project_id, idempotency_key, created_at,
                    claimed_at, heartbeat_at, lease_expires_at, cancel_requested_at, payload
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.run_id,
                    job.status,
                    tenant_id,
                    project_id,
                    job.idempotency_key,
                    job.created_at.isoformat(),
                    job.claimed_at.isoformat() if job.claimed_at else None,
                    job.heartbeat_at.isoformat() if job.heartbeat_at else None,
                    job.lease_expires_at.isoformat() if job.lease_expires_at else None,
                    job.cancel_requested_at.isoformat() if job.cancel_requested_at else None,
                    json_dumps(payload),
                ),
            )
            conn.commit()
        return job

    def get_job(self, job_id: str) -> RunJobRecord:
        with self.connection() as conn:
            row = conn.execute("SELECT payload FROM run_jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return run_job_record_from_dict(json_loads(row["payload"]))

    def get_job_by_idempotency_key(self, idempotency_key: str) -> RunJobRecord | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT payload FROM run_jobs WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        if row is None:
            return None
        return run_job_record_from_dict(json_loads(row["payload"]))

    def list_jobs(self, status: str | None = None, *, tenant_id: str | None = None, project_id: str | None = None) -> list[RunJobRecord]:
        clauses = []
        params: list[Any] = []
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM run_jobs{where} ORDER BY created_at, rowid", tuple(params)).fetchall()
        return [run_job_record_from_dict(json_loads(row["payload"])) for row in rows]

    def claim_next_queued(self, *, lease_seconds: int = 300) -> RunJobRecord | None:
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT payload FROM run_jobs
                WHERE status = 'queued'
                ORDER BY created_at, rowid
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                conn.commit()
                return None
            job = run_job_record_from_dict(json_loads(row["payload"]))
            now = datetime.now(UTC)
            job.status = "running"
            job.attempts += 1
            job.started_at = now
            job.claimed_at = now
            job.heartbeat_at = now
            job.lease_expires_at = now + timedelta(seconds=lease_seconds)
            job.ended_at = None
            payload = serialize(job)
            tenant_id, project_id = _scope_values(payload)
            conn.execute(
                """
                UPDATE run_jobs
                SET status = ?, tenant_id = ?, project_id = ?, claimed_at = ?, heartbeat_at = ?, lease_expires_at = ?, payload = ?
                WHERE id = ?
                """,
                (
                    job.status,
                    tenant_id,
                    project_id,
                    job.claimed_at.isoformat(),
                    job.heartbeat_at.isoformat(),
                    job.lease_expires_at.isoformat(),
                    json_dumps(payload),
                    job.id,
                ),
            )
            conn.commit()
            return job

    def heartbeat_job(self, job_id: str, *, lease_seconds: int = 300) -> RunJobRecord:
        job = self.get_job(job_id)
        now = datetime.now(UTC)
        job.heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        return self.update_job(job)

    def request_cancel(self, job_id: str, *, requested_at: datetime | None = None) -> RunJobRecord:
        job = self.get_job(job_id)
        job.cancel_requested_at = requested_at or datetime.now(UTC)
        return self.update_job(job)

    def recover_stale_running_jobs(self, *, now: datetime | None = None) -> list[RunJobRecord]:
        current = now or datetime.now(UTC)
        recovered = []
        for job in self.list_jobs(status="running"):
            stale = job.lease_expires_at is not None and job.lease_expires_at <= current
            timed_out = job.timeout_seconds is not None and job.claimed_at is not None and job.claimed_at + timedelta(seconds=job.timeout_seconds) <= current
            if not stale and not timed_out:
                continue
            job.last_error = "Run job lease expired." if stale else "Run job timed out."
            job.ended_at = current
            if job.attempts < job.max_attempts:
                job.status = "queued"
                job.ended_at = None
                job.claimed_at = None
                job.heartbeat_at = None
                job.lease_expires_at = None
            else:
                job.status = "failed"
            recovered.append(self.update_job(job))
        return recovered


class SQLiteArtifactStore(SQLiteStore, ArtifactStorePort):
    def save_artifact(self, artifact: ArtifactRecord) -> ArtifactRecord:
        with self.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO artifacts (id, run_id, kind, name, payload) VALUES (?, ?, ?, ?, ?)",
                (artifact.id, artifact.run_id, artifact.kind, artifact.name, json_dumps(serialize(artifact))),
            )
            conn.commit()
        return artifact

    def list_artifacts(self, run_id: str) -> list[ArtifactRecord]:
        with self.connection() as conn:
            rows = conn.execute("SELECT payload FROM artifacts WHERE run_id = ? ORDER BY name", (run_id,)).fetchall()
        return [artifact_record_from_dict(json_loads(row["payload"])) for row in rows]


class SQLiteFeedbackStore(SQLiteStore, FeedbackPort):
    def add_feedback(self, feedback: FeedbackRecord) -> FeedbackRecord:
        with self.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO feedback (id, run_id, label, severity, payload) VALUES (?, ?, ?, ?, ?)",
                (feedback.id, feedback.run_id, feedback.label, feedback.severity, json_dumps(serialize(feedback))),
            )
            conn.commit()
        return feedback

    def list_feedback(self, run_id: str) -> list[FeedbackRecord]:
        with self.connection() as conn:
            rows = conn.execute("SELECT payload FROM feedback WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
        return [feedback_record_from_dict(json_loads(row["payload"])) for row in rows]


class SQLiteAnalyticsStore(SQLiteStore, AnalyticsStorePort):
    def save_judge_decisions(self, run_id: str, scorecard_id: str, decisions: Sequence[JudgeDecision]) -> None:
        with self.connection() as conn:
            tenant_id, project_id = _scope_from_run(conn, run_id)
            conn.execute("DELETE FROM judge_decisions_readmodel WHERE run_id = ? AND scorecard_id = ?", (run_id, scorecard_id))
            conn.executemany(
                """
                INSERT OR REPLACE INTO judge_decisions_readmodel (
                    id, run_id, scorecard_id, judge_name, score, verdict, tenant_id, project_id, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        decision.id,
                        run_id,
                        scorecard_id,
                        decision.judge_name,
                        decision.score,
                        decision.verdict,
                        tenant_id,
                        project_id,
                        json_dumps(serialize(decision)),
                    )
                    for decision in decisions
                ],
            )
            conn.commit()

    def list_judge_decision_rows(
        self,
        *,
        run_id: str | None = None,
        judge_name: str | None = None,
        tenant_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if judge_name is not None:
            clauses.append("judge_name = ?")
            params.append(judge_name)
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM judge_decisions_readmodel{where} ORDER BY judge_name, id", tuple(params)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def save_metric_results(self, run_id: str, scorecard_id: str, metrics: Sequence[MetricResult]) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM metric_results WHERE run_id = ? AND scorecard_id = ?", (run_id, scorecard_id))
            conn.executemany(
                """
                INSERT OR REPLACE INTO metric_results (id, run_id, scorecard_id, metric_name, severity, passed, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        metric.id,
                        run_id,
                        scorecard_id,
                        metric.metric_name,
                        metric.severity,
                        1 if metric.passed else 0,
                        json_dumps(serialize(metric)),
                    )
                    for metric in metrics
                ],
            )
            conn.commit()

    def save_failure_modes(self, run_id: str, scorecard_id: str, failures: Sequence[FailureMode]) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM failure_modes WHERE run_id = ? AND scorecard_id = ?", (run_id, scorecard_id))
            conn.executemany(
                """
                INSERT OR REPLACE INTO failure_modes (id, run_id, scorecard_id, metric_name, category, severity, payload)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        failure.id,
                        run_id,
                        scorecard_id,
                        failure.metric_name,
                        failure.category,
                        failure.severity,
                        json_dumps(serialize(failure)),
                    )
                    for failure in failures
                ],
            )
            conn.commit()

    def list_metric_results(
        self,
        *,
        run_id: str | None = None,
        scorecard_id: str | None = None,
        metric_name: str | None = None,
        severity: str | None = None,
        passed: bool | None = None,
    ) -> list[MetricResult]:
        clauses = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if scorecard_id is not None:
            clauses.append("scorecard_id = ?")
            params.append(scorecard_id)
        if metric_name is not None:
            clauses.append("metric_name = ?")
            params.append(metric_name)
        if severity is not None:
            clauses.append("severity = ?")
            params.append(severity)
        if passed is not None:
            clauses.append("passed = ?")
            params.append(1 if passed else 0)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM metric_results{where} ORDER BY metric_name, id", tuple(params)).fetchall()
        return [metric_result_from_dict(json_loads(row["payload"])) for row in rows]

    def list_failure_modes(
        self,
        *,
        run_id: str | None = None,
        scorecard_id: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        metric_name: str | None = None,
    ) -> list[FailureMode]:
        clauses = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if scorecard_id is not None:
            clauses.append("scorecard_id = ?")
            params.append(scorecard_id)
        if category is not None:
            clauses.append("category = ?")
            params.append(category)
        if severity is not None:
            clauses.append("severity = ?")
            params.append(severity)
        if metric_name is not None:
            clauses.append("metric_name = ?")
            params.append(metric_name)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM failure_modes{where} ORDER BY category, metric_name, id", tuple(params)).fetchall()
        return [failure_mode_from_dict(json_loads(row["payload"])) for row in rows]

    def create_release_decision(self, decision: ReleaseDecisionRecord) -> ReleaseDecisionRecord:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO release_decisions (id, run_id, scorecard_id, decision, created_at, payload)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    decision.id,
                    decision.run_id,
                    decision.scorecard_id,
                    decision.decision,
                    decision.created_at.isoformat(),
                    json_dumps(serialize(decision)),
                ),
            )
            conn.commit()
        return decision

    def get_release_decision(self, decision_id: str) -> ReleaseDecisionRecord:
        with self.connection() as conn:
            row = conn.execute("SELECT payload FROM release_decisions WHERE id = ?", (decision_id,)).fetchone()
        if row is None:
            raise KeyError(decision_id)
        return release_decision_record_from_dict(json_loads(row["payload"]))

    def list_release_decisions(self, *, run_id: str | None = None, decision: str | None = None) -> list[ReleaseDecisionRecord]:
        clauses = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if decision is not None:
            clauses.append("decision = ?")
            params.append(decision)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM release_decisions{where} ORDER BY created_at DESC, id DESC", tuple(params)).fetchall()
        return [release_decision_record_from_dict(json_loads(row["payload"])) for row in rows]


class SQLiteRegistry(SQLiteStore, RegistryPort):
    def register(self, kind: str, name: str, value: Any) -> None:
        payload = serialize(value) if hasattr(value, "to_dict") else value
        with self.connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO registry (kind, name, payload) VALUES (?, ?, ?)",
                (kind, name, json_dumps(payload)),
            )
            if kind == "comparison":
                report = comparison_report_from_dict(payload) if isinstance(payload, dict) else value
                self._save_comparison_readmodel(conn, report)
            conn.commit()

    def get(self, kind: str, name: str) -> Any:
        with self.connection() as conn:
            row = conn.execute("SELECT payload FROM registry WHERE kind = ? AND name = ?", (kind, name)).fetchone()
        if row is None:
            raise KeyError((kind, name))
        return json_loads(row["payload"])

    def list(self, kind: str) -> Iterable[str]:
        with self.connection() as conn:
            rows = conn.execute("SELECT name FROM registry WHERE kind = ? ORDER BY name", (kind,)).fetchall()
        return tuple(row["name"] for row in rows)

    def list_comparison_rows(
        self,
        *,
        tenant_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if tenant_id is not None:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if project_id is not None:
            clauses.append("project_id = ?")
            params.append(project_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT payload FROM comparison_reports{where} ORDER BY id", tuple(params)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def list_comparison_delta_rows(self, comparison_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute("SELECT payload FROM comparison_deltas WHERE comparison_id = ? ORDER BY metric_name", (comparison_id,)).fetchall()
        return [json_loads(row["payload"]) for row in rows]

    def _save_comparison_readmodel(self, conn: sqlite3.Connection, report: ComparisonReport) -> None:
        payload = serialize(report)
        tenant_id, project_id = _scope_from_run(conn, report.candidate_run_id)
        conn.execute(
            """
            INSERT OR REPLACE INTO comparison_reports (
                id, baseline_run_id, candidate_run_id, regression_count, tenant_id, project_id, payload
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report.id,
                report.baseline_run_id,
                report.candidate_run_id,
                int((report.summary or {}).get("regression_count", 0)),
                tenant_id,
                project_id,
                json_dumps(payload),
            ),
        )
        conn.execute("DELETE FROM comparison_deltas WHERE comparison_id = ?", (report.id,))
        conn.executemany(
            """
            INSERT OR REPLACE INTO comparison_deltas (
                id, comparison_id, metric_name, baseline_score, candidate_score, delta, regression, tenant_id, project_id, payload
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    delta.id,
                    report.id,
                    delta.metric_name,
                    delta.baseline_score,
                    delta.candidate_score,
                    delta.delta,
                    1 if delta.regression else 0,
                    tenant_id,
                    project_id,
                    json_dumps(serialize(delta)),
                )
                for delta in report.deltas
            ],
        )


class SQLitePolicyEngine(SQLiteStore, PolicyPort):
    def apply_release_gates(self, scorecard: Scorecard, gates: Sequence[ReleaseGate]) -> dict[str, Any]:
        metric_map = scorecard.summary.get("metrics", {})
        evaluations = []
        for gate in gates:
            score = metric_map.get(gate.metric_name)
            passed = True
            if gate.minimum is not None and (score is None or score < gate.minimum):
                passed = False
            if gate.maximum is not None and (score is None or score > gate.maximum):
                passed = False
            evaluations.append(
                {
                    "gate_id": gate.id,
                    "metric_name": gate.metric_name,
                    "score": score,
                    "passed": passed,
                    "severity": gate.severity,
                }
            )
        result = {
            "passed": all(item["passed"] for item in evaluations) if evaluations else True,
            "evaluations": evaluations,
        }
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO gate_evaluations (scorecard_id, payload) VALUES (?, ?)",
                (scorecard.id, json_dumps(result)),
            )
            conn.commit()
        return result

    def list_evaluations(self, scorecard_id: str) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT payload FROM gate_evaluations WHERE scorecard_id = ? ORDER BY id",
                (scorecard_id,),
            ).fetchall()
        return [json_loads(row["payload"]) for row in rows]


class SQLiteAuditSink(SQLiteStore, AuditPort):
    """Durable audit sink for self-hosted deployments."""

    def record(self, actor: str, action: str, resource: str, metadata: dict[str, Any] | None = None) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO audit_events (actor, action, resource, metadata, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    actor,
                    action,
                    resource,
                    json_dumps(metadata or {}),
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()

    def list_events(
        self,
        *,
        actor: str | None = None,
        resource: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if actor:
            clauses.append("actor = ?")
            params.append(actor)
        if resource:
            clauses.append("resource = ?")
            params.append(resource)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 1000)))
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT actor, action, resource, metadata, created_at
                FROM audit_events
                {where}
                ORDER BY id DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
        return [
            {
                "actor": row["actor"],
                "action": row["action"],
                "resource": row["resource"],
                "metadata": json_loads(row["metadata"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]


class SQLiteApiKeyStore(SQLiteStore):
    """Durable hashed API-key store for self-hosted enterprise-style deployments."""

    def issue_key(
        self,
        *,
        actor: str,
        roles: Sequence[str] = ("viewer",),
        tenant_id: str | None = None,
        project_ids: Sequence[str] = (),
        expires_at: datetime | None = None,
        metadata: dict[str, Any] | None = None,
        prefix: str = "de",
    ) -> tuple[str, ApiKeyRecord]:
        api_key = generate_api_key(prefix)
        record = ApiKeyRecord(
            key_id=f"key_{time.time_ns()}",
            key_hash=hash_api_key(api_key),
            actor=actor,
            roles=tuple(dict.fromkeys(roles)) or ("viewer",),
            tenant_id=tenant_id,
            project_ids=tuple(dict.fromkeys(project_ids)),
            expires_at=expires_at,
            metadata=metadata or {},
        )
        self.save_record(record)
        return api_key, record

    def save_record(self, record: ApiKeyRecord) -> ApiKeyRecord:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO api_keys (
                    key_id, key_hash, actor, tenant_id, roles, project_ids,
                    created_at, expires_at, revoked_at, last_used_at, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.key_id,
                    record.key_hash,
                    record.actor,
                    record.tenant_id,
                    json_dumps(list(record.roles)),
                    json_dumps(list(record.project_ids)),
                    record.created_at.isoformat(),
                    record.expires_at.isoformat() if record.expires_at else None,
                    record.revoked_at.isoformat() if record.revoked_at else None,
                    record.last_used_at.isoformat() if record.last_used_at else None,
                    json_dumps(record.metadata),
                ),
            )
            conn.commit()
        return record

    def lookup_key(self, api_key: str) -> ApiKeyRecord | None:
        key_hash = hash_api_key(api_key)
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM api_keys WHERE key_hash = ?", (key_hash,)).fetchone()
        return self._record_from_row(row) if row else None

    def get_key(self, key_id: str) -> ApiKeyRecord:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM api_keys WHERE key_id = ?", (key_id,)).fetchone()
        if row is None:
            raise KeyError(key_id)
        return self._record_from_row(row)

    def list_keys(self, *, actor: str | None = None, tenant_id: str | None = None, include_revoked: bool = False) -> list[ApiKeyRecord]:
        clauses = []
        params: list[Any] = []
        if actor:
            clauses.append("actor = ?")
            params.append(actor)
        if tenant_id:
            clauses.append("tenant_id = ?")
            params.append(tenant_id)
        if not include_revoked:
            clauses.append("revoked_at IS NULL")
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(f"SELECT * FROM api_keys{where} ORDER BY created_at DESC", tuple(params)).fetchall()
        return [self._record_from_row(row) for row in rows]

    def mark_used(self, key_id: str, *, used_at: datetime | None = None) -> None:
        with self.connection() as conn:
            conn.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE key_id = ?",
                ((used_at or datetime.now(UTC)).isoformat(), key_id),
            )
            conn.commit()

    def revoke_key(self, key_id: str, *, revoked_at: datetime | None = None) -> ApiKeyRecord:
        with self.connection() as conn:
            conn.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE key_id = ? AND revoked_at IS NULL",
                ((revoked_at or datetime.now(UTC)).isoformat(), key_id),
            )
            conn.commit()
        return self.get_key(key_id)

    def rotate_key(self, key_id: str, *, prefix: str = "de") -> tuple[str, ApiKeyRecord]:
        old = self.revoke_key(key_id)
        return self.issue_key(
            actor=old.actor,
            roles=old.roles,
            tenant_id=old.tenant_id,
            project_ids=old.project_ids,
            expires_at=old.expires_at,
            metadata={**old.metadata, "rotated_from": old.key_id},
            prefix=prefix,
        )

    def _record_from_row(self, row: sqlite3.Row) -> ApiKeyRecord:
        return ApiKeyRecord(
            key_id=row["key_id"],
            key_hash=row["key_hash"],
            actor=row["actor"],
            roles=tuple(json_loads(row["roles"]) or ()),
            tenant_id=row["tenant_id"],
            project_ids=tuple(json_loads(row["project_ids"]) or ()),
            created_at=datetime.fromisoformat(row["created_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]) if row["expires_at"] else None,
            revoked_at=datetime.fromisoformat(row["revoked_at"]) if row["revoked_at"] else None,
            last_used_at=datetime.fromisoformat(row["last_used_at"]) if row["last_used_at"] else None,
            metadata=json_loads(row["metadata"]) or {},
        )


class StaticRoleAuthzService(AuthzPort):
    """Small explicit authorization adapter for local self-hosted deployments.

    It is intentionally simple: callers pass an actor string, and the adapter
    checks it against a static role/action map configured at process start.
    """

    DEFAULT_ROLE_ACTIONS = {
        "admin": {"*"},
        "runner": {"api.read", "run.execute", "run.manage", "run.read", "trace.read", "dataset.read"},
        "analyst": {
            "api.read",
            "comparison.create",
            "dataset.read",
            "dataset.write",
            "feedback.create",
            "run.execute",
            "run.read",
            "trace.ingest",
            "trace.read",
        },
        "viewer": {"api.read", "run.read", "trace.read", "dataset.read"},
    }

    def __init__(
        self,
        *,
        actor_roles: dict[str, set[str] | list[str] | tuple[str, ...]] | None = None,
        role_actions: dict[str, set[str] | list[str] | tuple[str, ...]] | None = None,
        allow_system: bool = True,
    ) -> None:
        self.actor_roles = {actor: set(roles) for actor, roles in (actor_roles or {}).items()}
        self.role_actions = {role: set(actions) for role, actions in self.DEFAULT_ROLE_ACTIONS.items()}
        for role, actions in (role_actions or {}).items():
            self.role_actions[role] = set(actions)
        self.allow_system = allow_system

    def authorize(self, actor: str, action: str, resource: str) -> bool:
        if self.allow_system and actor == "system":
            return True
        for role in self.actor_roles.get(actor, ()):
            allowed = self.role_actions.get(role, set())
            if "*" in allowed or action in allowed:
                return True
        return False


class SQLiteScorecardStore(SQLiteStore):
    """Lightweight helper for persisted scorecards and comparisons via artifacts."""

    def save_scorecard(self, scorecard: Scorecard) -> None:
        artifact = ArtifactRecord(run_id=scorecard.run_id, kind="scorecard", name=scorecard.id, payload=serialize(scorecard))
        SQLiteArtifactStore.save_artifact(self, artifact)

    def get_scorecard(self, run_id: str) -> Scorecard | None:
        artifacts = SQLiteArtifactStore.list_artifacts(self, run_id)
        for artifact in artifacts:
            if artifact.kind == "scorecard":
                return scorecard_from_dict(artifact.payload)
        return None
