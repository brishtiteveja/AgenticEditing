export type StageStatus =
  | "done" | "ready" | "running" | "failed" | "waiting" | "claude" | "fix" | "review" | "approved" | "later";

export interface Stage {
  id: string;
  name: string;
  who: "code" | "claude" | "you";
  status: StageStatus;
  detail: string;
  action: "run" | "footage" | "claude" | "approve" | null;
  command: string | null;
}

export interface Span { start: number; end: number; kept: boolean }

export interface SourceLine {
  n: number;
  start: number;
  end: number;
  text: string;
  status: "uncut" | "kept" | "trimmed" | "dropped";
  spans: Span[];
  unsure: string[];
}

export interface CutCue { k: number; text: string; matched: boolean; start: number; end: number }

export interface CutState {
  duration: number;
  speech: number;
  kept: number;
  hasMaster: boolean;
  approved: boolean;
  errors: string[];
  warnings: string[];
  notes: string[];
  master: CutCue[];
  source: SourceLine[];
}

export interface Job {
  stage: string;
  status: "running" | "done" | "failed";
  step: string;
  progress: number | null;
  started: number;
  ended: number | null;
  error: string | null;
  log: string[];
}

export type ShotKind = "talking-head" | "screen" | "generated" | "plate";
export type ShotStatus = "idea" | "ready" | "done";
export type Aspect = "16:9" | "9:16" | "1:1";

export interface Shot {
  id: string;
  title: string;
  kind: ShotKind;
  script: string;
  prompt: string;
  duration: number;
  status: ShotStatus;
  asset: string | null;
  assetUrl?: string | null;
}

export interface Storyboard { aspect: Aspect; shots: Shot[] }

export interface Probe {
  duration: number;
  width: number | null;
  height: number | null;
  fps: number | null;
  video: string | null;
  audio: string | null;
}

export interface Project {
  slug: string;
  name: string;
  created: number;
  path: string;
  footage: { name: string; linked: boolean; bytes: number } | null;
  probe: Probe | null;
  media: { proxy: string | null; poster: string | null; waveform: string | null };
  stages: Stage[];
  cut: CutState | null;
  job: Job | null;
  storyboard: Storyboard;
  brief: string;
}

export interface ProjectSummary {
  slug: string;
  name: string;
  created: number;
  poster: string | null;
  done: number;
  total: number;
  next: { id: string; name: string; status: StageStatus } | null;
  shots: number;
}
