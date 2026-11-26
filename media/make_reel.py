"""Build the Larry 2.0 demo reel from the screen recordings in media/demo/.

    python media/make_reel.py

Title card -> find & label (3x speed) -> teaching -> control station tour -> end card,
1280x720, captions in a band under the video, no audio. Uses the ffmpeg binary
bundled with the imageio-ffmpeg package.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
DEMO = HERE / "demo"
OUT = DEMO / "larry-demo-reel.mp4"
FONT = "C\\:/Windows/Fonts/bahnschrift.ttf"
W, H, BAND = 1280, 720, 70

CLIPS = [
    ("larry-find-and-label-trigger-wire.mp4", 3.0,
     "Larry searches with his hand camera, finds the device and marks the TRIGGER WIRE  (3x speed)"),
    ("larry-teach-and-dashboard.mp4", 1.0,
     "Teaching Larry the wire positions, then the mission dashboard and results"),
    ("larry-control-station-tour-short.mp4", 1.0,
     "The control station: camera, safety, arm, workspace map, diagnostics"),
]


def esc(t: str) -> str:
    """Escape text for ffmpeg drawtext inside a filtergraph."""
    return t.replace("\\", "\\\\").replace(":", "\\:").replace(",", "\\,").replace("'", "")


def card(lines: list[tuple[str, int, str]], seconds: float) -> str:
    """A text card as an ffmpeg lavfi source."""
    draws = ",".join(
        f"drawtext=fontfile='{FONT}':text='{esc(t)}':fontsize={s}:fontcolor={c}:x=(w-text_w)/2:y={y}"
        for (t, s, c), y in zip(lines, range(250, 250 + 90 * len(lines), 90)))
    return f"color=c=0x0b0c0b:s={W}x{H}:d={seconds}:r=30,{draws},format=yuv420p"


def main() -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    inputs, filters, labels = [], [], []
    title = card([("LARRY 2.0", 84, "0xb2c665"),
                  ("Guardian Autonomous", 40, "0xcfd5c9"),
                  ("Human-supervised EOD training robot", 32, "0x52c4d0")], 4)
    end = card([("Every move toward the device is approved by a human", 32, "0xcfd5c9"),
                ("Inert training prop only  -  no weapon functions", 28, "0xe2a73b"),
                ("Larry 2.0  -  Guardian Autonomous", 36, "0xb2c665")], 4)
    inputs += ["-f", "lavfi", "-i", title]
    labels.append("[0:v]")
    vh = H - BAND
    for i, (name, speed, caption) in enumerate(CLIPS, start=1):
        inputs += ["-i", str(DEMO / name)]
        filters.append(
            f"[{i}:v]setpts=PTS/{speed},fps=30,scale={W}:{vh}:force_original_aspect_ratio=decrease,"
            f"pad={W}:{H}:(ow-iw)/2:0:color=0x0b0c0b,"
            f"drawtext=fontfile='{FONT}':text='{esc(caption)}':fontsize=26:fontcolor=0xcfd5c9:"
            f"x=(w-text_w)/2:y={vh}+(({BAND}-text_h)/2),format=yuv420p,setsar=1[c{i}]")
        labels.append(f"[c{i}]")
    inputs += ["-f", "lavfi", "-i", end]
    labels.append(f"[{len(CLIPS) + 1}:v]")
    filters.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[out]")
    cmd = [ff, "-hide_banner", "-loglevel", "error", "-y", *inputs,
           "-filter_complex", ";".join(filters), "-map", "[out]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-movflags", "+faststart", str(OUT)]
    subprocess.run(cmd, check=True)
    print(f"wrote {OUT}  ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
