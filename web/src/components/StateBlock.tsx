type StateBlockProps = {
  title: string;
  detail: string;
  variant?: "neutral" | "error" | "success" | "loading" | "empty";
};

export function StateBlock({ title, detail, variant = "neutral" }: StateBlockProps) {
  return (
    <div className={`stateBlock stateBlock--${variant}`} role="status">
      <span className="stateBlock__marker" aria-hidden="true" />
      <strong>{title}</strong>
      <span>{detail}</span>
    </div>
  );
}
