import { Suspense, lazy, useState } from "react";
import { Loader2 } from "lucide-react";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { useSystemStatus } from "./hooks/useSystemStatus";
import { OverviewPage } from "./pages/OverviewPage";
import { NAV_ITEMS } from "./services/navigation";
import type { NavSectionId } from "./types/system";

const MemoryGraphPage = lazy(() =>
  import("./pages/MemoryGraphPage").then((m) => ({ default: m.MemoryGraphPage }))
);
const ConflictArenaPage = lazy(() =>
  import("./pages/ConflictArenaPage").then((m) => ({
    default: m.ConflictArenaPage,
  }))
);
const TimeMachinePage = lazy(() =>
  import("./pages/TimeMachinePage").then((m) => ({ default: m.TimeMachinePage }))
);
const ImpactAnalysisPage = lazy(() =>
  import("./pages/ImpactAnalysisPage").then((m) => ({
    default: m.ImpactAnalysisPage,
  }))
);
const AuditLogsPage = lazy(() =>
  import("./pages/AuditLogsPage").then((m) => ({ default: m.AuditLogsPage }))
);
const BenchmarksPage = lazy(() =>
  import("./pages/BenchmarksPage").then((m) => ({ default: m.BenchmarksPage }))
);

function SectionFallback({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-center gap-2 rounded-xl border border-mesh-border bg-mesh-surface p-10 text-xs text-mesh-muted">
      <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
      <span>Loading {label} workspace...</span>
    </div>
  );
}

export function App() {
  const [activeSection, setActiveSection] = useState<NavSectionId>("overview");
  const [focusedImpactReportId, setFocusedImpactReportId] = useState<string | null>(
    null
  );
  const [graphEntityId, setGraphEntityId] = useState<string | null>(null);
  const [arenaOptions, setArenaOptions] = useState<{
    startDemo?: boolean;
    scenarioId?: string | null;
  }>({});
  const [timeMachineOptions, setTimeMachineOptions] = useState<{
    entityName?: string | null;
    validAt?: string | null;
  }>({});
  const [mobileOpen, setMobileOpen] = useState(false);
  const systemStatus = useSystemStatus();

  const currentModule =
    NAV_ITEMS.find((item) => item.id === activeSection) ?? NAV_ITEMS[0];

  const handleOpenImpactAnalysis = (reportId?: string) => {
    setFocusedImpactReportId(reportId ?? null);
    setActiveSection("impact-analysis");
  };

  const handleOpenMemoryGraph = (options?: { entityId?: string }) => {
    setGraphEntityId(options?.entityId ?? null);
    setActiveSection("memory-graph");
  };

  const handleOpenConflictArena = (options?: {
    startDemo?: boolean;
    scenarioId?: string;
  }) => {
    setArenaOptions({
      startDemo: options?.startDemo,
      scenarioId: options?.scenarioId ?? null,
    });
    setActiveSection("conflict-arena");
  };

  const handleOpenTimeMachine = (options?: {
    entityName?: string;
    validAt?: string;
  }) => {
    setTimeMachineOptions({
      entityName: options?.entityName ?? null,
      validAt: options?.validAt ?? null,
    });
    setActiveSection("time-machine");
  };

  return (
    <div className="flex min-h-screen bg-mesh-bg text-mesh-text">
      <Sidebar
        activeSection={activeSection}
        onSelectSection={setActiveSection}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
        backendVersion={systemStatus.health?.version ?? null}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          currentModule={currentModule}
          connectionState={systemStatus.state}
          backendVersion={systemStatus.health?.version ?? null}
          isRefreshing={systemStatus.isRefreshing}
          onRefresh={systemStatus.refresh}
          onOpenMobileMenu={() => setMobileOpen(true)}
        />

        <main className="mx-auto w-full min-w-0 max-w-7xl flex-1 px-4 py-6 md:px-8">
          {activeSection === "overview" ? (
            <OverviewPage
              status={systemStatus}
              onRetry={systemStatus.refresh}
              onNavigateSection={setActiveSection}
              onOpenConflictArena={handleOpenConflictArena}
              onOpenImpactAnalysis={handleOpenImpactAnalysis}
            />
          ) : (
            <Suspense fallback={<SectionFallback label={currentModule.label} />}>
              {activeSection === "memory-graph" ? (
                <MemoryGraphPage initialEntityId={graphEntityId} />
              ) : activeSection === "conflict-arena" ? (
                <ConflictArenaPage
                  initialScenarioId={arenaOptions.scenarioId ?? null}
                  startDemo={Boolean(arenaOptions.startDemo)}
                  onOpenMemoryGraph={handleOpenMemoryGraph}
                  onOpenImpactAnalysis={handleOpenImpactAnalysis}
                  onOpenTimeMachine={handleOpenTimeMachine}
                  onOpenAuditLogs={() => setActiveSection("audit-logs")}
                />
              ) : activeSection === "time-machine" ? (
                <TimeMachinePage
                  initialEntityName={timeMachineOptions.entityName ?? null}
                  initialValidAt={timeMachineOptions.validAt ?? null}
                />
              ) : activeSection === "impact-analysis" ? (
                <ImpactAnalysisPage initialReportId={focusedImpactReportId} />
              ) : activeSection === "audit-logs" ? (
                <AuditLogsPage />
              ) : (
                <BenchmarksPage />
              )}
            </Suspense>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
