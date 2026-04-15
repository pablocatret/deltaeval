import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "../components/AppShell";
import { ComparisonsPage } from "../routes/ComparisonsPage";
import { DatasetsPage } from "../routes/DatasetsPage";
import { FailuresPage } from "../routes/FailuresPage";
import { ReleaseControlPage } from "../routes/ReleaseControlPage";
import { RunDetailPage } from "../routes/RunDetailPage";
import { RunJobsPage } from "../routes/RunJobsPage";
import { RunsPage } from "../routes/RunsPage";
import { SettingsPage } from "../routes/SettingsPage";

export function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<Navigate to="/runs" replace />} />
        <Route path="/runs" element={<RunsPage />} />
        <Route path="/run-jobs" element={<RunJobsPage />} />
        <Route path="/runs/:runId" element={<RunDetailPage />} />
        <Route path="/comparisons" element={<ComparisonsPage />} />
        <Route path="/comparisons/:comparisonId" element={<ComparisonsPage />} />
        <Route path="/datasets" element={<DatasetsPage />} />
        <Route path="/datasets/:datasetName" element={<DatasetsPage />} />
        <Route path="/failures" element={<FailuresPage />} />
        <Route path="/release-control" element={<ReleaseControlPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Routes>
    </AppShell>
  );
}
