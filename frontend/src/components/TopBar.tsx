import { Menu, RefreshCw } from "lucide-react";
import type { ConnectionState, NavItemConfig } from "../types/system";
import { StatusBadge } from "./StatusBadge";

interface TopBarProps {
  currentModule: NavItemConfig;
  connectionState: ConnectionState;
  backendVersion?: string | null;
  isRefreshing: boolean;
  onRefresh: () => void;
  onOpenMobileMenu: () => void;
}

export function TopBar({
  currentModule,
  connectionState,
  backendVersion,
  isRefreshing,
  onRefresh,
  onOpenMobileMenu,
}: TopBarProps) {
  return (
    <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-4 border-b border-mesh-border bg-mesh-surface/90 px-4 py-3.5 backdrop-blur md:px-8">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="rounded-lg border border-mesh-border bg-mesh-elevated p-2 text-slate-300 hover:border-cyan-500/40 hover:text-slate-100 lg:hidden"
          aria-label="Open navigation menu"
        >
          <Menu className="h-4 w-4" />
        </button>

        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="hidden font-mono text-[11px] text-mesh-muted sm:inline">
              MemoryMesh /
            </span>
            <h1 className="text-base font-semibold tracking-tight text-slate-100 md:text-lg">
              {currentModule.label}
            </h1>
            <span className="hidden rounded border border-mesh-border bg-mesh-bg px-2 py-0.5 font-mono text-[11px] text-mesh-subtle sm:inline-block">
              {currentModule.phase}
            </span>
            {backendVersion && (
              <span className="hidden rounded border border-cyan-500/25 bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] text-cyan-300 md:inline-block">
                API v{backendVersion}
              </span>
            )}
          </div>
          <p className="text-xs text-mesh-subtle">{currentModule.summary}</p>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <StatusBadge state={connectionState} />
        <button
          type="button"
          onClick={onRefresh}
          disabled={isRefreshing || connectionState === "loading"}
          className="inline-flex items-center gap-2 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-cyan-500/40 hover:text-cyan-200 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`}
          />
          <span>Probe Now</span>
        </button>
      </div>
    </header>
  );
}
