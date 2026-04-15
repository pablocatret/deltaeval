import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAsyncData, useMutation } from "../lib/hooks";
import { DataTable } from "../components/DataTable";
import { MetricStrip } from "../components/MetricStrip";
import { PageHeader } from "../components/PageHeader";
import { StateBlock } from "../components/StateBlock";
import { EmptyState } from "../components/EmptyState";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { RefreshIndicator } from "../components/RefreshIndicator";
import { onMockExample } from "../lib/mockExamples";
import type { DatasetCreatePayload, DatasetListItem, MaterializeDatasetPayload } from "../types/api";

const DEFAULT_DATASET_FORM: DatasetCreatePayload = {
  name: "",
  description: "",
  dataset_kind: "source",
  version_label: "v1",
  examples: [
    {
      input: { question: "What is DeltaEval?" },
      expected_output: { answer: "Self-hosted evaluation tooling for LLM, RAG, and agent systems." },
      labels: { channel: "seed" },
      split: "train"
    }
  ]
};

const DEFAULT_MATERIALIZE_FORM: MaterializeDatasetPayload = {
  source_trace_ids: [],
  name: "",
  parent_dataset_id: null
};

export function DatasetsPage() {
  const navigate = useNavigate();
  const { datasetName } = useParams();
  const listQuery = useAsyncData((signal) => api.listV1Datasets(undefined, signal), []);
  const [datasetForm, setDatasetForm] = useState<DatasetCreatePayload>(DEFAULT_DATASET_FORM);
  const [materializeForm, setMaterializeForm] = useState<MaterializeDatasetPayload>(DEFAULT_MATERIALIZE_FORM);
  const [inputJson, setInputJson] = useState(JSON.stringify(DEFAULT_DATASET_FORM.examples[0].input, null, 2));
  const [outputJson, setOutputJson] = useState(JSON.stringify(DEFAULT_DATASET_FORM.examples[0].expected_output, null, 2));
  const [jsonError, setJsonError] = useState<string | null>(null);
  const createDataset = useMutation(api.createDataset);
  const materializeDataset = useMutation(api.materializeDataset);

  const rows = listQuery.data?.items ?? [];
  const activeName = datasetName ?? rows[0]?.name ?? null;
  const detail = useAsyncData((signal) => (activeName ? api.getV1Dataset(activeName, signal) : Promise.resolve(null)), [activeName ?? ""], { keepPreviousData: false });
  const selected = useMemo(() => rows.find((item) => item.name === activeName) ?? null, [rows, activeName]);

  useEffect(
    () =>
      onMockExample("datasets.prefillSource", () => {
        const input = {
          question: "How can I reset a billing workspace password?",
          account_tier: "business",
          locale: "en-US"
        };
        const expected = {
          answer: "Open billing settings, select the workspace, and use the password reset flow. Escalate to support if SSO is enforced.",
          required_citations: ["billing_settings", "sso_policy"]
        };
        setDatasetForm({
          name: "support_qa_mock_v1",
          description: "Mock example: source QA dataset for support-answer regression checks.",
          dataset_kind: "source",
          version_label: "v1",
          examples: [
            {
              input,
              expected_output: expected,
              labels: { channel: "support", demo: true },
              split: "eval"
            }
          ]
        });
        setInputJson(JSON.stringify(input, null, 2));
        setOutputJson(JSON.stringify(expected, null, 2));
        setJsonError(null);
      }),
    []
  );

  useEffect(
    () =>
      onMockExample("datasets.prefillMaterialize", () => {
        setMaterializeForm({
          name: "support_shadow_failures_mock",
          parent_dataset_id: rows.find((row) => row.name.includes("demo"))?.id ?? rows[0]?.id ?? null,
          source_trace_ids: ["run_candidate_demo", "trace_support_grounding_001"]
        });
      }),
    [rows]
  );

  async function handleCreateDataset(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    let parsedInput: Record<string, unknown>;
    let parsedOutput: Record<string, unknown>;
    try {
      parsedInput = parseJson(inputJson);
      parsedOutput = parseJson(outputJson);
      setJsonError(null);
    } catch (error) {
      setJsonError(error instanceof Error ? error.message : "Invalid JSON payload.");
      return;
    }
    const payload: DatasetCreatePayload = {
      ...datasetForm,
      examples: [
        {
          ...datasetForm.examples[0],
          input: parsedInput,
          expected_output: parsedOutput
        }
      ]
    };
    const result = await createDataset.mutate(payload);
    listQuery.setData((current) => {
      const next = current ?? { items: [], page: { limit: 50, offset: 0, total: 0, next_offset: null } };
      const items = next.items;
      if (items.some((item) => item.name === result.name)) {
        return next;
      }
      return {
        ...next,
        items: [
          ...items,
          {
            id: result.id,
            name: result.name,
            description: result.description,
            dataset_kind: result.dataset_kind,
            version_label: result.version_label ?? null,
            example_count: payload.examples.length,
            parent_dataset_id: result.parent_dataset_id ?? null
          }
        ],
        page: { ...next.page, total: next.page.total + 1 }
      };
    });
    listQuery.reload();
    navigate(`/datasets/${encodeURIComponent(result.name)}`);
  }

  async function handleMaterialize(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = await materializeDataset.mutate(materializeForm);
    listQuery.setData((current) => {
      const next = current ?? { items: [], page: { limit: 50, offset: 0, total: 0, next_offset: null } };
      const items = next.items;
      if (items.some((item) => item.name === result.name)) {
        return next;
      }
      return {
        ...next,
        items: [
          ...items,
          {
            id: result.id,
            name: result.name,
            description: result.description,
            dataset_kind: result.dataset_kind,
            version_label: result.version_label ?? null,
            example_count: 0,
            parent_dataset_id: result.parent_dataset_id ?? null
          }
        ],
        page: { ...next.page, total: next.page.total + 1 }
      };
    });
    listQuery.reload();
    navigate(`/datasets/${encodeURIComponent(result.name)}`);
  }

  return (
    <section className="page">
      <PageHeader
        eyebrow="Dataset Registry"
        title="Datasets"
        detail="Track source datasets, production-derived sets, regression benchmarks, versions, and lineage."
        aside={
          <MetricStrip
            items={[
              { label: "Datasets", value: String(rows.length) },
              { label: "Derived", value: String(rows.filter((row) => row.dataset_kind !== "source").length) },
              { label: "Examples", value: String(rows.reduce((sum, row) => sum + row.example_count, 0)) }
            ]}
          />
        }
      />

      <section className="panelGrid panelGrid--two">
        <section className="surface" data-tour="dataset-create">
          <div className="surface__header">
            <h3>Create Source Dataset</h3>
            <span>Create a versioned source dataset with one explicit example.</span>
          </div>
          <div className="surface__body">
            <form className="formGrid" onSubmit={handleCreateDataset}>
              <label className="field">
                <span>Name</span>
                <input
                  required
                  value={datasetForm.name}
                  onChange={(event) => setDatasetForm((current) => ({ ...current, name: event.target.value }))}
                />
              </label>
              <label className="field">
                <span>Version</span>
                <input
                  required
                  value={datasetForm.version_label ?? ""}
                  onChange={(event) => setDatasetForm((current) => ({ ...current, version_label: event.target.value }))}
                />
              </label>
              <label className="field field--full">
                <span>Description</span>
                <input
                  value={datasetForm.description ?? ""}
                  onChange={(event) => setDatasetForm((current) => ({ ...current, description: event.target.value }))}
                />
              </label>
              <label className="field field--full" data-tour="dataset-input">
                <span>Example Input JSON</span>
                <textarea
                  aria-label="Example Input JSON"
                  rows={6}
                  value={inputJson}
                  onChange={(event) => setInputJson(event.target.value)}
                />
                <small className="fieldHelp">Must contain the keys used by run input keys, for example question.</small>
              </label>
              <label className="field field--full" data-tour="dataset-expected">
                <span>Expected Output JSON</span>
                <textarea
                  aria-label="Expected Output JSON"
                  rows={6}
                  value={outputJson}
                  onChange={(event) => setOutputJson(event.target.value)}
                />
                <small className="fieldHelp">Reference payload used by evaluators and judges.</small>
              </label>
              {jsonError ? <StateBlock title="JSON validation failed" detail={jsonError} variant="error" /> : null}
              {createDataset.error ? <StateBlock title="Dataset creation failed" detail={createDataset.error} variant="error" /> : null}
              {createDataset.success ? <StateBlock title="Dataset created" detail="Dataset created. Use it from Runs with a runtime and evaluator set." /> : null}
              <div className="actionBar">
                <button className="button button--primary" type="submit" disabled={createDataset.loading}>
                  {createDataset.loading ? "Creating..." : "Create Dataset"}
                </button>
              </div>
            </form>
          </div>
        </section>

        <section className="surface" data-tour="dataset-materialize">
          <div className="surface__header">
            <h3>Materialize from Production</h3>
            <span>Create a derived dataset from run IDs or root trace IDs.</span>
          </div>
          <div className="surface__body">
            <form className="formGrid formGrid--compact" onSubmit={handleMaterialize}>
              <label className="field">
                <span>Name</span>
                <input
                  required
                  value={materializeForm.name}
                  onChange={(event) => setMaterializeForm((current) => ({ ...current, name: event.target.value }))}
                />
              </label>
              <label className="field">
                <span>Parent Dataset Id</span>
                <input
                  value={materializeForm.parent_dataset_id ?? ""}
                  onChange={(event) =>
                    setMaterializeForm((current) => ({ ...current, parent_dataset_id: event.target.value || null }))
                  }
                />
              </label>
              <label className="field field--full">
                <span>Run or Trace Ids</span>
                <textarea
                  required
                  rows={4}
                  value={materializeForm.source_trace_ids.join(", ")}
                  onChange={(event) =>
                    setMaterializeForm((current) => ({ ...current, source_trace_ids: splitCsv(event.target.value) }))
                  }
                />
                <small className="fieldHelp">Comma-separated source IDs for production-derived datasets.</small>
              </label>
              {materializeDataset.error ? <StateBlock title="Materialization failed" detail={materializeDataset.error} variant="error" /> : null}
              {materializeDataset.success ? <StateBlock title="Derived dataset created" detail="Derived dataset created. Review lineage, then run it against a candidate runtime." /> : null}
              <div className="actionBar">
                <button className="button" type="submit" disabled={materializeDataset.loading}>
                  {materializeDataset.loading ? "Materializing..." : "Materialize Dataset"}
                </button>
              </div>
            </form>
          </div>
        </section>
      </section>

      <section className="surface" data-tour="dataset-inventory">
        <div className="surface__header">
          <h3>Dataset Inventory</h3>
          <span><RefreshIndicator active={listQuery.refreshing} /> {listQuery.data?.page.total ?? rows.length} datasets registered</span>
        </div>
        <div className="surface__body panelGrid panelGrid--two">
          <div>
            {listQuery.loading && rows.length === 0 ? <LoadingSkeleton label="Loading datasets" rows={5} /> : null}
            {listQuery.error ? <StateBlock title="Datasets unavailable" detail={listQuery.error} variant="error" /> : null}
            {!listQuery.loading && !listQuery.error && rows.length > 0 ? (
              <DataTable<DatasetListItem>
                columns={[
                  {
                    key: "name",
                    header: "Dataset",
                    render: (row) => (
                      <Link className="linkButton" to={`/datasets/${encodeURIComponent(row.name)}`}>
                        {row.name}
                      </Link>
                    )
                  },
                  { key: "kind", header: "Kind", render: (row) => row.dataset_kind },
                  { key: "version", header: "Version", render: (row) => row.version_label ?? "--" },
                  { key: "examples", header: "Examples", render: (row) => String(row.example_count) }
                ]}
                rows={rows}
                getRowKey={(row) => row.id}
              />
            ) : null}
            {!listQuery.loading && !listQuery.error && rows.length === 0 ? (
              <EmptyState title="No datasets yet" detail="Create a source dataset, materialize one from production traces, or seed a complete walkthrough." command="make seed-demo" />
            ) : null}
          </div>
          <div className="surface">
            <div className="surface__header">
              <h3>{selected?.name ?? String(detail.data?.dataset?.name ?? "Dataset Detail")}</h3>
              <span>{selected?.dataset_kind ?? String(detail.data?.stats?.dataset_kind ?? "Select a dataset")}</span>
            </div>
            <div className="surface__body">
              {detail.loading ? <StateBlock title="Loading dataset detail" detail="Reading split stats, lineage, and version information." /> : null}
              {detail.error ? <StateBlock title="Dataset detail unavailable" detail={detail.error} variant="error" /> : null}
              {!detail.loading && !detail.error && !detail.data ? (
              <StateBlock title="No dataset selected" detail="Select a dataset from the table or create a source dataset." />
              ) : null}
              {detail.data ? (
                <>
                  <MetricStrip
                    items={[
                      { label: "Examples", value: String(detail.data.stats.example_count) },
                      { label: "Kind", value: detail.data.stats.dataset_kind },
                      { label: "Version", value: detail.data.stats.version_label ?? "--" }
                    ]}
                  />
                  <div className="listStack">
                    {Object.entries(detail.data.stats.splits).map(([split, count]) => (
                      <div key={split} className="listStack__item">
                        <h4>{split}</h4>
                        <span>{count} examples</span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
            </div>
          </div>
        </div>
      </section>
    </section>
  );
}

function splitCsv(value: string) {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function parseJson(value: string) {
  return value ? (JSON.parse(value) as Record<string, unknown>) : {};
}
