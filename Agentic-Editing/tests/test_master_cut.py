import json

from pipeline import srt
from pipeline.master_cut import Source, check, main, review_md, snapped, transcript_md


def whisper(segments):
    """Build Whisper-shaped JSON from lists of (word, start, end[, probability])."""
    out = []
    for words in segments:
        ws = [{"word": " " + w[0], "start": w[1], "end": w[2],
               "probability": w[3] if len(w) > 3 else 0.99} for w in words]
        out.append({"start": ws[0]["start"], "end": ws[-1]["end"],
                    "text": " " + " ".join(w[0] for w in words), "words": ws})
    return {"language": "en", "segments": out}


DATA = whisper([
    [("Hi,", 0.0, 0.3), ("I'm", 0.4, 0.6), ("Andy.", 0.6, 1.0)],
    [("Let", 2.5, 2.6), ("me", 2.6, 2.7), ("show", 2.7, 2.9), ("you...", 2.9, 3.2)],
    [("Let", 3.5, 3.6), ("me", 3.6, 3.7), ("show", 3.7, 3.9), ("you", 3.9, 4.0),
     ("the", 4.0, 4.1), ("kitchen.", 4.1, 4.6)],
    [("Um,", 5.0, 5.2, 0.3), ("this", 5.3, 5.5), ("is", 5.5, 5.6), ("end-to-end.", 5.6, 6.2)],
])
SRC = Source(DATA)
Cue = srt.Cue


def test_exact_copy_passes_clean():
    r = check([Cue(0.0, 1.0, "Hi, I'm Andy."), Cue(3.5, 4.6, "Let me show you the kitchen.")], SRC)
    assert (r.errors, r.warnings, r.off) == ([], [], [])
    assert round(r.kept, 2) == 2.1


def test_reworded_text_is_rejected():
    r = check([Cue(0.0, 1.0, "Hi, I am Andy.")], SRC)
    assert len(r.errors) == 1 and "not one continuous stretch" in r.errors[0]


def test_skipping_words_in_the_middle_is_rejected():
    r = check([Cue(3.5, 4.6, "Let me show the kitchen.")], SRC)
    assert r.errors and "split it into two cues" in r.errors[0]


def test_trimmed_cue_snaps_onto_kept_words():
    cues = [Cue(5.0, 6.2, "this is end to end")]  # hyphens and punctuation differ from the source
    r = check(cues, SRC)
    assert r.errors == [] and r.off == [1]
    assert snapped(cues, r) == [Cue(5.3, 6.2, "this is end to end")]


def test_retake_uses_the_take_nearest_the_timecode():
    first = check([Cue(2.5, 3.2, "Let me show you")], SRC).matches[0]
    second = check([Cue(3.5, 4.0, "Let me show you")], SRC).matches[0]
    assert (first.start, first.takes) == (2.5, 2)
    assert (second.start, second.end) == (3.5, 4.0)


def test_reorder_is_noted_and_reuse_is_warned():
    reorder = check([Cue(3.5, 4.6, "Let me show you the kitchen."), Cue(0.0, 1.0, "Hi, I'm Andy.")], SRC)
    assert any("reorders the footage" in n for n in reorder.notes)
    reuse = check([Cue(0.0, 1.0, "Hi, I'm Andy."), Cue(0.0, 1.0, "Hi, I'm Andy.")], SRC)
    assert reuse.warnings == ["cue 2 repeats source words already used by cue 1."]


def test_copied_hint_line_is_caught():
    r = check([Cue(0.0, 1.0, "Hi, I'm Andy. ↳ restarted in #3")], SRC)
    assert r.errors and "hint line" in r.errors[0]


def test_transcript_flags_false_start_gap_and_low_confidence():
    md = transcript_md(SRC, "test")
    block2 = md.split("#2\n", 1)[1].split("\n\n", 1)[0]
    assert "ends unfinished" in block2 and "restarted in #3" in block2 and "1.5 s of silence before" in block2
    assert '"Um," 0.30' in md


def test_review_marks_kept_trimmed_and_dropped():
    cues = [Cue(0.0, 1.0, "Hi, I'm Andy."), Cue(3.5, 4.6, "Let me show you the kitchen."),
            Cue(5.3, 6.2, "this is end-to-end.")]
    md = review_md(SRC, cues, check(cues, SRC), "test")
    assert "Speech kept: 3.0 s of 4.0 s (75%)" in md
    assert "2 source cues kept whole · 1 trimmed · 1 dropped" in md
    assert "| #2 | **dropped** | 00:02.50 | ~~Let me show you...~~ |" in md
    assert "| #4 | trimmed | 00:05.00 | ~~Um,~~ this is end-to-end. |" in md


def test_cli_prepare_then_check_and_fix(tmp_path, capsys):
    cut = tmp_path / "clip" / "cut"
    cut.mkdir(parents=True)
    video = str(tmp_path / "clip")
    assert main(["check", video]) == 2  # no words.json yet

    (cut / "words.json").write_text(json.dumps(DATA))
    assert main(["prepare", video]) == 0
    assert (cut / "transcript.md").exists() and (cut / "source.srt").exists()

    (cut / "master.srt").write_text(srt.render([Cue(5.0, 6.2, "this is end-to-end.")]))
    assert main(["check", video]) == 0
    assert "Run check --fix" in capsys.readouterr().out
    assert main(["check", video, "--fix"]) == 0
    assert srt.parse((cut / "master.srt").read_text()) == [Cue(5.3, 6.2, "this is end-to-end.")]
    assert "Snapped 1 cue(s)" in (cut / "review.md").read_text()

    (cut / "master.srt").write_text(srt.render([Cue(0.0, 1.0, "Hello, I am Andy.")]))
    assert main(["check", video]) == 1
