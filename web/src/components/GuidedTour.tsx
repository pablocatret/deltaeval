import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, RefObject } from "react";
import { useLocation } from "react-router-dom";
import { applyMockExample, type MockExampleAction } from "../lib/mockExamples";

type TourStep = {
  selector: string;
  fallbackSelector?: string;
  eyebrow: string;
  title: string;
  body: string;
  bullets?: string[];
};

type Spotlight = {
  top: number;
  left: number;
  width: number;
  height: number;
  placement: TourPlacement;
};

type SpotlightState = {
  index: number;
  spotlight: Spotlight;
};

type TourPlacement = "top" | "bottom" | "left" | "right";

type PositionedPanel = {
  style: CSSProperties;
  placement: TourPlacement;
};

type HelpMode = "tour" | "examples";

type MockExample = {
  title: string;
  intent: string;
  fields: Array<[string, string]>;
  result: string;
  command?: string;
  apply?: {
    action: MockExampleAction;
    label: string;
  };
};

const COMMON_STEPS: TourStep[] = [
  {
    selector: "[data-tour='brand']",
    eyebrow: "Orientation",
    title: "Evaluation console",
    body: "Use this view to move between runs, trace evidence, comparisons, datasets, failures, jobs, and release review."
  },
  {
    selector: "[data-tour='nav']",
    eyebrow: "Navigation",
    title: "Move by workflow",
    body: "The navigation follows the evaluation lifecycle: execute runs, inspect evidence, compare candidates, curate datasets, and decide releases."
  },
  {
    selector: "[data-tour='page-header']",
    eyebrow: "Current view",
    title: "Read the page contract first",
    body: "Start with the page goal, live counters, filters, and shortcuts before reviewing detailed rows."
  }
];

const ROUTE_STEPS: Array<{ match: (pathname: string) => boolean; steps: TourStep[] }> = [
  {
    match: (pathname) => pathname === "/runs",
    steps: [
      {
        selector: "[data-tour='run-submit']",
        eyebrow: "Execute",
        title: "Submit a synchronous run",
        body: "Use this when you want immediate feedback from a registered runtime, dataset, and evaluator set.",
        bullets: [
          "Runs execute now and return a completed scorecard before the page moves on.",
          "Use jobs instead when you need retries, leases, cancellation requests, or worker processing."
        ]
      },
      {
        selector: "[data-tour='run-dataset']",
        eyebrow: "Field",
        title: "Dataset defines the evaluation population",
        body: "This value must match a dataset in the registry. The engine reads its examples and records the dataset name on the run for filtering, lineage, and comparisons.",
        bullets: [
          "Changing it changes which examples are scored.",
          "Use versioned dataset names or labels when you need reproducible release evidence."
        ]
      },
      {
        selector: "[data-tour='run-runtime']",
        eyebrow: "Field",
        title: "Runtime is the system under test",
        body: "The runtime preset is the registered callable that produces predictions and traces. It is where model, pipeline, prompt, or agent behavior enters the evaluation.",
        bullets: [
          "A candidate runtime should be compared against a stable baseline runtime.",
          "Trace quality depends on what this runtime emits."
        ]
      },
      {
        selector: "[data-tour='run-task']",
        eyebrow: "Contract",
        title: "Task and keys define IO shape",
        body: "Task name, input keys, and output keys tell evaluators how to read each example and prediction payload.",
        bullets: [
          "Input keys must exist in dataset example input JSON.",
          "Output keys should match the runtime prediction shape."
        ]
      },
      {
        selector: "[data-tour='run-evaluators']",
        eyebrow: "Field",
        title: "Evaluators create metric evidence",
        body: "Selected evaluators run against every example and produce metric results, failure modes, and scorecard aggregates.",
        bullets: [
          "Use multiple evaluators when you need answer quality plus RAG or agent trajectory evidence.",
          "No evaluator means the run can execute but gives little product signal."
        ]
      },
      {
        selector: "[data-tour='run-thresholds']",
        eyebrow: "Gate",
        title: "Thresholds mark metric pass or fail",
        body: "Threshold metric and minimum are written into the run spec. They affect scorecard evaluation but do not by themselves create a release decision.",
        bullets: [
          "Metric names must match evaluator output, for example global_score.",
          "Use conservative thresholds for regressions; use release gates for promotion policy."
        ]
      },
      {
        selector: "[data-tour='run-release-gates']",
        eyebrow: "Release",
        title: "Release gates become review evidence",
        body: "Release metric and minimum produce gate results that appear in Release Review for approval, block, or override workflows.",
        bullets: [
          "A failed gate blocks release review until a reviewer records approval or an override-capable actor records an override.",
          "Keep gate definitions stable across baseline and candidate runs."
        ]
      },
      {
        selector: "[data-tour='run-replay']",
        eyebrow: "Replay",
        title: "Compare against a baseline",
        body: "Prefill a baseline run, execute a replay, and persist the comparison for regression review.",
        bullets: [
          "Baseline Run is the historical reference run.",
          "Run Spec identifies the stored spec to replay against the selected runtime and evaluators."
        ]
      },
      {
        selector: "[data-tour='run-history']",
        eyebrow: "Inspect",
        title: "Run history is the entry point",
        body: "Open a run to review scorecards, spans, queryable evidence, failures, feedback, and release actions.",
        bullets: [
          "Score is the aggregated scorecard result.",
          "Gate shows release policy status; failures shows actionable taxonomy rows."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname.startsWith("/runs/"),
    steps: [
      {
        selector: "[data-tour='run-summary']",
        eyebrow: "Trace",
        title: "Start with the span tree",
        body: "Select spans to inspect payloads, retrieval hits, tool calls, events, tokens, and cost in context.",
        bullets: [
          "The tree keeps agent and RAG behavior as trajectory evidence, not a single opaque answer.",
          "The inspector shows the raw payloads behind each selected span."
        ]
      },
      {
        selector: "[data-tour='run-evidence']",
        eyebrow: "Evidence",
        title: "Use read-model evidence",
        body: "These tables expose retrieval, tools, usage, and judge decisions without forcing you through raw JSON first.",
        bullets: [
          "Retrieval hits support coverage, ranking, attribution, and groundedness review.",
          "Tool calls and usage expose latency, cost, success, and agent path behavior."
        ]
      },
      {
        selector: "[data-tour='run-feedback']",
        eyebrow: "Review",
        title: "Attach human judgment",
        body: "Persist analyst notes on the active run or span so product feedback remains connected to evidence.",
        bullets: [
          "Label is the review type; severity is how urgently the issue should affect triage.",
          "Notes are stored with the active span when one is selected."
        ]
      },
      {
        selector: "[data-tour='run-rag-gold']",
        eyebrow: "Curation",
        title: "Promote RAG evidence",
        body: "Turn attributed retrieval hits into a reusable gold dataset for future ranking and grounding evaluation.",
        bullets: [
          "Attributed-only keeps examples where retrieval evidence can be linked to output.",
          "Minimum score filters weak retrieval hits before creating the derived dataset."
        ]
      },
      {
        selector: "[data-tour='run-failures']",
        eyebrow: "Action",
        title: "Failures include next steps",
        body: "Failure rows include severity, source metric, evidence, probable cause, and recommended action.",
        bullets: [
          "Category groups the product failure mode.",
          "Metric source tells you which evaluator produced the signal."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname === "/run-jobs",
    steps: [
      {
        selector: "[data-tour='job-enqueue']",
        eyebrow: "Queue",
        title: "Create durable run jobs",
        body: "Jobs are persisted before execution, so self-hosted workers can retry, recover, and process explicitly.",
        bullets: [
          "The form mirrors run submission, but creates a queued run instead of executing immediately.",
          "Use this path for longer evaluations or beta self-hosted operation."
        ]
      },
      {
        selector: "[data-tour='job-idempotency']",
        eyebrow: "Field",
        title: "Idempotency prevents duplicate jobs",
        body: "When a client retries the same request with the same key, the API returns the existing job instead of creating another run.",
        bullets: [
          "Use a deterministic key from your pipeline or CI job.",
          "Leave empty only for manual one-off jobs."
        ]
      },
      {
        selector: "[data-tour='job-attempts']",
        eyebrow: "Reliability",
        title: "Max attempts controls retry budget",
        body: "Failed or timed-out jobs are retried while attempts stay below this limit. When exhausted, the run is marked failed.",
        bullets: [
          "Use low values for deterministic failures.",
          "Use higher values only when runtime dependencies are flaky."
        ]
      },
      {
        selector: "[data-tour='job-timeout']",
        eyebrow: "Reliability",
        title: "Timeout bounds worker execution",
        body: "Timeout seconds defines when a claimed job should stop being trusted as healthy and become eligible for failure or recovery logic.",
        bullets: [
          "Set it above expected run duration plus a small buffer.",
          "Too high delays stale recovery; too low creates noisy retries."
        ]
      },
      {
        selector: "[data-tour='worker-controls']",
        eyebrow: "Worker",
        title: "Operate the local worker",
        body: "Process one job or recover stale leases during local and beta self-hosted operation.",
        bullets: [
          "Process Next claims the oldest queued job and executes it once.",
          "Recover Stale scans running jobs whose lease expired after a crash or restart."
        ]
      },
      {
        selector: "[data-tour='job-queue']",
        eyebrow: "Reliability",
        title: "Audit queue state",
        body: "Track attempts, leases, status, errors, and retry or cancel actions from one dense queue view.",
        bullets: [
          "Attempts shows how much retry budget is already consumed.",
          "Lease shows whether a worker currently owns the job."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname.startsWith("/comparisons"),
    steps: [
      {
        selector: "[data-tour='comparison-create']",
        eyebrow: "Baseline",
        title: "Create a durable comparison",
        body: "Persist baseline-versus-candidate reports so regressions can be reviewed later and linked to releases.",
        bullets: [
          "Baseline Run is the trusted reference.",
          "Candidate Run is the new model, prompt, pipeline, or agent behavior being challenged."
        ]
      },
      {
        selector: "[data-tour='comparison-baseline']",
        eyebrow: "Field",
        title: "Baseline should be stable",
        body: "Choose a completed run that represents the currently accepted behavior for the same task and dataset.",
        bullets: [
          "Mismatched datasets make deltas misleading.",
          "Use reviewer-accepted runs when possible."
        ]
      },
      {
        selector: "[data-tour='comparison-candidate']",
        eyebrow: "Field",
        title: "Candidate is what changed",
        body: "Choose the run produced by the new version. The comparison stores metric deltas and regression flags against the baseline.",
        bullets: [
          "Candidate should share evaluator set with the baseline.",
          "Open the candidate run when deltas require trace-level inspection."
        ]
      },
      {
        selector: "[data-tour='comparison-reports']",
        eyebrow: "Reports",
        title: "Review comparisons by severity",
        body: "Reports are sorted toward regression risk so you can focus on candidate changes that matter.",
        bullets: [
          "Regression count is the fastest signal for release risk.",
          "Largest delta highlights the metric with the biggest movement."
        ]
      },
      {
        selector: "[data-tour='comparison-deltas']",
        fallbackSelector: "[data-tour='comparison-reports']",
        eyebrow: "Deltas",
        title: "Inspect metric movement",
        body: "Metric deltas show what improved, what regressed, and which run should be opened next.",
        bullets: [
          "Positive or negative is judged relative to metric direction encoded by the comparison.",
          "Use links above the table to inspect baseline or candidate evidence."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname.startsWith("/datasets"),
    steps: [
      {
        selector: "[data-tour='dataset-create']",
        eyebrow: "Source",
        title: "Create source datasets",
        body: "Register versioned examples with explicit input and expected output payloads.",
        bullets: [
          "Name is the registry lookup used by runs.",
          "Version helps reviewers know which benchmark snapshot was used."
        ]
      },
      {
        selector: "[data-tour='dataset-input']",
        eyebrow: "Example",
        title: "Input JSON must match run input keys",
        body: "This payload is passed to the runtime. If a run expects input key question, the JSON must contain question.",
        bullets: [
          "Keep examples explicit; avoid hiding test inputs in code.",
          "Labels and splits stay with the example for later curation."
        ]
      },
      {
        selector: "[data-tour='dataset-expected']",
        eyebrow: "Example",
        title: "Expected output is evaluator reference",
        body: "This JSON is the reference answer or structured target used by evaluators and judges.",
        bullets: [
          "It should match output keys expected by the task.",
          "For RAG, keep enough reference content to evaluate grounding and attribution."
        ]
      },
      {
        selector: "[data-tour='dataset-materialize']",
        eyebrow: "Lineage",
        title: "Materialize production evidence",
        body: "Create derived datasets from run IDs or trace IDs and reuse production signals in evaluation.",
        bullets: [
          "Run or trace IDs define the source evidence used to build the derived dataset.",
          "Parent dataset ID preserves lineage for data derived from an existing benchmark."
        ]
      },
      {
        selector: "[data-tour='dataset-inventory']",
        eyebrow: "Registry",
        title: "Inspect dataset inventory",
        body: "Review kind, version, examples, split stats, and lineage before using a dataset in a run.",
        bullets: [
          "Kind distinguishes source data from production-derived datasets.",
          "Check split counts and version metadata before execution."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname === "/failures",
    steps: [
      {
        selector: "[data-tour='failure-clusters']",
        eyebrow: "Taxonomy",
        title: "Failures are grouped across runs",
        body: "Clusters show categories, affected runs, examples, and metrics so teams can fix patterns instead of isolated scores.",
        bullets: [
          "Category is the product failure type.",
          "Metrics show which evaluators repeatedly produced the signal."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname === "/release-control",
    steps: [
      {
        selector: "[data-tour='gate-results']",
        eyebrow: "Release",
        title: "Make release decisions from evidence",
        body: "Gate results combine score, blockers, failure counts, and reviewer decisions before a run is accepted or blocked.",
        bullets: [
          "Approval records a reviewer decision; it is not a safety, security, or compliance certification.",
          "Block records a reviewer stop; Override requires stronger permission and should explain why gates are bypassed."
        ]
      }
    ]
  },
  {
    match: (pathname) => pathname === "/settings",
    steps: [
      {
        selector: "[data-tour='api-connection']",
        eyebrow: "Connection",
        title: "Point the browser at your API",
        body: "Set the API base URL and optional key locally. This is self-hosted configuration, not a login system.",
        bullets: [
          "API Base URL should point to the FastAPI server, usually http://127.0.0.1:8000 locally.",
          "API Key is sent as X-DeltaEval-API-Key when auth is enabled."
        ]
      },
      {
        selector: "[data-tour='api-key-field']",
        eyebrow: "Security",
        title: "API key controls visible actions",
        body: "Use a viewer key for read-only review and an admin or runner key when you need to create runs, jobs, or release decisions.",
        bullets: [
          "The key stays in browser localStorage.",
          "When auth is disabled, the backend accepts local unauthenticated development traffic."
        ]
      },
      {
        selector: "[data-tour='demo-dataset']",
        eyebrow: "Onboarding",
        title: "Seed a complete walkthrough",
        body: "Use the demo seed to populate runs, traces, evidence, comparisons, jobs, and release decisions from scratch.",
        bullets: [
          "Seed data is marked as demo so it is visually separate from real evaluation data.",
          "The generated data covers every main view."
        ]
      }
    ]
  }
];

const COMMON_EXAMPLES: MockExample[] = [
  {
    title: "Seed a complete local walkthrough",
    intent: "Use this when the UI is empty and you need realistic runs, traces, evidence, comparisons, jobs, and release decisions.",
    fields: [
      ["Database", ".testdata/deltaeval_api.db"],
      ["API key", "local-viewer for read-only review, local-admin for release decisions"]
    ],
    result: "Open Runs, inspect the demo candidate run, review retrieval evidence, then open Release Review.",
    command: "make seed-demo"
  }
];

const ROUTE_EXAMPLES: Array<{ match: (pathname: string) => boolean; examples: MockExample[] }> = [
  {
    match: (pathname) => pathname === "/runs",
    examples: [
      {
        title: "Evaluate a candidate RAG pipeline",
        intent: "A team changed retrieval ranking and wants to check grounding before release.",
        fields: [
          ["Dataset", "demo_support_rag_agent"],
          ["Runtime", "candidate-rag-v2"],
          ["Evaluators", "groundedness, retrieval_quality"],
          ["Threshold Metric", "global_score"],
          ["Release Metric", "groundedness"]
        ],
        result: "A completed run appears in history. Open it to inspect evidence, failures, and release gates.",
        apply: { action: "runs.prefillRun", label: "Fill submit form" }
      },
      {
        title: "Replay a baseline before release",
        intent: "A stable baseline run should be compared against a new candidate runtime.",
        fields: [
          ["Baseline Run", "run_baseline_2026_04"],
          ["Run Spec", "support_rag_eval"],
          ["Runtime", "candidate-rag-v2"],
          ["Evaluators", "groundedness, citation_precision"]
        ],
        result: "A comparison report records metric deltas and regression flags.",
        apply: { action: "runs.prefillReplay", label: "Fill replay form" }
      }
    ]
  },
  {
    match: (pathname) => pathname.startsWith("/runs/"),
    examples: [
      {
        title: "Diagnose a grounding failure",
        intent: "A candidate is blocked and the reviewer needs to know whether retrieval or generation caused it.",
        fields: [
          ["Diagnosis", "Top failure: grounding / Worst metric: groundedness 0.62"],
          ["Retrieval Hits", "Check rank, score, document_id, chunk_id"],
          ["Tool Calls", "Verify retrieve_docs success and latency"],
          ["Feedback", "Attach a reviewer note to the selected span"]
        ],
        result: "The reviewer can decide whether to fix retrieval ranking, update citations, or block release."
      },
      {
        title: "Create a RAG gold dataset",
        intent: "Turn useful retrieval chunks from production traces into regression fixtures.",
        fields: [
          ["Gold Dataset Name", "support_rag_gold_v2"],
          ["Minimum Hit Score", "0.75"],
          ["Attributed only", "enabled"]
        ],
        result: "A derived dataset appears in Datasets and can be used by future retrieval evaluations."
      }
    ]
  },
  {
    match: (pathname) => pathname === "/run-jobs",
    examples: [
      {
        title: "Queue an evaluation from CI",
        intent: "CI may retry the same request, so the job must not duplicate runs.",
        fields: [
          ["Name", "pr-184-rag-eval"],
          ["Idempotency Key", "pr-184-commit-a1b2c3"],
          ["Max Attempts", "2"],
          ["Timeout Seconds", "900"]
        ],
        result: "Repeated submits with the same key return the same queued job.",
        apply: { action: "jobs.prefillJob", label: "Fill job form" }
      },
      {
        title: "Recover after a worker restart",
        intent: "A job was running when the local worker stopped.",
        fields: [
          ["Lease", "expired"],
          ["Action", "Recover Stale"],
          ["Next", "Process Next"]
        ],
        result: "Expired running jobs return to a retryable state or fail after exhausting attempts."
      }
    ]
  },
  {
    match: (pathname) => pathname.startsWith("/comparisons"),
    examples: [
      {
        title: "Review a candidate against baseline",
        intent: "Release review needs stable baseline-versus-candidate evidence.",
        fields: [
          ["Baseline Run", "run_prod_approved_0420"],
          ["Candidate Run", "run_candidate_0421"],
          ["Largest Delta", "groundedness -0.18"],
          ["Regressions", "1"]
        ],
        result: "Open the candidate run when a metric regresses and inspect trace evidence before release.",
        apply: { action: "comparisons.prefillCreate", label: "Fill comparison form" }
      }
    ]
  },
  {
    match: (pathname) => pathname.startsWith("/datasets"),
    examples: [
      {
        title: "Create a source QA dataset",
        intent: "A reviewer wants a stable benchmark for support-answer quality.",
        fields: [
          ["Name", "support_qa_v1"],
          ["Input JSON", "{\"question\":\"How do I reset billing?\"}"],
          ["Expected JSON", "{\"answer\":\"Use billing settings...\"}"],
          ["Version", "v1"]
        ],
        result: "The dataset becomes selectable from Runs and preserves explicit input/output provenance.",
        apply: { action: "datasets.prefillSource", label: "Fill dataset form" }
      },
      {
        title: "Materialize production traces",
        intent: "Production failures should become regression examples.",
        fields: [
          ["Name", "support_shadow_failures_v2"],
          ["Run or Trace Ids", "run_abc123, trace_xyz789"],
          ["Parent Dataset Id", "dataset_support_shadow"]
        ],
        result: "A derived dataset records lineage back to production evidence.",
        apply: { action: "datasets.prefillMaterialize", label: "Fill materialize form" }
      }
    ]
  },
  {
    match: (pathname) => pathname === "/failures",
    examples: [
      {
        title: "Triage repeated grounding failures",
        intent: "Multiple runs show the same failure category.",
        fields: [
          ["Category", "grounding"],
          ["Metrics", "groundedness, citation_precision"],
          ["Affected Runs", "candidate-rag-v2, candidate-rag-v3"]
        ],
        result: "Open an affected run, inspect retrieval evidence, then decide whether the issue is retrieval, generation, or citation policy."
      }
    ]
  },
  {
    match: (pathname) => pathname === "/release-control",
    examples: [
      {
        title: "Record approval, block, or override",
        intent: "A reviewer needs an auditable release decision.",
        fields: [
          ["Gate", "BLOCK because groundedness < 0.70"],
          ["Compare Before Release", "Open candidate comparison"],
          ["Decision", "Block unless admin override has a recorded reason"]
        ],
        result: "The latest decision is stored and appears with the run in release review."
      }
    ]
  },
  {
    match: (pathname) => pathname === "/settings",
    examples: [
      {
        title: "Connect to a local API",
        intent: "The backend is running locally and auth may be enabled.",
        fields: [
          ["API Base URL", "http://127.0.0.1:8000"],
          ["API Key", "local-viewer"],
          ["Checklist", "API reachable, datasets, runtimes, evaluators, completed runs"]
        ],
        result: "The browser stores config locally and every page uses the selected API/key.",
        apply: { action: "settings.prefillLocalApi", label: "Fill settings form" }
      }
    ]
  }
];

export function GuidedTour() {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const [mode, setMode] = useState<HelpMode>("tour");
  const [spotlightState, setSpotlightState] = useState<SpotlightState | null>(null);
  const openerRef = useRef<HTMLButtonElement | null>(null);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const wasOpenRef = useRef(false);
  const steps = useMemo(() => [...COMMON_STEPS, ...stepsForPath(location.pathname)], [location.pathname]);
  const examples = useMemo(() => [...COMMON_EXAMPLES, ...examplesForPath(location.pathname)], [location.pathname]);
  const current = steps[Math.min(index, steps.length - 1)];

  useEffect(() => {
    setOpen(false);
    setIndex(0);
  }, [location.pathname]);

  useLayoutEffect(() => {
    if (!open || !current || mode === "examples") {
      setSpotlightState(null);
      return;
    }

    let frame = 0;
    let disposed = false;

    const commitSpotlight = (nextSpotlight: Spotlight) => {
      if (disposed) {
        return;
      }
      setSpotlightState((currentState) => {
        if (currentState?.index === index && sameSpotlight(currentState.spotlight, nextSpotlight)) {
          return currentState;
        }
        return { index, spotlight: nextSpotlight };
      });
    };

    const update = (scrollTarget = false) => {
      const target = findStepTarget(current);
      if (!target) {
        commitSpotlight(centerSpotlight());
        return;
      }
      if (scrollTarget && typeof target.scrollIntoView === "function") {
        target.scrollIntoView({ block: "center", inline: "nearest", behavior: "auto" });
      }
      const rect = target.getBoundingClientRect();
      const padding = 10;
      const top = Math.max(10, rect.top - padding);
      const left = Math.max(10, rect.left - padding);
      const width = Math.min(window.innerWidth - left - 10, rect.width + padding * 2);
      const height = Math.min(window.innerHeight - top - 10, rect.height + padding * 2);
      const measured = {
        top,
        left,
        width: Math.max(width, 80),
        height: Math.max(height, 48)
      };
      commitSpotlight({
        ...measured,
        placement: choosePlacement(measured)
      });
    };

    update(true);
    const measure = () => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => update(false));
    };
    const observedTarget = findStepTarget(current);
    const observer = typeof ResizeObserver === "undefined" || !observedTarget ? null : new ResizeObserver(measure);
    if (observer && observedTarget) {
      observer.observe(observedTarget);
    }
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      disposed = true;
      window.cancelAnimationFrame(frame);
      observer?.disconnect();
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [current, index, mode, open]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
      if (event.key === "ArrowRight") {
        move(1);
      }
      if (event.key === "ArrowLeft") {
        move(-1);
      }
      if (event.key === "Tab") {
        trapFocus(event);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, steps.length]);

  useEffect(() => {
    if (open) {
      closeRef.current?.focus();
    } else if (wasOpenRef.current) {
      openerRef.current?.focus();
    }
    wasOpenRef.current = open;
  }, [open]);

  function startTour() {
    setSpotlightState(null);
    setIndex(0);
    setMode("tour");
    setOpen(true);
  }

  function move(delta: number) {
    setIndex((value) => clampStepIndex(value + delta, steps.length));
  }

  const activeSpotlight = mode === "tour" && spotlightState?.index === index ? spotlightState.spotlight : null;
  const positionedPanel = mode === "examples" ? examplesPanelPosition() : activeSpotlight ? panelPosition(activeSpotlight) : tourFallbackPanelPosition();

  return (
    <>
      <button ref={openerRef} className="tourHelpButton" type="button" aria-label="Open page tour" onClick={startTour}>
        ?
      </button>
      {open && current ? (
        <div className="tourLayer" role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-body">
          <div className={mode === "examples" ? "tourBackdrop tourBackdrop--examples" : "tourBackdrop"} onClick={() => setOpen(false)} />
          {activeSpotlight ? <div className="tourSpotlight" style={spotlightStyle(activeSpotlight)} /> : null}
          <section className={`tourCard tourCard--${positionedPanel?.placement ?? "bottom"}`} style={positionedPanel?.style}>
            <HelpTabs mode={mode} onModeChange={setMode} />
            {mode === "examples" ? (
              <MockExamples examples={examples} onClose={() => setOpen(false)} closeRef={closeRef} />
            ) : (
              <>
                <div className="tourCard__meta">
                  <span className="tourCard__eyebrow">{current.eyebrow}</span>
                  <span>{index + 1} / {steps.length}</span>
                </div>
                <h2 id="tour-title">{current.title}</h2>
                <p id="tour-body">{current.body}</p>
                {current.bullets?.length ? (
                  <ul className="tourCard__list" aria-label="Tour details">
                    {current.bullets.map((bullet) => (
                      <li key={bullet}>{bullet}</li>
                    ))}
                  </ul>
                ) : null}
                <div className="tourProgress" aria-label={`Step ${index + 1} of ${steps.length}`}>
                  {steps.map((step, stepIndex) => (
                    <button
                      key={`${step.selector}-${stepIndex}`}
                      type="button"
                      tabIndex={-1}
                      className={stepIndex === index ? "tourProgress__dot tourProgress__dot--active" : "tourProgress__dot"}
                      aria-label={`Go to tour step ${stepIndex + 1}: ${step.title}`}
                      aria-current={stepIndex === index ? "step" : undefined}
                      onClick={() => {
                        setIndex(stepIndex);
                      }}
                    />
                  ))}
                </div>
                <div className="tourActions">
                  <button ref={closeRef} className="button button--ghost" type="button" onClick={() => setOpen(false)}>
                    Close
                  </button>
                  <button className="button button--ghost" type="button" disabled={index === 0} onClick={() => move(-1)}>
                    Back
                  </button>
                  <button
                    className="button button--primary"
                    type="button"
                    onClick={() => {
                      if (index === steps.length - 1) {
                        setOpen(false);
                      } else {
                        move(1);
                      }
                    }}
                  >
                    {index === steps.length - 1 ? "Finish" : "Next"}
                  </button>
                </div>
              </>
            )}
          </section>
        </div>
      ) : null}
    </>
  );
}

function trapFocus(event: KeyboardEvent) {
  const controls = Array.from(document.querySelectorAll<HTMLElement>(".tourCard button:not(.tourProgress__dot):not(:disabled)"));
  if (!controls.length) {
    return;
  }
  const first = controls[0];
  const last = controls[controls.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function stepsForPath(pathname: string) {
  return ROUTE_STEPS.find((entry) => entry.match(pathname))?.steps ?? [];
}

function examplesForPath(pathname: string) {
  return ROUTE_EXAMPLES.find((entry) => entry.match(pathname))?.examples ?? [];
}

function HelpTabs({ mode, onModeChange }: { mode: HelpMode; onModeChange: (mode: HelpMode) => void }) {
  return (
    <div className="tourTabs" role="tablist" aria-label="Help mode">
      <button type="button" role="tab" aria-selected={mode === "tour"} className={mode === "tour" ? "tourTabs__item tourTabs__item--active" : "tourTabs__item"} onClick={() => onModeChange("tour")}>
        Tour
      </button>
      <button type="button" role="tab" aria-selected={mode === "examples"} className={mode === "examples" ? "tourTabs__item tourTabs__item--active" : "tourTabs__item"} onClick={() => onModeChange("examples")}>
        Mock Examples
      </button>
    </div>
  );
}

function MockExamples({ examples, onClose, closeRef }: { examples: MockExample[]; onClose: () => void; closeRef: RefObject<HTMLButtonElement> }) {
  return (
    <div className="mockExamples" id="tour-body">
      <div className="tourCard__meta">
        <span className="tourCard__eyebrow">Examples</span>
        <span>{examples.length} cases</span>
      </div>
      <h2 id="tour-title">Page Guide</h2>
      <p>Mock scenarios with concrete field values. Apply fills the real form only; it never submits or writes data.</p>
      <div className="mockExamples__list">
        {examples.map((example) => {
          const apply = example.apply;
          return (
            <article key={example.title} className="mockExample">
              <h3>{example.title}</h3>
              <p>{example.intent}</p>
              <dl>
                {example.fields.map(([label, value]) => (
                  <div key={`${example.title}-${label}`}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
              {example.command ? <code>{example.command}</code> : null}
              <strong>{example.result}</strong>
              {apply ? (
                <button
                  className="button button--ghost mockExample__apply"
                  type="button"
                  onClick={() => {
                    applyMockExample(apply.action);
                    onClose();
                  }}
                >
                  {apply.label}
                </button>
              ) : null}
            </article>
          );
        })}
      </div>
      <div className="tourActions">
        <button ref={closeRef} className="button button--ghost" type="button" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}

function findStepTarget(step: TourStep) {
  return document.querySelector<HTMLElement>(step.selector) ?? (step.fallbackSelector ? document.querySelector<HTMLElement>(step.fallbackSelector) : null);
}

function clampStepIndex(value: number, stepCount: number) {
  return Math.min(Math.max(value, 0), Math.max(stepCount - 1, 0));
}

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches);
}

function centerSpotlight(): Spotlight {
  return {
    top: window.innerHeight * 0.28,
    left: window.innerWidth * 0.22,
    width: window.innerWidth * 0.56,
    height: 140,
    placement: "bottom"
  };
}

function spotlightStyle(spotlight: Spotlight): CSSProperties {
  return {
    top: `${spotlight.top}px`,
    left: `${spotlight.left}px`,
    width: `${spotlight.width}px`,
    height: `${spotlight.height}px`
  };
}

function examplesPanelPosition(): PositionedPanel {
  const panelWidth = Math.min(620, window.innerWidth - 28);
  return {
    placement: "bottom",
    style: {
      width: `${panelWidth}px`,
      maxHeight: `${Math.max(260, window.innerHeight - 28)}px`,
      left: `${Math.max(14, (window.innerWidth - panelWidth) / 2)}px`,
      top: "14px"
    }
  };
}

function tourFallbackPanelPosition(): PositionedPanel {
  const panelWidth = Math.min(430, window.innerWidth - 28);
  return {
    placement: "bottom",
    style: {
      width: `${panelWidth}px`,
      maxHeight: `${Math.max(220, window.innerHeight - 28)}px`,
      left: `${Math.max(14, (window.innerWidth - panelWidth) / 2)}px`,
      top: "14px"
    }
  };
}

function panelPosition(spotlight: Spotlight): PositionedPanel {
  const panelWidth = Math.min(430, window.innerWidth - 28);
  const maxHeight = Math.max(220, window.innerHeight - 28);
  const cardHeightEstimate = Math.min(390, maxHeight);
  const gap = 18;
  const centeredLeft = clamp(spotlight.left + spotlight.width / 2 - panelWidth / 2, 14, window.innerWidth - panelWidth - 14);
  const centeredTop = clamp(spotlight.top + spotlight.height / 2 - cardHeightEstimate / 2, 14, window.innerHeight - cardHeightEstimate - 14);
  const sideTop = clamp(spotlight.top + spotlight.height / 2 - cardHeightEstimate / 2, 14, window.innerHeight - cardHeightEstimate - 14);
  const positions: Record<TourPlacement, { left: number; top: number }> = {
    bottom: {
      left: centeredLeft,
      top: clamp(spotlight.top + spotlight.height + gap, 14, window.innerHeight - cardHeightEstimate - 14)
    },
    top: {
      left: centeredLeft,
      top: clamp(spotlight.top - cardHeightEstimate - gap, 14, window.innerHeight - cardHeightEstimate - 14)
    },
    right: {
      left: clamp(spotlight.left + spotlight.width + gap, 14, window.innerWidth - panelWidth - 14),
      top: sideTop
    },
    left: {
      left: clamp(spotlight.left - panelWidth - gap, 14, window.innerWidth - panelWidth - 14),
      top: sideTop
    }
  };
  const candidates = uniquePlacements([spotlight.placement, "bottom", "top", "right", "left"]);
  const selectedPlacement =
    candidates.find((placement) => {
      const position = positions[placement];
      return (
        !rectsIntersect(
          { left: position.left, top: position.top, width: panelWidth, height: cardHeightEstimate },
          { left: spotlight.left, top: spotlight.top, width: spotlight.width, height: spotlight.height }
        )
      );
    }) ?? spotlight.placement;
  const selected = positions[selectedPlacement] ?? { left: centeredLeft, top: centeredTop };
  return {
    placement: selectedPlacement,
    style: {
      width: `${panelWidth}px`,
      maxHeight: `${maxHeight}px`,
      left: `${selected.left}px`,
      top: `${selected.top}px`
    }
  };
}

function choosePlacement(spotlight: Omit<Spotlight, "placement">): TourPlacement {
  const panelWidth = Math.min(430, window.innerWidth - 28);
  const estimatedHeight = 340;
  const gap = 18;
  const spaces = {
    bottom: window.innerHeight - (spotlight.top + spotlight.height) - gap - 14,
    top: spotlight.top - gap - 14,
    right: window.innerWidth - (spotlight.left + spotlight.width) - gap - 14,
    left: spotlight.left - gap - 14
  };
  const verticalPreferred: TourPlacement = spotlight.top > window.innerHeight * 0.5 ? "top" : "bottom";
  if (spaces[verticalPreferred] >= estimatedHeight) {
    return verticalPreferred;
  }
  const oppositeVertical: TourPlacement = verticalPreferred === "bottom" ? "top" : "bottom";
  if (spaces[oppositeVertical] >= estimatedHeight) {
    return oppositeVertical;
  }
  if (spaces.right >= panelWidth) {
    return "right";
  }
  if (spaces.left >= panelWidth) {
    return "left";
  }
  const ranked = (Object.entries(spaces) as Array<[TourPlacement, number]>).sort((left, right) => right[1] - left[1]);
  return ranked[0]?.[0] ?? "bottom";
}

function clamp(value: number, min: number, max: number) {
  if (max < min) {
    return min;
  }
  return Math.min(Math.max(value, min), max);
}

function sameSpotlight(left: Spotlight, right: Spotlight) {
  return (
    Math.abs(left.top - right.top) < 1 &&
    Math.abs(left.left - right.left) < 1 &&
    Math.abs(left.width - right.width) < 1 &&
    Math.abs(left.height - right.height) < 1 &&
    left.placement === right.placement
  );
}

function uniquePlacements(placements: TourPlacement[]) {
  return placements.filter((placement, index) => placements.indexOf(placement) === index);
}

function rectsIntersect(
  first: { left: number; top: number; width: number; height: number },
  second: { left: number; top: number; width: number; height: number }
) {
  return !(
    first.left + first.width < second.left ||
    second.left + second.width < first.left ||
    first.top + first.height < second.top ||
    second.top + second.height < first.top
  );
}
