export function formatScore(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "--";
  }
  return value.toFixed(2);
}

export function formatLabel(value: string): string {
  return value.replace(/[_-]+/g, " ");
}

