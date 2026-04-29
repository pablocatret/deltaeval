import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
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
import { EvaluatorPicker } from "../components/EvaluatorPicker";
import { onMockExample } from "../lib/mockExamples";
import type { ReplayPayload, RunSubmissionPayload, RunSummary } from "../types/api";

const DEFAULT_RUN_FORM: RunSubmissionPayload = {
  name: "evaluation-run",
  dataset_name: "",
  task: {
    name: "question_answering",
    description: "Operator-submitted evaluation run.",
    input_keys: ["question"],
    output_keys: ["answer"],
    constraints: {},
    tags: ["manual"]
  },
  evaluator_names: [],
  runtime_name: "",
  environment: "dev",
  thresholds: {},
  release_gates: []
};

const DEFAULT_REPLAY_FORM: ReplayPayload = {
  baseline_run_id: "",
  run_spec_name: "",
  runtime_name: "",
  evaluator_names: []
};

const EVALUATOR_METRIC_NAMES: Record<string, string[]> = {
  exact_match: ["exact_match"],
  semantic_match: ["semantic_match"],
  structured_validation: ["structured_validation"],
  rubric_score: ["rubric_score"],
  pairwise_preference: ["pairwise_preference"],
  calibration: ["calibration"],
  retrieval_quality: [
    "retrieval_quality",
    "retrieval_coverage",
    "retrieval_ranking_quality",
    "citation_precision",
    "citation_recall",
    "context_noise",
    "retrieval_ndcg",
    "retrieval_mrr"
  ],
  groundedness: ["groundedness", "groundedness_by_chunk", "claim_groundedness"],
  context_efficiency: ["context_efficiency"],
  agent_trajectory: [
    "agent_trajectory",
    "agent_loop_score",
    "agent_dead_end_score",
    "agent_tool_failure_score",
    "agent_tool_efficiency",
    "agent_path_cost_efficiency",
    "agent_task_completion"
  ],
  heuristic_judge_score: ["heuristic_judge_score"],
  judge_score: ["judge_score"],
  confidence_summary: ["confidence_summary"]
};

export function RunsPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const deferredSearch = useDeferredValue(params.toString());
  const queryParams = useMemo(() => new URLSearchParams(deferredSearch), [deferredSearch]);
  const runsQuery = useAsyncData((signal) => api.listV1Runs(queryParams, signal), [deferredSearch]);
  const allRunsQuery = useAsyncData((signal) => api.listV1Runs(new URLSearchParams("limit=200"), signal), []);
  const datasetsQuery = useAsyncData((signal) => api.listV1Datasets(undefined, signal), []);
  const runtimeQuery = useAsyncData((signal) => api.listRuntimePresets(signal), []);
  const evaluatorQuery = useAsyncData((signal) => api.listEvaluators(signal), []);

  const [runForm, setRunForm] = useState<RunSubmissionPayload>(DEFAULT_RUN_FORM);
  const [replayForm, setReplayForm] = useState<ReplayPayload>(DEFAULT_REPLAY_FORM);
  const [thresholdMetric, setThresholdMetric] = useState("global_score");
  const [thresholdMinimum, setThresholdMinimum] = useState("0.7");
  const [releaseMetric, setReleaseMetric] = useState("global_score");
  const [releaseMinimum, setReleaseMinimum] = useState("0.7");

  const submitRun = useMutation(api.submitRun);
  const submitReplay = useMutation(api.createReplay);

  const runs = runsQuery.data?.items ?? [];
  const filterRuns = allRunsQuery.data?.items ?? runs;
  const page = runsQuery.data?.page;
  const datasets = datasetsQuery.data?.items ?? [];
  const runtimePresets = runtimeQuery.data ?? [];
  const evaluators = evaluatorQuery.data ?? [];

  const selectedFilters = useMemo(
    () => ({
      dataset_name: params.get("dataset_name") ?? "",
      environment: params.get("environment") ?? "",
      status: params.get("status") ?? "",
      model_version: params.get("model_version") ?? ""
    }),
    [params]
  );
  const filterOptions = useMemo(
    () => ({
      datasetNames: uniqueSorted([
        ...filterRuns.map((run) => run.dataset_name),
        ...datasets.map((dataset) => dataset.name)
      ]),
      environments: uniqueSorted(filterRuns.map((run) => String(run.summary?.environment ?? "")).filter(Boolean)),
      modelVersions: uniqueSorted(
        filterRuns.flatMap((run) => Object.values((run.summary?.model_versions ?? {}) as Record<string, unknown>).map((value) => String(value)))
      )
    }),
    [filterRuns, datasets]
  );
  const metricOptions = useMemo(() => metricNamesForEvaluators(runForm.evaluator_names), [runForm.evaluator_names]);
  const runIdOptions = useMemo(() => filterRuns.map((run) => ({ value: run.id, label: `${run.name} / ${run.dataset_name} / ${run.status}` })), [filterRuns]);

  useEffect(() => {
    const replayId = params.get("replay");
    const runSpecName = params.get("runSpec");
    if (!replayId && !runSpecName) {
      return;
    }
    setReplayForm((current) => ({
      ...current,
      baseline_run_id: replayId ?? current.baseline_run_id,
      run_spec_name: runSpecName ?? current.run_spec_name,
      runtime_name: current.runtime_name || runtimePresets[0]?.name || "",
      evaluator_names: current.evaluator_names.length ? current.evaluator_names : evaluators.slice(0, 1).map((item) => item.name)
    }));
  }, [params, runtimePresets, evaluators]);

  useEffect(
    () =>
      onMockExample("runs.prefillRun", () => {
        const datasetName = datasets.find((dataset) => dataset.name.includes("demo"))?.name ?? datasets[0]?.name ?? "";
        const runtimeName =
          runtimePresets.find((preset) => preset.name.includes("candidate") || preset.name.includes("rag"))?.name ??
          runtimePresets[0]?.name ??
          "";
        const evaluatorNames = preferredEvaluatorNames(evaluators, ["ground", "retrieval", "rag"]);
        setRunForm({
          name: "candidate-rag-grounding-check",
          dataset_name: datasetName,
          runtime_name: runtimeName,
          evaluator_names: evaluatorNames,
          environment: "staging",
          task: {
            name: "support_rag_answering",
            description: "Mock example: evaluate a candidate RAG pipeline before release.",
            input_keys: ["question"],
            output_keys: ["answer"],
            constraints: { evidence_required: true },
            tags: ["mock-example", "rag", "release-check"]
          },
          thresholds: {},
          release_gates: []
        });
        setThresholdMetric("global_score");
        setThresholdMinimum("0.70");
        setReleaseMetric("groundedness");
        setReleaseMinimum("0.75");
      }),
    [datasets, runtimePresets, evaluators]
  );

  useEffect(
    () =>
      onMockExample("runs.prefillReplay", () => {
        const baseline = runs.find((run) => Boolean(run.metadata?.demo) && run.status === "completed") ?? runs.find((run) => run.status === "completed") ?? runs[0];
        setReplayForm({
          baseline_run_id: baseline?.id ?? "run_baseline_2026_04",
          run_spec_name: baseline?.name ?? "support_rag_eval",
          runtime_name:
            runtimePresets.find((preset) => preset.name.includes("candidate") || preset.name.includes("rag"))?.name ??
            runtimePresets[0]?.name ??
            "",
          evaluator_names: preferredEvaluatorNames(evaluators, ["ground", "citation", "retrieval"])
        });
      }),
    [runs, runtimePresets, evaluators]
  );

  async function handleRunSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload: RunSubmissionPayload = {
      ...runForm,
      thresholds: thresholdMetric && thresholdMinimum ? { [thresholdMetric]: Number(thresholdMinimum) } : {},
      release_gates:
        releaseMetric && releaseMinimum
          ? [
              {
                metric_name: releaseMetric,
                minimum: Number(releaseMinimum),
                severity: "high",
                description: "Minimum release threshold"
              }
            ]
          : []
    };
    const result = await submitRun.mutate(payload);
    setRunForm(DEFAULT_RUN_FORM);
    runsQuery.reload();
    navigate(`/runs/${String(result.run.id)}`);
  }

  async function handleReplaySubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = await submitReplay.mutate(replayForm);
    runsQuery.reload();
    navigate(`/comparisons/${result.comparison.id}`);
  }

  function prefillReplay(run: RunSummary) {
    setReplayForm({
      baseline_run_id: run.id,
      run_spec_name: run.name,
      runtime_name: replayForm.runtime_name || runtimePresets[0]?.name || "",
      evaluator_names: replayForm.evaluator_names.length ? replayForm.evaluator_names : evaluators.slice(0, 1).map((item) => item.name)
    });
  }

  return (
    <section className="page">
      <PageHeader
        eyebrow="Run Review"
        title="Runs"
        detail="Filter evaluated runs by dataset, environment, model, and status. Start a new run or replay a baseline without leaving the run history."
        aside={
          <MetricStrip
            items={[
              { label: "Runs", value: String(runs.length) },
              { label: "Completed", value: String(runs.filter((run) => run.status === "completed").length), tone: "positive" },
              { label: "Failed", value: String(runs.filter((run) => run.status === "failed").length), tone: "negative" }
            ]}
          />
        }
      >
        <div className="filters">
          <SelectFilterField
            label="Dataset"
            value={selectedFilters.dataset_name}
            options={filterOptions.datasetNames}
            onChange={(value) => setFilter(params, setParams, "dataset_name", value)}
          />
          <SelectFilterField
            label="Environment"
            value={selectedFilters.environment}
            options={filterOptions.environments}
            onChange={(value) => setFilter(params, setParams, "environment", value)}
          />
          <SelectFilterField
            label="Status"
            value={selectedFilters.status}
            options={["queued", "running", "completed", "failed", "cancelled"]}
            onChange={(value) => setFilter(params, setParams, "status", value)}
          />
          <SelectFilterField
            label="Model"
            value={selectedFilters.model_version}
            options={filterOptions.modelVersions}
            onChange={(value) => setFilter(params, setParams, "model_version", value)}
          />
        </div>
      </PageHeader>

      <section className="panelGrid panelGrid--two">
        <section className="surface" data-tour="run-submit">
          <div className="surface__header">
            <h3>Submit Run</h3>
            <span>Execute one registered runtime against a dataset and evaluator set.</span>
          </div>
          <div className="surface__body">
            <form className="formGrid" onSubmit={handleRunSubmit}>
              <label className="field">
                <span>Name</span>
                <input
                  required
                  value={runForm.name}
                  onChange={(event) => setRunForm((current) => ({ ...current, name: event.target.value }))}
                />
              </label>
              <label className="field" data-tour="run-dataset">
                <span>Dataset</span>
                <select
                  required
                  value={runForm.dataset_name}
                  onChange={(event) => setRunForm((current) => ({ ...current, dataset_name: event.target.value }))}
                >
                  <option value="">Select dataset</option>
                  {datasets.map((dataset) => (
                    <option key={dataset.id} value={dataset.name}>
                      {dataset.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field" data-tour="run-runtime">
                <span>Runtime</span>
                <select
                  required
                  value={runForm.runtime_name}
                  onChange={(event) => setRunForm((current) => ({ ...current, runtime_name: event.target.value }))}
                >
                  <option value="">Select runtime</option>
                  {runtimePresets.map((preset) => (
                    <option key={preset.name} value={preset.name}>
                      {preset.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Environment</span>
                <input
                  value={runForm.environment ?? ""}
                  onChange={(event) => setRunForm((current) => ({ ...current, environment: event.target.value }))}
                />
              </label>
              <label className="field" data-tour="run-task">
                <span>Task</span>
                <input
                  required
                  value={runForm.task.name}
                  onChange={(event) =>
                    setRunForm((current) => ({
                      ...current,
                      task: { ...current.task, name: event.target.value }
                    }))
                  }
                />
                <small className="fieldHelp">Logical task contract used by evaluators and scorecard summaries.</small>
              </label>
              <label className="field">
                <span>Input Keys</span>
                <input
                  required
                  value={runForm.task.input_keys.join(", ")}
                  onChange={(event) =>
                    setRunForm((current) => ({
                      ...current,
                      task: { ...current.task, input_keys: splitCsv(event.target.value) }
                    }))
                  }
                />
                <small className="fieldHelp">Comma-separated keys expected in each dataset example input payload.</small>
              </label>
              <label className="field">
                <span>Output Keys</span>
                <input
                  required
                  value={runForm.task.output_keys.join(", ")}
                  onChange={(event) =>
                    setRunForm((current) => ({
                      ...current,
                      task: { ...current.task, output_keys: splitCsv(event.target.value) }
                    }))
                  }
                />
                <small className="fieldHelp">Comma-separated keys expected from runtime predictions or references.</small>
              </label>
              <div data-tour="run-evaluators">
                <EvaluatorPicker
                  evaluators={evaluators}
                  selected={runForm.evaluator_names}
                  onChange={(evaluatorNames) => setRunForm((current) => ({ ...current, evaluator_names: evaluatorNames }))}
                />
              </div>
              <label className="field" data-tour="run-thresholds">
                <span>Threshold Metric</span>
                <MetricNameInput value={thresholdMetric} options={metricOptions} onChange={setThresholdMetric} />
                <small className="fieldHelp">Scorecard metric name. Suggestions follow the selected evaluators.</small>
              </label>
              <label className="field">
                <span>Threshold Minimum</span>
                <input type="number" step="0.01" value={thresholdMinimum} onChange={(event) => setThresholdMinimum(event.target.value)} />
                <small className="fieldHelp">Scorecard pass/fail cutoff for this metric.</small>
              </label>
              <label className="field" data-tour="run-release-gates">
                <span>Release Metric</span>
                <MetricNameInput value={releaseMetric} options={metricOptions} onChange={setReleaseMetric} />
                <small className="fieldHelp">Release Review gate metric. Suggestions follow the selected evaluators.</small>
              </label>
              <label className="field">
                <span>Release Minimum</span>
                <input type="number" step="0.01" value={releaseMinimum} onChange={(event) => setReleaseMinimum(event.target.value)} />
                <small className="fieldHelp">Promotion gate minimum shown in release review.</small>
              </label>
              {submitRun.error ? <StateBlock title="Run submission failed" detail={submitRun.error} variant="error" /> : null}
              {submitRun.success ? <StateBlock title="Run submitted" detail="Run completed. Inspect evidence, failures, and release readiness from the run detail view." /> : null}
              <div className="actionBar">
                <button className="button button--primary" type="submit" disabled={submitRun.loading}>
                  {submitRun.loading ? "Submitting..." : "Start Run"}
                </button>
              </div>
            </form>
          </div>
        </section>

        <section className="surface" data-tour="run-replay">
          <div className="surface__header">
            <h3>Replay Run</h3>
            <span>Re-run a stored spec against a baseline and persist the comparison.</span>
          </div>
          <div className="surface__body">
            <form className="formGrid" onSubmit={handleReplaySubmit}>
              <label className="field">
                <span>Baseline Run</span>
                <RunIdInput value={replayForm.baseline_run_id} options={runIdOptions} onChange={(value) => setReplayForm((current) => ({ ...current, baseline_run_id: value }))} />
                <small className="fieldHelp">Use the exact run ID. Suggestions list visible runs.</small>
              </label>
              <label className="field">
                <span>Run Spec</span>
                <input
                  required
                  value={replayForm.run_spec_name}
                  onChange={(event) => setReplayForm((current) => ({ ...current, run_spec_name: event.target.value }))}
                />
              </label>
              <label className="field">
                <span>Runtime</span>
                <select
                  required
                  value={replayForm.runtime_name}
                  onChange={(event) => setReplayForm((current) => ({ ...current, runtime_name: event.target.value }))}
                >
                  <option value="">Select runtime</option>
                  {runtimePresets.map((preset) => (
                    <option key={preset.name} value={preset.name}>
                      {preset.label}
                    </option>
                  ))}
                </select>
              </label>
              <EvaluatorPicker
                evaluators={evaluators}
                selected={replayForm.evaluator_names}
                onChange={(evaluatorNames) => setReplayForm((current) => ({ ...current, evaluator_names: evaluatorNames }))}
              />
              {submitReplay.error ? <StateBlock title="Replay failed" detail={submitReplay.error} variant="error" /> : null}
              {submitReplay.success ? <StateBlock title="Replay created" detail="Comparison created. Review regressions and metric deltas." /> : null}
              <div className="actionBar">
                <button className="button" type="submit" disabled={submitReplay.loading}>
                  {submitReplay.loading ? "Launching..." : "Launch Replay"}
                </button>
              </div>
            </form>
          </div>
        </section>
      </section>

      <section className="surface" data-tour="run-history">
        <div className="surface__header">
          <h3>Run History</h3>
          <span><RefreshIndicator active={runsQuery.refreshing} /> {page?.total ?? runs.length} runs match filters</span>
        </div>
        <div className="surface__body">
          {runsQuery.loading && !runs.length ? <LoadingSkeleton label="Loading runs" rows={6} /> : null}
          {runsQuery.error ? <StateBlock title="Runs unavailable" detail={runsQuery.error} variant="error" /> : null}
          {!runsQuery.loading && !runsQuery.error && !runsQuery.refreshing && runs.length === 0 ? (
            <EmptyState title="No runs found" detail="Seed sample data, then create a dataset, select a runtime, choose evaluators, and start the first run." command="make seed-demo" action={{ label: "Open settings", to: "/settings" }} />
          ) : null}
          {!runsQuery.loading && !runsQuery.error && runs.length > 0 ? (
            <DataTable<RunSummary>
              columns={[
                {
                  key: "name",
                  header: "Run",
                  render: (row) => (
                    <div>
                      <Link to={`/runs/${encodeURIComponent(row.id)}`}>{row.name}</Link>
                      <div className="tableSubtle">{row.dataset_name}</div>
                      {Boolean(row.metadata?.demo) ? <StatusBadge value="demo" tone="warning" /> : null}
                    </div>
                  )
                },
                {
                  key: "status",
                  header: "Status",
                  render: (row) => <StatusBadge value={row.status} />
                },
                {
                  key: "score",
                  header: "Score",
                  align: "right",
                  render: (row) => formatScore(row.global_score)
                },
                {
                  key: "gate",
                  header: "Gate",
                  render: (row) => <StatusBadge value={row.gate_passed} />
                },
                {
                  key: "traces",
                  header: "Trace / Artifact",
                  render: (row) => `${row.trace_count} / ${row.artifact_count}`
                },
                {
                  key: "failures",
                  header: "Failures",
                  render: (row) => String(row.failure_count)
                },
                {
                  key: "actions",
                  header: "Actions",
                  render: (row) => (
                    <div className="inlineLinks">
                      <Link to={`/runs/${encodeURIComponent(row.id)}`}>Inspect</Link>
                      <Link to={`/release-control?run_id=${encodeURIComponent(row.id)}`}>Release</Link>
                      <Link to={`/comparisons?candidate=${encodeURIComponent(row.id)}`}>Compare</Link>
                      <button className="linkButton" type="button" onClick={() => prefillReplay(row)}>
                        Replay
                      </button>
                    </div>
                  )
                }
              ]}
              rows={runs}
              getRowKey={(row) => row.id}
            />
          ) : null}
        </div>
      </section>
    </section>
  );
}

function setFilter(
  params: URLSearchParams,
  setParams: (next: URLSearchParams) => void,
  key: string,
  value: string
) {
  const next = new URLSearchParams(params);
  if (value) {
    next.set(key, value);
  } else {
    next.delete(key);
  }
  setParams(next);
}

function splitCsv(value: string) {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function preferredEvaluatorNames(evaluators: Array<{ name: string }>, terms: string[]) {
  const selected = evaluators.filter((evaluator) => terms.some((term) => evaluator.name.toLowerCase().includes(term))).slice(0, 2);
  return (selected.length ? selected : evaluators.slice(0, 2)).map((evaluator) => evaluator.name);
}

function uniqueSorted(values: string[]) {
  return Array.from(new Set(values.filter(Boolean))).sort((left, right) => left.localeCompare(right));
}

function metricNamesForEvaluators(evaluatorNames: string[]) {
  return uniqueSorted([
    "global_score",
    ...evaluatorNames.flatMap((name) => EVALUATOR_METRIC_NAMES[name] ?? [name])
  ]);
}

function MetricNameInput({ value, options, onChange }: { value: string; options: string[]; onChange: (value: string) => void }) {
  return (
    <>
      <input list="run-metric-options" value={value} onChange={(event) => onChange(event.target.value)} placeholder="Select metric" />
      <datalist id="run-metric-options">
        {options.map((option) => (
          <option key={option} value={option} />
        ))}
      </datalist>
    </>
  );
}

function RunIdInput({
  value,
  options,
  onChange
}: {
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
}) {
  return (
    <>
      <input required list="run-id-options" value={value} onChange={(event) => onChange(event.target.value)} placeholder="Select run ID" />
      <datalist id="run-id-options">
        {options.map((option) => (
          <option key={option.value} value={option.value} label={option.label} />
        ))}
      </datalist>
    </>
  );
}

function SelectFilterField({
  label,
  value,
  options,
  onChange
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const selectedLabel = value || "Any";
  const visibleOptions = ["", ...options];

  useEffect(() => {
    if (!open) {
      return undefined;
    }

    function closeIfOutside(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    }

    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }

    document.addEventListener("mousedown", closeIfOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", closeIfOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  return (
    <div className="field filterSelect" ref={rootRef}>
      <label>{label}</label>
      <button
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-label={`${label} filter`}
        className="filterSelect__button"
        type="button"
        onClick={() => setOpen((current) => !current)}
      >
        <span>{selectedLabel}</span>
        <b aria-hidden="true">v</b>
      </button>
      {open ? (
        <div className="filterSelect__menu" role="listbox" aria-label={`${label} options`}>
          {visibleOptions.map((option) => (
            <button
              key={option || "any"}
              aria-selected={option === value}
              className="filterSelect__option"
              role="option"
              type="button"
              onClick={() => {
                onChange(option);
                setOpen(false);
              }}
            >
              {option || "Any"}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
