import { Link } from "react-router-dom";
import { useEffect, useState } from "react";
import { api, getClientConfig } from "../lib/api";
import { CopyCommand } from "./CopyCommand";
import { StatusBadge } from "./StatusBadge";

type CheckStatus = "pass" | "warn" | "fail";

type ChecklistItem = {
  label: string;
  status: CheckStatus;
  detail: string;
  action?: { label: string; to: string };
  command?: string;
};

export function FirstUseChecklist() {
  const [items, setItems] = useState<ChecklistItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const listener = () => setReloadKey((value) => value + 1);
    window.addEventListener("deltaeval:client-config", listener);
    return () => window.removeEventListener("deltaeval:client-config", listener);
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      const [health, ready, datasets, runtimes, evaluators, runs, decisions] = await Promise.allSettled([
        api.health(),
        api.ready(),
        api.listV1Datasets(),
        api.listRuntimePresets(),
        api.listEvaluators(),
        api.listV1Runs(new URLSearchParams("limit=200")),
        api.listReleaseDecisions(new URLSearchParams("limit=50"))
      ]);
      if (cancelled) {
        return;
      }
      const runItems = runs.status === "fulfilled" ? runs.value.items : [];
      const hasDemo = runItems.some((run) => Boolean(run.metadata?.demo) || run.dataset_name.includes("demo") || run.name.includes("demo"));
      const config = getClientConfig();
      setItems([
        {
          label: "API reachable",
          status: health.status === "fulfilled" ? "pass" : "fail",
          detail: health.status === "fulfilled" ? `Health ${health.value.status}` : "API did not answer /health.",
          action: health.status === "fulfilled" ? undefined : { label: "Check settings", to: "/settings" }
        },
        {
          label: "Dependencies ready",
          status: ready.status === "fulfilled" ? "pass" : "fail",
          detail: ready.status === "fulfilled" ? `Ready ${ready.value.status}` : "The API readiness endpoint is not passing."
        },
        {
          label: "Auth configured",
          status: config.apiKey ? "pass" : "warn",
          detail: config.apiKey ? "Browser has an API key saved." : "No API key is saved. This is fine only when backend auth is disabled."
        },
        {
          label: "Demo data present",
          status: hasDemo ? "pass" : "warn",
          detail: hasDemo ? "Demo runs detected." : "Demo data not detected.",
          command: "make seed-demo"
        },
        {
          label: "Datasets",
          status: datasets.status === "fulfilled" && datasets.value.items.length > 0 ? "pass" : "warn",
          detail: datasets.status === "fulfilled" ? `${datasets.value.items.length} datasets available.` : "Datasets could not be loaded.",
          action: { label: "Open datasets", to: "/datasets" }
        },
        {
          label: "Runtime presets",
          status: runtimes.status === "fulfilled" && runtimes.value.length > 0 ? "pass" : "fail",
          detail: runtimes.status === "fulfilled" ? `${runtimes.value.length} runtime presets registered.` : "Runtime presets could not be loaded."
        },
        {
          label: "Evaluators",
          status: evaluators.status === "fulfilled" && evaluators.value.length > 0 ? "pass" : "fail",
          detail: evaluators.status === "fulfilled" ? `${evaluators.value.length} evaluators registered.` : "Evaluators could not be loaded."
        },
        {
          label: "Completed runs",
          status: runItems.some((run) => run.status === "completed") ? "pass" : "warn",
          detail: `${runItems.filter((run) => run.status === "completed").length} completed runs found.`,
          action: { label: "Open runs", to: "/runs" }
        },
        {
          label: "Release decisions",
          status: decisions.status === "fulfilled" && decisions.value.items.length > 0 ? "pass" : "warn",
          detail: decisions.status === "fulfilled" ? `${decisions.value.items.length} decisions recorded.` : "Release decisions could not be loaded.",
          action: { label: "Open release control", to: "/release-control" }
        }
      ]);
      setLoading(false);
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  return (
    <section className="surface">
      <div className="surface__header">
        <h3>First-use Checklist</h3>
        <span>{loading ? "Checking local API, data, and permissions..." : "Operational readiness for a first product walkthrough."}</span>
      </div>
      <div className="surface__body checklist">
        {items.map((item) => (
          <div key={item.label} className="checklist__item">
            <StatusBadge value={item.status} tone={item.status === "pass" ? "positive" : item.status === "fail" ? "negative" : "warning"} />
            <div>
              <strong>{item.label}</strong>
              <span>{item.detail}</span>
              {item.command ? <CopyCommand command={item.command} /> : null}
            </div>
            {item.action ? <Link to={item.action.to}>{item.action.label}</Link> : null}
          </div>
        ))}
      </div>
    </section>
  );
}
