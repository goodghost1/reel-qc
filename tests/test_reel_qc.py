#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tests for reel-qc. Run: python3 -m unittest discover -s tests -v"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import reel_qc  # noqa: E402


def good_meta(**overrides):
    meta = {
        "width": 1080, "height": 1920, "fps": 30.0, "video_codec": "h264",
        "audio_codec": "aac", "has_audio": True, "duration_s": 70.7,
        "size_bytes": 18 * 1024 * 1024, "container": "mov",
        "mean_volume_db": -25.9, "max_volume_db": -8.3,
    }
    meta.update(overrides)
    return meta


class ParseTests(unittest.TestCase):
    def test_parse_fps(self):
        self.assertEqual(reel_qc.parse_fps("30/1"), 30.0)
        self.assertAlmostEqual(reel_qc.parse_fps("30000/1001"), 29.97, places=2)
        self.assertEqual(reel_qc.parse_fps("0/0"), 0.0)
        self.assertEqual(reel_qc.parse_fps(None), 0.0)

    def test_parse_ffprobe(self):
        data = {
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080,
                 "height": 1920, "avg_frame_rate": "24/1"},
                {"codec_type": "audio", "codec_name": "aac"},
            ],
            "format": {"duration": "70.7", "size": "18300000", "format_name": "mov,mp4"},
        }
        meta = reel_qc.parse_ffprobe(data)
        self.assertEqual(meta["width"], 1080)
        self.assertEqual(meta["fps"], 24.0)
        self.assertTrue(meta["has_audio"])
        self.assertEqual(meta["container"], "mov")

    def test_parse_volumedetect(self):
        text = "[Parsed_volumedetect] mean_volume: -25.9 dB\nmax_volume: -8.3 dB"
        vol = reel_qc.parse_volumedetect(text)
        self.assertEqual(vol["mean_volume_db"], -25.9)
        self.assertEqual(vol["max_volume_db"], -8.3)


class EvaluateTests(unittest.TestCase):
    def test_good_video_passes_all_platforms(self):
        for platform in reel_qc.PLATFORMS:
            report = reel_qc.evaluate(good_meta(), platform, "x.mp4")
            self.assertEqual(report.overall, reel_qc.PASS, platform)

    def test_short_video_fails_tiktok_rewards(self):
        report = reel_qc.evaluate(good_meta(duration_s=40.0), "tiktok")
        self.assertEqual(report.overall, reel_qc.FAIL)

    def test_long_video_fails_shorts(self):
        report = reel_qc.evaluate(good_meta(duration_s=240.0), "shorts")
        self.assertEqual(report.overall, reel_qc.FAIL)

    def test_landscape_fails_resolution(self):
        report = reel_qc.evaluate(good_meta(width=1920, height=1080), "shorts")
        self.assertEqual(report.overall, reel_qc.FAIL)

    def test_no_audio_fails(self):
        report = reel_qc.evaluate(good_meta(has_audio=False, audio_codec=None), "facebook")
        self.assertEqual(report.overall, reel_qc.FAIL)

    def test_quiet_audio_fails(self):
        report = reel_qc.evaluate(good_meta(mean_volume_db=-42.0), "tiktok")
        self.assertEqual(report.overall, reel_qc.FAIL)

    def test_low_res_9_16_warns(self):
        report = reel_qc.evaluate(good_meta(width=720, height=1280), "shorts")
        self.assertEqual(report.overall, reel_qc.WARN)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg/ffprobe not installed")
class IntegrationTests(unittest.TestCase):
    def test_generated_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = os.path.join(tmp, "sample.mp4")
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error",
                 "-f", "lavfi", "-i", "color=c=teal:s=1080x1920:r=30:d=65",
                 "-f", "lavfi", "-i", "sine=frequency=440:d=65",
                 "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", sample],
                check=True, timeout=300)
            meta = reel_qc.probe(sample)
            self.assertEqual((meta["width"], meta["height"]), (1080, 1920))
            self.assertTrue(meta["has_audio"])
            report = reel_qc.evaluate(meta, "tiktok", sample)
            duration = next(c for c in report.checks if c.name == "duration")
            self.assertEqual(duration.status, reel_qc.PASS)


if __name__ == "__main__":
    unittest.main()
