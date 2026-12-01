"""Project folders. The folder is the project: every stage reads and writes files here,
so the web app and Claude Code always see the same state.

projects/<slug>/
  project.json            name, created
  brief.md                what the video is for; read by Claude Code skills
  footage/<file>          the recording (an upload, or a link to a file on this Mac)
  proxy/proxy.mp4         stage 01: small H.264 copy the browser can play
  proxy/poster.jpg        stage 01
  audio/audio.wav         stage 01: mono 16 kHz for Whisper
  audio/waveform.png      stage 01
  cut/probe.json          stage 01
  cut/words.json          stage 02: Whisper output with word timings (plus source.srt)
  cut/transcript.md       stage 02/03: what Claude reads
  cut/master.srt          stage 03: written by Claude Code, adjusted in the app
  cut/approved.json       stage 03 gate: hash of the master.srt you approved
  create/storyboard.json  Create tab
  create/assets/*         images and clips attached to shots
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import BinaryIO

from pipeline import srt
from pipeline.master_cut import Source, check

REPO = Path(__file__).resolve().parent.parent
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".mxf", ".avi"}
ASSET_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".webm"}
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
KINDS = ("talking-head", "screen", "generated", "plate")
SHOT_STATUS = ("idea", "ready", "done")
ASPECTS = ("16:9", "9:16", "1:1")
SERVABLE = ("proxy/", "audio/waveform.png", "create/assets/")

STAGES = [
    ("00", "Project folder", "code"),
    ("01", "Probe & proxy", "code"),
    ("02", "Transcribe", "code"),
    ("03", "Master cut", "claude"),
    ("04", "Tighten edges", "code"),
    ("05", "Build timeline", "code"),
    ("06", "Plan the visuals", "claude"),
    ("07", "Render plates", "code"),
    ("08", "Composite", "code"),
    ("09", "Polish & export", "you"),
]
STAGE01_FILES = ("cut/probe.json", "audio/audio.wav", "audio/waveform.png", "proxy/poster.jpg", "proxy/proxy.mp4")


class NotFound(Exception):
    pass


class Invalid(Exception):
    pass


class Conflict(Exception):
    pass


# ---------------------------------------------------------------- folders

def root() -> Path:
    r = Path(os.environ.get("STUDIO_PROJECTS", REPO / "projects"))
    r.mkdir(parents=True, exist_ok=True)
    return r


def folder(slug: str) -> Path:
    if not SLUG.match(slug or ""):
        raise NotFound(slug)
    p = root() / slug
    if not (p / "project.json").is_file():
        raise NotFound(slug)
    return p


def display_path(p: Path) -> str:
    """How Claude Code should refer to the project: relative to the repo when it lives there."""
    try:
        return str(p.resolve().relative_to(REPO))
    except ValueError:
        return str(p.resolve())


def create(name: str) -> dict:
    name = (name or "").strip()[:120]
    if not name:
        raise Invalid("Give the project a name.")
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "project"
    slug, n = base, 2
    while (root() / slug).exists():
        slug, n = f"{base}-{n}", n + 1
    p = root() / slug
    for d in ("footage", "proxy", "audio", "cut", "create/assets"):
        (p / d).mkdir(parents=True, exist_ok=True)
    (p / "project.json").write_text(json.dumps({"name": name, "created": time.time()}, indent=2))
    return {"slug": slug, "name": name}


def meta(p: Path) -> dict:
    return json.loads((p / "project.json").read_text())


def footage(p: Path) -> Path | None:
    d = p / "footage"
    if not d.is_dir():
        return None
    for f in sorted(d.iterdir()):
        if f.suffix.lower() in VIDEO_EXT and f.exists():  # exists() is False for a broken link
            return f
    return None


def _write_atomic(path: Path, data: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data)
    os.replace(tmp, path)


def add_footage(slug: str, filename: str, stream: BinaryIO) -> None:
    p = folder(slug)
    if footage(p):
        raise Conflict("This project already has its recording. Start a new project for another one.")
    ext = Path(filename or "").suffix.lower()
    if ext not in VIDEO_EXT:
        raise Invalid(f"That isn't a video file this app reads ({', '.join(sorted(VIDEO_EXT))}).")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)
    dest = p / "footage" / safe
    tmp = dest.with_name(dest.name + ".part")
    with open(tmp, "wb") as out:
        shutil.copyfileobj(stream, out, 8 * 1024 * 1024)
    os.replace(tmp, dest)


def link_footage(slug: str, path: str) -> None:
    """Point the project at a file already on this Mac instead of copying gigabytes."""
    p = folder(slug)
    if footage(p):
        raise Conflict("This project already has its recording. Start a new project for another one.")
    src = Path(path.strip()).expanduser()
    if not src.is_file():
        raise Invalid(f"No file at {path}.")
    if src.suffix.lower() not in VIDEO_EXT:
        raise Invalid(f"That isn't a video file this app reads ({', '.join(sorted(VIDEO_EXT))}).")
    os.symlink(src.resolve(), p / "footage" / src.name)


def servable(slug: str, rel: str) -> Path:
    """A file the browser may load: only proxies, the waveform and shot assets, never anything else."""
    p = folder(slug).resolve()
    target = (p / rel).resolve()
    if not rel.startswith(SERVABLE) or not target.is_relative_to(p) or not target.is_file():
        raise NotFound(rel)
    return target


def _url(p: Path, rel: str) -> str | None:
    f = p / rel
    if not f.is_file():
        return None
    return f"/api/projects/{p.name}/files/{rel}?v={f.stat().st_mtime_ns}"


# ---------------------------------------------------------------- cut state

_cut_cache: dict[str, tuple[tuple, dict]] = {}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cut_state(p: Path) -> dict | None:
    """The source transcript, the master cut and its check, shaped for the timeline. None before stage 02."""
    words, master, approved = p / "cut/words.json", p / "cut/master.srt", p / "cut/approved.json"
    if not words.is_file():
        return None
    mtime = lambda f: f.stat().st_mtime_ns if f.is_file() else 0  # noqa: E731
    key = (mtime(words), mtime(master), mtime(approved))
    cached = _cut_cache.get(str(p))
    if cached and cached[0] == key:
        return cached[1]

    src = Source(json.loads(words.read_text()))
    state = {"duration": src.duration, "speech": src.speech, "kept": 0.0, "hasMaster": master.is_file(),
             "approved": False, "errors": [], "warnings": [], "notes": [], "master": [], "source": []}
    used: dict[int, int] = {}
    if master.is_file():
        try:
            cues = srt.parse(master.read_text())
        except ValueError as e:
            state["errors"].append(f"master.srt is not valid SRT: {e}")
            cues = []
        report = check(cues, src)
        used = report.used
        by_cue = {m.cue: m for m in report.matches}
        state.update(kept=report.kept, errors=state["errors"] + report.errors,
                     warnings=report.warnings, notes=report.notes)
        if report.off:
            state["warnings"].append(f"{len(report.off)} cue(s) have timecodes off their words. "
                                     "The timeline uses the word times; Claude Code can run check --fix.")
        for k, c in enumerate(cues, 1):
            m = by_cue.get(k)
            state["master"].append({"k": k, "text": c.text, "matched": m is not None,
                                    "start": m.start if m else c.start, "end": m.end if m else c.end})
        if approved.is_file() and not state["errors"]:
            state["approved"] = json.loads(approved.read_text()).get("sha256") == _sha(master)

    for ci, cue in enumerate(src.cues):
        ws = [w for w in src.by_cue[ci] if src.keys[w.i]]
        spans: list[dict] = []
        for w in ws:
            kept = w.i in used
            if spans and spans[-1]["kept"] == kept:
                spans[-1]["end"] = w.end
            else:
                spans.append({"start": w.start, "end": w.end, "kept": kept})
        if not master.is_file():
            status = "uncut"
        elif ws and all(s["kept"] for s in spans):
            status = "kept"
        elif not any(s["kept"] for s in spans):
            status = "dropped"
        else:
            status = "trimmed"
        state["source"].append({"n": ci + 1, "start": cue.start, "end": cue.end, "text": cue.text,
                                "status": status, "spans": spans,
                                "unsure": [w.text for w in src.by_cue[ci] if w.prob < 0.5]})
    _cut_cache[str(p)] = (key, state)
    return state


def drop_cue(slug: str, k: int) -> None:
    master = folder(slug) / "cut/master.srt"
    if not master.is_file():
        raise Invalid("There is no master cut yet.")
    cues = srt.parse(master.read_text())
    if not 1 <= k <= len(cues):
        raise Invalid(f"The cut has no cue {k}.")
    del cues[k - 1]
    _write_atomic(master, srt.render(cues))


def restore_cue(slug: str, n: int) -> None:
    """Put a dropped source line back, whole, after the last cut cue that comes before it in the source."""
    p = folder(slug)
    master = p / "cut/master.srt"
    if not master.is_file():
        raise Invalid("There is no master cut yet.")
    src = Source(json.loads((p / "cut/words.json").read_text()))
    if not 1 <= n <= len(src.cues):
        raise Invalid(f"The source has no line {n}.")
    words = [w for w in src.by_cue[n - 1] if src.keys[w.i]]
    if not words:
        raise Invalid("That line has no words.")
    cues = srt.parse(master.read_text())
    report = check(cues, src)
    if any(w.i in report.used for w in words):
        raise Conflict("Part of this line is already in the cut.")
    new = srt.Cue(words[0].start, words[-1].end, " ".join(w.text for w in src.by_cue[n - 1]))
    by_cue = {m.cue: m for m in report.matches}
    pos = 0
    for k in range(1, len(cues) + 1):
        if k in by_cue and by_cue[k].start < new.start:
            pos = k
    cues.insert(pos, new)
    _write_atomic(master, srt.render(cues))


def approve(slug: str) -> None:
    p = folder(slug)
    state = cut_state(p)
    if not state or not state["hasMaster"]:
        raise Invalid("There is no master cut to approve yet.")
    if state["errors"]:
        raise Invalid("Fix the errors in the cut before approving it.")
    _write_atomic(p / "cut/approved.json",
                  json.dumps({"sha256": _sha(p / "cut/master.srt"), "approved_at": time.time()}, indent=2))


# ---------------------------------------------------------------- stages

def stages(p: Path, job: dict | None) -> list[dict]:
    has = lambda rel: (p / rel).is_file()  # noqa: E731
    running = job["stage"] if job and job["status"] == "running" else None
    failed = job["stage"] if job and job["status"] == "failed" else None
    s01 = all(has(f) for f in STAGE01_FILES)
    s02 = has("cut/words.json")
    cut = cut_state(p)

    def stage(sid: str, status: str, detail: str, action: str | None = None, command: str | None = None):
        name, who = next((n, w) for i, n, w in STAGES if i == sid)
        return {"id": sid, "name": name, "who": who, "status": status, "detail": detail,
                "action": action, "command": command}

    def runnable(sid: str, done: bool, ready: bool, done_text: str, ready_text: str, wait_text: str):
        if done:
            return stage(sid, "done", done_text)
        if running == sid:
            return stage(sid, "running", job["step"])
        if failed == sid:
            return stage(sid, "failed", job["error"] or "It stopped with an error.", "run")
        if ready:
            return stage(sid, "ready", ready_text, "run")
        return stage(sid, "waiting", wait_text)

    f = footage(p)
    out = [stage("00", "done", f.name) if f else stage("00", "ready", "Add the recording.", "footage")]
    out.append(runnable("01", s01, bool(f), "Proxy, audio and waveform made.",
                        "Make a playable proxy, the audio and a waveform.", "Needs the recording."))
    out.append(runnable("02", s02, s01, "Word-timed transcript ready.",
                        "Transcribe with Whisper on this Mac's GPU.", "Needs stage 01."))
    claude_cmd = f"Make the master cut for {display_path(p)}"
    if not cut:
        out.append(stage("03", "waiting", "Needs the transcript."))
    elif not cut["hasMaster"]:
        out.append(stage("03", "claude", "Waiting for Claude Code to write the cut.", "claude", claude_cmd))
    elif cut["errors"]:
        out.append(stage("03", "fix", f"{len(cut['errors'])} problem(s) in master.srt.", "claude",
                         f"Fix the master cut for {display_path(p)}: run check and fix every error"))
    elif cut["approved"]:
        out.append(stage("03", "approved", "You approved this cut."))
    else:
        out.append(stage("03", "review", "Your review: play the cut, adjust it, approve it.", "approve"))
    for sid in ("04", "05", "06", "07", "08", "09"):
        out.append(stage(sid, "later", "Not built yet."))
    return out


def _probe_summary(p: Path) -> dict | None:
    f = p / "cut/probe.json"
    if not f.is_file():
        return None
    info = json.loads(f.read_text())
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps = None
    if v.get("r_frame_rate") and "/" in v["r_frame_rate"]:
        num, den = v["r_frame_rate"].split("/")
        fps = round(int(num) / int(den), 3) if int(den) else None
    return {"duration": float(info.get("format", {}).get("duration") or 0), "width": v.get("width"),
            "height": v.get("height"), "fps": fps, "video": v.get("codec_name"), "audio": a.get("codec_name")}


# ---------------------------------------------------------------- create

def load_storyboard(p: Path) -> dict:
    f = p / "create/storyboard.json"
    return json.loads(f.read_text()) if f.is_file() else {"aspect": "16:9", "shots": []}


def save_storyboard(slug: str, data: dict) -> dict:
    p = folder(slug)
    if not isinstance(data, dict) or not isinstance(data.get("shots"), list):
        raise Invalid("A storyboard needs a list of shots.")
    shots = []
    for s in data["shots"][:500]:
        if not isinstance(s, dict):
            raise Invalid("Every shot must be an object.")
        asset = s.get("asset")
        if not (isinstance(asset, str) and asset.startswith("create/assets/") and ".." not in asset
                and (p / asset).is_file()):
            asset = None
        try:
            duration = min(600.0, max(0.0, float(s.get("duration") or 0)))
        except (TypeError, ValueError):
            duration = 0.0
        shots.append({
            "id": str(s.get("id") or secrets.token_hex(4))[:32],
            "title": str(s.get("title") or "")[:200],
            "kind": s.get("kind") if s.get("kind") in KINDS else "generated",
            "script": str(s.get("script") or "")[:4000],
            "prompt": str(s.get("prompt") or "")[:4000],
            "duration": duration,
            "status": s.get("status") if s.get("status") in SHOT_STATUS else "idea",
            "asset": asset,
        })
    clean = {"aspect": data.get("aspect") if data.get("aspect") in ASPECTS else "16:9", "shots": shots}
    _write_atomic(p / "create/storyboard.json", json.dumps(clean, indent=2))
    return clean


def save_asset(slug: str, shot_id: str, filename: str, stream: BinaryIO) -> str:
    p = folder(slug)
    ext = Path(filename or "").suffix.lower()
    if ext not in ASSET_EXT:
        raise Invalid(f"Shots take images or clips ({', '.join(sorted(ASSET_EXT))}).")
    safe_id = re.sub(r"[^A-Za-z0-9-]+", "", shot_id)[:32] or "shot"
    rel = f"create/assets/{safe_id}-{secrets.token_hex(3)}{ext}"
    (p / "create/assets").mkdir(parents=True, exist_ok=True)
    with open(p / rel, "wb") as out:
        shutil.copyfileobj(stream, out, 8 * 1024 * 1024)
    return rel


def read_brief(p: Path) -> str:
    f = p / "brief.md"
    return f.read_text() if f.is_file() else ""


def write_brief(slug: str, text: str) -> None:
    if len(text) > 100_000:
        raise Invalid("The brief is too long (100 KB max).")
    _write_atomic(folder(slug) / "brief.md", text)


# ---------------------------------------------------------------- views

def detail(slug: str, job: dict | None) -> dict:
    p = folder(slug)
    m = meta(p)
    f = footage(p)
    board = load_storyboard(p)
    for shot in board["shots"]:
        shot["assetUrl"] = _url(p, shot["asset"]) if shot.get("asset") else None
    return {
        "slug": slug, "name": m["name"], "created": m["created"], "path": display_path(p),
        "footage": {"name": f.name, "linked": f.is_symlink(), "bytes": f.stat().st_size} if f else None,
        "probe": _probe_summary(p),
        "media": {"proxy": _url(p, "proxy/proxy.mp4"), "poster": _url(p, "proxy/poster.jpg"),
                  "waveform": _url(p, "audio/waveform.png")},
        "stages": stages(p, job),
        "cut": cut_state(p),
        "job": job,
        "storyboard": board,
        "brief": read_brief(p),
    }


def summary(p: Path, job: dict | None) -> dict:
    st = stages(p, job)
    nxt = next((s for s in st if s["status"] not in ("done", "approved")), None)
    return {"slug": p.name, "name": meta(p)["name"], "created": meta(p)["created"],
            "poster": _url(p, "proxy/poster.jpg"),
            "done": sum(s["status"] in ("done", "approved") for s in st), "total": len(st),
            "next": {"id": nxt["id"], "name": nxt["name"], "status": nxt["status"]} if nxt else None,
            "shots": len(load_storyboard(p)["shots"])}


def list_all(jobs_for) -> list[dict]:
    items = [summary(p, jobs_for(p.name)) for p in root().iterdir() if (p / "project.json").is_file()]
    return sorted(items, key=lambda x: x["created"], reverse=True)
