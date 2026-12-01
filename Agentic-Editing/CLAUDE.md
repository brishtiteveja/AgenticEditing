# Agentic-Editing

Claude-driven video editing. A local web app (Agentic Studio) is the cockpit; Claude Code makes the editing calls by writing files; DaVinci Resolve finishes.

**The folder is the project.** Every stage reads and writes files in `projects/<slug>/`. The app and Claude Code never talk to each other directly: the app re-reads the folder every couple of seconds, so a file Claude Code writes shows up in the app on its own.

## Run

- App: `./studio` → http://127.0.0.1:4610 (bound to this Mac only; it has no login).
- Tests: `.venv/bin/python -m pytest -q`
- Frontend dev with hot reload: `./studio` in one terminal, `cd web && npm run dev` in another → http://127.0.0.1:4611

## Layout

```
pipeline/       stage logic, no web code (srt.py, master_cut.py)
app/            FastAPI server: projects.py (folder layout, stage status), jobs.py (stages 01-02), server.py
web/            React app (Vite). Built into web/dist, which the server serves.
.claude/skills/ one skill per judgment stage (master-cut)
projects/       user projects, git-ignored
```

## A project folder

```
project.json            name, created
brief.md                what the video is for; read it before cutting or planning
footage/<file>          the recording (may be a symlink to the original)
proxy/proxy.mp4         stage 01, H.264 for the browser    proxy/poster.jpg
audio/audio.wav         stage 01, mono 16 kHz              audio/waveform.png
cut/probe.json          stage 01 (written last: marks the stage done)
cut/words.json          stage 02, Whisper JSON with word timings (written last)
cut/source.srt          stage 02
cut/transcript.md       what Claude reads for stage 03
cut/master.srt          stage 03, written by Claude Code (master-cut skill), adjusted in the app
cut/review.md           stage 03 check report
cut/approved.json       stage 03 gate: sha256 of the master.srt the user approved
create/storyboard.json  the Create tab's storyboard
create/assets/*         images and clips attached to shots
```

Stage status is derived from which files exist, never stored. Write outputs atomically (temp name, then rename) so a half-written file never reads as done.

## Stages

00 folder · 01 probe & proxy · 02 transcribe · **03 master cut (Claude, then the user's gate)** · 04 tighten edges · 05 build timeline · **06 plan visuals (Claude, gate)** · 07 render plates · 08 composite · 09 polish & export (user). 04-09 are not built.

- Never move past a gate the user hasn't approved. Stage 03 is approved when `cut/approved.json` holds the hash of the current `master.srt`; any edit to the cut clears it.
- Stage 04 must not hard-code "remove pauses over 0.2 s": in dialogue the pauses are the timing. Make it a per-video setting.

## Writing the storyboard

When asked to draft or change a storyboard, write `create/storyboard.json` in this shape (the app validates and cleans it on save):

```json
{
  "aspect": "16:9",
  "shots": [
    {
      "id": "a1b2c3d4",
      "title": "Hook",
      "kind": "talking-head",
      "script": "What's said: voiceover or on-screen words",
      "prompt": "What we see: picture, framing, motion. Doubles as the generation prompt.",
      "duration": 3.5,
      "status": "idea",
      "asset": null
    }
  ]
}
```

- `aspect`: `16:9`, `9:16` or `1:1`. `kind`: `talking-head`, `screen`, `generated`, `plate`. `status`: `idea`, `ready`, `done`. `duration` in seconds.
- `asset` is null or a path under `create/assets/` that exists. To attach something you made, save it in `create/assets/` and set the path.
- Keep existing shot `id`s when editing; new shots get a short random hex id.
