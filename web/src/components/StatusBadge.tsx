type StatusBadgeProps = {
  value: string | boolean | null | undefined;
  tone?: "neutral" | "positive" | "negative" | "warning" | "running";
};

export function StatusBadge({ value, tone }: StatusBadgeProps) {
  const label = formatStatus(value);
  const resolvedTone = tone ?? inferTone(label);
  return <span className={`statusBadge statusBadge--${resolvedTone}`}>{label}</span>;
}

function formatStatus(value: string | boolean | null | undefined) {
  if (value === true) {
    return "PASS";
  }
  if (value === false) {
    return "BLOCK";
  }
  if (value === null || value === undefined || value === "") {
    return "PENDING";
  }
  return String(value).replace(/_/g, " ").toUpperCase();
}

function inferTone(label: string) {
  const normalized = label.toLowerCase();
  if (["pass", "passed", "completed", "approved", "success"].includes(normalized)) {
    return "positive";
  }
  if (["block", "blocked", "failed", "failure", "cancelled", "rejected"].includes(normalized)) {
    return "negative";
  }
  if (["running", "processing"].includes(normalized)) {
    return "running";
  }
  if (["queued", "pending", "retry"].includes(normalized)) {
    return "warning";
  }
  return "neutral";
}
