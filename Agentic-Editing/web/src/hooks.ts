import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Project } from "./types";

export function useHash(): string {
  const [hash, setHash] = useState(() => location.hash);
  useEffect(() => {
    const onChange = () => setHash(location.hash);
    addEventListener("hashchange", onChange);
    return () => removeEventListener("hashchange", onChange);
  }, []);
  return hash;
}

/** The project, kept fresh by polling: files change underneath the app when Claude Code works. */
export function useProject(slug: string) {
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  const running = project?.job?.status === "running";

  const reload = useCallback(async () => {
    try {
      setProject(await api.get(slug));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [slug]);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    const id = setInterval(() => void reload(), running ? 1000 : 2500);
    return () => clearInterval(id);
  }, [reload, running]);

  return { project, setProject, error };
}
