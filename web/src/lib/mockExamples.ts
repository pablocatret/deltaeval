export const APPLY_MOCK_EXAMPLE_EVENT = "deltaeval:apply-mock-example";

export type MockExampleAction =
  | "runs.prefillRun"
  | "runs.prefillReplay"
  | "jobs.prefillJob"
  | "datasets.prefillSource"
  | "datasets.prefillMaterialize"
  | "comparisons.prefillCreate"
  | "settings.prefillLocalApi";

export function applyMockExample(action: MockExampleAction) {
  window.dispatchEvent(new CustomEvent(APPLY_MOCK_EXAMPLE_EVENT, { detail: { action } }));
}

export function onMockExample(action: MockExampleAction, handler: () => void) {
  const listener = (event: Event) => {
    if (!(event instanceof CustomEvent) || event.detail?.action !== action) {
      return;
    }
    handler();
  };
  window.addEventListener(APPLY_MOCK_EXAMPLE_EVENT, listener);
  return () => window.removeEventListener(APPLY_MOCK_EXAMPLE_EVENT, listener);
}
