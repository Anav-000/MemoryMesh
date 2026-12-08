import { useState } from "react";
import { Check, Copy } from "lucide-react";
import {
  formatMemoryValuePretty,
  isStructuredValue,
} from "../services/valueFormatter";

interface StructuredValueBlockProps {
  value: unknown;
  label?: string;
  compact?: boolean;
  className?: string;
}

export function StructuredValueBlock({
  value,
  label,
  compact = false,
  className = "",
}: StructuredValueBlockProps) {
  const [copied, setCopied] = useState(false);
  const structured = isStructuredValue(value);
  const formatted = formatMemoryValuePretty(value);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(formatted);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div
      className={`rounded-lg border border-mesh-border bg-mesh-bg/80 ${
        compact ? "p-2" : "p-3"
      } ${className}`}
    >
      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="font-mono text-[10px] uppercase tracking-wider text-mesh-muted">
          {label ?? (structured ? "Structured Value (JSON)" : "Value")}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 font-mono text-[10px] text-mesh-subtle hover:border-cyan-500/40 hover:text-slate-100"
          aria-label={`Copy ${label ?? "value"}`}
        >
          {copied ? (
            <>
              <Check className="h-2.5 w-2.5 text-emerald-400" />
              <span>Copied</span>
            </>
          ) : (
            <>
              <Copy className="h-2.5 w-2.5" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      {structured ? (
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-cyan-200">
          {formatted}
        </pre>
      ) : (
        <div className="whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-cyan-200">
          {formatted}
        </div>
      )}
    </div>
  );
}
