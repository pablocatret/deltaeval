type RefreshIndicatorProps = {
  active: boolean;
  label?: string;
};

export function RefreshIndicator({ active, label = "Refreshing" }: RefreshIndicatorProps) {
  return (
    <span className={`refreshIndicator${active ? " refreshIndicator--active" : ""}`} aria-live="polite">
      <span aria-hidden="true" />
      {active ? label : "Current"}
    </span>
  );
}
