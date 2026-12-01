import { memo, useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { clock } from "./format";
import type { SourceLine } from "./types";

export interface Seg { start: number; end: number; k: number; text: string }
/** Kept cues that follow each other in the source with nothing dropped between them, played as one stretch. */
export interface Run { start: number; end: number; cues: Seg[] }

/**
 * Stage 03 only decides which lines go, so the preview removes dropped material and keeps the
 * recording's own pauses. Stage 04 is where pauses get decided.
 */
export function buildRuns(segs: Seg[], lines: SourceLine[]): Run[] {
  const dropped = lines.flatMap((l) => l.spans.filter((s) => !s.kept).map((s) => [s.start, s.end] as const));
  const runs: Run[] = [];
  for (const s of segs) {
    const last = runs[runs.length - 1];
    const contiguous =
      last !== undefined && s.start >= last.end - 0.001 && !dropped.some(([a, b]) => a < s.start && b > last.end);
    if (contiguous) {
      last.end = s.end;
      last.cues.push(s);
    } else {
      runs.push({ start: s.start, end: s.end, cues: [s] });
    }
  }
  return runs;
}

const STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800];
const MAX_PPS = 240;
const runLength = (runs: Run[]) => runs.reduce((a, r) => a + (r.end - r.start), 0);

const Ruler = memo(function Ruler({ duration, pps, step }: { duration: number; pps: number; step: number }) {
  const ticks = [];
  for (let t = 0; t <= duration + 0.001; t += step) {
    ticks.push(
      <span key={t} className="tick-mark" style={{ left: t * pps }}>
        {clock(t)}
      </span>,
    );
  }
  return <div className="ruler">{ticks}</div>;
});

const SourceLane = memo(function SourceLane({ lines, pps }: { lines: SourceLine[]; pps: number }) {
  return (
    <div className="lane source-lane">
      {lines.map((l) => {
        const w = Math.max(2, (l.end - l.start) * pps);
        return (
          <div
            key={l.n}
            className={`line-block lb-${l.status}`}
            style={{ left: l.start * pps, width: w }}
            title={`#${l.n} ${l.text}`}
          >
            {l.status === "uncut"
              ? null
              : l.spans.map((s, i) => (
                  <span
                    key={i}
                    className={s.kept ? "span kept" : "span dropped"}
                    style={{ left: (s.start - l.start) * pps, width: Math.max(1, (s.end - s.start) * pps) }}
                  />
                ))}
            {w > 56 && <span className="lbl">{l.text}</span>}
          </div>
        );
      })}
    </div>
  );
});

const CutLane = memo(function CutLane({ runs, pps, onPick }: {
  runs: Run[];
  pps: number;
  onPick: (run: number, at: number) => void;
}) {
  const offsets: number[] = [];
  let acc = 0;
  for (const r of runs) {
    offsets.push(acc);
    acc += r.end - r.start;
  }
  return (
    <div className="lane cut-lane">
      <div className="film" style={{ width: acc * pps }}>
        {runs.map((r, i) =>
          r.cues.map((c) => {
            const w = Math.max(2, (c.end - c.start) * pps);
            return (
              <button
                key={c.k}
                type="button"
                className="cut-block"
                style={{ left: (offsets[i] + c.start - r.start) * pps, width: w }}
                title={`Play the cut from here: ${c.text}`}
                onClick={() => onPick(i, c.start)}
              >
                {w > 56 && <span className="lbl">{c.text}</span>}
              </button>
            );
          }),
        )}
        {offsets.slice(1).map((x, i) => (
          <span key={i} className="splice" style={{ left: x * pps }} title="Splice: dropped material was removed here" />
        ))}
      </div>
    </div>
  );
});

interface Props {
  duration: number;
  lines: SourceLine[];
  runs: Run[];
  waveform: string | null;
  time: number;
  playing: boolean;
  cutIdx: number | null;
  onSeek: (t: number) => void;
  onPlayCutFrom: (run: number, at: number) => void;
}

export function Timeline(p: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(900);
  const [zoom, setZoom] = useState<number | null>(null); // px per second; null fits the whole recording
  const scrubbing = useRef(false);

  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  const fit = Math.max(0.5, (width - 4) / Math.max(1, p.duration));
  const pps = zoom ?? fit;
  const total = Math.max(width - 4, p.duration * pps);
  const step = STEPS.find((s) => s * pps >= 64) ?? 1800;

  useEffect(() => {
    const el = scroller.current;
    if (!el || !p.playing) return;
    const x = p.time * pps;
    if (x < el.scrollLeft + 24 || x > el.scrollLeft + el.clientWidth - 48) {
      el.scrollLeft = Math.max(0, x - el.clientWidth / 3);
    }
  }, [p.time, p.playing, pps]);

  function timeAt(e: PointerEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    return Math.min(p.duration, Math.max(0, (e.clientX - rect.left) / pps));
  }

  let cutX: number | null = null;
  const run = p.cutIdx !== null ? p.runs[p.cutIdx] : undefined;
  if (run && p.cutIdx !== null) {
    cutX = (runLength(p.runs.slice(0, p.cutIdx)) + Math.min(run.end - run.start, Math.max(0, p.time - run.start))) * pps;
  }
  const splices = Math.max(0, p.runs.length - 1);

  return (
    <section className="timeline" aria-label="Timeline">
      <header className="tl-head">
        <h2>Timeline</h2>
        <ul className="legend">
          <li><span className="sw sw-kept" />Kept</li>
          <li><span className="sw sw-dropped" />Dropped</li>
          <li><span className="sw sw-uncut" />Not cut yet</li>
          <li><span className="sw sw-splice" />Splice</li>
        </ul>
        <div className="zoom">
          <button type="button" className="btn small ghost" onClick={() => setZoom(null)} disabled={zoom === null}>Fit</button>
          <button
            type="button"
            className="btn small ghost"
            aria-label="Zoom out"
            onClick={() => setZoom(pps / 1.6 <= fit ? null : pps / 1.6)}
            disabled={zoom === null}
          >
            −
          </button>
          <button
            type="button"
            className="btn small ghost"
            aria-label="Zoom in"
            onClick={() => setZoom(Math.min(MAX_PPS, pps * 1.6))}
            disabled={pps >= MAX_PPS}
          >
            +
          </button>
        </div>
      </header>
      <div className="tl-scroll" ref={scroller}>
        <div className="tl-canvas" style={{ width: total }}>
          <div
            className="tl-source"
            onPointerDown={(e) => {
              scrubbing.current = true;
              e.currentTarget.setPointerCapture(e.pointerId);
              p.onSeek(timeAt(e));
            }}
            onPointerMove={(e) => {
              if (scrubbing.current) p.onSeek(timeAt(e));
            }}
            onPointerUp={() => {
              scrubbing.current = false;
            }}
          >
            <Ruler duration={p.duration} pps={pps} step={step} />
            <div className="lane wave-lane">
              {p.waveform && <img src={p.waveform} alt="" draggable={false} style={{ width: p.duration * pps }} />}
            </div>
            <SourceLane lines={p.lines} pps={pps} />
            <div className="playhead" style={{ left: p.time * pps }} />
          </div>
          <div className="tl-cut-label">
            {p.runs.length
              ? `The cut, in playing order: ${clock(runLength(p.runs))} with the recording's own pauses, ${splices} ${splices === 1 ? "splice" : "splices"}. Stage 04 decides which pauses stay.`
              : "The cut, in playing order"}
          </div>
          {p.runs.length ? (
            <div className="tl-cut">
              <CutLane runs={p.runs} pps={pps} onPick={p.onPlayCutFrom} />
              {cutX !== null && <div className="playhead cut-playhead" style={{ left: cutX }} />}
            </div>
          ) : (
            <p className="tl-cut-empty">No cut yet.</p>
          )}
        </div>
      </div>
    </section>
  );
}
