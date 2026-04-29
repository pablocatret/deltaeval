import { useEffect, useState } from "react";
import { api, defaultClientConfig, getClientConfig, resetClientConfig, saveClientConfig, type ClientConfig } from "../lib/api";
import { PageHeader } from "../components/PageHeader";
import { StateBlock } from "../components/StateBlock";
import { FirstUseChecklist } from "../components/FirstUseChecklist";
import { CopyCommand } from "../components/CopyCommand";
import { onMockExample } from "../lib/mockExamples";
import { Link } from "react-router-dom";
import { StatusBadge } from "../components/StatusBadge";
import type { DemoStatus, LLMJudgeStatus } from "../types/api";

type StartState = {
  health: "pass" | "fail";
  ready: "pass" | "fail";
  demoStatus: DemoStatus | null;
  llmJudgeStatus: LLMJudgeStatus | null;
  demoPresent: boolean;
  dataLoaded: boolean;
};

export function SettingsPage() {
  const [form, setForm] = useState<ClientConfig>(() => getClientConfig());
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoResult, setDemoResult] = useState<{ candidate_run_id: string; comparison_id: string; run_job_id: string } | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [startState, setStartState] = useState<StartState>({
    health: "fail",
    ready: "fail",
    demoStatus: null,
    llmJudgeStatus: null,
    demoPresent: false,
    dataLoaded: false
  });

  useEffect(() => {
    setForm(getClientConfig());
  }, []);

  useEffect(
    () =>
      onMockExample("settings.prefillLocalApi", () => {
        setForm({
          apiBaseUrl: "http://127.0.0.1:8000",
          apiKey: "local-viewer"
        });
        setStatus("Mock settings filled. Save and check when the API is running.");
        setError(null);
      }),
    []
  );

  useEffect(() => {
    void loadStartState();
    const listener = () => void loadStartState();
    window.addEventListener("deltaeval:client-config", listener);
    return () => window.removeEventListener("deltaeval:client-config", listener);
  }, []);

  async function loadStartState() {
    const [health, ready, demoStatus, llmJudgeStatus, runs] = await Promise.allSettled([
      api.health(),
      api.ready(),
      api.demoStatus(),
      api.llmJudgeStatus(),
      api.listV1Runs(new URLSearchParams("limit=200"))
    ]);
    const runItems = runs.status === "fulfilled" ? runs.value.items : [];
    setStartState({
      health: health.status === "fulfilled" ? "pass" : "fail",
      ready: ready.status === "fulfilled" ? "pass" : "fail",
      demoStatus: demoStatus.status === "fulfilled" ? demoStatus.value : null,
      llmJudgeStatus: llmJudgeStatus.status === "fulfilled" ? llmJudgeStatus.value : null,
      demoPresent: runItems.some((run) => Boolean(run.metadata?.demo) || run.dataset_name.includes("demo") || run.name.includes("demo")),
      dataLoaded: runs.status === "fulfilled"
    });
  }

  async function checkConnection(config?: ClientConfig) {
    setLoading(true);
    setError(null);
    setStatus(null);
    if (config) {
      saveClientConfig(config);
    }
    try {
      const health = await api.health();
      const ready = await api.ready();
      setStatus(`API ${health.status}; dependencies ${ready.status}.`);
      await loadStartState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connection check failed.");
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void checkConnection(form);
  }

  async function seedDemoFromUi() {
    setDemoLoading(true);
    setDemoError(null);
    setDemoResult(null);
    try {
      const result = await api.seedDemo();
      setDemoResult({
        candidate_run_id: result.summary.candidate_run_id,
        comparison_id: result.summary.comparison_id,
        run_job_id: result.summary.run_job_id
      });
      await loadStartState();
    } catch (err) {
      setDemoError(err instanceof Error ? err.message : "Demo seed failed.");
    } finally {
      setDemoLoading(false);
    }
  }

  const uiOrigin = typeof window !== "undefined" ? window.location.origin : "this UI origin";
  const defaults = defaultClientConfig();

  function useLocalDemoDefaults() {
    const next = { apiBaseUrl: defaults.apiBaseUrl, apiKey: "" };
    setForm(next);
    saveClientConfig(next);
    setStatus("Local demo defaults saved. Run make demo-api, then check the connection.");
    setError(null);
    void loadStartState();
  }

  return (
    <section className="page">
      <PageHeader
        eyebrow="Local Connection"
        title="API Settings"
        detail="Set the API endpoint and optional API key for this browser. Values stay in localStorage."
      />

      <section className="surface startHere" data-tour="start-here">
        <div className="surface__header">
          <h3>Start Here</h3>
          <span>Minimum checks for a usable local product walkthrough.</span>
        </div>
        <div className="surface__body">
          <div className="startHere__grid">
            <StartItem label="API reachable" status={startState.health} detail={startState.health === "pass" ? "Health endpoint answered." : "Start the API with make demo-api."} />
            <StartItem label="Ready" status={startState.ready} detail={startState.ready === "pass" ? "Stores and registry are available." : "API dependencies are not ready yet."} />
            <StartItem
              label="Demo seed"
              status={startState.demoStatus?.demo_mutations_enabled && startState.demoStatus.demo_seed_configured ? "pass" : "warn"}
              detail={startState.demoStatus ? (startState.demoStatus.demo_mutations_enabled ? "UI demo seeding is enabled." : "API demo seeding is disabled.") : "Demo status could not be loaded."}
            />
            <StartItem
              label="Demo data"
              status={startState.demoPresent ? "pass" : "warn"}
              detail={startState.demoPresent ? "Demo runs are present." : startState.dataLoaded ? "Seed demo data below." : "Runs could not be read; check auth or API URL."}
            />
          </div>
          <div className="startHere__meta">
            <span>UI origin: <code>{uiOrigin}</code></span>
            <span>Auth: <code>{startState.demoStatus?.auth_mode ?? "unknown"}</code></span>
            <span>CORS: <code>{startState.demoStatus?.cors_origins.includes(uiOrigin) ? "origin allowed" : startState.demoStatus ? "origin not listed" : "unknown"}</code></span>
          </div>
          <div className="actionBar">
            <button className="button button--primary" type="button" onClick={useLocalDemoDefaults}>
              Use Local Demo Defaults
            </button>
            <CopyCommand command="make demo-api" />
          </div>
        </div>
      </section>

      <section className="surface" data-tour="api-connection">
        <div className="surface__header">
          <h3>API Connection</h3>
          <span>Environment defaults are used first; saved browser settings override them.</span>
        </div>
        <div className="surface__body">
          <form className="formGrid" onSubmit={handleSubmit}>
            <label className="field field--full">
              <span>API Base URL</span>
              <input
                aria-label="API Base URL"
                required
                value={form.apiBaseUrl}
                onChange={(event) => setForm((current) => ({ ...current, apiBaseUrl: event.target.value }))}
                placeholder="http://127.0.0.1:8000"
              />
              <small className="fieldHelp">FastAPI endpoint used by this browser. Local default is http://127.0.0.1:8000.</small>
            </label>
            <label className="field field--full" data-tour="api-key-field">
              <span>API Key</span>
              <input
                aria-label="API Key"
                value={form.apiKey}
                onChange={(event) => setForm((current) => ({ ...current, apiKey: event.target.value }))}
                placeholder="local-viewer"
                type="password"
              />
              <small className="fieldHelp">Stored in localStorage and sent as a bearer token. Viewer is read-only; runner executes; admin can override releases.</small>
            </label>
            <div className="actionBar">
              <button className="button button--primary" type="submit" disabled={loading}>
                {loading ? "Checking..." : "Save and Check"}
              </button>
              <button
                className="button button--ghost"
                type="button"
                onClick={() => {
                  resetClientConfig();
                  setForm(defaultClientConfig());
                  setStatus("Local settings cleared.");
                  setError(null);
                }}
              >
                Reset Defaults
              </button>
            </div>
          </form>
          {status ? <StateBlock title="Connection ready" detail={status} /> : null}
          {error ? <StateBlock title="Connection unavailable" detail={`${error} Check API URL, auth mode, or API key.`} variant="error" /> : null}
        </div>
      </section>

      <FirstUseChecklist />

      <section className="surface" data-tour="llm-judge">
        <div className="surface__header">
          <h3>LLM Judge</h3>
          <span>Optional external judge configured on the API server. Provider keys are never stored in this browser.</span>
        </div>
        <div className="surface__body listStack">
          <div className="startHere__grid">
            <StartItem
              label="Enabled"
              status={startState.llmJudgeStatus?.enabled ? "pass" : "warn"}
              detail={startState.llmJudgeStatus?.enabled ? "External LLM judge is enabled on the API." : "Set DELTAEVAL_LLM_JUDGE_ENABLED=true on the API to enable it."}
            />
            <StartItem
              label="Configured"
              status={startState.llmJudgeStatus?.configured ? "pass" : "warn"}
              detail={startState.llmJudgeStatus?.configured ? `Model ${startState.llmJudgeStatus.model} is configured.` : "Base URL, API key, and model must be set on the API server."}
            />
            <StartItem
              label="Network"
              status={startState.llmJudgeStatus?.private_network_allowed ? "warn" : "pass"}
              detail={startState.llmJudgeStatus ? (startState.llmJudgeStatus.private_network_allowed ? "Private network access is allowed for local gateways." : "Private network targets are blocked.") : "Status unavailable."}
            />
            <StartItem
              label="Prompt"
              status={startState.llmJudgeStatus ? "pass" : "warn"}
              detail={startState.llmJudgeStatus ? `Prompt version ${startState.llmJudgeStatus.prompt_version}. Host ${startState.llmJudgeStatus.base_url_host || "not configured"}.` : "Status unavailable."}
            />
          </div>
          <CopyCommand command="DELTAEVAL_LLM_JUDGE_ENABLED=true DELTAEVAL_LLM_JUDGE_BASE_URL=https://your-gateway.example.com/v1 DELTAEVAL_LLM_JUDGE_API_KEY=replace-me DELTAEVAL_LLM_JUDGE_MODEL=judge-model make demo-api" />
          <StateBlock
            title="Use in runs"
            detail="Select llm_judge_score only after the API status reports configured. The default heuristic_judge_score remains deterministic and offline."
          />
        </div>
      </section>

      <section className="surface" data-tour="demo-dataset">
        <div className="surface__header">
          <h3>Demo Dataset</h3>
          <span>Populate a local SQLite database with runs, traces, feedback, jobs, comparisons, and decisions.</span>
        </div>
        <div className="surface__body listStack">
          <StateBlock
            title="Seed demo data"
            detail="Use the button when the API was started with DELTAEVAL_DEMO_MUTATIONS=true. Otherwise run the command below."
          />
          <div className="actionBar">
            <button className="button button--primary" type="button" disabled={demoLoading} onClick={seedDemoFromUi}>
              {demoLoading ? "Seeding Demo..." : "Seed Demo From UI"}
            </button>
          </div>
          <CopyCommand command="make seed-demo" />
          <CopyCommand command="make demo-api" />
          <CopyCommand command="DELTAEVAL_DEMO_MUTATIONS=true DELTAEVAL_BOOTSTRAP_MUTATIONS=true DELTAEVAL_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:4173,http://127.0.0.1:4173 docker compose up --build" />
          {demoError ? <StateBlock title="Demo seed unavailable" detail={`${demoError} For local browser seeding, start the API with make demo-api. If Vite is not on port 5173, run make demo-api UI_ORIGINS=${uiOrigin}. Use an admin key if auth is enabled.`} variant="error" /> : null}
          {demoResult ? (
            <StateBlock
              title="Demo ready"
              detail="Demo resources are seeded. Start with the candidate run, then review comparison deltas, release review, and the queued job."
            />
          ) : null}
          {demoResult ? (
            <div className="productWalkthrough">
              <strong>Product Walkthrough</strong>
              <Link to={`/runs/${encodeURIComponent(demoResult.candidate_run_id)}`}>1. Inspect candidate run evidence</Link>
              <Link to={`/comparisons/${encodeURIComponent(demoResult.comparison_id)}`}>2. Review comparison deltas</Link>
              <Link to="/release-control">3. Check release review</Link>
              <Link to="/run-jobs">4. Review queued job</Link>
            </div>
          ) : null}
        </div>
      </section>
    </section>
  );
}

function StartItem({ label, status, detail }: { label: string; status: "pass" | "warn" | "fail"; detail: string }) {
  return (
    <div className="startHere__item">
      <StatusBadge value={status} tone={status === "pass" ? "positive" : status === "fail" ? "negative" : "warning"} />
      <strong>{label}</strong>
      <span>{detail}</span>
    </div>
  );
}
