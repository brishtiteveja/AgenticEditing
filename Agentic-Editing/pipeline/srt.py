"""Read and write SRT subtitle files.

Times are float seconds. Cues keep the order the file gives them: a master cut
lists cues in playing order, so its source timecodes can run backwards.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_TIME = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
_TIMING_LINE = re.compile(r"^\s*(\S+)\s*-->\s*(\S+)")


@dataclass
class Cue:
    start: float
    end: float
    text: str


def parse_time(s: str) -> float:
    m = _TIME.fullmatch(s.strip())
    if not m:
        raise ValueError(f"not an SRT timestamp: {s!r}")
    h, mi, se, ms = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000


def format_time(t: float) -> str:
    total_ms = max(0, round(t * 1000))
    h, rest = divmod(total_ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse(text: str) -> list[Cue]:
    """Parse SRT text. Index lines are optional; anything above the timing line is ignored."""
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    cues: list[Cue] = []
    for block in re.split(r"\n[ \t]*\n", text.strip()):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        for i, line in enumerate(lines):
            m = _TIMING_LINE.match(line)
            if m:
                cues.append(Cue(parse_time(m.group(1)), parse_time(m.group(2)), " ".join(lines[i + 1:])))
                break
        else:
            raise ValueError(f"SRT block has no 'start --> end' line: {lines[0][:60]!r}")
    return cues


def render(cues: list[Cue]) -> str:
    return "\n".join(
        f"{n}\n{format_time(c.start)} --> {format_time(c.end)}\n{c.text}\n"
        for n, c in enumerate(cues, 1)
    )
