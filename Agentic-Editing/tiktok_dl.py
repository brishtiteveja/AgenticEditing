#!/usr/bin/env python3
"""Download public TikTok videos with yt-dlp.

Usage:
    python3 tiktok_dl.py URL [URL ...] [-o DIR] [--cookies chrome] [-a urls.txt] [--h264]

Output: <DIR>/<uploader>_<id>.mp4 plus <uploader>_<id>.info.json (metadata:
caption, duration, author, etc.). Picks highest resolution (often HEVC 1080p,
which Resolve on Apple Silicon decodes); --h264 forces H.264 instead.
Requires the `yt-dlp` CLI (brew install yt-dlp) and ffmpeg.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def build_cmd(urls, out_dir, cookies_browser, batch_file, h264_only=False):
    # TikTok often serves 1080p only as HEVC (h265) and H.264 only up to 540p.
    # Default: highest resolution, H.264 as tie-breaker. --h264: H.264 at any res.
    sort = "vcodec:h264,res,br" if h264_only else "res,vcodec:h264,br"
    cmd = [
        "yt-dlp",
        "-S", sort,
        "--merge-output-format", "mp4",
        "-o", str(out_dir / "%(uploader)s_%(id)s.%(ext)s"),
        "--write-info-json",
        "--no-playlist",
        "--restrict-filenames",
        "--no-overwrites",
        "--retries", "5",
    ]
    if cookies_browser:
        # Reuse your logged-in browser session (needed for age-gated/region-locked videos).
        cmd += ["--cookies-from-browser", cookies_browser]
    if batch_file:
        cmd += ["-a", str(batch_file)]
    return cmd + list(urls)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("urls", nargs="*", help="TikTok video URLs")
    p.add_argument("-o", "--out", default="downloads", help="output dir (default: downloads)")
    p.add_argument("--cookies", metavar="BROWSER", help="load cookies from browser, e.g. chrome")
    p.add_argument("-a", "--batch-file", type=Path, help="text file with one URL per line")
    p.add_argument("--h264", action="store_true", help="prefer H.264 over resolution (max ~540p on TikTok)")
    args = p.parse_args()

    if not args.urls and not args.batch_file:
        p.error("give at least one URL or --batch-file")
    if not shutil.which("yt-dlp"):
        sys.exit("yt-dlp not found: brew install yt-dlp")

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = build_cmd(args.urls, out_dir, args.cookies, args.batch_file, args.h264)
    sys.exit(subprocess.run(cmd).returncode)


if __name__ == "__main__":
    main()
