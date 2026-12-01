import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import type { ProjectSummary } from "./types";

function nextText(p: ProjectSummary): string {
  const n = p.next;
  if (!n) return "Every stage is done.";
  switch (n.status) {
    case "claude": return `Waiting for Claude Code: ${n.name.toLowerCase()}`;
    case "review": return `Your review: ${n.name.toLowerCase()}`;
    case "fix": return `${n.name} needs fixes`;
    case "running": return `Running: ${n.name.toLowerCase()}`;
    case "failed": return `${n.name} failed. Open it to try again.`;
    case "later": return `Next: ${n.name.toLowerCase()}, not built yet`;
    default: return n.id === "00" ? "Add the recording" : `Next: ${n.name.toLowerCase()}`;
  }
}

/** Ten ticks, one per stage: a reel you can read at a glance. */
function Reel({ p }: { p: ProjectSummary }) {
  return (
    <div className="reel" aria-label={`${p.done} of ${p.total} stages done`}>
      {Array.from({ length: p.total }, (_, i) => (
        <span
          key={i}
          className={i < p.done ? "tick done" : i === p.done && p.next ? `tick next tick-${p.next.status}` : "tick"}
        />
      ))}
    </div>
  );
}

export function Projects() {
  const [items, setItems] = useState<ProjectSummary[] | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const load = () =>
      api.list().then(
        (x) => live && setItems(x),
        (e: Error) => live && setError(e.message),
      );
    void load();
    const id = setInterval(load, 4000);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      const p = await api.create(name);
      location.hash = `#/p/${p.slug}`;
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="page home">
      <header className="home-head">
        <h1 className="slate">Agentic Studio</h1>
        <p className="lede">
          Each project is a folder on this Mac. The studio runs the mechanical stages, Claude Code makes the editing
          calls, and nothing moves past a review gate until you approve it.
        </p>
      </header>

      <form className="new-project" onSubmit={create}>
        <label htmlFor="new-name">New project</label>
        <input
          id="new-name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Creator Grid launch video"
          autoComplete="off"
        />
        <button className="btn primary" type="submit" disabled={!name.trim()}>
          Create project
        </button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}

      {items && items.length === 0 && (
        <p className="empty">No projects yet. Name one above, then add a recording to it.</p>
      )}
      <ul className="bin">
        {items?.map((p) => (
          <li key={p.slug}>
            <a href={`#/p/${p.slug}`} className="bin-item">
              <div className="poster">
                {p.poster ? <img src={p.poster} alt="" /> : <span className="poster-empty">No recording yet</span>}
              </div>
              <div className="bin-body">
                <h2 className="slate">{p.name}</h2>
                <Reel p={p} />
                <p className="bin-next">{nextText(p)}</p>
                {p.shots > 0 && <p className="bin-shots">{p.shots} {p.shots === 1 ? "shot" : "shots"} planned</p>}
              </div>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
