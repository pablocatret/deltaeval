import { useDeferredValue, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAsyncData, useMutation } from "../lib/hooks";
import { DataTable } from "../components/DataTable";
import { MetricStrip } from "../components/MetricStrip";
import { PageHeader } from "../components/PageHeader";
import { StateBlock } from "../components/StateBlock";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { RefreshIndicator } from "../components/RefreshIndicator";
import { StatusBadge } from "../components/StatusBadge";
import { EvaluatorPicker } from "../components/EvaluatorPicker";
import { onMockExample } from "../lib/mockExamples";
import type { RunJob, RunJobSubmissionPayload } from "../types/api";

const DEFAULT_JOB_FORM: RunJobSubmissionPayload = {
  name: "queued-evaluation-run",
  dataset_name: "",
  task: {
    name: "question_answering",
    description: "Queued evaluation run.",
    input_keys: ["question"],
    output_keys: ["answer"],
    constraints: {},
    tags: ["queued"]
  },
  evaluator_names: [],
  runtime_name: "",
  environment: "dev",
  thresholds: {},
  release_gates: [],
  idempotency_key: "",
  max_attempts: 2,
  timeout_seconds: 300
};

export function RunJobsPage() {
  const [params, setParams] = useSearchParams();
  const deferredSearch = useDeferredValue(params.toString());
  const queryParams = useMemo(() => new URLSearchParams(deferredSearch), [deferredSearch]);
  const jobsQuery = useAsyncData((signal) => api.listRunJobs(queryParams, signal), [deferredSearch]);
  const datasetsQuery = useAsyncData((signal) => api.listV1Datasets(undefined, signal), []);
  const runtimeQuery = useAsyncData((signal) => api.listRuntimePresets(signal), []);
  const evaluatorQuery = useAsyncData((signal) => api.listEvaluators(signal), []);
  const enqueueJob = useMutation(api.enqueueRunJob);
  const processNext = useMutation((_: void) => api.processNextRunJob());
  const recoverStale = useMutation((_: void) => api.recoverStaleRunJobs());
  const cancelJob = useMutation((jobId: string) => api.cancelRunJob(jobId));
  const retryJob = useMutation((jobId: string) => api.retryRunJob(jobId));
  const [jobForm, setJobForm] = useState<RunJobSubmissionPayload>(DEFAULT_JOB_FORM);

  const jobs = jobsQuery.data?.items ?? [];
  const page = jobsQuery.data?.page;
  const status = params.get("status") ?? "";
  const statusCounts = useMemo(() => countByStatus(jobs), [jobs]);

  useEffect(
    () =>
      onMockExample("jobs.prefillJob", () => {
        const datasetName = datasetsQuery.data?.items.find((dataset) => dataset.name.includes("demo"))?.name ?? datasetsQuery.data?.items[0]?.name ?? "";
        const runtimeName =
          (runtimeQuery.data ?? []).find((preset) => preset.name.includes("candidate") || preset.name.includes("rag"))?.name ??
          runtimeQuery.data?.[0]?.name ??
          "";
        const evaluatorNames = preferredEvaluatorNames(evaluatorQuery.data ?? [], ["ground", "retrieval", "rag"]);
        setJobForm({
          name: "pr-184-rag-eval",
          dataset_name: datasetName,
          runtime_name: runtimeName,
          evaluator_names: evaluatorNames,
          environment: "ci",
          idempotency_key: "pr-184-commit-a1b2c3",
          max_attempts: 2,
          timeout_seconds: 900,
          task: {
            name: "support_rag_answering",
            description: "Mock example: queued CI evaluation for a candidate RAG pipeline.",
            input_keys: ["question"],
            output_keys: ["answer"],
            constraints: { evidence_required: true },
            tags: ["mock-example", "ci", "queued"]
          },
          thresholds: { global_score: 0.7 },
          release_gates: [{ metric_name: "groundedness", minimum: 0.75, severity: "high", description: "Mock release gate" }]
        });
      }),
    [datasetsQuery.data, runtimeQuery.data, evaluatorQuery.data]
  );

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await enqueueJob.mutate({
      ...jobForm,
      idempotency_key: jobForm.idempotency_key || null,
      timeout_seconds: jobForm.timeout_seconds || null,
      evaluator_names: jobForm.evaluator_names,
      max_attempts: jobForm.max_attempts ?? 1
    });
    setJobForm(DEFAULT_JOB_FORM);
    jobsQuery.reload();
  }

  async function runMutation(action: () => Promise<unknown>) {
    await action();
    jobsQuery.reload();
  }

  return (
    <section className="page">
      <PageHeader
        eyebrow="Execution Queue"
        title="Run Jobs"
        detail="Persistent local queue for asynchronous runs, retries, cancellation requests, and stale lease recovery."
        aside={
          <MetricStrip
            items={[
              { label: "Visible Jobs", value: String(jobs.length) },
              { label: "Queued", value: String(statusCounts.queued ?? 0), tone: "positive" },
              { label: "Running", value: String(statusCounts.running ?? 0) },
              { label: "Failed", value: String(statusCounts.failed ?? 0), tone: "negative" }
            ]}
          />
        }
      >
        <div className="filters">
          <div className="field">
            <label>Status</label>
            <select value={status} onChange={(event) => setStatusFilter(params, setParams, event.target.value)}>
              <option value="">All</option>
              <option value="queued">Queued</option>
              <option value="running">Running</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </div>
        </div>
      </PageHeader>

      <section className="panelGrid panelGrid--two">
        <section className="surface" data-tour="job-enqueue">
          <div className="surface__header">
            <h3>Enqueue Job</h3>
            <span>Create a durable queued run without waiting for evaluation execution.</span>
          </div>
          <div className="surface__body">
            <form className="formGrid" onSubmit={handleSubmit}>
              <label className="field">
                <span>Name</span>
                <input required value={jobForm.name} onChange={(event) => setJobForm((current) => ({ ...current, name: event.target.value }))} />
              </label>
              <label className="field">
                <span>Dataset</span>
                <select required value={jobForm.dataset_name} onChange={(event) => setJobForm((current) => ({ ...current, dataset_name: event.target.value }))}>
                  <option value="">Select dataset</option>
                  {(datasetsQuery.data?.items ?? []).map((dataset) => (
                    <option key={dataset.id} value={dataset.name}>
                      {dataset.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Runtime</span>
                <select required value={jobForm.runtime_name} onChange={(event) => setJobForm((current) => ({ ...current, runtime_name: event.target.value }))}>
                  <option value="">Select runtime</option>
                  {(runtimeQuery.data ?? []).map((preset) => (
                    <option key={preset.name} value={preset.name}>
                      {preset.label}
                    </option>
                  ))}
                </select>
              </label>
              <EvaluatorPicker
                evaluators={evaluatorQuery.data ?? []}
                selected={jobForm.evaluator_names}
                onChange={(evaluatorNames) => setJobForm((current) => ({ ...current, evaluator_names: evaluatorNames }))}
              />
              <label className="field" data-tour="job-idempotency">
                <span>Idempotency Key</span>
                <input value={jobForm.idempotency_key ?? ""} onChange={(event) => setJobForm((current) => ({ ...current, idempotency_key: event.target.value }))} />
                <small className="fieldHelp">Prevents duplicate queued jobs when CI or an operator retries the same submit.</small>
              </label>
              <label className="field" data-tour="job-attempts">
                <span>Max Attempts</span>
                <input type="number" min={1} max={10} value={jobForm.max_attempts ?? 1} onChange={(event) => setJobForm((current) => ({ ...current, max_attempts: Number(event.target.value) }))} />
                <small className="fieldHelp">Retry budget before the job and run are treated as failed.</small>
              </label>
              <label className="field" data-tour="job-timeout">
                <span>Timeout Seconds</span>
                <input type="number" min={1} value={jobForm.timeout_seconds ?? ""} onChange={(event) => setJobForm((current) => ({ ...current, timeout_seconds: Number(event.target.value) || null }))} />
                <small className="fieldHelp">Lease and recovery boundary for long-running local workers.</small>
              </label>
              <label className="field">
                <span>Environment</span>
                <input value={jobForm.environment ?? ""} onChange={(event) => setJobForm((current) => ({ ...current, environment: event.target.value }))} />
              </label>
              {enqueueJob.error ? <StateBlock title="Job enqueue failed" detail={enqueueJob.error} variant="error" /> : null}
              {enqueueJob.success ? <StateBlock title="Job enqueued" detail="Job queued. Process next here or start the worker loop from the CLI." /> : null}
              <div className="actionBar field--full">
                <button className="button button--primary" type="submit" disabled={enqueueJob.loading}>
                  {enqueueJob.loading ? "Enqueuing..." : "Enqueue Job"}
                </button>
              </div>
            </form>
          </div>
        </section>

        <section className="surface" data-tour="worker-controls">
          <div className="surface__header">
            <h3>Worker Controls</h3>
            <span>Manual controls for local/SQLite worker operation.</span>
          </div>
          <div className="surface__body listStack">
            <button className="button" type="button" disabled={processNext.loading} onClick={() => runMutation(() => processNext.mutate(undefined))}>
              {processNext.loading ? "Processing..." : "Process Next"}
            </button>
            <button className="button button--ghost" type="button" disabled={recoverStale.loading} onClick={() => runMutation(() => recoverStale.mutate(undefined))}>
              {recoverStale.loading ? "Recovering..." : "Recover Stale"}
            </button>
            {processNext.error ? <StateBlock title="Process-next failed" detail={processNext.error} variant="error" /> : null}
            {recoverStale.error ? <StateBlock title="Stale recovery failed" detail={recoverStale.error} variant="error" /> : null}
            {processNext.success ? <StateBlock title="Worker step complete" detail="One queue step finished. Inspect the linked run for evidence and failures." /> : null}
            {recoverStale.success ? <StateBlock title="Recovery complete" detail="Expired running leases were scanned." /> : null}
          </div>
        </section>
      </section>

      <section className="surface" data-tour="job-queue">
        <div className="surface__header">
          <h3>Job Queue</h3>
          <span><RefreshIndicator active={jobsQuery.refreshing} /> {page?.total ?? jobs.length} jobs match filters</span>
        </div>
        <div className="surface__body">
          {jobsQuery.loading && jobs.length === 0 ? <LoadingSkeleton label="Loading run jobs" rows={6} /> : null}
          {jobsQuery.error ? <StateBlock title="Run jobs unavailable" detail={jobsQuery.error} variant="error" /> : null}
          {!jobsQuery.loading && !jobsQuery.error && jobs.length === 0 ? <EmptyState title="No jobs found" detail="Enqueue a job, clear the status filter, or run the local worker against seeded demo data." command="python -m deltaeval.worker --once" /> : null}
          {jobs.length > 0 ? (
            <DataTable<RunJob>
              columns={[
                { key: "job", header: "Job", render: (row) => <span>{row.id}</span> },
                { key: "run", header: "Run", render: (row) => <Link to={`/runs/${encodeURIComponent(row.run_id)}`}>{row.run_spec_name}</Link> },
                { key: "status", header: "Status", render: (row) => <StatusBadge value={row.status} /> },
                { key: "attempts", header: "Attempts", render: (row) => `${row.attempts} / ${row.max_attempts}` },
                { key: "runtime", header: "Runtime", render: (row) => row.runtime_name },
                { key: "lease", header: "Lease", render: (row) => row.lease_expires_at ? new Date(row.lease_expires_at).toLocaleString() : "None" },
                { key: "error", header: "Last Error", render: (row) => row.last_error ?? "None" },
                {
                  key: "actions",
                  header: "Actions",
                  render: (row) => (
                    <div className="inlineLinks">
                      {row.status === "queued" || row.status === "running" ? (
                        <button className="linkButton" type="button" disabled={cancelJob.loading} onClick={() => runMutation(() => cancelJob.mutate(row.id))}>
                          Cancel
                        </button>
                      ) : null}
                      {row.status === "failed" ? (
                        <button className="linkButton" type="button" disabled={retryJob.loading} onClick={() => runMutation(() => retryJob.mutate(row.id))}>
                          Retry
                        </button>
                      ) : null}
                      <Link to={`/runs/${encodeURIComponent(row.run_id)}`}>Inspect</Link>
                    </div>
                  )
                }
              ]}
              rows={jobs}
              getRowKey={(row) => row.id}
            />
          ) : null}
          {cancelJob.error ? <StateBlock title="Cancel failed" detail={cancelJob.error} variant="error" /> : null}
          {retryJob.error ? <StateBlock title="Retry failed" detail={retryJob.error} variant="error" /> : null}
        </div>
      </section>
    </section>
  );
}

function countByStatus(jobs: RunJob[]) {
  return jobs.reduce<Record<string, number>>((counts, job) => {
    counts[job.status] = (counts[job.status] ?? 0) + 1;
    return counts;
  }, {});
}

function setStatusFilter(
  params: URLSearchParams,
  setParams: (next: URLSearchParams) => void,
  value: string
) {
  const next = new URLSearchParams(params);
  if (value) {
    next.set("status", value);
  } else {
    next.delete("status");
  }
  setParams(next);
}

function preferredEvaluatorNames(evaluators: Array<{ name: string }>, terms: string[]) {
  const selected = evaluators.filter((evaluator) => terms.some((term) => evaluator.name.toLowerCase().includes(term))).slice(0, 2);
  return (selected.length ? selected : evaluators.slice(0, 2)).map((evaluator) => evaluator.name);
}
