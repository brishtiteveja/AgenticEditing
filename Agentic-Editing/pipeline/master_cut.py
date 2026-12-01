"""Stage 03: the master cut.

Claude reads cut/transcript.md and writes cut/master.srt: the cues to keep, in
the order the video should play, each carrying its source timecode. This module
does the deterministic work on either side of that judgment:

    prepare   cut/words.json -> cut/transcript.md   what Claude reads
    check     cut/master.srt -> cut/review.md       what you read at the gate

check anchors each cue on its words, not its timecode. A cue must be one
continuous stretch of source words, word for word; anything else is an error.
The timecode only says which take is meant when the same words were said more
than once, and --fix rewrites it to the exact word boundaries.

Run from the project root:
    .venv/bin/python -m pipeline.master_cut prepare videos/<name>
    .venv/bin/python -m pipeline.master_cut check videos/<name> --fix
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import srt

LOW_CONFIDENCE = 0.5   # Whisper word probability below this gets flagged
LONG_GAP = 1.0         # seconds of silence before a cue that gets flagged
TIME_TOLERANCE = 0.01  # seconds; Whisper word times move in 0.02 s steps
UNFINISHED = ("...", "…", "-", "—", "–")
HINT = "↳"        # the arrow that starts a hint line in transcript.md


def norm(s: str) -> str:
    """Lowercase letters and digits only, so spacing, punctuation and hyphens never block a match."""
    return "".join(ch for ch in s.lower() if ch.isalnum())


def _tokens(text: str) -> list[str]:
    return [t for t in (norm(x) for x in text.split()) if t]


@dataclass
class Word:
    i: int
    start: float
    end: float
    text: str
    prob: float
    cue: int  # index of the Whisper segment (source cue) it belongs to


class Source:
    """A Whisper transcript: its cues (segments) and every timed word."""

    def __init__(self, whisper: dict):
        self.cues: list[srt.Cue] = []
        self.words: list[Word] = []
        self.by_cue: list[list[Word]] = []
        for ci, seg in enumerate(whisper.get("segments", [])):
            self.cues.append(srt.Cue(float(seg["start"]), float(seg["end"]), seg["text"].strip()))
            mine = []
            for w in seg.get("words", []):
                word = Word(len(self.words), float(w["start"]), float(w["end"]),
                            w["word"].strip(), float(w.get("probability", 1.0)), ci)
                self.words.append(word)
                mine.append(word)
            self.by_cue.append(mine)
        self.keys = [norm(w.text) for w in self.words]

    @property
    def duration(self) -> float:
        return max((c.end for c in self.cues), default=0.0)

    @property
    def speech(self) -> float:
        """Seconds of speech: each source cue from its first word to its last, silences between cues excluded."""
        return sum(ws[-1].end - ws[0].start for ws in self.by_cue if ws)

    def find_runs(self, text: str) -> list[tuple[int, int]]:
        """Every (first, last) word-index span whose words spell `text` exactly."""
        target = norm(text)
        runs: list[tuple[int, int]] = []
        if not target:
            return runs
        for i, key in enumerate(self.keys):
            if not key or not target.startswith(key):
                continue
            acc = ""
            for j in range(i, len(self.keys)):
                acc += self.keys[j]
                if acc == target:
                    runs.append((i, j))
                    break
                if not target.startswith(acc):
                    break
        return runs


# ---------------------------------------------------------------- prepare

def _hints(source: Source, ci: int) -> list[str]:
    cue = source.cues[ci]
    hints = []
    if ci > 0:
        gap = cue.start - source.cues[ci - 1].end
        if gap >= LONG_GAP:
            hints.append(f"{gap:.1f} s of silence before")
    if cue.text.rstrip().endswith(UNFINISHED):
        hints.append("ends unfinished")
    mine, toks = norm(cue.text), _tokens(cue.text)
    for cj in range(ci + 1, min(ci + 3, len(source.cues))):
        theirs = norm(source.cues[cj].text)
        if len(mine) >= 4 and theirs.startswith(mine):
            hints.append(f"said again in #{cj + 1}" if theirs == mine else f"restarted in #{cj + 1}")
            break
        if len(toks) >= 3 and toks[:3] == _tokens(source.cues[cj].text)[:3]:
            hints.append(f"opens like #{cj + 1}")
            break
    unsure = [w for w in source.by_cue[ci] if w.prob < LOW_CONFIDENCE]
    if unsure:
        hints.append("unsure: " + ", ".join(f'"{w.text}" {w.prob:.2f}' for w in unsure))
    return hints


def transcript_md(source: Source, name: str) -> str:
    out = [
        f"# Source transcript: {name}",
        "",
        f"{source.duration:.1f} s · {len(source.cues)} cues · {len(source.words)} words. "
        "Every time is a source timecode.",
        "",
        "Copy the cue blocks to keep into master.srt, in the order the video should play. "
        "To trim a cue, delete words from its text and leave the timecode; `check --fix` snaps it. "
        f"Lines starting with {HINT} are pipeline hints: never copy them.",
        "",
    ]
    for ci, cue in enumerate(source.cues):
        out += [f"#{ci + 1}", f"{srt.format_time(cue.start)} --> {srt.format_time(cue.end)}", cue.text]
        hints = _hints(source, ci)
        if hints:
            out.append(f"{HINT} " + " · ".join(hints))
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------- check

@dataclass
class Match:
    cue: int     # 1-based position in master.srt
    first: int   # word indices, inclusive
    last: int
    start: float
    end: float
    takes: int   # how many places in the source say exactly these words


@dataclass
class Report:
    matches: list[Match] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    off: list[int] = field(default_factory=list)        # cues whose timecode is not on their words
    used: dict[int, int] = field(default_factory=dict)  # word index -> first cue that uses it

    @property
    def kept(self) -> float:
        return sum(m.end - m.start for m in self.matches)


def _short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def check(cues: list[srt.Cue], source: Source, tolerance: float = TIME_TOLERANCE) -> Report:
    r = Report()
    prev: Match | None = None
    for k, cue in enumerate(cues, 1):
        at = srt.format_time(cue.start)
        if HINT in cue.text:
            r.errors.append(f"cue {k} ({at}) contains a {HINT} hint line from transcript.md. Delete that line.")
            continue
        if not norm(cue.text):
            r.errors.append(f"cue {k} ({at}) has no words.")
            continue
        runs = source.find_runs(cue.text)
        if not runs:
            r.errors.append(
                f'cue {k} ({at}) "{_short(cue.text)}" is not one continuous stretch of source words. '
                "Check for typos or reworded text; to skip words in the middle, split it into two cues.")
            continue
        first, last = min(runs, key=lambda run: abs(source.words[run[0]].start - cue.start)
                          + abs(source.words[run[1]].end - cue.end))
        m = Match(k, first, last, source.words[first].start, source.words[last].end, len(runs))
        r.matches.append(m)

        if abs(cue.start - m.start) > tolerance or abs(cue.end - m.end) > tolerance:
            r.off.append(k)
        if m.takes > 1 and len(_tokens(cue.text)) >= 3:
            r.notes.append(f"cue {k}: these words occur {m.takes} times in the source; "
                           f"used the take at {srt.format_time(m.start)}, nearest the cue's timecode.")
        clash = sorted({r.used[i] for i in range(first, last + 1) if i in r.used})
        if clash:
            r.warnings.append(f"cue {k} repeats source words already used by cue {', '.join(map(str, clash))}.")
        for i in range(first, last + 1):
            r.used.setdefault(i, k)
        if prev is not None and first < prev.first:
            r.notes.append(f"cue {k} comes from earlier in the source than cue {prev.cue}: "
                           "the cut reorders the footage here.")
        prev = m
    return r


def snapped(cues: list[srt.Cue], report: Report) -> list[srt.Cue]:
    """The same cues with every matched timecode moved onto its exact word boundaries."""
    by_cue = {m.cue: m for m in report.matches}
    return [srt.Cue(by_cue[k].start, by_cue[k].end, c.text) if k in by_cue else c
            for k, c in enumerate(cues, 1)]


# ---------------------------------------------------------------- review

def _clock(t: float) -> str:
    m, s = divmod(t, 60)
    h, m = divmod(int(m), 60)
    return f"{h}:{m:02d}:{s:05.2f}" if h else f"{m:02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("|", "\\|")


def _strike(words: list[Word], covered: list[bool]) -> str:
    parts, run = [], []
    for w, c in zip(words, covered):
        if c:
            if run:
                parts.append(f"~~{_esc(' '.join(run))}~~")
                run = []
            parts.append(_esc(w.text))
        else:
            run.append(w.text)
    if run:
        parts.append(f"~~{_esc(' '.join(run))}~~")
    return " ".join(parts)


def review_md(source: Source, cues: list[srt.Cue], report: Report, name: str) -> str:
    rows, counts = [], {"kept": 0, "trimmed": 0, "dropped": 0}
    for ci, cue in enumerate(source.cues):
        words = [w for w in source.by_cue[ci] if source.keys[w.i]]
        covered = [w.i in report.used for w in words]
        if words and all(covered):
            status, text = "kept", _esc(cue.text)
        elif not any(covered):
            status, text = "dropped", f"~~{_esc(cue.text)}~~"
        else:
            status, text = "trimmed", _strike(words, covered)
        counts[status] += 1
        label = f"**{status}**" if status == "dropped" else status
        rows.append(f"| #{ci + 1} | {label} | {_clock(cue.start)} | {text} |")

    speech = source.speech
    pct = round(100 * report.kept / speech) if speech else 0
    out = [
        f"# Master cut review: {name}",
        "",
        f"**Speech kept: {report.kept:.1f} s of {speech:.1f} s ({pct}%).** "
        f"The source runs {source.duration:.1f} s; the silences between cues are stage 04's call.",
        "",
        f"{counts['kept']} source cues kept whole · {counts['trimmed']} trimmed · "
        f"{counts['dropped']} dropped · {len(cues)} cues in the cut.",
        "",
    ]
    for title, items in (("Fix before approving", report.errors), ("Check", report.warnings),
                         ("Notes", report.notes)):
        if items:
            out += [f"## {title}", ""] + [f"- {x}" for x in items] + [""]

    by_cue = {m.cue: m for m in report.matches}
    out += ["## The cut, in playing order", ""]
    for k, cue in enumerate(cues, 1):
        m = by_cue.get(k)
        where = _clock(m.start) if m else "not matched"
        out.append(f"{k}. `{where}` {cue.text}")
    out += ["", "## Source, cue by cue", "", "| Cue | Status | Source | Text |", "|---|---|---|---|"]
    out += rows
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m pipeline.master_cut",
                                description="Stage 03: prepare a transcript for cutting, or check a master cut.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare", help="write cut/transcript.md from cut/words.json")
    pr.add_argument("video_dir", type=Path)
    ch = sub.add_parser("check", help="check cut/master.srt against the source words and write cut/review.md")
    ch.add_argument("video_dir", type=Path)
    ch.add_argument("--fix", action="store_true", help="rewrite master.srt timecodes onto exact word boundaries")
    args = p.parse_args(argv)

    cut = args.video_dir / "cut"
    name = args.video_dir.resolve().name
    words_path = cut / "words.json"
    if not words_path.exists():
        print(f"No {words_path}. Run stage 02 (transcribe) first.", file=sys.stderr)
        return 2
    source = Source(json.loads(words_path.read_text()))

    if args.cmd == "prepare":
        (cut / "transcript.md").write_text(transcript_md(source, name))
        if not (cut / "source.srt").exists():
            (cut / "source.srt").write_text(srt.render(source.cues))
        print(f"{source.duration:.1f} s · {len(source.cues)} cues · {len(source.words)} words")
        print(f"wrote {cut / 'transcript.md'}")
        return 0

    master_path = cut / "master.srt"
    if not master_path.exists():
        print(f"No {master_path} yet. Write it from {cut / 'transcript.md'} first.", file=sys.stderr)
        return 2
    try:
        cues = srt.parse(master_path.read_text())
    except ValueError as e:
        print(f"{master_path} is not valid SRT: {e}", file=sys.stderr)
        return 1

    report = check(cues, source)
    if report.off:
        listed = ", ".join(map(str, report.off))
        if args.fix:
            master_path.write_text(srt.render(snapped(cues, report)))
            report.notes.insert(0, f"Snapped {len(report.off)} cue(s) onto their exact word boundaries: {listed}.")
        else:
            report.warnings.append(f"{len(report.off)} cue(s) have timecodes off their words ({listed}). "
                                   "Run check --fix to snap them.")
    review_path = cut / "review.md"
    review_path.write_text(review_md(source, cues, report, name))

    print(f"speech kept {report.kept:.1f} s of {source.speech:.1f} s · {len(cues)} cues · "
          f"{len(report.errors)} errors · {len(report.warnings)} warnings")
    for e in report.errors:
        print(f"error: {e}")
    for w in report.warnings:
        print(f"warning: {w}")
    print(f"review: {review_path}")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
