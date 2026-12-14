# reel-qc

[![license: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A tiny CLI that checks a vertical short-form video for
**monetization-readiness specs** on TikTok, YouTube Shorts, and Facebook
before you upload it.

## Why

Short-form creators lose money on boring technicalities: a 40-second video
that TikTok Creator Rewards won't pay on (it only pays over 1 minute), a
landscape export that gets letterboxed, narration so quiet viewers scroll
past. reel-qc catches those in one command, locally, before upload.

It grew out of a real workflow: producing original food-fact shorts for a
small creator account and QC-ing every render (resolution, duration,
loudness) by hand with ffprobe. This tool automates that checklist.

> reel-qc is a technical pre-flight check, not a monetization guarantee.
> Platforms also judge originality, policy compliance, and account standing.

## What it checks

- **Resolution / aspect** — 1080x1920 PASS; other 9:16 WARN; non-vertical FAIL
- **Duration per platform** — TikTok: must be over 60s for Creator Rewards;
  Shorts: must fit 3 minutes; Facebook: warns on very short clips
- **Frame rate** — 24 fps or above
- **Audio** — stream present, mean/max loudness via ffmpeg `volumedetect`
  (too quiet FAILs, clipping risk WARNs)
- **File size** and **codec/container** sanity

Output is a PASS/WARN/FAIL report with a reason for every check.
Exit code is `1` if any check FAILs, so it drops into CI or a render script.

## Install

Requirements: Python 3.10+ and `ffmpeg`/`ffprobe` on PATH. No pip packages.

```bash
git clone https://github.com/goodghost1/reel-qc.git
cd reel-qc
python3 reel_qc.py your-video.mp4
```

## Usage

```bash
python3 reel_qc.py video.mp4                      # all three platforms
python3 reel_qc.py --platform tiktok video.mp4    # one platform
python3 reel_qc.py --json video.mp4               # machine-readable report
```

### Example: a passing video

Real output on a 70.7s food-fact short:

```text
$ python3 reel_qc.py kentang-luar-angkasa-v3.mp4

reel-qc: kentang-luar-angkasa-v3.mp4 [tiktok]
  [PASS] resolution: 1080x1920 (full HD vertical)
  [PASS] duration: 70.7s is over the 60s Creator Rewards threshold
  [PASS] fps: 24 fps
  [PASS] audio: mean volume -25.9 dB, max -8.3 dB
  [PASS] file size: 17.4 MB
  [PASS] codec: h264 in mov
  overall: PASS
```

### Example: caught before upload

A 40-second cut that would have earned nothing on TikTok:

```text
$ python3 reel_qc.py --platform tiktok nanas-makan-kamu-balik-v4.mp4

reel-qc: nanas-makan-kamu-balik-v4.mp4 [tiktok]
  [PASS] resolution: 1080x1920 (full HD vertical)
  [FAIL] duration: 40.1s is not over 60s; TikTok Creator Rewards only pays on videos longer than 1 minute
  [PASS] fps: 30 fps
  [PASS] audio: mean volume -26.4 dB, max -7.1 dB
  [PASS] file size: 2.9 MB
  [PASS] codec: h264 in mov
  overall: FAIL
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Unit tests cover ffprobe/volumedetect parsing and the rule engine; an
integration test generates a sample video with ffmpeg and probes it end to end.

## Roadmap

- [ ] Caption safe-area estimation (detect burned-in text in platform UI zones)
- [ ] Loudness in LUFS (ffmpeg `loudnorm` analysis) alongside dB
- [ ] Batch mode for a folder of renders
- [ ] `--fix` suggestions (exact ffmpeg command to repair each FAIL)

## License

MIT — see [LICENSE](LICENSE).
