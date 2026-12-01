import type { Project, ProjectSummary, Storyboard } from "./types";

async function errorText(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* not JSON */
  }
  return `The studio answered ${res.status}.`;
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    throw new Error("Can't reach the studio. Is it still running?");
  }
  if (!res.ok) throw new Error(await errorText(res));
  return (await res.json()) as T;
}

/** XHR instead of fetch: fetch can't report upload progress, and recordings can be gigabytes. */
function upload(url: string, form: FormData, onProgress: (fraction: number) => void): Promise<Project> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* not JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as Project);
      else reject(new Error((data as { detail?: string } | null)?.detail ?? `The upload failed (${xhr.status}).`));
    };
    xhr.onerror = () => reject(new Error("The upload was interrupted. Is the studio still running?"));
    xhr.send(form);
  });
}

const at = (slug: string) => `/api/projects/${encodeURIComponent(slug)}`;

export const api = {
  list: () => request<ProjectSummary[]>("GET", "/api/projects"),
  create: (name: string) => request<{ slug: string; name: string }>("POST", "/api/projects", { name }),
  get: (slug: string) => request<Project>("GET", at(slug)),
  linkFootage: (slug: string, path: string) => request<Project>("POST", `${at(slug)}/footage/link`, { path }),
  uploadFootage: (slug: string, file: File, onProgress: (f: number) => void) => {
    const form = new FormData();
    form.append("file", file);
    return upload(`${at(slug)}/footage`, form, onProgress);
  },
  run: (slug: string, stage: string) => request<Project>("POST", `${at(slug)}/stages/${stage}/run`),
  drop: (slug: string, k: number) => request<Project>("POST", `${at(slug)}/cut/drop/${k}`),
  restore: (slug: string, n: number) => request<Project>("POST", `${at(slug)}/cut/restore/${n}`),
  approve: (slug: string) => request<Project>("POST", `${at(slug)}/cut/approve`),
  saveBrief: (slug: string, text: string) => request<{ ok: boolean }>("PUT", `${at(slug)}/brief`, { text }),
  saveStoryboard: (slug: string, board: Storyboard) => request<Project>("PUT", `${at(slug)}/storyboard`, board),
  uploadAsset: (slug: string, shot: string, file: File) => {
    const form = new FormData();
    form.append("shot", shot);
    form.append("file", file);
    return request<{ asset: string }>("POST", `${at(slug)}/assets`, form);
  },
};
