type JsonPanelProps = {
  title: string;
  value: unknown;
};

export function JsonPanel({ title, value }: JsonPanelProps) {
  return (
    <section className="jsonPanel">
      <header>{title}</header>
      <pre>{JSON.stringify(value, null, 2)}</pre>
    </section>
  );
}

