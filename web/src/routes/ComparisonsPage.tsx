import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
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
import { onMockExample } from "../lib/mockExamples";
import type { ComparisonPayload, ComparisonReport, RunSummary } from "../types/api";

export function ComparisonsPage() {
  const navigate = useNavigate();
  const { comparisonId } = useParams();
  const [searchParams] = useSearchParams();
  const deferredSearch = useDeferredValue(searchParams.toString());
  const queryParams = useMemo(() => new URLSearchParams(deferredSearch), [deferredSearch]);
  const { data, error, loading, refreshing, reload } = useAsyncData((signal) => api.listV1Comparisons(queryParams, signal), [deferredSearch]);
  const runsQuery = useAsyncData((signal) => api.listV1Runs(new URLSearchParams("limit=200"), signal), []);
  const detail = useAsyncData(
    (signal) => (comparisonId ? api.getV1Comparison(comparisonId, signal) : Promise.resolve(null)),
    [comparisonId ?? ""],
    { keepPreviousData: false }
  );
  const deltas = useAsyncData(
    (signal) => (comparisonId ? api.listComparisonDeltas(comparisonId, undefined, signal) : Promise.resolve(null)),
    [comparisonId ?? ""],
    { keepPreviousData: false }
  );
  const createComparison = useMutation(api.createComparison);
  const [form, setForm] = useState<ComparisonPayload>({
    baseline_run_id: searchParams.get("baseline") ?? "",
    candidate_run_id: searchParams.get("candidate") ?? ""
  });

  useEffect(() => {
    setForm({
      baseline_run_id: searchParams.get("baseline") ?? "",
      candidate_run_id: searchParams.get("candidate") ?? ""
    });
  }, [searchParams]);

  useEffect(
    () =>
      onMockExample("comparisons.prefillCreate", () => {
        const existing = detail.data ?? data?.items[0] ?? null;
        setForm({
          baseline_run_id: existing?.baseline_run_id ?? searchParams.get("baseline") ?? "run_prod_approved_0420",
          candidate_run_id: existing?.candidate_run_id ?? searchParams.get("candidate") ?? "run_candidate_0421"
        });
      }),
    [data, detail.data, searchParams]
  );

  const rows = useMemo(
    () => [...(data?.items ?? [])].sort((left, right) => (right.summary.regression_count ?? 0) - (left.summary.regression_count ?? 0)),
    [data]
  );
  const runOptions = useMemo(
    () => (runsQuery.data?.items ?? []).map((run) => ({ value: run.id, label: runOptionLabel(run) })),
    [runsQuery.data]
  );
  const selected = comparisonId ? detail.data : rows[0];
  const selectedDeltas = useMemo(
    () =>
      [...(comparisonId ? deltas.data?.items ?? selected?.deltas ?? [] : selected?.deltas ?? [])].sort(
        (left, right) => Number(right.regression) - Number(left.regression) || Math.abs(right.delta) - Math.abs(left.delta)
      ),
    [comparisonId, deltas.data, selected]
  );

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = await createComparison.mutate(form);
    reload();
    navigate(`/comparisons/${result.id}`);
  }

  return (
    <section className="page">
      <PageHeader
        eyebrow="Regression Review"
        title="Comparisons"
        detail="Compare baseline and candidate runs with persisted metric deltas, regressions, and improvements."
        aside={
          <MetricStrip
            items={[
              { label: "Reports", value: String(rows.length) },
              { label: "Regressions", value: String(rows.reduce((sum, row) => sum + (row.summary.regression_count ?? 0), 0)), tone: "negative" },
              { label: "Improvements", value: String(rows.reduce((sum, row) => sum + (row.summary.improvement_count ?? 0), 0)), tone: "positive" }
            ]}
          />
        }
      />

      <section className="surface" data-tour="comparison-create">
        <div className="surface__header">
          <h3>Create Comparison</h3>
          <span>Persist a baseline-versus-candidate report for later review.</span>
        </div>
        <div className="surface__body">
          <form className="formGrid formGrid--compact" onSubmit={handleSubmit}>
            <label className="field" data-tour="comparison-baseline">
              <span>Baseline Run</span>
              <ComparisonRunInput
                listId="comparison-baseline-runs"
                value={form.baseline_run_id}
                options={runOptions}
                onChange={(value) => setForm((current) => ({ ...current, baseline_run_id: value }))}
              />
              <small className="fieldHelp">Use a completed accepted run as the reference.</small>
            </label>
            <label className="field" data-tour="comparison-candidate">
              <span>Candidate Run</span>
              <ComparisonRunInput
                listId="comparison-candidate-runs"
                value={form.candidate_run_id}
                options={runOptions}
                onChange={(value) => setForm((current) => ({ ...current, candidate_run_id: value }))}
              />
              <small className="fieldHelp">Use the run produced by the new model, prompt, pipeline, or agent.</small>
            </label>
            {createComparison.error ? <StateBlock title="Comparison failed" detail={createComparison.error} variant="error" /> : null}
            {createComparison.success ? <StateBlock title="Comparison created" detail="Comparison created. Review regressions and metric deltas before release." /> : null}
            <div className="actionBar">
              <button className="button" type="submit" disabled={createComparison.loading}>
                {createComparison.loading ? "Creating..." : "Create Comparison"}
              </button>
            </div>
          </form>
        </div>
      </section>

      <section className="surface" data-tour="comparison-reports">
        <div className="surface__header">
          <h3>Comparison Reports</h3>
          <span><RefreshIndicator active={refreshing} /> {data?.page.total ?? rows.length} comparison reports</span>
        </div>
        <div className="surface__body">
          {loading && rows.length === 0 ? <LoadingSkeleton label="Loading comparisons" rows={5} /> : null}
          {error ? <StateBlock title="Comparisons unavailable" detail={error} variant="error" /> : null}
          {!loading && !error && rows.length > 0 ? (
            <DataTable<ComparisonReport>
              columns={[
                { key: "baseline", header: "Baseline", render: (row) => <Link to={`/runs/${encodeURIComponent(row.baseline_run_id)}`}>{row.baseline_run_id}</Link> },
                {
                  key: "candidate",
                  header: "Candidate",
                  render: (row) => <Link to={`/comparisons/${encodeURIComponent(row.id)}`}>{row.candidate_run_id}</Link>
                },
                { key: "regressions", header: "Regressions", render: (row) => String(row.summary.regression_count ?? 0) },
                { key: "improvements", header: "Improvements", render: (row) => String(row.summary.improvement_count ?? 0) },
                {
                  key: "topdelta",
                  header: "Largest Delta",
                  render: (row) => {
                    const top = [...row.deltas].sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))[0];
                    return top ? `${top.metric_name}: ${formatScore(top.delta)}` : "--";
                  }
                }
              ]}
              rows={rows}
              getRowKey={(row) => row.id}
            />
          ) : null}
          {!loading && !error && rows.length === 0 ? (
            <EmptyState title="No comparisons yet" detail="Create a comparison from two completed runs, or replay a baseline run to persist regression evidence." action={{ label: "Open runs", to: "/runs" }} />
          ) : null}
        </div>
      </section>

      {selected ? (
        <section className="surface" data-tour="comparison-deltas">
          <div className="surface__header">
            <h3>Metric Deltas</h3>
            <span>{comparisonId ? `Report ${comparisonId}` : "Most recent report expanded into metric-level movement."}</span>
          </div>
          <div className="surface__body">
            {comparisonId && deltas.error ? <StateBlock title="Comparison deltas unavailable" detail={deltas.error} variant="error" /> : null}
            <DataQualityNotice
              items={[
                selectedDeltas.length === 0 ? "Comparison has no metric deltas. Regression confidence is limited." : "",
                selected.baseline_run_id === selected.candidate_run_id ? "Baseline and candidate are the same run. Use this only for smoke checks." : ""
              ]}
            />
            <div className="inlineLinks">
              <Link to={`/runs/${encodeURIComponent(selected.baseline_run_id)}`}>Baseline run</Link>
              <Link to={`/runs/${encodeURIComponent(selected.candidate_run_id)}`}>Candidate run</Link>
            </div>
            <DataTable
              columns={[
                { key: "metric", header: "Metric", render: (row) => row.metric_name },
                { key: "baseline_score", header: "Baseline", render: (row) => formatScore(row.baseline_score) },
                { key: "candidate_score", header: "Candidate", render: (row) => formatScore(row.candidate_score) },
                {
                  key: "delta",
                  header: "Delta",
                  render: (row) => <StatusBadge value={formatScore(row.delta)} tone={row.regression ? "negative" : "positive"} />
                }
              ]}
              rows={selectedDeltas}
              getRowKey={(row) => `${selected.id}-${row.metric_name}`}
            />
          </div>
        </section>
      ) : null}
    </section>
  );
}

function ComparisonRunInput({
  listId,
  value,
  options,
  onChange
}: {
  listId: string;
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
}) {
  return (
    <>
      <input required list={listId} value={value} onChange={(event) => onChange(event.target.value)} placeholder="Select run ID" />
      <datalist id={listId}>
        {options.map((option) => (
          <option key={option.value} value={option.value} label={option.label} />
        ))}
      </datalist>
    </>
  );
}

function runOptionLabel(run: RunSummary) {
  return `${run.name} / ${run.dataset_name} / ${run.status}`;
}
