import type { EvaluatorSummary } from "../types/api";

type EvaluatorPickerProps = {
  label?: string;
  evaluators: EvaluatorSummary[];
  selected: string[];
  onChange: (selected: string[]) => void;
};

export function EvaluatorPicker({ label = "Evaluators", evaluators, selected, onChange }: EvaluatorPickerProps) {
  const selectedSet = new Set(selected);

  function toggle(name: string) {
    if (selectedSet.has(name)) {
      onChange(selected.filter((item) => item !== name));
      return;
    }
    onChange([...selected, name]);
  }

  return (
    <fieldset className="field field--full evaluatorPicker">
      <legend>{label}</legend>
      <div className="evaluatorPicker__header">
        <span>{selected.length ? `${selected.length} selected` : "Select one or more"}</span>
        {selected.length ? (
          <button className="linkButton" type="button" onClick={() => onChange([])}>
            Clear
          </button>
        ) : null}
      </div>
      <div className="evaluatorPicker__list" role="group" aria-label={label}>
        {evaluators.map((evaluator) => (
          <label key={evaluator.name} className="evaluatorChoice">
            <input
              type="checkbox"
              checked={selectedSet.has(evaluator.name)}
              onChange={() => toggle(evaluator.name)}
            />
            <span>
              <strong>{evaluator.label || evaluator.name}</strong>
              <code>{evaluator.name}</code>
            </span>
          </label>
        ))}
      </div>
      <small className="fieldHelp">Each selected evaluator adds metrics to the run scorecard. Select several for RAG or agent checks.</small>
    </fieldset>
  );
}
