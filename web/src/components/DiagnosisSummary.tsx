import { MetricStrip } from "./MetricStrip";

type DiagnosisSummaryProps = {
  topFailureCategory: string;
  worstMetric: string;
  retrievalHitCount: number;
  toolFailureRate: number | null;
  totalTokens: number;
  totalCost: number;
  mostExpensiveSpan: string;
  suggestedAction: string;
};

export function DiagnosisSummary({
  topFailureCategory,
  worstMetric,
  retrievalHitCount,
  toolFailureRate,
  totalTokens,
  totalCost,
  mostExpensiveSpan,
  suggestedAction
}: DiagnosisSummaryProps) {
  return (
    <section className="surface diagnosisSummary" aria-label="Diagnosis summary">
      <div className="surface__header">
        <h3>Diagnosis Summary</h3>
        <span>Fast read on failure mode, evidence coverage, usage, and next action.</span>
      </div>
      <div className="surface__body">
        <MetricStrip
          items={[
            { label: "Top Failure", value: topFailureCategory },
            { label: "Worst Metric", value: worstMetric },
            { label: "Retrieval Hits", value: String(retrievalHitCount), tone: retrievalHitCount > 0 ? "positive" : "negative" },
            { label: "Tool Fail Rate", value: toolFailureRate === null ? "--" : `${Math.round(toolFailureRate * 100)}%`, tone: toolFailureRate !== null && toolFailureRate > 0 ? "negative" : undefined },
            { label: "Tokens", value: String(totalTokens) },
            { label: "Cost", value: totalCost.toFixed(4) }
          ]}
        />
        <div className="diagnosisGrid">
          <div>
            <span>Most expensive span</span>
            <strong>{mostExpensiveSpan}</strong>
          </div>
          <div>
            <span>Suggested next action</span>
            <strong>{suggestedAction}</strong>
          </div>
        </div>
      </div>
    </section>
  );
}
