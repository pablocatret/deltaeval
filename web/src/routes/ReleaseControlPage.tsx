import { useDeferredValue, useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { formatScore } from "../lib/format";
import { useAsyncData, useMutation } from "../lib/hooks";
import { DataTable } from "../components/DataTable";
import { MetricStrip } from "../components/MetricStrip";
import { PageHeader } from "../components/PageHeader";
import { StateBlock } from "../components/StateBlock";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { RefreshIndicator } from "../components/RefreshIndicator";
import { StatusBadge } from "../components/StatusBadge";
import { DataQualityNotice } from "../components/DataQualityNotice";
import type { ComparisonReport, ReleaseControlRow, ReleaseDecisionPayload } from "../types/api";

export function ReleaseControlPage() {
  const [searchParams] = useSearchParams();
  const deferredSearch = useDeferredValue(searchParams.toString());
  const queryParams = useMemo(() => new URLSearchParams(deferredSearch), [deferredSearch]);
  const { data, error, loading, refreshing, reload } = useAsyncData((signal) => api.listV1ReleaseControl(queryParams, signal), [deferredSearch]);
  const comparisonsQuery = useAsyncData((signal) => api.listV1Comparisons(new URLSearchParams("limit=200"), signal), []);
  const createDecision = useMutation(api.createReleaseDecision);
  const requestedRunId = searchParams.get("run_id");
  const allRows = data?.items ?? [];
  const rows = useMemo(() => allRows.filter((row) => !requestedRunId || row.run_id === requestedRunId), [allRows, requestedRunId]);
  const comparisons = comparisonsQuery.data?.items ?? [];
  const approvedBaseline = useMemo(
    () => allRows.find((row) => row.latest_decision?.decision === "approved" || row.gate_passed === true),
    [allRows]
  );

  async function decide(payload: ReleaseDecisionPayload) {
    await createDecision.mutate(payload);
    reload();
  }

  return (
    <section className="page">
      <PageHeader
        eyebrow="Release Review"
        title="Release Review"
        detail="Review gate results, blocking metrics, and reviewer decisions before promoting a run. Decisions are audit records, not safety, security, or compliance certifications."
        aside={
          <MetricStrip
            items={[
              { label: "Runs", value: String(rows.length) },
              { label: "Passing", value: String(rows.filter((row) => row.gate_passed).length), tone: "positive" },
              { label: "Blocked", value: String(rows.filter((row) => row.gate_passed === false).length), tone: "negative" },
              { label: "Decided", value: String(rows.filter((row) => row.latest_decision).length) }
            ]}
          />
        }
      />

      <section className="surface" data-tour="gate-results">
        <div className="surface__header">
          <h3>Gate Results</h3>
          <span><RefreshIndicator active={refreshing} /> {requestedRunId ? `Run ${requestedRunId}` : "Gate outcomes by run"}</span>
        </div>
          <div className="surface__body">
          {loading && rows.length === 0 ? <LoadingSkeleton label="Loading release review" rows={5} /> : null}
          {error ? <StateBlock title="Release review unavailable" detail={error} variant="error" /> : null}
          {!loading && !error && rows.length > 0 ? (
            <DataTable<ReleaseControlRow>
              columns={[
                {
                  key: "run",
                  header: "Run",
                  render: (row) => <Link to={`/runs/${encodeURIComponent(row.run_id)}`}>{row.run_name}</Link>
                },
                { key: "dataset", header: "Dataset", render: (row) => row.dataset_name },
                { key: "score", header: "Score", render: (row) => formatScore(row.global_score) },
                {
                  key: "gate",
                  header: "Gate",
                  render: (row) => (
                    <StatusBadge value={row.gate_status === "passed" ? "pass" : row.gate_status === "blocked" ? "block" : "pending"} />
                  )
                },
                { key: "failures", header: "Failures", render: (row) => String(row.failure_count) },
                {
                  key: "decision",
                  header: "Latest Decision",
                  render: (row) =>
                    row.latest_decision ? (
                      <StatusBadge value={row.latest_decision.decision} />
                    ) : (
                      "None"
                    )
                },
                {
                  key: "blocking",
                  header: "Blocking Metrics",
                  render: (row) =>
                    row.gates
                      .filter((gate) => !gate.passed)
                      .map((gate) => gate.metric_name)
                      .join(", ") || "None"
                },
                {
                  key: "comparison",
                  header: "Compare Before Release",
                  render: (row) => <CompareBeforeRelease row={row} comparisons={comparisons} approvedBaselineRunId={approvedBaseline?.run_id ?? null} />
                },
                {
                  key: "actions",
                  header: "Actions",
                  render: (row) => (
                    <div className="inlineLinks">
                      <Link to={`/runs/${encodeURIComponent(row.run_id)}`}>Inspect</Link>
                      <Link to={`/comparisons?candidate=${encodeURIComponent(row.run_id)}`}>Compare</Link>
                      <button className="linkButton" type="button" disabled={createDecision.loading} onClick={() => decide({ run_id: row.run_id, decision: "approved", notes: "Reviewer approval recorded after evidence check." })}>
                        Record approval
                      </button>
                      <button className="linkButton" type="button" disabled={createDecision.loading} onClick={() => decide({ run_id: row.run_id, decision: "blocked", notes: "Blocked by reviewer." })}>
                        Block
                      </button>
                      <button className="linkButton" type="button" disabled={createDecision.loading} onClick={() => decide({ run_id: row.run_id, decision: "override", override_reason: "Reviewer override recorded in release review." })}>
                        Override
                      </button>
                    </div>
                  )
                }
              ]}
              rows={rows}
              getRowKey={(row) => row.run_id}
            />
          ) : null}
          {!loading && !error && rows.length === 0 ? (
            <EmptyState title="No gate evaluations yet" detail="Run evaluations with release_gates so Release Review can show pass/block decisions." command="make seed-demo" action={{ label: "Create run", to: "/runs" }} />
          ) : null}
          {createDecision.error ? <StateBlock title="Release decision failed" detail={createDecision.error} variant="error" /> : null}
          {createDecision.success ? <StateBlock title="Release decision recorded" detail="Decision recorded. Release Review has been refreshed with the latest reviewer state." /> : null}
        </div>
      </section>
    </section>
  );
}

function CompareBeforeRelease({
  row,
  comparisons,
  approvedBaselineRunId
}: {
  row: ReleaseControlRow;
  comparisons: ComparisonReport[];
  approvedBaselineRunId: string | null;
}) {
  const existing = comparisons.find((comparison) => comparison.candidate_run_id === row.run_id);
  if (existing) {
    return (
      <div className="listStack">
        <Link to={`/comparisons/${encodeURIComponent(existing.id)}`}>Open candidate comparison</Link>
        <DataQualityNotice items={existing.deltas.length ? [] : ["Comparison has no metric deltas. Regression confidence is limited."]} />
      </div>
    );
  }
  if (approvedBaselineRunId && approvedBaselineRunId !== row.run_id) {
    return <Link to={`/comparisons?baseline=${encodeURIComponent(approvedBaselineRunId)}&candidate=${encodeURIComponent(row.run_id)}`}>Compare against accepted baseline</Link>;
  }
  return (
    <div className="tableSubtle">
      No accepted baseline found. <Link to={`/comparisons?candidate=${encodeURIComponent(row.run_id)}`}>Open candidate comparison</Link>
    </div>
  );
}
