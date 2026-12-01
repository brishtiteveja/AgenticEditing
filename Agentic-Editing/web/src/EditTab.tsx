import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { FootageIntake } from "./FootageIntake";
import { secs, size, tc } from "./format";
import type { Act } from "./ProjectView";
import { StageRail } from "./StageRail";
import { buildRuns, Timeline, type Run, type Seg } from "./Timeline";
import type { CutCue, Project, SourceLine, Stage } from "./types";
import { CopyCommand, Progress } from "./ui";

const HEAD: Partial<Record<Stage["status"], string>> = {
  waiting: "No cut yet",
  claude: "Waiting for Claude Code",
  fix: "The cut needs fixing",
  review: "Your review",
  approved: "Cut approved",
};
const SUB: Partial<Record<Stage["status"], string>> = {
  waiting: "The cut starts once the recording is transcribed.",
  claude: "Claude Code reads the transcript and writes the master cut into this project's folder. It shows up here as soon as the file lands.",
  fix: "The checker found cues that aren't word for word from the recording. Claude Code can fix them.",
  review: "Play the cut, drop or restore lines, then approve it. Nothing past this stage runs until you do.",
  approved: "Any change to the cut asks for your approval again.",
};
const LINE_TEXT = { uncut: "", kept: "Kept", trimmed: "Trimmed", dropped: "Dropped" } as const;

function counts(lines: SourceLine[]) {
  const c = { kept: 0, trimmed: 0, dropped: 0 };
  for (const l of lines) if (l.status !== "uncut") c[l.status] += 1;
  return c;
}

const LineList = memo(function LineList(props: {
  lines: SourceLine[];
  cues: CutCue[];
  currentN: number | null;
  canEdit: boolean;
  busy: boolean;
  following: boolean;
  onSeek: (t: number) => void;
  onDrop: (k: number) => void;
  onRestore: (n: number) => void;
}) {
  const current = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (props.following) current.current?.scrollIntoView({ block: "nearest" });
  }, [props.currentN, props.following]);

  return (
    <section className="lines" aria-label="Lines">
      <header className="lines-head">
        <h2>Lines</h2>
        <p className="muted">Every line Whisper heard, in recording order. Select a time to jump the player there.</p>
      </header>
      <ol>
        {props.lines.map((l) => {
          const covering = props.cues.filter((c) => c.matched && c.start < l.end - 0.001 && c.end > l.start + 0.001);
          return (
            <li
              key={l.n}
              ref={props.currentN === l.n ? current : undefined}
              className={`line ln-${l.status}${props.currentN === l.n ? " current" : ""}`}
            >
              <button type="button" className="line-time" onClick={() => props.onSeek(l.start)}>
                {tc(l.start)}
              </button>
              <p className="line-text">
                <span className="words">{l.text}</span>
                {l.unsure.length > 0 && (
                  <span className="unsure" title="Whisper was unsure of these words. Listen before trusting them.">
                    Whisper unsure: {l.unsure.join(", ")}
                  </span>
                )}
              </p>
              <span className="line-status">{LINE_TEXT[l.status]}</span>
              <span className="line-action">
                {props.canEdit &&
                  (l.status === "dropped" ? (
                    <button type="button" className="btn small" disabled={props.busy} onClick={() => props.onRestore(l.n)}>
                      Restore
                    </button>
                  ) : covering.length === 1 ? (
                    <button
                      type="button"
                      className="btn small ghost"
                      disabled={props.busy}
                      title={`Removes cue ${covering[0].k} from the cut`}
                      onClick={() => props.onDrop(covering[0].k)}
                    >
                      Drop
                    </button>
                  ) : (
                    <span className="muted" title="This line is split across several cues. Change it through Claude Code.">
                      Split
                    </span>
                  ))}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
});

function NextStep({ project, busy, onRun }: { project: Project; busy: boolean; onRun: (id: string) => void }) {
  const s = project.stages.find((x) => ["ready", "running", "failed"].includes(x.status) && (x.id === "01" || x.id === "02"));
  if (!s) return null;
  return (
    <section className="next-step">
      <h2 className="slate">{s.id === "01" ? "Make the proxy and audio" : "Transcribe the recording"}</h2>
      <p>
        {s.id === "01"
          ? "Makes a small copy the browser can play, extracts the audio for Whisper and draws the waveform. Your original file isn't touched."
          : "Runs Whisper on this Mac's GPU and times every word. The first run downloads the model, about 1.6 GB."}
      </p>
      {s.status === "running" && project.job ? (
        <div className="stage-progress wide">
          <Progress value={project.job.progress} />
          <span>{project.job.step}</span>
        </div>
      ) : (
        <button type="button" className="btn primary" disabled={busy} onClick={() => onRun(s.id)}>
          {s.status === "failed" ? "Try again" : s.id === "01" ? "Make proxy and audio" : "Transcribe"}
        </button>
      )}
      {s.status === "failed" && <p className="error">{s.detail}</p>}
    </section>
  );
}

export function EditTab({ project, act, busy, onProject }: {
  project: Project;
  act: Act;
  busy: boolean;
  onProject: (p: Project) => void;
}) {
  const slug = project.slug;
  const cut = project.cut;
  const s03 = project.stages.find((s) => s.id === "03")!;
  const video = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [cutIdx, setCutIdx] = useState<number | null>(null);
  const cutRef = useRef<number | null>(null);
  const programmatic = useRef(false);
  const timer = useRef<number | undefined>(undefined);

  const segKey = (cut?.master ?? []).map((c) => (c.matched ? `${c.k}:${c.start}:${c.end}` : "x")).join("|");
  const segs = useMemo<Seg[]>(
    () => (cut?.master ?? []).filter((c) => c.matched).map((c) => ({ start: c.start, end: c.end, k: c.k, text: c.text })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [segKey],
  );
  const lines = cut?.source ?? [];
  const droppedKey = lines
    .map((l) => l.spans.filter((s) => !s.kept).map((s) => `${s.start}-${s.end}`).join(","))
    .join("|");
  const runs = useMemo<Run[]>(
    () => buildRuns(segs, lines),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [segs, droppedKey],
  );
  const runsRef = useRef(runs);

  const leaveCut = useCallback(() => {
    window.clearTimeout(timer.current);
    cutRef.current = null;
    setCutIdx(null);
  }, []);

  useEffect(() => {
    runsRef.current = runs;
    if (cutRef.current !== null) leaveCut(); // the cut changed under the player
  }, [runs, leaveCut]);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const seekTo = useCallback((t: number) => {
    const v = video.current;
    if (!v) return;
    programmatic.current = true;
    v.currentTime = t;
  }, []);

  /**
   * While playing the cut: at the end of a run, splice to the next one. A timer set for the
   * run's end does the jump, because the browser can pause animation frames and a late jump
   * replays audio. The frame loop below is only a backup.
   */
  const advance = useCallback(() => {
    window.clearTimeout(timer.current);
    const v = video.current;
    const i = cutRef.current;
    const list = runsRef.current;
    if (!v || i === null || v.paused) return;
    let run = list[i];
    if (!run) {
      cutRef.current = null;
      setCutIdx(null);
      return;
    }
    if (v.currentTime >= run.end - 0.03) {
      if (i + 1 >= list.length) {
        v.pause();
        cutRef.current = null;
        setCutIdx(null);
        return;
      }
      run = list[i + 1];
      cutRef.current = i + 1;
      setCutIdx(i + 1);
      programmatic.current = true;
      v.currentTime = run.start;
    }
    const wait = (run.end - 0.03 - v.currentTime) / (v.playbackRate || 1);
    timer.current = window.setTimeout(advance, Math.max(10, wait * 1000));
  }, []);

  // The playhead follows the video every frame.
  useEffect(() => {
    let raf = 0;
    let last = -1;
    const tick = () => {
      const v = video.current;
      if (v) {
        const i = cutRef.current;
        const run = i !== null ? runsRef.current[i] : undefined;
        if (run && !v.paused && v.currentTime >= run.end - 0.03) advance();
        if (Math.abs(v.currentTime - last) > 0.03) {
          last = v.currentTime;
          setTime(last);
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [advance]);

  const onSeek = useCallback((t: number) => {
    leaveCut();
    seekTo(t);
  }, [leaveCut, seekTo]);

  const playCutFrom = useCallback((i: number, at?: number) => {
    const v = video.current;
    const list = runsRef.current;
    if (!v || !list[i]) return;
    cutRef.current = i;
    setCutIdx(i);
    seekTo(at ?? list[i].start);
    void v.play();
    advance();
  }, [seekTo, advance]);

  const stopCut = useCallback(() => {
    video.current?.pause();
    leaveCut();
  }, [leaveCut]);

  const onRun = useCallback((id: string) => void act(() => api.run(slug, id)), [act, slug]);
  const onDrop = useCallback((k: number) => void act(() => api.drop(slug, k)), [act, slug]);
  const onRestore = useCallback((n: number) => void act(() => api.restore(slug, n)), [act, slug]);

  const currentN = useMemo(() => lines.find((l) => time >= l.start && time < l.end + 0.2)?.n ?? null, [time, lines]);
  const c = cut?.hasMaster ? counts(lines) : null;
  const probe = project.probe;

  return (
    <div className="edit">
      <StageRail project={project} busy={busy} onRun={onRun} />
      <div className="edit-main">
        {!project.footage ? (
          <FootageIntake slug={slug} onProject={onProject} />
        ) : (
          <>
            <div className="monitor">
              <div className="viewer">
                {project.media.proxy ? (
                  <video
                    ref={video}
                    src={project.media.proxy}
                    poster={project.media.poster ?? undefined}
                    controls
                    playsInline
                    preload="metadata"
                    onPlay={() => {
                      setPlaying(true);
                      if (cutRef.current !== null) advance();
                    }}
                    onPause={() => setPlaying(false)}
                    onSeeking={() => {
                      if (!programmatic.current) leaveCut();
                    }}
                    onSeeked={() => {
                      programmatic.current = false;
                      if (cutRef.current !== null) advance(); // re-time the next splice from where the seek landed
                    }}
                  />
                ) : (
                  <div className="viewer-empty">
                    <p className="slate">{project.footage.name}</p>
                    <p className="muted">
                      {size(project.footage.bytes)}
                      {project.footage.linked ? ", linked from where it lives on this Mac" : ""}. The player appears once
                      stage 01 has made a playable proxy.
                    </p>
                  </div>
                )}
                {probe && (
                  <p className="viewer-meta">
                    <span>{tc(time)} / {tc(probe.duration)}</span>
                    <span>
                      {probe.width}×{probe.height}
                      {probe.fps ? `, ${probe.fps} fps` : ""}
                      {probe.video ? `, ${probe.video.toUpperCase()}` : ""}
                    </span>
                  </p>
                )}
              </div>

              <aside className={`cutpanel cp-${s03.status}`}>
                <p className="cp-stage">Stage 03, master cut</p>
                <h2 className="slate">{HEAD[s03.status] ?? s03.name}</h2>
                <p className="cp-sub">{SUB[s03.status] ?? s03.detail}</p>
                {cut?.hasMaster && c && (
                  <dl className="cp-figures">
                    <div>
                      <dt>Speech kept</dt>
                      <dd>{secs(cut.kept)} of {secs(cut.speech)}</dd>
                    </div>
                    <div>
                      <dt>Lines</dt>
                      <dd>{c.kept} kept, {c.trimmed} trimmed, {c.dropped} dropped</dd>
                    </div>
                  </dl>
                )}
                {cut && cut.errors.length > 0 && (
                  <ul className="cp-list cp-errors">
                    {cut.errors.map((e) => <li key={e}>{e}</li>)}
                  </ul>
                )}
                {cut && cut.warnings.length > 0 && (
                  <ul className="cp-list cp-warnings">
                    {cut.warnings.map((w) => <li key={w}>{w}</li>)}
                  </ul>
                )}
                {cut && cut.notes.length > 0 && (
                  <details className="cp-notes">
                    <summary>{cut.notes.length} {cut.notes.length === 1 ? "note" : "notes"} from the checker</summary>
                    <ul className="cp-list">{cut.notes.map((n) => <li key={n}>{n}</li>)}</ul>
                  </details>
                )}
                {segs.length > 0 && project.media.proxy && (
                  <div className="cp-actions">
                    {cutIdx === null ? (
                      <button type="button" className="btn primary" onClick={() => playCutFrom(0)}>Play the cut</button>
                    ) : (
                      <button type="button" className="btn" onClick={stopCut}>Stop</button>
                    )}
                    {s03.status === "review" && (
                      <button type="button" className="btn approve" disabled={busy} onClick={() => void act(() => api.approve(slug))}>
                        Approve cut
                      </button>
                    )}
                  </div>
                )}
                {s03.command && (s03.status === "claude" || s03.status === "fix") && (
                  <CopyCommand label="Ask Claude Code" command={s03.command} />
                )}
              </aside>
            </div>

            {cut ? (
              <>
                <Timeline
                  duration={cut.duration || probe?.duration || 0}
                  lines={lines}
                  runs={runs}
                  waveform={project.media.waveform}
                  time={time}
                  playing={playing}
                  cutIdx={cutIdx}
                  onSeek={onSeek}
                  onPlayCutFrom={playCutFrom}
                />
                <LineList
                  lines={lines}
                  cues={cut.master}
                  currentN={currentN}
                  canEdit={cut.hasMaster}
                  busy={busy}
                  following={playing}
                  onSeek={onSeek}
                  onDrop={onDrop}
                  onRestore={onRestore}
                />
              </>
            ) : (
              <NextStep project={project} busy={busy} onRun={onRun} />
            )}
          </>
        )}
      </div>
    </div>
  );
}
