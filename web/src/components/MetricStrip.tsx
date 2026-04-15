import type { CSSProperties } from "react";

type MetricStripProps = {
  items: Array<{
    label: string;
    value: string;
    tone?: "neutral" | "positive" | "negative";
  }>;
};

export function MetricStrip({ items }: MetricStripProps) {
  const style = { "--metric-count": String(Math.max(items.length, 1)) } as CSSProperties;
  return (
    <div className="metricStrip" style={style}>
      {items.map((item) => (
        <div key={item.label} className={`metricStrip__item metricStrip__item--${item.tone ?? "neutral"}`}>
          <span>{item.label}</span>
          <strong>{item.value}</strong>
        </div>
      ))}
    </div>
  );
}
