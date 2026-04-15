import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { MetricStrip } from "../components/MetricStrip";
import { PageHeader } from "../components/PageHeader";
import { StateBlock } from "../components/StateBlock";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { RefreshIndicator } from "../components/RefreshIndicator";
import { useAsyncData } from "../lib/hooks";

export function FailuresPage() {
  const { data, error, loading, refreshing } = useAsyncData((signal) => api.listV1Failures(undefined, signal), []);
  const rows = data?.items ?? [];

  return (
    <section className="page">
      <PageHeader
        eyebrow="Failure Taxonomy"
        title="Failures"
        detail="Failure categories grouped across runs, with affected examples, metrics, and release links."
        aside={
          <MetricStrip
            items={[
              { label: "Clusters", value: String(rows.length) },
              { label: "Examples", value: String(rows.reduce((sum, row) => sum + row.example_ids.length, 0)) },
              { label: "Runs", value: String(new Set(rows.flatMap((row) => row.run_ids)).size) }
            ]}
          />
        }
      />
      <section className="surface" data-tour="failure-clusters">
        <div className="surface__header">
          <h3>Failure Clusters</h3>
          <span><RefreshIndicator active={refreshing} /> {data?.page.total ?? rows.length} failure clusters</span>
        </div>
        <div className="surface__body">
          {loading && rows.length === 0 ? <LoadingSkeleton label="Loading failures" rows={5} /> : null}
          {error ? <StateBlock title="Failure clusters unavailable" detail={error} variant="error" /> : null}
          {!loading && !error && rows.length === 0 ? <EmptyState title="No failures registered" detail="Run an evaluation that produces failure rows, or seed demo data." command="make seed-demo" /> : null}
          {!loading && !error && rows.length > 0 ? (
            <div className="listStack">
              {rows.map((row) => (
                <div key={row.category} className="listStack__item">
                  <h4>{row.category}</h4>
                  <p>{row.metrics.join(", ") || "No metrics attached"}</p>
                  <span>Affected runs: {row.run_ids.map((id) => id).join(", ")}</span>
                  <div className="inlineLinks">
                    {row.run_ids.slice(0, 4).map((runId) => (
                      <Link key={runId} to={`/runs/${encodeURIComponent(runId)}`}>
                        Inspect {runId}
                      </Link>
                    ))}
                    {row.run_ids[0] ? (
                      <Link to={`/release-control?run_id=${encodeURIComponent(row.run_ids[0])}`}>
                        Open release review
                      </Link>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </section>
    </section>
  );
}
