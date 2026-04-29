import type {
  ApiErrorPayload,
  ComparisonReport,
  ComparisonPayload,
  DatasetDetail,
  DatasetCreatePayload,
  DatasetMutationResult,
  DemoSeedResult,
  DemoStatus,
  DatasetListItem,
  EvaluatorSummary,
  FailureCluster,
  FailureMode,
  FeedbackRecord,
  FeedbackPayload,
  MaterializeDatasetPayload,
  LLMJudgeStatus,
  PaginatedResponse,
  RagGoldCandidate,
  RagGoldDatasetPayload,
  ReleaseControlRow,
  ReleaseDecision,
  ReleaseDecisionPayload,
  ReleaseGateEvaluation,
  RunJob,
  RunJobProcessResult,
  RunJobRecoverResult,
  RunJobSubmissionPayload,
  RunJobSubmissionResult,
  RunDetail,
  RunSubmissionResult,
  RunSubmissionPayload,
  RunSummary,
  RuntimePresetSummary,
  ReplayResult,
  ReplayPayload,
  TraceTreeResponse
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://127.0.0.1:8000";
const API_KEY = import.meta.env.VITE_DELTAEVAL_API_KEY as string | undefined;
const REQUEST_TIMEOUT_MS = 30000;
const CONFIG_STORAGE_KEY = "deltaeval.controlRoom.config";

export type ClientConfig = {
  apiBaseUrl: string;
  apiKey: string;
};

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "request_failed") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

function segment(value: string) {
  return encodeURIComponent(value);
}

export function defaultClientConfig(): ClientConfig {
  return {
    apiBaseUrl: API_BASE,
    apiKey: API_KEY ?? ""
  };
}

export function getClientConfig(): ClientConfig {
  try {
    const raw = window.localStorage.getItem(CONFIG_STORAGE_KEY);
    if (!raw) {
      return defaultClientConfig();
    }
    const parsed = JSON.parse(raw) as Partial<ClientConfig>;
    return {
      apiBaseUrl: String(parsed.apiBaseUrl || API_BASE).replace(/\/+$/, ""),
      apiKey: String(parsed.apiKey ?? API_KEY ?? "")
    };
  } catch {
    return defaultClientConfig();
  }
}

export function saveClientConfig(config: ClientConfig) {
  window.localStorage.setItem(
    CONFIG_STORAGE_KEY,
    JSON.stringify({
      apiBaseUrl: config.apiBaseUrl.replace(/\/+$/, "") || API_BASE,
      apiKey: config.apiKey
    })
  );
  window.dispatchEvent(new Event("deltaeval:client-config"));
}

export function resetClientConfig() {
  window.localStorage.removeItem(CONFIG_STORAGE_KEY);
  window.dispatchEvent(new Event("deltaeval:client-config"));
}

function mergeSignals(signal?: AbortSignal | null) {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(new Error("Request timed out.")), REQUEST_TIMEOUT_MS);

  if (signal) {
    if (signal.aborted) {
      controller.abort(signal.reason);
    } else {
      signal.addEventListener("abort", () => controller.abort(signal.reason), { once: true });
    }
  }

  return {
    signal: controller.signal,
    cleanup: () => window.clearTimeout(timeoutId)
  };
}

function networkGuidance(config: ClientConfig) {
  const uiOrigin = typeof window !== "undefined" ? window.location.origin : "unknown UI origin";
  return `API Base URL: ${config.apiBaseUrl}. UI origin: ${uiOrigin}. The API may be stopped, the API Base URL may be wrong, or CORS may not allow this UI origin.`;
}

async function parsePayload(response: Response) {
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    return null;
  }
  return (await response.json()) as unknown;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const merged = mergeSignals(init?.signal);
  let response: Response;
  const config = getClientConfig();
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, {
      ...init,
      signal: merged.signal,
      headers: {
        Accept: "application/json",
        ...(config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : {}),
        ...(init?.headers ?? {})
      }
    });
  } catch (error) {
    merged.cleanup();
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiError("Request was aborted.", 499, "aborted");
    }
    const message = error instanceof Error ? error.message : "Network request failed.";
    throw new ApiError(
      `${message}. ${networkGuidance(config)}`,
      0,
      "network_error"
    );
  }
  merged.cleanup();
  const payload = await parsePayload(response);
  if (!response.ok) {
    const detail = payload as { detail?: ApiErrorPayload } | null;
    const serverMessage = detail?.detail?.message ?? `Request failed: ${response.status}`;
    const guidance =
      response.status === 401
        ? " Set an API key in Settings. Viewer can read; runner can execute; admin can override."
        : response.status === 403
          ? " Your key is not authorized for this action. Viewer is read-only; runner can execute jobs/runs; admin is required for overrides."
          : "";
    throw new ApiError(
      `${serverMessage}${guidance}`,
      response.status,
      detail?.detail?.code ?? "request_failed"
    );
  }
  if (payload === null) {
    throw new ApiError("Expected a JSON response from the API.", response.status, "invalid_response");
  }
  return payload as T;
}

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  return requestJson<T>(path, { method: "GET", signal });
}

async function mutate<T>(path: string, method: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return requestJson<T>(path, {
    method,
    signal,
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  });
}

export const api = {
  health: (signal?: AbortSignal) => request<{ status: string }>("/health", signal),
  ready: (signal?: AbortSignal) => request<{ status: string }>("/ready", signal),
  demoStatus: (signal?: AbortSignal) => request<DemoStatus>("/demo/status", signal),
  llmJudgeStatus: (signal?: AbortSignal) => request<LLMJudgeStatus>("/llm-judge/status", signal),
  seedDemo: (signal?: AbortSignal) => mutate<DemoSeedResult>("/demo/seed", "POST", {}, signal),
  listRuntimePresets: (signal?: AbortSignal) => request<RuntimePresetSummary[]>("/runtime-presets", signal),
  listEvaluators: (signal?: AbortSignal) => request<EvaluatorSummary[]>("/evaluators", signal),
  listRuns: (query?: URLSearchParams, signal?: AbortSignal) => request<RunSummary[]>(`/runs${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listV1Runs: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<RunSummary>>(`/v1/runs${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  getRun: (runId: string, signal?: AbortSignal) => request<RunDetail>(`/v1/runs/${segment(runId)}`, signal),
  getRunTraces: (runId: string, signal?: AbortSignal) => request<TraceTreeResponse>(`/v1/runs/${segment(runId)}/traces`, signal),
  getRunScorecard: (runId: string, signal?: AbortSignal) => request<RunDetail["scorecard"]>(`/runs/${segment(runId)}/scorecard`, signal),
  listRunRetrievalHits: (runId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<Record<string, unknown>>>(`/v1/runs/${segment(runId)}/retrieval-hits${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listRunToolCalls: (runId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<Record<string, unknown>>>(`/v1/runs/${segment(runId)}/tool-calls${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listRunUsage: (runId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<Record<string, unknown>>>(`/v1/runs/${segment(runId)}/usage${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listRunJudgeDecisions: (runId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<Record<string, unknown>>>(`/v1/runs/${segment(runId)}/judge-decisions${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listRunFailures: (runId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<FailureMode>>(`/v1/runs/${segment(runId)}/failures${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listRagGoldCandidates: (runId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<RagGoldCandidate>>(`/v1/runs/${segment(runId)}/rag-gold-candidates${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listComparisons: (signal?: AbortSignal) => request<ComparisonReport[]>("/comparisons", signal),
  listV1Comparisons: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<ComparisonReport>>(`/v1/comparisons${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  getComparison: (comparisonId: string, signal?: AbortSignal) => request<ComparisonReport>(`/comparisons/${segment(comparisonId)}`, signal),
  getV1Comparison: (comparisonId: string, signal?: AbortSignal) => request<ComparisonReport>(`/v1/comparisons/${segment(comparisonId)}`, signal),
  listComparisonDeltas: (comparisonId: string, query?: URLSearchParams, signal?: AbortSignal) =>
    request<PaginatedResponse<ComparisonReport["deltas"][number]>>(`/v1/comparisons/${segment(comparisonId)}/deltas${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listDatasets: (signal?: AbortSignal) => request<DatasetListItem[]>("/datasets", signal),
  listV1Datasets: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<DatasetListItem>>(`/v1/datasets${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  getDataset: (name: string, signal?: AbortSignal) => request<DatasetDetail>(`/datasets/${segment(name)}`, signal),
  getV1Dataset: (name: string, signal?: AbortSignal) => request<DatasetDetail>(`/v1/datasets/${segment(name)}`, signal),
  listFailures: (signal?: AbortSignal) => request<FailureCluster[]>("/failures", signal),
  listV1Failures: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<FailureCluster>>(`/v1/failures${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listReleaseGates: (runId: string, signal?: AbortSignal) => request<ReleaseGateEvaluation[]>(`/release-gates/${segment(runId)}`, signal),
  listReleaseControl: (signal?: AbortSignal) => request<ReleaseControlRow[]>("/release-control", signal),
  listV1ReleaseControl: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<ReleaseControlRow>>(`/v1/release-control${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  listReleaseDecisions: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<ReleaseDecision>>(`/v1/release-decisions${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  createReleaseDecision: (payload: ReleaseDecisionPayload, signal?: AbortSignal) => mutate<ReleaseDecision>("/v1/release-decisions", "POST", payload, signal),
  listRunJobs: (query?: URLSearchParams, signal?: AbortSignal) => request<PaginatedResponse<RunJob>>(`/v1/run-jobs${query && query.toString() ? `?${query.toString()}` : ""}`, signal),
  enqueueRunJob: (payload: RunJobSubmissionPayload, signal?: AbortSignal) => mutate<RunJobSubmissionResult>("/run-jobs", "POST", payload, signal),
  processNextRunJob: (signal?: AbortSignal) => mutate<RunJobProcessResult>("/run-jobs/process-next", "POST", {}, signal),
  recoverStaleRunJobs: (signal?: AbortSignal) => mutate<RunJobRecoverResult>("/run-jobs/recover-stale", "POST", {}, signal),
  cancelRunJob: (jobId: string, signal?: AbortSignal) => mutate<{ job: RunJob; run: RunSummary & Record<string, unknown> }>(`/run-jobs/${segment(jobId)}/cancel`, "POST", {}, signal),
  retryRunJob: (jobId: string, signal?: AbortSignal) => mutate<{ job: RunJob; run: RunSummary & Record<string, unknown> }>(`/run-jobs/${segment(jobId)}/retry`, "POST", {}, signal),
  createDataset: (payload: DatasetCreatePayload, signal?: AbortSignal) => mutate<DatasetMutationResult>("/datasets", "POST", payload, signal),
  materializeDataset: (payload: MaterializeDatasetPayload, signal?: AbortSignal) => mutate<DatasetMutationResult>("/datasets/materialize", "POST", payload, signal),
  materializeRagGoldDataset: (payload: RagGoldDatasetPayload, signal?: AbortSignal) => mutate<DatasetDetail>("/v1/datasets/rag-gold", "POST", payload, signal),
  submitRun: (payload: RunSubmissionPayload, signal?: AbortSignal) => mutate<RunSubmissionResult>("/runs", "POST", payload, signal),
  createReplay: (payload: ReplayPayload, signal?: AbortSignal) => mutate<ReplayResult>("/replays", "POST", payload, signal),
  createComparison: (payload: ComparisonPayload, signal?: AbortSignal) => mutate<ComparisonReport>("/comparisons", "POST", payload, signal),
  submitFeedback: (payload: FeedbackPayload, signal?: AbortSignal) => mutate<FeedbackRecord>("/feedback", "POST", payload, signal)
};
