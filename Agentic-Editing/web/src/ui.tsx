import { useRef, useState } from "react";
import type { StageStatus } from "./types";

export const STATUS_TEXT: Record<StageStatus, string> = {
  done: "Done",
  ready: "Ready",
  running: "Running",
  failed: "Failed",
  waiting: "Waiting",
  claude: "Claude Code",
  fix: "Needs fixes",
  review: "Your review",
  approved: "Approved",
  later: "Not built",
};

export function CopyCommand({ label, command, compact = false }: { label: string; command: string; compact?: boolean }) {
  const [copied, setCopied] = useState(false);
  const text = useRef<HTMLElement>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      const sel = getSelection();
      if (sel && text.current) {
        const range = document.createRange();
        range.selectNodeContents(text.current);
        sel.removeAllRanges();
        sel.addRange(range);
      }
    }
  }

  return (
    <div className={compact ? "copy compact" : "copy"}>
      <span className="copy-label">{label}</span>
      <code ref={text}>{command}</code>
      <button type="button" className="btn small" onClick={copy}>
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

export function Progress({ value }: { value: number | null }) {
  const pct = value == null ? undefined : Math.round(value * 100);
  return (
    <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <div
        className={value == null ? "progress-bar indeterminate" : "progress-bar"}
        style={value == null ? undefined : { width: `${Math.max(2, value * 100)}%` }}
      />
    </div>
  );
}
