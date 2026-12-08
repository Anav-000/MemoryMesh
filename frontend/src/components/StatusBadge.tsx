import { AlertTriangle, CheckCircle2, Loader2, WifiOff } from "lucide-react";
import type { ConnectionState } from "../types/system";

interface StatusBadgeProps {
  state: ConnectionState;
}

const STATE_CONFIG: Record<
  ConnectionState,
  {
    label: string;
    containerClass: string;
    dotClass: string;
    Icon: typeof CheckCircle2;
    spin?: boolean;
  }
> = {
  loading: {
    label: "Probing Backend",
    containerClass:
      "border-cyan-500/30 bg-cyan-500/10 text-cyan-300",
    dotClass: "bg-cyan-400",
    Icon: Loader2,
    spin: true,
  },
  connected: {
    label: "Connected",
    containerClass:
      "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    dotClass: "bg-emerald-400",
    Icon: CheckCircle2,
  },
  degraded: {
    label: "Degraded",
    containerClass:
      "border-amber-500/30 bg-amber-500/10 text-amber-300",
    dotClass: "bg-amber-400",
    Icon: AlertTriangle,
  },
  disconnected: {
    label: "Disconnected",
    containerClass:
      "border-rose-500/30 bg-rose-500/10 text-rose-300",
    dotClass: "bg-rose-400",
    Icon: WifiOff,
  },
};

export function StatusBadge({ state }: StatusBadgeProps) {
  const cfg = STATE_CONFIG[state];
  const Icon = cfg.Icon;

  return (
    <span
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium tracking-wide ${cfg.containerClass}`}
    >
      <Icon className={`h-3.5 w-3.5 ${cfg.spin ? "animate-spin" : ""}`} />
      <span>{cfg.label}</span>
    </span>
  );
}
