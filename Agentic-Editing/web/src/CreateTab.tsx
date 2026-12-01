import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Aspect, Project, Shot, ShotKind, ShotStatus, Storyboard } from "./types";
import { CopyCommand } from "./ui";

const KINDS: { value: ShotKind; label: string }[] = [
  { value: "talking-head", label: "Talking head" },
  { value: "screen", label: "Screen recording" },
  { value: "generated", label: "Generated" },
  { value: "plate", label: "Motion plate" },
];
const STATUSES: { value: ShotStatus; label: string }[] = [
  { value: "idea", label: "Idea" },
  { value: "ready", label: "Ready to make" },
  { value: "done", label: "Done" },
];
const isVideo = (url: string) => /\.(mp4|mov|webm)(\?|$)/i.test(url);
type SaveState = "saved" | "editing" | "saving" | "error";
const SAVE_TEXT: Record<SaveState, string> = {
  saved: "Saved",
  editing: "Editing",
  saving: "Saving",
  error: "Not saved. Is the studio running?",
};

/**
 * Local edits win over polling while they're unsaved; once saved, the server's copy
 * (which Claude Code may also be writing) flows back in.
 */
function useSynced<T>(server: T, save: (v: T) => Promise<unknown>, delay: number) {
  const [value, setValue] = useState(server);
  const [state, setState] = useState<SaveState>("saved");
  const version = useRef(0);
  const saved = useRef(0);
  const serverJson = JSON.stringify(server);

  useEffect(() => {
    if (version.current === saved.current) setValue(JSON.parse(serverJson) as T);
  }, [serverJson]);

  useEffect(() => {
    if (version.current === saved.current) return;
    const mine = version.current;
    setState("editing");
    const id = setTimeout(async () => {
      setState("saving");
      try {
        await save(value);
        saved.current = Math.max(saved.current, mine);
        setState(version.current === mine ? "saved" : "editing");
      } catch {
        setState("error");
      }
    }, delay);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  const update = (next: T) => {
    version.current += 1;
    setValue(next);
  };
  return [value, update, state] as const;
}

function ShotCard(props: {
  shot: Shot;
  index: number;
  count: number;
  aspect: Aspect;
  preview: string | null;
  onChange: (patch: Partial<Shot>) => void;
  onMove: (dir: -1 | 1) => void;
  onRemove: () => void;
  onAttach: (file: File) => void;
}) {
  const { shot } = props;
  const [confirm, setConfirm] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const id = (f: string) => `shot-${shot.id}-${f}`;
  const media = props.preview ?? shot.assetUrl ?? null;

  return (
    <li className={`shot shot-${shot.status}`}>
      <div className="frame" style={{ aspectRatio: props.aspect.replace(":", " / ") }}>
        {media ? (
          (shot.asset ? isVideo(shot.asset) : isVideo(media)) ? (
            <video src={media} muted playsInline controls preload="metadata" />
          ) : (
            <img src={media} alt={shot.title || `Shot ${props.index + 1}`} />
          )
        ) : (
          <p className="frame-prompt">{shot.prompt || "Describe what we see, or attach an image or clip."}</p>
        )}
        <span className="shot-n">{String(props.index + 1).padStart(2, "0")}</span>
      </div>
      <div className="shot-fields">
        <label className="sr" htmlFor={id("title")}>Title</label>
        <input
          id={id("title")}
          className="shot-title"
          value={shot.title}
          placeholder="Name this shot"
          onChange={(e) => props.onChange({ title: e.target.value })}
        />
        <div className="shot-row">
          <label htmlFor={id("kind")}>
            <span>Kind</span>
            <select id={id("kind")} value={shot.kind} onChange={(e) => props.onChange({ kind: e.target.value as ShotKind })}>
              {KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
          </label>
          <label htmlFor={id("duration")}>
            <span>Seconds</span>
            <input
              id={id("duration")}
              type="number"
              min={0}
              max={600}
              step={0.5}
              value={shot.duration}
              onChange={(e) => props.onChange({ duration: Number(e.target.value) })}
            />
          </label>
          <label htmlFor={id("status")}>
            <span>Status</span>
            <select id={id("status")} value={shot.status} onChange={(e) => props.onChange({ status: e.target.value as ShotStatus })}>
              {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </label>
        </div>
        <label htmlFor={id("script")}>
          <span>What's said</span>
          <textarea
            id={id("script")}
            rows={2}
            value={shot.script}
            placeholder="Voiceover or on-screen words"
            onChange={(e) => props.onChange({ script: e.target.value })}
          />
        </label>
        <label htmlFor={id("prompt")}>
          <span>What we see</span>
          <textarea
            id={id("prompt")}
            rows={3}
            value={shot.prompt}
            placeholder="The picture, framing and motion. This doubles as the prompt when a shot is generated."
            onChange={(e) => props.onChange({ prompt: e.target.value })}
          />
        </label>
      </div>
      <div className="shot-actions">
        <button type="button" className="btn small" onClick={() => file.current?.click()}>
          {shot.asset ? "Replace file" : "Attach file"}
        </button>
        <input
          ref={file}
          type="file"
          accept="image/*,video/mp4,video/quicktime,video/webm"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) props.onAttach(f);
            e.target.value = "";
          }}
        />
        <span className="spacer" />
        <button type="button" className="btn small ghost" aria-label="Move earlier" disabled={props.index === 0} onClick={() => props.onMove(-1)}>
          Earlier
        </button>
        <button type="button" className="btn small ghost" aria-label="Move later" disabled={props.index === props.count - 1} onClick={() => props.onMove(1)}>
          Later
        </button>
        {confirm ? (
          <button type="button" className="btn small danger" onClick={props.onRemove} onBlur={() => setConfirm(false)} autoFocus>
            Remove shot {props.index + 1}
          </button>
        ) : (
          <button type="button" className="btn small ghost" onClick={() => setConfirm(true)}>Remove</button>
        )}
      </div>
    </li>
  );
}

function newShot(): Shot {
  return { id: Math.random().toString(16).slice(2, 10), title: "", kind: "generated", script: "", prompt: "", duration: 4, status: "idea", asset: null };
}

export function CreateTab({ project, onProject }: { project: Project; onProject: (p: Project) => void }) {
  const slug = project.slug;
  const [brief, setBrief, briefState] = useSynced(project.brief, (t: string) => api.saveBrief(slug, t), 700);
  const [board, setBoard, boardState] = useSynced<Storyboard>(
    { aspect: project.storyboard.aspect, shots: project.storyboard.shots.map(({ assetUrl: _drop, ...s }) => s) },
    async (b) => onProject(await api.saveStoryboard(slug, b)),
    600,
  );
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const urls = Object.fromEntries(project.storyboard.shots.map((s) => [s.id, s.assetUrl ?? null]));

  const shots = board.shots;
  const setShots = (next: Shot[]) => setBoard({ ...board, shots: next });
  const total = shots.reduce((a, s) => a + (s.duration || 0), 0);

  async function attach(shot: Shot, file: File) {
    setError(null);
    try {
      const { asset } = await api.uploadAsset(slug, shot.id, file);
      setPreviews((p) => ({ ...p, [shot.id]: URL.createObjectURL(file) }));
      setShots(shots.map((s) => (s.id === shot.id ? { ...s, asset } : s)));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="create">
      <section className="brief">
        <header>
          <h2 className="slate">Brief</h2>
          <span className={`save save-${briefState}`}>{SAVE_TEXT[briefState]}</span>
        </header>
        <p className="muted">
          What the video is for, who it's for, how long it should run. Claude Code reads this when it cuts the recording
          and when it drafts the storyboard.
        </p>
        <label className="sr" htmlFor="brief-text">Brief</label>
        <textarea
          id="brief-text"
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
          placeholder="A 45-second launch video for brands. Hook in the first 3 seconds, then the two things they still do themselves, then the call to action."
        />
      </section>

      <section className="board">
        <header className="board-head">
          <h2 className="slate">Storyboard</h2>
          <span className="muted">
            {shots.length} {shots.length === 1 ? "shot" : "shots"}, {total.toFixed(1)} s
          </span>
          <label htmlFor="aspect" className="aspect">
            <span>Frame</span>
            <select id="aspect" value={board.aspect} onChange={(e) => setBoard({ ...board, aspect: e.target.value as Aspect })}>
              <option value="16:9">16:9 landscape</option>
              <option value="9:16">9:16 vertical</option>
              <option value="1:1">1:1 square</option>
            </select>
          </label>
          <span className={`save save-${boardState}`}>{SAVE_TEXT[boardState]}</span>
          <button type="button" className="btn primary" onClick={() => setShots([...shots, newShot()])}>Add shot</button>
        </header>
        <div className="board-help">
          <CopyCommand label="Ask Claude Code" command={`Draft the storyboard for ${project.path} from brief.md`} />
          <p className="muted">
            Generating images and clips isn't connected yet. Attach a file to a shot, or ask Claude Code to make one with
            the tools it has and attach it to the shot.
          </p>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {shots.length === 0 ? (
          <p className="empty">No shots yet. Add one, or ask Claude Code to draft the storyboard from the brief.</p>
        ) : (
          <ol className={board.aspect === "9:16" ? "shots tall" : "shots"}>
            {shots.map((s, i) => (
              <ShotCard
                key={s.id}
                shot={{ ...s, assetUrl: urls[s.id] }}
                index={i}
                count={shots.length}
                aspect={board.aspect}
                preview={previews[s.id] ?? null}
                onChange={(patch) => setShots(shots.map((x) => (x.id === s.id ? { ...x, ...patch } : x)))}
                onMove={(dir) => {
                  const next = [...shots];
                  const [moved] = next.splice(i, 1);
                  next.splice(i + dir, 0, moved);
                  setShots(next);
                }}
                onRemove={() => setShots(shots.filter((x) => x.id !== s.id))}
                onAttach={(f) => void attach(s, f)}
              />
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}
