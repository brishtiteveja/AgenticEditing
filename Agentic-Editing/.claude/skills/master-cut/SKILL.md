---
name: master-cut
description: Stage 03 of the agentic edit pipeline. Turns a video's Whisper transcript into cut/master.srt, the cues to keep in playing order with their source timecodes, then stops at a review gate. Use when the user asks to make, redo or revise the master cut for a video folder, or to remove retakes, false starts and dead air from footage.
---

# Stage 03: master cut

**In:** `<video>/cut/words.json`, the Whisper output from stage 02.
**Out:** `<video>/cut/master.srt`, checked, plus `<video>/cut/review.md` for the user.

This stage ends at a review gate. The user approves `master.srt` before stage 04 runs. Never start stage 04 on your own.

## If stage 02 hasn't run

From the project root, with the footage at `<video>/footage/<file>`:

```bash
mkdir -p <video>/audio <video>/cut
ffmpeg -v error -i <video>/footage/<file> -ac 1 -ar 16000 <video>/audio/audio.wav
.venv/bin/mlx_whisper <video>/audio/audio.wav --model mlx-community/whisper-large-v3-turbo \
  --word-timestamps True --output-format all --output-dir <video>/cut --output-name source
mv <video>/cut/source.json <video>/cut/words.json
```

## Steps

1. `.venv/bin/python -m pipeline.master_cut prepare <video>` writes `cut/transcript.md`.
2. Read all of `transcript.md` before cutting anything. Read `<video>/brief.md` too if it exists.
3. Write `cut/master.srt` by copying the cue blocks to keep, in playing order.
4. `.venv/bin/python -m pipeline.master_cut check <video> --fix`. Fix every error and run it again until it exits 0. Read the warnings and notes; each one is a question about your cut.
5. Present the gate (below) and stop.

## Cutting rules

- **Select, never write.** A cue's text must be the source words, in order. No rewording, no grammar fixes, no stitching words from different places. The checker rejects anything else, by design: it is what lets the user trust the cut.
- **One cue is one continuous stretch of speech.** To skip words in the middle, split the cue in two.
- **Trim by deleting words** from a cue's text and leaving its timecode. `--fix` moves the timecode onto the words you kept.
- **Retakes:** keep the last complete take unless an earlier one is clearly better delivered. Drop the others whole.
- **False starts:** drop a cue that breaks off when the next one restarts the same thought.
- **Hints are not decisions.** The `↳` lines in `transcript.md` flag likely retakes, false starts, long silences and words Whisper was unsure of. Judge each one. Never copy a `↳` line into `master.srt`.
- **Keep source order** unless the brief asks for a restructure.
- **Without a brief, make a clean cut:** remove retakes, false starts, and cues that are only filler (um, uh). Keep everything else. Cutting for length or dropping tangents needs a brief or the user's say-so.
- **Low-confidence words:** leave them in. Tell the user about any that could change the meaning.

## Presenting the gate

Tell the user, in a few lines:

- speech kept against speech in the source, from the first line of `review.md`. Silences between cues are not cut here: stage 04 decides them, so don't describe them as removed
- how many cues you dropped and trimmed
- every call they might disagree with: which take you kept and why, anything you cut that wasn't an obvious retake, any low-confidence word that matters

Point them to `cut/review.md` for the full cue-by-cue list, then ask for approval or changes. Changes go back through steps 3 and 4.
