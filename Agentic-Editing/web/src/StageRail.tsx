import type { Project } from "./types";
import { CopyCommand, Progress, STATUS_TEXT } from "./ui";

const WHO = { code: null, claude: "Claude Code's call", you: "Your call" } as const;

export function StageRail({ project, busy, onRun }: { project: Project; busy: boolean; onRun: (id: string) => void }) {
  const job = project.job;
  return (
    <nav className="rail" aria-label="Pipeline stages">
      <ol>
        {project.stages.map((s) => (
          <li key={s.id} className={`stage st-${s.status} who-${s.who}`}>
            <div className="stage-head">
              <span className="stage-n">{s.id}</span>
              <span className="stage-name">{s.name}</span>
              <span className={`chip chip-${s.status}`}>{STATUS_TEXT[s.status]}</span>
            </div>
            {s.status !== "later" && (
              <div className="stage-body">
                {WHO[s.who] && <p className="stage-who">{WHO[s.who]}</p>}
                <p className="stage-detail">{s.detail}</p>
                {s.status === "running" && job && (
                  <div className="stage-progress">
                    <Progress value={job.progress} />
                    {job.progress != null && <span>{Math.round(job.progress * 100)}%</span>}
                  </div>
                )}
                {s.status === "failed" && job?.log.length ? (
                  <details className="log">
                    <summary>What it printed</summary>
                    <pre>{job.log.join("\n")}</pre>
                  </details>
                ) : null}
                {s.action === "run" && (
                  <button type="button" className="btn" disabled={busy} onClick={() => onRun(s.id)}>
                    {s.status === "failed" ? "Try again" : s.id === "01" ? "Make proxy and audio" : "Transcribe"}
                  </button>
                )}
                {s.action === "claude" && s.command && <CopyCommand label="Ask Claude Code" command={s.command} />}
              </div>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
