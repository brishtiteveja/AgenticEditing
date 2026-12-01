import pytest

from pipeline import srt


def test_round_trip():
    cues = [srt.Cue(0.0, 2.18, "Honey, I'm back."), srt.Cue(3661.5, 3662.0, "Taco!")]
    assert srt.parse(srt.render(cues)) == cues


def test_parse_tolerates_crlf_bom_missing_index_and_dot_separator():
    text = "﻿00:00:01.500 --> 00:00:02,000\r\nHello\r\nthere\r\n\r\n#7\r\n00:00:03,000 --> 00:00:04,000\r\nAgain\r\n"
    assert srt.parse(text) == [srt.Cue(1.5, 2.0, "Hello there"), srt.Cue(3.0, 4.0, "Again")]


def test_empty_text_has_no_cues():
    assert srt.parse("  \n\n ") == []


def test_block_without_timing_line_is_an_error():
    with pytest.raises(ValueError, match="no 'start --> end' line"):
        srt.parse("1\nJust words\n")


def test_format_time_rounds_up_across_the_minute():
    assert srt.format_time(59.9996) == "00:01:00,000"
    assert srt.format_time(3725.25) == "01:02:05,250"
