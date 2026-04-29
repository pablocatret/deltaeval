import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const fetchMock = vi.fn();

const runs = [
  {
    id: "run_candidate",
    name: "candidate-run",
    status: "completed",
    dataset_name: "support-shadow",
    summary: {},
    artifact_count: 2,
    trace_count: 1,
    failure_count: 1,
    gate_passed: false,
    global_score: 0.62
  }
];

const runDetail = {
  run: runs[0],
  traces: [],
  artifacts: [{ id: "artifact_1", name: "scorecard", kind: "scorecard" }],
  feedback: [],
  scorecard: {
    run_id: "run_candidate",
    global_score: 0.62,
    summary: { failure_count: 1, metrics: { groundedness: 0.62 } },
    failures: [{ category: "grounding_weak" }]
  }
};

const createdRunDetail = {
  ...runDetail,
  run: { ...runs[0], id: "run_new", name: "evaluation-run", gate_passed: true, global_score: 0.81 },
  scorecard: {
    run_id: "run_new",
    global_score: 0.81,
    summary: { failure_count: 0, metrics: { groundedness: 0.81 } },
    failures: []
  }
};

const traceTree = {
  run_id: "run_candidate",
  spans: [
    {
      id: "span_root",
      name: "root run",
      kind: "run",
      status: "completed",
      input_payload: { question: "What is DeltaEval?" },
      output_payload: { answer: "A self-hosted evaluation platform." },
      events: [],
      tool_calls: [],
      retrieval_hits: [],
      cost: 0.1,
      tokens: 120,
      children: [
        {
          id: "span_retrieval",
          name: "retrieval step",
          kind: "retrieval",
          status: "completed",
          input_payload: {},
          output_payload: {},
          events: [],
          tool_calls: [],
          retrieval_hits: [{ id: "doc-1" }],
          cost: 0.03,
          tokens: 20,
          children: []
        }
      ]
    }
  ]
};

const datasets = [
  {
    id: "dataset_1",
    name: "support-shadow",
    dataset_kind: "production_derived",
    version_label: "shadow-v1",
    example_count: 2,
    parent_dataset_id: "dataset_0"
  }
];

const datasetDetail = {
  dataset: { id: "dataset_1", name: "support-shadow" },
  stats: {
    example_count: 2,
    splits: { shadow: 2 },
    dataset_kind: "production_derived",
    version_label: "shadow-v1"
  }
};

const createdDatasetDetail = {
  dataset: { id: "dataset_new", name: "evaluation-dataset" },
  stats: {
    example_count: 1,
    splits: { train: 1 },
    dataset_kind: "source",
    version_label: "v1"
  }
};

const comparisons = [
  {
    id: "cmp_1",
    baseline_run_id: "run_baseline",
    candidate_run_id: "run_candidate",
    deltas: [{ metric_name: "groundedness", baseline_score: 0.8, candidate_score: 0.62, delta: -0.18, regression: true }],
    summary: { regression_count: 1, improvement_count: 0 }
  }
];

const failures = [
  {
    category: "grounding_weak",
    count: 1,
    run_ids: ["run_candidate"],
    metrics: ["groundedness"],
    example_ids: ["example_1"]
  }
];

const releaseControl = [
  {
    run_id: "run_candidate",
    run_name: "candidate-run",
    dataset_name: "support-shadow",
    gate_passed: false,
    gate_status: "blocked",
    global_score: 0.62,
    failure_count: 1,
    gates: [{ gate_id: "gate_1", metric_name: "groundedness", score: 0.62, passed: false, severity: "high" }],
    latest_decision: null
  }
];

const runJobs = [
  {
    id: "job_1",
    run_id: "run_candidate",
    run_spec_name: "candidate-run",
    runtime_name: "local-static",
    evaluator_names: ["groundedness"],
    actor: "system",
    status: "queued",
    attempts: 0,
    max_attempts: 2,
    lease_expires_at: null,
    last_error: null
  }
];

const runFailures = [
  {
    id: "failure_1",
    name: "groundedness_failures",
    description: "Answer was weakly grounded.",
    severity: "high",
    example_ids: ["example_1"],
    span_ids: ["span_root"],
    evidence: [{ chunk_id: "doc-1" }],
    probable_cause: "Answer was unsupported.",
    recommended_action: "Inspect citation coverage.",
    metric_name: "groundedness",
    category: "grounding"
  }
];

const ragGoldCandidates = [
  {
    run_id: "run_candidate",
    example_id: "example_1",
    span_id: "span_root",
    candidate_id: "example_1:doc-1:c1",
    selected: true,
    selection_reason: "attributed",
    supporting_terms: ["deltaeval", "grounding"],
    hit: {
      document_id: "doc-1",
      chunk_id: "c1",
      text: "DeltaEval grounding evidence.",
      score: 0.91,
      rank: 1,
      attributed: true
    },
    feedback: []
  }
];

const retrievalHits = [
  { id: "hit_1", document_id: "doc-1", chunk_id: "c1", rank: 1, score: 0.91, span_id: "span_retrieval" }
];

const toolCalls = [
  { id: "tool_1", tool_name: "retrieve_docs", success: true, latency_ms: 42, span_id: "span_root" }
];

const usageRows = [
  { span_id: "span_root", kind: "run", tokens: 120, cost: 0.1 }
];

const judgeDecisions = [
  { id: "judge_1", judge_name: "grounding_judge", verdict: "fail", score: 0.42 }
];

function page<T>(items: T[]) {
  return {
    items,
    page: { limit: 50, offset: 0, total: items.length, next_offset: null }
  };
}

function jsonResponse(payload: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } }));
}

describe("App", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.endsWith("/ready")) {
        return jsonResponse({ status: "ready" });
      }
      if (url.endsWith("/demo/status")) {
        return jsonResponse({
          status: "ok",
          auth_enabled: false,
          auth_mode: "disabled",
          bootstrap_mutations_enabled: true,
          demo_mutations_enabled: true,
          demo_seed_configured: true,
          cors_origins: ["http://localhost:5173"],
          llm_judge: {
            status: "ok",
            enabled: true,
            configured: true,
            model: "judge-model",
            base_url_host: "judge.example.com",
            private_network_allowed: false,
            prompt_version: "v1"
          }
        });
      }
      if (url.endsWith("/llm-judge/status")) {
        return jsonResponse({
          status: "ok",
          enabled: true,
          configured: true,
          model: "judge-model",
          base_url_host: "judge.example.com",
          private_network_allowed: false,
          prompt_version: "v1"
        });
      }
      if (method === "POST" && url.endsWith("/demo/seed")) {
        return jsonResponse({
          seeded: true,
          summary: {
            dataset: "support-shadow",
            baseline_run_id: "run_baseline",
            candidate_run_id: "run_candidate",
            comparison_id: "cmp_1",
            release_decision_id: "decision_1",
            run_job_id: "job_1"
          }
        });
      }
      if (method === "POST" && url.endsWith("/datasets")) {
        return jsonResponse({
          id: "dataset_new",
          name: "evaluation-dataset",
          dataset_kind: "source",
          version_label: "v1"
        });
      }
      if (method === "POST" && url.endsWith("/runs")) {
        return jsonResponse({
          run: { ...runs[0], id: "run_new", name: "evaluation-run", gate_passed: true, global_score: 0.81 },
          scorecard: { run_id: "run_new", global_score: 0.81, summary: { failure_count: 0 } },
          gate_report: {}
        });
      }
      if (method === "POST" && url.endsWith("/replays")) {
        return jsonResponse({
          run: { ...runs[0], id: "run_replay", name: "candidate-run" },
          scorecard: { run_id: "run_replay", global_score: 0.77, summary: { failure_count: 0 } },
          comparison: comparisons[0],
          gate_report: {}
        });
      }
      if (method === "POST" && url.endsWith("/comparisons")) {
        return jsonResponse(comparisons[0]);
      }
      if (method === "POST" && url.endsWith("/feedback")) {
        return jsonResponse({
          id: "feedback_1",
          run_id: "run_candidate",
          label: "reviewer_note",
          notes: "Needs grounding review",
          severity: "medium",
          tags: []
        });
      }
      if (method === "POST" && url.endsWith("/run-jobs")) {
        return jsonResponse({ job: runJobs[0], run: runs[0], idempotent: false });
      }
      if (method === "POST" && url.endsWith("/run-jobs/process-next")) {
        return jsonResponse({ processed: true, job: { ...runJobs[0], status: "completed", attempts: 1 }, run: runs[0], scorecard: null, gate_report: {}, error: null });
      }
      if (method === "POST" && url.endsWith("/run-jobs/recover-stale")) {
        return jsonResponse({ recovered: 0, jobs: [] });
      }
      if (method === "POST" && url.includes("/run-jobs/job_1/cancel")) {
        return jsonResponse({ job: { ...runJobs[0], status: "cancelled" }, run: runs[0] });
      }
      if (method === "POST" && url.endsWith("/v1/release-decisions")) {
        return jsonResponse({
          id: "decision_1",
          run_id: "run_candidate",
          decision: "approved",
          policy_version: "v1",
          reviewer: "system",
          notes: "Ready.",
          override_reason: "",
          gate_passed: false,
          gate_report: { passed: false }
        });
      }
      if (method === "POST" && url.endsWith("/v1/datasets/rag-gold")) {
        return jsonResponse({
          dataset: {
            id: "dataset_gold",
            name: "run_candidate_rag_gold",
            dataset_kind: "gold",
            examples: [{ labels: { gold_chunks: [{ chunk_id: "c1" }] } }]
          },
          stats: { example_count: 1, splits: { train: 1 }, dataset_kind: "gold", version_label: "rag-gold-test" }
        });
      }
      if (url.endsWith("/runtime-presets")) {
        return jsonResponse([{ name: "local-static", capability_type: "runtime_preset", mode: "static", label: "Local Static", description: "" }]);
      }
      if (url.endsWith("/evaluators")) {
        return jsonResponse([{ name: "groundedness", capability_type: "evaluator", label: "Groundedness", description: "" }]);
      }
      if (url.includes("/runs/run_candidate/traces")) {
        return jsonResponse(traceTree);
      }
      if (url.includes("/runs/run_new/traces")) {
        return jsonResponse({ ...traceTree, run_id: "run_new" });
      }
      if (url.includes("/v1/runs/run_candidate/failures")) {
        return jsonResponse(page(runFailures));
      }
      if (url.includes("/v1/runs/run_candidate/rag-gold-candidates")) {
        return jsonResponse(page(ragGoldCandidates));
      }
      if (url.includes("/v1/runs/run_candidate/retrieval-hits")) {
        return jsonResponse(page(retrievalHits));
      }
      if (url.includes("/v1/runs/run_candidate/tool-calls")) {
        return jsonResponse(page(toolCalls));
      }
      if (url.includes("/v1/runs/run_candidate/usage")) {
        return jsonResponse(page(usageRows));
      }
      if (url.includes("/v1/runs/run_candidate/judge-decisions")) {
        return jsonResponse(page(judgeDecisions));
      }
      if (url.includes("/v1/runs/run_candidate") && !url.includes("/traces")) {
        return jsonResponse(runDetail);
      }
      if (url.includes("/v1/runs/run_new") && !url.includes("/traces")) {
        return jsonResponse(createdRunDetail);
      }
      if (url.includes("/v1/runs")) {
        return jsonResponse(page(runs));
      }
      if (url.includes("/v1/run-jobs")) {
        return jsonResponse(page(runJobs));
      }
      if (url.includes("/v1/release-control")) {
        return jsonResponse(page(releaseControl));
      }
      if (url.includes("/v1/release-decisions")) {
        return jsonResponse(page([]));
      }
      if (url.includes("/v1/datasets/evaluation-dataset")) {
        return jsonResponse(createdDatasetDetail);
      }
      if (url.includes("/v1/datasets/support-shadow")) {
        return jsonResponse(datasetDetail);
      }
      if (url.includes("/v1/datasets")) {
        return jsonResponse(page(datasets));
      }
      if (url.includes("/v1/comparisons/cmp_1")) {
        if (url.includes("/deltas")) {
          return jsonResponse(page(comparisons[0].deltas));
        }
        return jsonResponse(comparisons[0]);
      }
      if (url.includes("/v1/comparisons")) {
        return jsonResponse(page(comparisons));
      }
      if (url.includes("/v1/failures")) {
        return jsonResponse(page(failures));
      }
      if (url.includes("/runs/run_candidate") && !url.includes("/traces") && !url.includes("/scorecard")) {
        return jsonResponse(runDetail);
      }
      if (url.includes("/runs/run_new") && !url.includes("/traces") && !url.includes("/scorecard")) {
        return jsonResponse(createdRunDetail);
      }
      if (url.includes("/runs")) {
        return jsonResponse(runs);
      }
      if (url.includes("/datasets/evaluation-dataset")) {
        return jsonResponse(createdDatasetDetail);
      }
      if (url.includes("/comparisons/cmp_1")) {
        return jsonResponse(comparisons[0]);
      }
      if (url.endsWith("/comparisons")) {
        return jsonResponse(comparisons);
      }
      if (url.includes("/datasets/support-shadow")) {
        return jsonResponse(datasetDetail);
      }
      if (url.endsWith("/datasets")) {
        return jsonResponse(datasets);
      }
      if (url.endsWith("/failures")) {
        return jsonResponse(failures);
      }
      if (url.includes("/release-control")) {
        return jsonResponse(releaseControl);
      }
      if (url.includes("/release-gates/")) {
        return jsonResponse(releaseControl[0].gates);
      }
      return jsonResponse({});
    });
  });

  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  it("renders the evaluation console shell and default runs route", async () => {
    render(
      <MemoryRouter initialEntries={["/runs"]}>
        <App />
      </MemoryRouter>
    );

    expect(screen.getByText("Evaluation Console")).toBeInTheDocument();
    expect(screen.getByAltText("DeltaEval logo")).toBeInTheDocument();
    expect(screen.getByText("MODE self-hosted")).toBeInTheDocument();
    expect(screen.getByLabelText("System context")).toHaveTextContent("AUTH open/local");
    expect(screen.getByRole("button", { name: "Open page tour" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Runs" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Run Jobs" })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Run History")).toBeInTheDocument();
      expect(screen.getByText("candidate-run")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Start Run" })).toBeInTheDocument();
    });
    expect(screen.getByText("Scorecard metric name. Suggestions follow the selected evaluators.")).toBeInTheDocument();
    expect(screen.getAllByText("Select one or more").length).toBeGreaterThan(0);
  });

  it("opens and advances the guided page tour", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/runs"]}>
        <App />
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: "Open page tour" }));

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Evaluation console")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Move by workflow")).toBeInTheDocument();

    await user.keyboard("{ArrowRight}");
    expect(screen.getByText("Read the page contract first")).toBeInTheDocument();

    await user.keyboard("{ArrowLeft}");
    expect(screen.getByText("Move by workflow")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Submit a synchronous run")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Dataset defines the evaluation population")).toBeInTheDocument();
    expect(screen.getByText("Changing it changes which examples are scored.")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Mock Examples" }));
    expect(screen.getByText("Page Guide")).toBeInTheDocument();
    expect(screen.getByText("Evaluate a candidate RAG pipeline")).toBeInTheDocument();
    expect(screen.getAllByText("candidate-rag-v2").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Fill submit form" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(screen.getByDisplayValue("candidate-rag-grounding-check")).toBeInTheDocument();
    expect(screen.getByDisplayValue("support_rag_answering")).toBeInTheDocument();
  });

  it("explains API authorization failures with role guidance", async () => {
    fetchMock.mockImplementation(() =>
      jsonResponse(
        { detail: { code: "forbidden", message: "Actor is not authorized for this action." } },
        403
      )
    );
    render(
      <MemoryRouter initialEntries={["/runs"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getAllByText(/viewer is read-only/i).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/admin is required for overrides/i).length).toBeGreaterThan(0);
    });
  });

  it("submits a dataset from the datasets route and shows detail from the route binding", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/datasets/support-shadow"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getAllByText("support-shadow").length).toBeGreaterThan(0);
    });

    expect(screen.getAllByText("production_derived").length).toBeGreaterThan(0);
    const nameInput = screen.getAllByLabelText("Name")[0];
    await user.clear(nameInput);
    await user.type(nameInput, "evaluation-dataset");
    await user.click(screen.getByRole("button", { name: "Create Dataset" }));

    await waitFor(() => {
      expect(screen.getAllByText("evaluation-dataset")[0]).toBeInTheDocument();
    });
  });

  it("shows inline validation instead of crashing on invalid dataset json", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/datasets"]}>
        <App />
      </MemoryRouter>
    );

    await user.type(screen.getAllByLabelText("Name")[0], "broken-dataset");
    const inputJson = screen.getByLabelText("Example Input JSON");
    fireEvent.change(inputJson, { target: { value: "{invalid" } });
    await user.click(screen.getByRole("button", { name: "Create Dataset" }));

    await waitFor(() => {
      expect(screen.getByText("JSON validation failed")).toBeInTheDocument();
    });
  });

  it("submits a run and exposes operational actions from the run history", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/runs"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("candidate-run")).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText("Dataset"), "support-shadow");
    await user.selectOptions(screen.getAllByLabelText("Runtime")[0], "local-static");
    await user.click(screen.getAllByRole("checkbox", { name: /Groundedness/ })[0]);
    await user.click(screen.getByRole("button", { name: "Start Run" }));

    await waitFor(() => {
      expect(screen.getByText("evaluation-run")).toBeInTheDocument();
    });
  });

  it("renders trace detail, switches inspector selection, and submits feedback", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/runs/run_candidate"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("root run")).toBeInTheDocument();
    });

    expect(screen.getByText("Dataset support-shadow / status completed / scorecard, spans, evidence, and release actions.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /retrieval step/i }));
    await waitFor(() => {
      expect(screen.getByText("retrieval / retrieval step")).toBeInTheDocument();
    });

    await user.type(screen.getByLabelText("Notes"), "Needs grounding review");
    await user.click(screen.getByRole("button", { name: "Attach Feedback" }));

    await waitFor(() => {
      expect(screen.getByText("Feedback attached")).toBeInTheDocument();
    });

    expect(screen.getByText("Failure Actions")).toBeInTheDocument();
    expect(screen.getByText("Queryable Evidence")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Run workflow actions" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Evidence tables" })).toBeInTheDocument();
    expect(screen.getByText("Diagnosis Summary")).toBeInTheDocument();
    expect(screen.getByText("Suggested next action")).toBeInTheDocument();
    expect(screen.getAllByText("Retrieval Hits").length).toBeGreaterThan(0);
    expect(screen.getByText("retrieve_docs")).toBeInTheDocument();
    expect(screen.getByText("grounding_judge")).toBeInTheDocument();
    expect(screen.getAllByText("Inspect citation coverage.").length).toBeGreaterThan(0);
    expect(screen.getByText("RAG Gold Curation")).toBeInTheDocument();
    expect(screen.getByText("DeltaEval grounding evidence.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Create RAG Gold Dataset" }));
    await waitFor(() => {
      expect(screen.getByText("Gold dataset created")).toBeInTheDocument();
    });
  });

  it("focuses comparison detail from deep-link routing", async () => {
    render(
      <MemoryRouter initialEntries={["/comparisons/cmp_1"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Report cmp_1")).toBeInTheDocument();
      expect(screen.getByText("groundedness")).toBeInTheDocument();
    });
  });

  it("saves local API configuration and checks readiness", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <App />
      </MemoryRouter>
    );

    await user.clear(screen.getByLabelText("API Base URL"));
    await user.type(screen.getByLabelText("API Base URL"), "http://localhost:8000");
    await user.type(screen.getByLabelText("API Key"), "local-viewer");
    await user.click(screen.getByRole("button", { name: "Save and Check" }));

    await waitFor(() => {
      expect(screen.getByText("Connection ready")).toBeInTheDocument();
      expect(window.localStorage.getItem("deltaeval.controlRoom.config")).toContain("local-viewer");
    });
    expect(screen.getByText("Start Here")).toBeInTheDocument();
    expect(screen.getByText("Demo seed")).toBeInTheDocument();
    expect(screen.getByText("LLM Judge")).toBeInTheDocument();
    expect(screen.getByText("Model judge-model is configured.")).toBeInTheDocument();
    expect(screen.getByText("First-use Checklist")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Demo data present")).toBeInTheDocument();
    });
    expect(screen.getAllByText("make seed-demo").length).toBeGreaterThan(0);
  });

  it("seeds the demo from settings and exposes the product walkthrough", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <App />
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: "Use Local Demo Defaults" }));
    expect(window.localStorage.getItem("deltaeval.controlRoom.config")).toContain("apiBaseUrl");

    await user.click(screen.getByRole("button", { name: "Seed Demo From UI" }));
    await waitFor(() => {
      expect(screen.getByText("Demo ready")).toBeInTheDocument();
      expect(screen.getByText("Product Walkthrough")).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: "1. Inspect candidate run evidence" })).toHaveAttribute("href", "/runs/run_candidate");
    expect(screen.getByRole("link", { name: "2. Review comparison deltas" })).toHaveAttribute("href", "/comparisons/cmp_1");
  });

  it("renders failure and release-control routes with linked operational affordances", async () => {
    render(
      <MemoryRouter initialEntries={["/release-control?run_id=run_candidate"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Run run_candidate")).toBeInTheDocument();
      expect(screen.getAllByRole("link", { name: "Compare" }).length).toBeGreaterThan(0);
    });
    expect(screen.getByText("Open candidate comparison")).toBeInTheDocument();
  });

  it("renders run jobs and can process the next job", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/run-jobs"]}>
        <App />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Job Queue")).toBeInTheDocument();
      expect(screen.getByText("candidate-run")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "Process Next" }));
    await waitFor(() => {
      expect(screen.getByText("Worker step complete")).toBeInTheDocument();
    });
    expect(screen.getByText("Prevents duplicate queued jobs when CI or an operator retries the same submit.")).toBeInTheDocument();
  });
});
