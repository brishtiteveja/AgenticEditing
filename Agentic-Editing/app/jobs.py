"""Background runs of the mechanical stages (01 probe & proxy, 02 transcribe).

Files are the truth: a stage counts as done only when its outputs exist, and each
output is written under a temporary name and moved into place when complete.
A job here only adds live progress on top. One job per project at a time.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.master_cut import Source, transcript_md

from . import projects

WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"
BIN = Path(sys.executable).parent
# Longest side at most 1280 px, both sides even (H.264 requires it).
PROXY_SCALE = ("scale='if(gt(iw,ih),trunc(min(1280,iw)/2)*2,-2)':"
               "'if(gt(iw,ih),-2,trunc(min(1280,ih)/2)*2)'")


class Busy(Exception):
    pass


@dataclass
class Job:
    slug: str
    stage: str
    status: str = "running"
    step: str = "Starting"
    progress: float | None = None
    started: float = field(default_factory=time.time)
    ended: float | None = None
    error: str | None = None
    log: deque = field(default_factory=lambda: deque(maxlen=200))

    def public(self) -> dict:
        return {"stage": self.stage, "status": self.status, "step": self.step, "progress": self.progress,
                "started": self.started, "ended": self.ended, "error": self.error, "log": list(self.log)[-12:]}


_jobs: dict[str, Job] = {}
_lock = threading.Lock()


def current(slug: str) -> dict | None:
    j = _jobs.get(slug)
    return j.public() if j else None


def start(slug: str, stage: str) -> dict:
    p = projects.folder(slug)
    runner = RUNNERS.get(stage)
    if not runner:
        raise projects.Invalid(f"Stage {stage} isn't run from the app.")
    st = {s["id"]: s for s in projects.stages(p, current(slug))}[stage]
    if st["status"] == "done":
        raise projects.Conflict(f"Stage {stage} is already done.")
    if st["status"] not in ("ready", "failed"):
        raise projects.Invalid(st["detail"])
    with _lock:
        j = _jobs.get(slug)
        if j and j.status == "running":
            raise Busy(f"Stage {j.stage} is still running.")
        job = Job(slug, stage)
        _jobs[slug] = job
    threading.Thread(target=_run, args=(job, p, runner), daemon=True).start()
    return job.public()


def _run(job: Job, p: Path, runner) -> None:
    try:
        runner(job, p)
        job.status, job.step, job.progress = "done", "Done", 1.0
    except Exception as e:  # noqa: BLE001 - any failure is reported to the UI, never swallowed
        job.status, job.error = "failed", str(e)
        job.log.append(f"error: {e}")
    finally:
        job.ended = time.time()


def _exec(job: Job, cmd: list, on_line=None) -> None:
    cmd = [str(c) for c in cmd]
    job.log.append("$ " + " ".join(Path(cmd[0]).name if i == 0 else c for i, c in enumerate(cmd)))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert proc.stdout
    for line in proc.stdout:  # text mode also splits on \r, so progress bars arrive line by line
        line = line.rstrip()
        if not line:
            continue
        if on_line:
            on_line(line)
        if not line.startswith(("out_time", "frame=", "fps=", "stream_", "bitrate=", "total_size=",
                                "speed=", "dup_frames=", "drop_frames=", "progress=")):
            job.log.append(line)
    if proc.wait():
        tail = " | ".join(list(job.log)[-3:])
        raise RuntimeError(f"{Path(cmd[0]).name} exited with code {proc.returncode}. {tail}")


def _tmp(path: Path) -> Path:
    return path.with_name(f"{path.stem}.tmp{path.suffix}")


def _ffmpeg_to(job: Job, args: list, dest: Path, on_line=None) -> None:
    tmp = _tmp(dest)
    _exec(job, ["ffmpeg", "-v", "error", "-y", *args, tmp], on_line)
    os.replace(tmp, dest)


def _stage_01(job: Job, p: Path) -> None:
    src = projects.footage(p)
    if not src:
        raise RuntimeError("No recording in this project yet.")
    for d in ("proxy", "audio", "cut"):
        (p / d).mkdir(exist_ok=True)

    job.step = "Reading the recording"
    probe = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                            str(src)], capture_output=True, text=True)
    if probe.returncode:
        raise RuntimeError(probe.stderr.strip() or "ffprobe could not read the recording.")
    info = json.loads(probe.stdout)
    duration = float(info.get("format", {}).get("duration") or 0)
    if not any(s.get("codec_type") == "audio" for s in info.get("streams", [])):
        raise RuntimeError("The recording has no audio track to transcribe.")

    job.step = "Extracting the audio"
    _ffmpeg_to(job, ["-i", src, "-vn", "-ac", "1", "-ar", "16000"], p / "audio/audio.wav")

    job.step = "Drawing the waveform"
    width = int(min(16000, max(1600, duration * 40)))
    _ffmpeg_to(job, ["-i", p / "audio/audio.wav", "-filter_complex",
                     f"showwavespic=s={width}x160:colors=0xC9D4D3", "-frames:v", "1"], p / "audio/waveform.png")

    job.step = "Grabbing a poster frame"
    _ffmpeg_to(job, ["-ss", f"{min(1.0, duration / 2):.2f}", "-i", src, "-frames:v", "1",
                     "-vf", "scale='min(640,iw)':-2"], p / "proxy/poster.jpg")

    job.step = "Making the playback proxy"
    job.progress = 0.0

    def progress(line: str) -> None:
        if line.startswith("out_time_us=") and duration:
            try:
                job.progress = min(0.99, int(line.split("=", 1)[1]) / 1e6 / duration)
            except ValueError:
                pass

    common = ["-i", src, "-map", "0:v:0", "-map", "0:a:0?", "-vf", PROXY_SCALE, "-c:a", "aac", "-b:a", "128k",
              "-movflags", "+faststart", "-progress", "pipe:1", "-nostats"]
    try:
        _ffmpeg_to(job, [*common, "-c:v", "h264_videotoolbox", "-b:v", "3000k"], p / "proxy/proxy.mp4", progress)
    except RuntimeError:
        job.log.append("Hardware encoder failed; retrying in software.")
        _ffmpeg_to(job, [*common, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26"],
                   p / "proxy/proxy.mp4", progress)
    # probe.json last: with it, every stage 01 file exists and the stage reads as done.
    projects._write_atomic(p / "cut/probe.json", json.dumps(info, indent=2))


_WHISPER_TIME = re.compile(r"\[(?:(\d+):)?(\d+):(\d+(?:\.\d+)?) -->")


def _stage_02(job: Job, p: Path) -> None:
    wav, cut = p / "audio/audio.wav", p / "cut"
    if not wav.is_file():
        raise RuntimeError("Run stage 01 first.")
    duration = float(json.loads((cut / "probe.json").read_text())["format"].get("duration") or 0)

    job.step = "Transcribing (the first run downloads the model)"
    job.progress = 0.0

    def progress(line: str) -> None:
        m = _WHISPER_TIME.search(line)
        if m and duration:
            h, mi, s = m.groups()
            t = int(h or 0) * 3600 + int(mi) * 60 + float(s)
            job.progress = min(0.99, t / duration)
            job.step = "Transcribing"

    _exec(job, [BIN / "mlx_whisper", wav, "--model", WHISPER_MODEL, "--word-timestamps", "True",
                "--output-format", "all", "--output-dir", cut, "--output-name", "source"], progress)

    job.step = "Preparing the transcript for Claude"
    src = Source(json.loads((cut / "source.json").read_text()))
    projects._write_atomic(cut / "transcript.md", transcript_md(src, p.name))
    os.replace(cut / "source.json", cut / "words.json")  # last: its presence marks stage 02 done


RUNNERS = {"01": _stage_01, "02": _stage_02}
