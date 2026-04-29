import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { formatLabel, formatScore } from "../lib/format";
import { useAsyncData, useMutation } from "../lib/hooks";
import { JsonPanel } from "../components/JsonPanel";
import { DataTable } from "../components/DataTable";
import { MetricStrip } from "../components/MetricStrip";
import { PageHeader } from "../components/PageHeader";
import { StateBlock } from "../components/StateBlock";
import { TraceTree } from "../components/TraceTree";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { RefreshIndicator } from "../components/RefreshIndicator";
import { StatusBadge } from "../components/StatusBadge";
import { DiagnosisSummary } from "../components/DiagnosisSummary";
import { DataQualityNotice } from "../components/DataQualityNotice";
import type { FailureMode, FeedbackPayload, RagGoldCandidate, RagGoldDatasetPayload, TraceNode } from "../types/api";

export function RunDetailPage() {
  const navigate = useNavigate();
  const { runId: routeRunId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const runId = routeRunId;
  const detail = useAsyncData((signal) => api.getRun(runId, signal), [runId], { keepPreviousData: false });
  const traces = useAsyncData((signal) => api.getRunTraces(runId, signal), [runId], { keepPreviousData: false });
  const failures = useAsyncData((signal) => api.listRunFailures(runId, undefined, signal), [runId], { keepPreviousData: false });
  const ragCandidates = useAsyncData((signal) => api.listRagGoldCandidates(runId, undefined, signal), [runId], { keepPreviousData: false });
  const retrievalHits = useAsyncData((signal) => api.listRunRetrievalHits(runId, undefined, signal), [runId], { keepPreviousData: false });
  const toolCalls = useAsyncData((signal) => api.listRunToolCalls(runId, undefined, signal), [runId], { keepPreviousData: false });
  const usage = useAsyncData((signal) => api.listRunUsage(runId, undefined, signal), [runId], { keepPreviousData: false });
  const judgeDecisions = useAsyncData((signal) => api.listRunJudgeDecisions(runId, undefined, signal), [runId], { keepPreviousData: false });
  const submitFeedback = useMutation(api.submitFeedback);
  const materializeRagGold = useMutation(api.materializeRagGoldDataset);

  const [feedbackForm, setFeedbackForm] = useState<FeedbackPayload>({
    run_id: runId,
    label: "reviewer_note",
    notes: "",
    severity: "medium",
    tags: []
  });
  const [ragGoldForm, setRagGoldForm] = useState<RagGoldDatasetPayload>({
    run_id: runId,
    name: `${runId}_rag_gold`,
    include_attributed_only: true,
    min_score: 0
  });

  const rootSpans = Array.isArray(traces.data?.spans) ? traces.data.spans : [];
  const flatNodes = useMemo(() => flattenNodes(rootSpans), [rootSpans]);
  const scorecard = detail.data?.scorecard ?? null;
  const failureRows = pageItems<FailureMode>(failures.data);
  const ragCandidateRows = pageItems<RagGoldCandidate>(ragCandidates.data);
  const evidenceRows = {
    retrievalHits: pageItems<Record<string, unknown>>(retrievalHits.data),
    toolCalls: pageItems<Record<string, unknown>>(toolCalls.data),
    usage: pageItems<Record<string, unknown>>(usage.data),
    judgeDecisions: pageItems<Record<string, unknown>>(judgeDecisions.data),
    failures: failureRows
  };
  const diagnosis = useMemo(
    () => buildDiagnosis(scorecard, flatNodes, evidenceRows),
    [scorecard, flatNodes, evidenceRows.retrievalHits, evidenceRows.toolCalls, evidenceRows.usage, evidenceRows.failures]
  );
  const qualityNotices = useMemo(
    () => buildQualityNotices(flatNodes, evidenceRows),
    [flatNodes, evidenceRows.retrievalHits, evidenceRows.toolCalls, evidenceRows.usage, evidenceRows.judgeDecisions]
  );
  const selectedSpanId = searchParams.get("span");
  const activeNode = useMemo(
    () => flatNodes.find((node) => node.id === selectedSpanId) ?? flatNodes[0] ?? null,
    [flatNodes, selectedSpanId]
  );

  useEffect(() => {
    setFeedbackForm({
      run_id: runId,
      label: "reviewer_note",
      notes: "",
      severity: "medium",
      tags: []
    });
    setRagGoldForm({
      run_id: runId,
      name: `${runId}_rag_gold`,
      include_attributed_only: true,
      min_score: 0
    });
    submitFeedback.reset();
    materializeRagGold.reset();
  }, [runId]);

  async function handleFeedbackSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await submitFeedback.mutate({
      ...feedbackForm,
      run_id: runId,
      span_id: activeNode?.id ?? null,
      tags: splitCsv(feedbackForm.tags?.join(", ") ?? "")
    });
    setFeedbackForm({
      run_id: runId,
      label: "reviewer_note",
      notes: "",
      severity: "medium",
      tags: []
    });
    detail.reload();
  }

  async function handleRagGoldSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await materializeRagGold.mutate({
      ...ragGoldForm,
      run_id: runId,
      min_score: Number(ragGoldForm.min_score ?? 0)
    });
  }

  if ((detail.loading && !detail.data) || (traces.loading && !traces.data)) {
    return <LoadingSkeleton label="Loading run detail" rows={8} />;
  }

  if (detail.error || traces.error || !detail.data) {
    return <StateBlock title="Run detail unavailable" detail={detail.error ?? traces.error ?? "Unknown error"} variant="error" />;
  }

  const run = detail.data.run;
  const isDemo = Boolean((run.metadata as { demo?: boolean } | undefined)?.demo);

  return (
    <section className="page">
      <PageHeader
        eyebrow="Run Evidence"
        title={String(run.name)}
        detail={`Dataset ${String(run.dataset_name)} / status ${String(run.status)} / scorecard, spans, evidence, and release actions.`}
        aside={
          <MetricStrip
            items={[
              { label: "Global", value: formatScore(scorecard?.global_score), tone: (scorecard?.global_score ?? 0) >= 0.7 ? "positive" : "negative" },
              { label: "Failures", value: String(scorecard?.summary?.failure_count ?? 0), tone: (scorecard?.summary?.failure_count ?? 0) > 0 ? "negative" : "positive" },
              { label: "Artifacts", value: String(detail.data.artifacts.length) }
            ]}
          />
        }
      >
        <div className="breadcrumbs">
          <Link to="/runs">Back to runs</Link>
        </div>
        <div className="inlineLinks">
          {isDemo ? <StatusBadge value="demo" tone="warning" /> : null}
          <Link to={`/release-control?run_id=${encodeURIComponent(runId)}`}>Release review</Link>
          <Link to={`/comparisons?baseline=${encodeURIComponent(runId)}`}>Compare run</Link>
          <Link to={`/runs?replay=${encodeURIComponent(runId)}&runSpec=${encodeURIComponent(String(run.name))}`}>Replay run</Link>
        </div>
      </PageHeader>

      <nav className="contextRail" aria-label="Run workflow actions">
        <a href="#summary">Inspect</a>
        <a href="#evidence">Evidence</a>
        <a href="#failures">Failures</a>
        <a href="#feedback">Feedback</a>
        <Link to={`/comparisons?baseline=${encodeURIComponent(runId)}`}>Compare</Link>
        <Link to={`/release-control?run_id=${encodeURIComponent(runId)}`}>Release</Link>
      </nav>

      <DiagnosisSummary {...diagnosis} />
      <DataQualityNotice items={qualityNotices} />

      <section className="surface" id="summary" data-tour="run-summary">
        <div className="surface__header">
          <h3>Run Summary</h3>
          <span>Scorecard, gate result, span tree, and stored evidence for this run.</span>
        </div>
        <div className="surface__body">
          <div className="panelGrid panelGrid--two">
            <div className="surface">
              <div className="surface__header">
                <h3>Span Tree</h3>
                <span>{traces.refreshing ? "Refreshing spans..." : `${rootSpans.length} root spans`}</span>
              </div>
              <div className="surface__body">
                {rootSpans.length ? (
                  <TraceTree
                    nodes={rootSpans}
                    selectedId={activeNode?.id ?? null}
                    onSelect={(node) => {
                      const next = new URLSearchParams(searchParams);
                      next.set("span", node.id);
                      setSearchParams(next);
                    }}
                  />
                ) : (
                  <EmptyState title="No traces" detail="This runtime did not emit span evidence. Instrument traces before relying on trajectory or cost conclusions." />
                )}
              </div>
            </div>
            <div className="surface">
              <div className="surface__header">
                <h3>Inspector</h3>
                <span>{activeNode ? `${formatLabel(activeNode.kind)} / ${activeNode.name}` : "Select a span"}</span>
              </div>
              <div className="surface__body">
                {activeNode ? (
                  <div className="listStack">
                    <MetricStrip
                      items={[
                        { label: "Kind", value: formatLabel(activeNode.kind) },
                        { label: "Status", value: activeNode.status },
                        { label: "Cost", value: formatScore(activeNode.cost) },
                        { label: "Tokens", value: String(activeNode.tokens ?? 0) }
                      ]}
                    />
                    <JsonPanel title="Input Payload" value={activeNode.input_payload} />
                    <JsonPanel title="Output Payload" value={activeNode.output_payload} />
                    <JsonPanel title="Tool Calls" value={activeNode.tool_calls} />
                    <JsonPanel title="Retrieval Hits" value={activeNode.retrieval_hits} />
                    <JsonPanel title="Events" value={activeNode.events} />
                  </div>
                ) : (
                  <StateBlock title="No span selected" detail="Pick a span from the tree to inspect evidence and payloads." />
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="surface" id="evidence" data-tour="run-evidence">
        <div className="surface__header">
          <h3>Queryable Evidence</h3>
          <span><RefreshIndicator active={retrievalHits.refreshing || toolCalls.refreshing || usage.refreshing || judgeDecisions.refreshing} /> stored retrieval, tool, usage, and judge rows</span>
        </div>
        <nav className="evidenceTabs" aria-label="Evidence tables">
          <a href="#retrieval-hits">Retrieval hits <strong>{evidenceRows.retrievalHits.length}</strong></a>
          <a href="#tool-calls">Tool calls <strong>{evidenceRows.toolCalls.length}</strong></a>
          <a href="#usage">Usage <strong>{evidenceRows.usage.length}</strong></a>
          <a href="#judge-decisions">Judge decisions <strong>{evidenceRows.judgeDecisions.length}</strong></a>
        </nav>
        <div className="surface__body panelGrid panelGrid--two">
          <EvidencePanel
            id="retrieval-hits"
            title="Retrieval Hits"
            loading={retrievalHits.loading}
            error={retrievalHits.error}
            rows={evidenceRows.retrievalHits}
            columns={[
              { key: "document", header: "Document", render: (row) => String(row.document_id ?? "unknown") },
              { key: "chunk", header: "Chunk", render: (row) => String(row.chunk_id ?? "unknown") },
              { key: "rank", header: "Rank", render: (row) => String(row.rank ?? "--") },
              { key: "score", header: "Score", render: (row) => formatScore(Number(row.score ?? 0)) }
            ]}
          />
          <EvidencePanel
            id="tool-calls"
            title="Tool Calls"
            loading={toolCalls.loading}
            error={toolCalls.error}
            rows={evidenceRows.toolCalls}
            columns={[
              { key: "tool", header: "Tool", render: (row) => String(row.tool_name ?? "unknown") },
              { key: "success", header: "Success", render: (row) => String(row.success ?? true) },
              { key: "latency", header: "Latency", render: (row) => `${String(row.latency_ms ?? 0)}ms` }
            ]}
          />
          <EvidencePanel
            id="usage"
            title="Usage"
            loading={usage.loading}
            error={usage.error}
            rows={evidenceRows.usage}
            columns={[
              { key: "span", header: "Span", render: (row) => String(row.span_id ?? "unknown") },
              { key: "kind", header: "Kind", render: (row) => formatLabel(String(row.kind ?? "span")) },
              { key: "tokens", header: "Tokens", render: (row) => String(row.tokens ?? 0) },
              { key: "cost", header: "Cost", render: (row) => formatScore(Number(row.cost ?? 0)) }
            ]}
          />
          <EvidencePanel
            id="judge-decisions"
            title="Judge Decisions"
            loading={judgeDecisions.loading}
            error={judgeDecisions.error}
            rows={evidenceRows.judgeDecisions}
            columns={[
              { key: "judge", header: "Judge", render: (row) => String(row.judge_name ?? "judge") },
              { key: "verdict", header: "Verdict", render: (row) => String(row.verdict ?? "unknown") },
              { key: "score", header: "Score", render: (row) => formatScore(Number(row.score ?? 0)) }
            ]}
          />
        </div>
      </section>

      <section className="surface" id="feedback" data-tour="run-feedback">
        <div className="surface__header">
          <h3>Artifacts and Feedback</h3>
          <span>Persisted artifacts and human review notes linked to this run.</span>
        </div>
        <div className="surface__body panelGrid panelGrid--two">
          <div className="listStack">
            {detail.data.artifacts.length ? (
              detail.data.artifacts.map((artifact, index) => (
                <div key={String(artifact.id ?? index)} className="listStack__item">
                  <h4>{String(artifact.name ?? artifact.kind ?? `artifact-${index}`)}</h4>
                  <span>{String(artifact.kind ?? "artifact")}</span>
                </div>
              ))
            ) : (
              <EmptyState title="No artifacts yet" detail="No additional artifacts were persisted for this run." />
            )}
          </div>
          <div className="listStack">
            {detail.data.feedback.length ? (
              detail.data.feedback.map((item, index) => (
                <div key={String(item.id ?? index)} className="listStack__item">
                  <h4>{String(item.label ?? "feedback")}</h4>
                  <p>{String(item.notes ?? "")}</p>
                </div>
              ))
            ) : (
              <EmptyState title="No feedback yet" detail="Add a review note when the run needs follow-up or context." />
            )}
            <form className="formGrid formGrid--compact" onSubmit={handleFeedbackSubmit}>
              <label className="field">
                <span>Label</span>
                <input
                  required
                  value={feedbackForm.label}
                  onChange={(event) => setFeedbackForm((current) => ({ ...current, label: event.target.value }))}
                />
                <small className="fieldHelp">Review type, for example reviewer_note, bug, false_positive, or gold_override.</small>
              </label>
              <label className="field">
                <span>Severity</span>
                <select
                  value={feedbackForm.severity ?? "medium"}
                  onChange={(event) => setFeedbackForm((current) => ({ ...current, severity: event.target.value }))}
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                </select>
              </label>
              <label className="field field--full">
                <span>Notes</span>
                <textarea
                  aria-label="Notes"
                  required
                  rows={4}
                  value={feedbackForm.notes ?? ""}
                  onChange={(event) => setFeedbackForm((current) => ({ ...current, notes: event.target.value }))}
                />
                <small className="fieldHelp">Stored against this run and the active span when a span is selected.</small>
              </label>
              <label className="field field--full">
                <span>Tags</span>
                <input
                  value={(feedbackForm.tags ?? []).join(", ")}
                  onChange={(event) => setFeedbackForm((current) => ({ ...current, tags: splitCsv(event.target.value) }))}
                />
              </label>
              {submitFeedback.error ? <StateBlock title="Feedback submission failed" detail={submitFeedback.error} variant="error" /> : null}
              {submitFeedback.success ? <StateBlock title="Feedback attached" detail="Feedback is now linked to this run and active span context." /> : null}
              <div className="actionBar">
                <button className="button" type="submit" disabled={submitFeedback.loading}>
                  {submitFeedback.loading ? "Submitting..." : "Attach Feedback"}
                </button>
                <button
                  className="button button--ghost"
                  type="button"
                  onClick={() => navigate(`/comparisons?baseline=${runId}&candidate=${runId}`)}
                >
                  Prefill Comparison
                </button>
              </div>
            </form>
          </div>
        </div>
      </section>

      <section className="surface" id="rag-gold" data-tour="run-rag-gold">
        <div className="surface__header">
          <h3>RAG Gold Curation</h3>
          <span>{ragCandidates.refreshing ? "Refreshing candidates..." : "Turn attributed retrieval hits into a reusable gold dataset."}</span>
        </div>
        <div className="surface__body">
          {ragCandidates.loading && !ragCandidates.data ? <LoadingSkeleton label="Loading RAG candidates" rows={4} /> : null}
          {ragCandidates.error ? <StateBlock title="RAG curation unavailable" detail={ragCandidates.error} variant="error" /> : null}
          {!ragCandidates.loading && !ragCandidates.error && ragCandidateRows.length === 0 ? (
            <EmptyState title="No RAG candidates" detail="No retrieval hit in this run was marked as suitable gold evidence." />
          ) : null}
          {ragCandidateRows.length > 0 ? (
            <div className="listStack">
              <DataTable<RagGoldCandidate>
                rows={ragCandidateRows}
                getRowKey={(row) => row.candidate_id}
                columns={[
                  {
                    key: "hit",
                    header: "Chunk",
                    render: (row) => (
                      <div>
                        <strong>{String(row.hit.document_id ?? "unknown")}</strong>
                        <div className="tableSubtle">{String(row.hit.chunk_id ?? row.hit.rank ?? "chunk")}</div>
                      </div>
                    )
                  },
                  {
                    key: "reason",
                    header: "Reason",
                    render: (row) => <StatusBadge value={row.selection_reason} tone={row.selected ? "positive" : "negative"} />
                  },
                  {
                    key: "score",
                    header: "Score",
                    render: (row) => formatScore(Number(row.hit.score ?? 0))
                  },
                  {
                    key: "support",
                    header: "Support",
                    render: (row) => row.supporting_terms.length ? row.supporting_terms.join(", ") : "No term overlap"
                  },
                  {
                    key: "text",
                    header: "Evidence Text",
                    render: (row) => <span className="evidenceText">{String(row.hit.text ?? "")}</span>
                  }
                ]}
              />
              <form className="formGrid formGrid--compact" onSubmit={handleRagGoldSubmit}>
                <label className="field">
                  <span>Gold Dataset Name</span>
                  <input
                    required
                    value={ragGoldForm.name}
                    onChange={(event) => setRagGoldForm((current) => ({ ...current, name: event.target.value }))}
                  />
                </label>
                <label className="field">
                  <span>Minimum Hit Score</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={ragGoldForm.min_score ?? 0}
                    onChange={(event) => setRagGoldForm((current) => ({ ...current, min_score: Number(event.target.value) }))}
                  />
                  <small className="fieldHelp">Filters weak retrieval hits before creating a reusable gold dataset.</small>
                </label>
                <label className="field field--full checkboxField">
                  <input
                    type="checkbox"
                    checked={Boolean(ragGoldForm.include_attributed_only)}
                    onChange={(event) => setRagGoldForm((current) => ({ ...current, include_attributed_only: event.target.checked }))}
                  />
                  <span>Only materialize explicitly attributed chunks</span>
                </label>
                {materializeRagGold.error ? <StateBlock title="Gold dataset materialization failed" detail={materializeRagGold.error} variant="error" /> : null}
                {materializeRagGold.success ? (
                  <StateBlock
                    title="Gold dataset created"
                    detail={`Dataset ${ragGoldForm.name} now contains curated gold chunks.`}
                  />
                ) : null}
                <div className="actionBar">
                  <button className="button button--primary" type="submit" disabled={materializeRagGold.loading}>
                    {materializeRagGold.loading ? "Materializing..." : "Create RAG Gold Dataset"}
                  </button>
                  {materializeRagGold.success ? <Link className="button button--ghost" to={`/datasets/${encodeURIComponent(ragGoldForm.name)}`}>Open Dataset</Link> : null}
                </div>
              </form>
            </div>
          ) : null}
        </div>
      </section>

      <section className="surface" id="failures" data-tour="run-failures">
        <div className="surface__header">
          <h3>Failure Actions</h3>
          <span>{failures.refreshing ? "Refreshing failure read model..." : "Failure modes with cause, evidence, and a recommended next action."}</span>
        </div>
        <div className="surface__body">
          {failures.loading && !failures.data ? <LoadingSkeleton label="Loading failures" rows={4} /> : null}
          {failures.error ? <StateBlock title="Run failures unavailable" detail={failures.error} variant="error" /> : null}
          {!failures.loading && !failures.error && failureRows.length === 0 ? (
            <EmptyState title="No failure modes" detail="No failure rows were produced for this run." />
          ) : null}
          {failureRows.length > 0 ? (
            <div className="listStack">
              {failureRows.map((failure) => (
                <div key={failure.id} className="listStack__item">
                  <h4>{String(failure.category ?? failure.name)}</h4>
                  <p>{failure.description}</p>
                  <MetricStrip
                    items={[
                      { label: "Severity", value: failure.severity, tone: failure.severity === "high" || failure.severity === "critical" ? "negative" : undefined },
                      { label: "Metric", value: String(failure.metric_name ?? "unknown") },
                      { label: "Examples", value: String((failure.example_ids ?? []).length) }
                    ]}
                  />
                  {failure.probable_cause ? <p><strong>Cause:</strong> {failure.probable_cause}</p> : null}
                  {failure.recommended_action ? <p><strong>Action:</strong> {failure.recommended_action}</p> : null}
                  {failure.evidence?.length ? <JsonPanel title="Failure Evidence" value={failure.evidence} /> : null}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </section>
    </section>
  );
}

function flattenNodes(nodes: TraceNode[]): TraceNode[] {
  return nodes.flatMap((node) => [node, ...flattenNodes(node.children)]);
}

function splitCsv(value: string) {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function pageItems<T>(payload: { items?: T[] } | null | undefined): T[] {
  return Array.isArray(payload?.items) ? payload.items : [];
}

function buildDiagnosis(
  scorecard: { summary?: { metrics?: Record<string, number>; failure_categories?: string[] } } | null,
  spans: TraceNode[],
  evidence: {
    retrievalHits: Array<Record<string, unknown>>;
    toolCalls: Array<Record<string, unknown>>;
    usage: Array<Record<string, unknown>>;
    failures: Array<{ category?: string | null; name: string; severity: string; metric_name?: string | null; recommended_action?: string }>;
  }
) {
  const metrics = Object.entries(scorecard?.summary?.metrics ?? {});
  const worstMetric = metrics.length ? metrics.sort((left, right) => left[1] - right[1])[0] : null;
  const failedTools = evidence.toolCalls.filter((row) => row.success === false).length;
  const totalTokens = evidence.usage.reduce((sum, row) => sum + Number(row.tokens ?? 0), 0) || spans.reduce((sum, span) => sum + Number(span.tokens ?? 0), 0);
  const totalCost = evidence.usage.reduce((sum, row) => sum + Number(row.cost ?? 0), 0) || spans.reduce((sum, span) => sum + Number(span.cost ?? 0), 0);
  const expensiveSpan = [...spans].sort((left, right) => Number(right.cost ?? 0) - Number(left.cost ?? 0))[0];
  const topFailure = evidence.failures[0];
  return {
    topFailureCategory: String(topFailure?.category ?? scorecard?.summary?.failure_categories?.[0] ?? "none"),
    worstMetric: worstMetric ? `${worstMetric[0]} ${formatScore(worstMetric[1])}` : "none",
    retrievalHitCount: evidence.retrievalHits.length,
    toolFailureRate: evidence.toolCalls.length ? failedTools / evidence.toolCalls.length : null,
    totalTokens,
    totalCost,
    mostExpensiveSpan: expensiveSpan ? `${expensiveSpan.name} / ${formatScore(expensiveSpan.cost)}` : "none",
    suggestedAction: topFailure?.recommended_action ?? (evidence.retrievalHits.length === 0 ? "Instrument retrieval hits before RAG review." : "Inspect evidence and compare against a baseline.")
  };
}

function buildQualityNotices(
  spans: TraceNode[],
  evidence: {
    retrievalHits: Array<Record<string, unknown>>;
    toolCalls: Array<Record<string, unknown>>;
    usage: Array<Record<string, unknown>>;
    judgeDecisions: Array<Record<string, unknown>>;
  }
) {
  return [
    spans.length === 0 ? "Run has no spans. Trace-level diagnosis is limited." : "",
    evidence.usage.length === 0 ? "Run has no usage rows. Cost and token totals may be incomplete." : "",
    spans.some((span) => span.kind === "retrieval") && evidence.retrievalHits.length === 0 ? "RAG path has retrieval spans but no queryable retrieval hits." : "",
    spans.some((span) => span.kind === "tool" || span.tool_calls.length > 0) && evidence.toolCalls.length === 0 ? "Agent/tool path has spans but no queryable tool call rows." : "",
    evidence.judgeDecisions.length === 0 ? "No judge decisions were stored. Judge reasoning cannot be audited from this run." : ""
  ];
}

function evidenceKind(id: string) {
  return id.replace(/-/g, "_");
}

function EvidencePanel({
  id,
  title,
  loading,
  error,
  rows,
  columns
}: {
  id: string;
  title: string;
  loading: boolean;
  error: string | null;
  rows: Array<Record<string, unknown>>;
  columns: Array<{ key: string; header: string; render: (row: Record<string, unknown>) => ReactNode }>;
}) {
  return (
    <div className="surface evidencePanel" id={id}>
      <div className="surface__header">
        <h3>{title}</h3>
        <span>{rows.length} rows</span>
      </div>
      <div className="surface__body">
        {loading && rows.length === 0 ? <LoadingSkeleton label={`Loading ${title}`} rows={4} /> : null}
        {error ? <StateBlock title={`${title} unavailable`} detail={error} variant="error" /> : null}
        {!loading && !error && rows.length === 0 ? <EmptyState title={`No ${title}`} detail={`This runtime did not emit ${evidenceKind(id)} rows for this run.`} /> : null}
        {rows.length > 0 ? <DataTable rows={rows} columns={columns} getRowKey={(row) => String(row.id ?? row.span_id ?? JSON.stringify(row))} /> : null}
      </div>
    </div>
  );
}
