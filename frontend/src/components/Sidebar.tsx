import { X } from "lucide-react";
import { NAV_ICONS, NAV_ITEMS } from "../services/navigation";
import type { NavSectionId } from "../types/system";

interface SidebarProps {
  activeSection: NavSectionId;
  onSelectSection: (section: NavSectionId) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  backendVersion?: string | null;
}

function MeshLogo() {
  return (
    <svg
      viewBox="0 0 32 32"
      className="h-8 w-8 shrink-0 text-cyan-400"
      fill="none"
      aria-hidden="true"
    >
      <rect
        x="2"
        y="2"
        width="28"
        height="28"
        rx="7"
        className="fill-cyan-500/10 stroke-cyan-500/40"
        strokeWidth="1.5"
      />
      <circle cx="10" cy="10" r="2.2" className="fill-cyan-400" />
      <circle cx="22" cy="10" r="2.2" className="fill-slate-300" />
      <circle cx="16" cy="22" r="2.2" className="fill-cyan-300" />
      <path
        d="M12 10h8M11 11.9l4 8.2M21 11.9l-4 8.2"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Sidebar({
  activeSection,
  onSelectSection,
  mobileOpen,
  onCloseMobile,
  backendVersion,
}: SidebarProps) {
  const handleSelect = (id: NavSectionId) => {
    onSelectSection(id);
    onCloseMobile();
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/70 backdrop-blur-sm lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Primary Navigation"
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-mesh-border bg-mesh-surface transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between border-b border-mesh-border px-5 py-4">
          <div className="flex items-center gap-3">
            <MeshLogo />
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold tracking-tight text-slate-100">
                  MemoryMesh
                </span>
                <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[10px] font-medium text-cyan-300">
                  {backendVersion ? `v${backendVersion}` : "Local"}
                </span>
              </div>
              <p className="mt-0.5 text-[10px] leading-tight text-mesh-muted">
                Memory that evolves.
              </p>
              <p className="text-[11px] text-mesh-subtle">
                Conflict-Aware AI Memory
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-md p-1 text-mesh-subtle hover:bg-mesh-elevated hover:text-slate-100 lg:hidden"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          <div className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-mesh-muted">
            Console Modules
          </div>
          {NAV_ITEMS.map((item) => {
            const Icon = NAV_ICONS[item.id];
            const isActive = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelect(item.id)}
                aria-current={isActive ? "page" : undefined}
                className={`group flex w-full items-center justify-between rounded-lg border px-3 py-2.5 text-left text-sm transition-colors ${
                  isActive
                    ? "border-cyan-500/40 bg-cyan-500/10 text-slate-100"
                    : "border-transparent text-mesh-subtle hover:border-mesh-border hover:bg-mesh-elevated/70 hover:text-slate-200"
                }`}
              >
                <span className="flex items-center gap-3">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${
                      isActive
                        ? "text-cyan-400"
                        : "text-mesh-muted group-hover:text-slate-300"
                    }`}
                  />
                  <span className="font-medium">{item.label}</span>
                </span>
                <span
                  className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                    item.implemented
                      ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                      : "border border-mesh-border bg-mesh-bg/70 text-mesh-muted"
                  }`}
                >
                  {item.implemented ? "Live" : item.phase}
                </span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-mesh-border px-5 py-4 text-xs text-mesh-muted">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] text-slate-400">
              SNH-AI-03
            </span>
            <span className="rounded bg-mesh-elevated px-2 py-0.5 font-mono text-[10px] text-cyan-300">
              v1.0.0 · Phase 6
            </span>
          </div>
          <p className="mt-1.5 leading-relaxed text-mesh-muted">
            SpectoV National Hackathon 2026 · Local-first AI memory engine.
          </p>
        </div>
      </aside>
    </>
  );
}
