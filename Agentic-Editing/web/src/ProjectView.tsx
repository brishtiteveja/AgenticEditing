import { useCallback, useState } from "react";
import { CreateTab } from "./CreateTab";
import { EditTab } from "./EditTab";
import { useProject } from "./hooks";
import type { Project } from "./types";
import { CopyCommand } from "./ui";

export type Act = (fn: () => Promise<Project>) => Promise<void>;

export function ProjectView({ slug, tab }: { slug: string; tab: "edit" | "create" }) {
  const { project, setProject, error } = useProject(slug);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const act: Act = useCallback(
    async (fn) => {
      setBusy(true);
      setActionError(null);
      try {
        setProject(await fn());
      } catch (e) {
        setActionError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [setProject],
  );

  if (!project) {
    return (
      <div className="page">
        {error ? (
          <>
            <p className="error">{error === "Not found." ? "There's no project at this address." : error}</p>
            <a href="#/">Back to projects</a>
          </>
        ) : (
          <p className="muted">Opening the project…</p>
        )}
      </div>
    );
  }

  return (
    <div className="project">
      <header className="topbar">
        <a href="#/" className="back">Projects</a>
        <h1 className="slate">{project.name}</h1>
        <nav className="tabs" aria-label="Project sections">
          <a href={`#/p/${slug}`} aria-current={tab === "edit" ? "page" : undefined}>Edit</a>
          <a href={`#/p/${slug}/create`} aria-current={tab === "create" ? "page" : undefined}>Create</a>
        </nav>
        <CopyCommand label="Folder" command={project.path} compact />
      </header>
      {error && <p className="banner warn">Lost touch with the studio: {error}</p>}
      {actionError && (
        <p className="banner error" role="alert">
          {actionError}
          <button type="button" className="btn small ghost" onClick={() => setActionError(null)}>Dismiss</button>
        </p>
      )}
      {tab === "edit" ? (
        <EditTab project={project} act={act} busy={busy} onProject={setProject} />
      ) : (
        <CreateTab project={project} onProject={setProject} />
      )}
    </div>
  );
}
