#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""reel-qc: check a vertical short-form video for monetization-readiness specs.

Checks resolution/aspect, duration, fps, audio presence and loudness,
file size, and codec/container for TikTok, YouTube Shorts, and Facebook.
Uses ffprobe/ffmpeg. Python standard library only, no dependencies.

This is a technical pre-flight check, not a guarantee of monetization:
platform programs also judge originality, policy compliance, and account
standing, which no local tool can verify.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
PLATFORMS = ("tiktok", "shorts", "facebook")


@dataclass
class Check:
    name: str
    status: str
    detail: str


@dataclass
class Report:
    file: str
    platform: str
    overall: str = PASS
    meta: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)

    def add(self, name: str, status: str, detail: str) -> None:
        self.checks.append(Check(name, status, detail))
        if status == FAIL:
            self.overall = FAIL
        elif status == WARN and self.overall == PASS:
            self.overall = WARN


def parse_fps(rate: str | None) -> float:
    """Parse an ffprobe frame-rate string like '30/1' into a float."""
    if not rate:
        return 0.0
    try:
        if "/" in rate:
            num, den = rate.split("/", 1)
            den_f = float(den)
            return float(num) / den_f if den_f else 0.0
        return float(rate)
    except ValueError:
        return 0.0


def parse_ffprobe(data: dict) -> dict:
    """Extract the fields reel-qc needs from ffprobe JSON output."""
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = fmt.get("duration") or video.get("duration") or 0
    return {
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": round(parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate")), 3),
        "video_codec": video.get("codec_name") or "unknown",
        "audio_codec": (audio or {}).get("codec_name"),
        "has_audio": audio is not None,
        "duration_s": round(float(duration), 3),
        "size_bytes": int(fmt.get("size") or 0),
        "container": (fmt.get("format_name") or "unknown").split(",")[0],
    }


def parse_volumedetect(stderr: str) -> dict:
    """Parse mean/max volume (dB) from ffmpeg volumedetect output."""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+) dB", stderr)
    peak = re.search(r"max_volume:\s*(-?[\d.]+) dB", stderr)
    return {
        "mean_volume_db": float(mean.group(1)) if mean else None,
        "max_volume_db": float(peak.group(1)) if peak else None,
    }


def probe(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_streams", "-show_format", path],
        capture_output=True, text=True, timeout=120,
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {out.stderr.strip()[:300]}")
    meta = parse_ffprobe(json.loads(out.stdout))
    if meta["has_audio"]:
        vol = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", path, "-vn",
             "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=600,
        )
        meta.update(parse_volumedetect(vol.stderr))
    else:
        meta.update({"mean_volume_db": None, "max_volume_db": None})
    if not meta["size_bytes"]:
        meta["size_bytes"] = os.path.getsize(path)
    return meta


def check_duration(report: Report, duration: float, platform: str) -> None:
    if platform == "tiktok":
        if duration <= 60:
            report.add("duration", FAIL,
                       f"{duration:.1f}s is not over 60s; TikTok Creator Rewards "
                       "only pays on videos longer than 1 minute")
        elif duration <= 600:
            report.add("duration", PASS, f"{duration:.1f}s is over the 60s Creator Rewards threshold")
        else:
            report.add("duration", WARN, f"{duration:.1f}s is long for short-form; retention will be hard")
    elif platform == "shorts":
        if duration <= 180:
            report.add("duration", PASS, f"{duration:.1f}s fits the 3-minute Shorts limit")
        else:
            report.add("duration", FAIL, f"{duration:.1f}s exceeds the 3-minute Shorts limit")
    else:  # facebook
        if duration < 15:
            report.add("duration", WARN, f"{duration:.1f}s is very short for Facebook monetization")
        else:
            report.add("duration", PASS, f"{duration:.1f}s is a workable length for Facebook")


def evaluate(meta: dict, platform: str, filename: str = "") -> Report:
    report = Report(file=filename, platform=platform, meta=meta)
    w, h = meta["width"], meta["height"]

    if w == 1080 and h == 1920:
        report.add("resolution", PASS, "1080x1920 (full HD vertical)")
    elif w and h and abs(w / h - 9 / 16) < 0.01:
        report.add("resolution", WARN, f"{w}x{h} is 9:16 but not 1080x1920; platforms may upscale")
    elif h > w:
        report.add("resolution", WARN, f"{w}x{h} is vertical but not 9:16; expect letterboxing/cropping")
    else:
        report.add("resolution", FAIL, f"{w}x{h} is not vertical 9:16")

    check_duration(report, meta["duration_s"], platform)

    fps = meta["fps"]
    if fps >= 24:
        report.add("fps", PASS, f"{fps:g} fps")
    elif fps > 0:
        report.add("fps", WARN, f"{fps:g} fps is below 24; motion will look choppy")
    else:
        report.add("fps", FAIL, "could not determine frame rate")

    if not meta["has_audio"]:
        report.add("audio", FAIL, "no audio stream; narration/music expected for monetized shorts")
    else:
        mean, peak = meta.get("mean_volume_db"), meta.get("max_volume_db")
        if mean is None:
            report.add("audio", WARN, f"audio present ({meta['audio_codec']}) but loudness not measured")
        elif mean < -35:
            report.add("audio", FAIL, f"mean volume {mean:.1f} dB is too quiet; viewers will scroll past")
        elif mean < -30 or mean > -10:
            report.add("audio", WARN, f"mean volume {mean:.1f} dB, max {peak:.1f} dB; aim for mean around -25 to -14 dB")
        elif peak is not None and peak > -1:
            report.add("audio", WARN, f"max volume {peak:.1f} dB risks clipping; leave ~3 dB headroom")
        else:
            report.add("audio", PASS, f"mean volume {mean:.1f} dB, max {peak:.1f} dB")

    size_mb = meta["size_bytes"] / (1024 * 1024)
    if size_mb <= 256:
        report.add("file size", PASS, f"{size_mb:.1f} MB")
    else:
        report.add("file size", WARN, f"{size_mb:.1f} MB is large; uploads and processing will be slow")

    codec = meta["video_codec"]
    if codec in ("h264", "hevc", "av1", "vp9"):
        report.add("codec", PASS, f"{codec} in {meta['container']}")
    else:
        report.add("codec", WARN, f"{codec} in {meta['container']} may be re-encoded or rejected")

    return report


def format_text(report: Report) -> str:
    lines = [f"reel-qc: {report.file} [{report.platform}]"]
    for check in report.checks:
        lines.append(f"  [{check.status}] {check.name}: {check.detail}")
    lines.append(f"  overall: {report.overall}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reel-qc",
        description="Check a vertical video for TikTok/Shorts/Facebook monetization-readiness specs.")
    parser.add_argument("video", help="path to the video file")
    parser.add_argument("--platform", choices=(*PLATFORMS, "all"), default="all",
                        help="platform rules to check (default: all)")
    parser.add_argument("--json", action="store_true", help="output JSON instead of text")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.video):
        print(f"error: no such file: {args.video}", file=sys.stderr)
        return 2
    try:
        meta = probe(args.video)
    except (RuntimeError, subprocess.TimeoutExpired, FileNotFoundError) as exc:
        print(f"error: {exc} (is ffmpeg/ffprobe installed?)", file=sys.stderr)
        return 2

    platforms = PLATFORMS if args.platform == "all" else (args.platform,)
    reports = [evaluate(meta, p, args.video) for p in platforms]

    if args.json:
        print(json.dumps([asdict(r) for r in reports], indent=2))
    else:
        print("\n\n".join(format_text(r) for r in reports))
    return 1 if any(r.overall == FAIL for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
