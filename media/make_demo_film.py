"""Build the narrated Larry 2.0 demo film (Guardians Autonomous branding).

    python media/make_demo_film.py
    python media/make_demo_film.py --voice media/voice      # narrator lines from your own recordings

With --voice, narrator line N (numbered in media/voice/SCRIPT.md) is read from
NN.wav / NN.m4a / NN.mp3 in that folder; silence is trimmed and the level evened out.
Larry's lines, and any line without a recording, still use Piper.

Inputs: the phone clips and screen recordings listed in SOURCES (edit paths if they move),
the logo in media/brand/, and the Piper voice in %LOCALAPPDATA%/LarryVoices.
Output: media/demo/larry-2.0-demo-film.mp4 (1920x1080, narrated, music, subtitles).

Everything is generated locally: narration (Piper, offline neural TTS), music
(synthesised here, so there are no licensing issues), titles and captions (Pillow),
editing and mixing (ffmpeg via imageio-ffmpeg).
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
OUT = ROOT / "demo" / "larry-2.0-demo-film.mp4"
FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H, FPS, SR = 1920, 1080, 30, 44100
VOICE_DIR: Path | None = None   # set by --voice
AUDIO_EXT = (".wav", ".m4a", ".mp3", ".aac", ".flac", ".ogg", ".mov", ".mp4")

# ---- Guardians Autonomous brand
NAVY, NAVY_D, SLATE, BLUE, LIGHT, WHITE = "#002047", "#0a1a39", "#303e4c", "#0074fe", "#f8fafb", "#ffffff"
F_HEAD = "C:/Windows/Fonts/bahnschrift.ttf"
F_BODY = "C:/Windows/Fonts/segoeui.ttf"
F_BOLD = "C:/Windows/Fonts/seguisb.ttf"
LOGO = ROOT / "brand" / "guardians-autonomous-logo.png"
VOICE = Path(os.environ.get("LOCALAPPDATA", "")) / "LarryVoices" / "en_US-ryan-high.onnx"

DL = Path.home() / "Downloads"
REC = Path.home() / "Videos" / "Screen Recordings"
SOURCES = {
    "wide": DL / "IMG_5056.MOV",        # Larry + car + laptop, trigger label close-up, hand pointing
    "desk": DL / "IMG_5052.MOV",        # Larry sweeping next to the live dashboard, E-STOP
    "short": DL / "IMG_5050.MOV",       # dashboard close-up, arm by the car
    "find": REC / "Screen Recording 2026-11-26 131750.mp4",   # search + trigger label
    "teach": REC / "Screen Recording 2026-11-26 153053.mp4",  # teach poses, results, architecture
    "tour": REC / "Screen Recording 2026-11-26 151453.mp4",   # control-station tour
}
SCREEN = {"find", "teach", "tour"}   # letterboxed (keep the whole UI visible), phone clips fill the frame

# Public-domain U.S. DoD footage from DVIDS (dvidshub.net), downloaded with the user's OK.
# 346839 "EOD Demo and Robots-BROLL", 625035 "Robot Rodeo...", 855894 "Eglin EOD trains new robotic
# system", 795675 "U.S. Marines with EOD aboard MCAS Iwakuni showcase robots".
DVIDS = Path.home() / "Videos" / "DVIDS-EOD"
SOURCES.update({
    "d_broll": DVIDS / "dvids_346839_eod_demo_broll.mp4",
    "d_rodeo": DVIDS / "dvids_625035_robot_rodeo.mp4",
    "d_eglin": DVIDS / "dvids_855894_eglin_robot.mp4",
    "d_iwakuni": DVIDS / "dvids_795675_iwakuni_robots.mp4",
})
CREDIT = "Footage: U.S. Department of Defense / DVIDS (public domain)"

# ---- The film. Each section: title, clips (source, from_s, to_s), lines.
# A line starting with "LARRY:" is spoken in Larry's voice and shown in his speech box.
SECTIONS = [
    {"card": "intro", "lines": [
        "This is Larry two point oh, by Guardians Autonomous.",
        "A human-supervised bomb defusal robot."]},
    # Motion-graphics context section: one stat panel per narration line (kept to well-documented, general facts).
    {"title": "WHY IT MATTERS", "stats": [
        ("#1", "cause of U.S. combat deaths in Iraq and Afghanistan:", "improvised explosive devices"),
        ("EOD", "Explosive Ordnance Disposal", "one of the most dangerous jobs in uniform"),
        ("1000s", "of ground robots sent to war zones", "driven remotely, joystick and video only"),
        ("EVERY YEAR", "landmines and unexploded bombs", "kill or injure thousands of civilians"),
    ], "broll": [   # one list of (source, from_s, to_s) shots per stat
        [("d_eglin", 45, 51), ("d_eglin", 63, 68.5), ("d_broll", 520, 526)],
        [("d_eglin", 3, 6), ("d_broll", 340, 346), ("d_broll", 110, 115), ("d_broll", 350, 355)],
        [("d_iwakuni", 21, 26), ("d_broll", 40, 45), ("d_rodeo", 99, 105), ("d_eglin", 0, 3), ("d_iwakuni", 78, 84)],
        [("d_broll", 370, 376), ("d_broll", 380, 387), ("d_broll", 390, 396), ("d_broll", 400, 406)],
    ], "lines": [
        "In Iraq and Afghanistan, roadside bombs were the number one killer of American troops.",
        "The people who disarm them, explosive ordnance disposal technicians, do one of the most dangerous jobs in the military.",
        "The military sent thousands of robots to help. But almost all of them are remote controlled. "
        "A human still does all the seeing, and all the thinking.",
        "And long after wars end, landmines and unexploded bombs keep hurting people every single year."]},
    {"title": "THE PROBLEM", "clips": [("wide", 0, 9), ("desk", 13, 22)], "lines": [
        "Bomb squads use robots so that nobody has to get close to a suspicious device.",
        "But most of those robots can't understand what they are looking at.",
        "The operator has to work it out from a video feed, during the most dangerous part of the job."]},
    {"title": "MEET LARRY", "clips": [("short", 2.6, 4.1), ("desk", 30, 40), ("wide", 9, 15)], "lines": [
        "Larry is a five axis robotic arm, with a camera mounted in its hand.",
        "Our test device is an inert robot car, covered in coloured wires."]},
    {"title": "THE CONTROL STATION", "clips": [("tour", 0, 9), ("teach", 0, 8)], "lines": [
        "Everything runs from the Larry control station.",
        "Live video, every joint, the battery, the safety status and a full event log, streamed from the real robot."]},
    {"title": "STEP 1  ·  FIND", "clips": [("find", 0, 50), ("desk", 13, 27)], "lines": [
        "Press Find and Touch Wire, and Larry goes to work.",
        "LARRY: Searching for the device.",
        "He sweeps his head across the workspace, scores every view, and turns to face the device.",
        "LARRY: Device found. Looking at the wires."]},
    {"title": "STEP 2  ·  IDENTIFY", "clips": [("find", 54, 66), ("wide", 26.5, 32.5), ("desk", 52, 58)], "lines": [
        "Next, Larry picks out the trigger wire, locks on to that exact wire, and marks it on screen.",
        "Then he explains his decision.",
        "LARRY: I have marked the red wire as the trigger wire. It needs to be removed. Approve to let me touch it."]},
    {"title": "STEP 3  ·  HUMAN APPROVAL", "clips": [("find", 56, 64), ("desk", 86, 97)], "lines": [
        "Larry never acts alone. A human must approve every move toward the device, and that approval expires after ten seconds.",
        "If anything looks wrong, the emergency stop freezes the arm instantly, and Reset Larry brings him safely home."]},
    {"title": "STEP 4  ·  TEACH AND GRIP", "clips": [("teach", 0, 9), ("wide", 10, 24)], "lines": [
        "For precise work, the operator teaches Larry the exact position, just once.",
        "From then on, Larry can return to that wire, grip it, hold it, and let go, without ever pulling it out."]},
    {"title": "UNDER THE HOOD", "clips": [("teach", 9, 30)], "lines": [
        "Under the hood, a safety supervisor checks the arm twenty times a second, computer vision finds the wires, "
        "and forty five automated tests keep it reliable.",
        "And unlike the research we built on, we measure our results."]},
    {"card": "outro", "lines": [
        "Larry two point oh. Find it. Confirm it. Act safely.",
        "Guardians Autonomous."]},
]


# ---- The one-minute cut:  python media/make_demo_film.py --short
OUT_SHORT = ROOT / "demo" / "larry-2.0-demo-film-60s.mp4"
SHORT_SECTIONS = [
    {"card": "intro", "lines": ["Larry two point oh, by Guardians Autonomous.",
                                "A human-supervised bomb defusal robot."]},
    {"title": "WHY IT MATTERS", "stats": [
        ("#1", "cause of U.S. combat deaths in Iraq and Afghanistan:", "improvised explosive devices"),
        ("1000s", "of ground robots sent to war zones", "driven remotely, joystick and video only"),
    ], "broll": [
        [("d_eglin", 45, 51), ("d_eglin", 63, 68.5)],
        [("d_iwakuni", 21, 26), ("d_broll", 110, 115), ("d_iwakuni", 78, 84)],
    ], "lines": [
        "Roadside bombs were the number one killer of American troops in Iraq and Afghanistan.",
        "The robots sent to help are remote controlled. A human still does all the seeing and thinking."]},
    {"title": "MEET LARRY", "clips": [("desk", 30, 40), ("wide", 9, 15)], "lines": [
        "Larry is a robot arm with a camera in his hand, and he understands what he sees.",
        "Our test device is an inert robot car, covered in wires."]},
    {"title": "FIND AND IDENTIFY", "clips": [("find", 0, 50), ("find", 54, 66), ("wide", 26.5, 32.5)], "lines": [
        "Press one button, and Larry searches, finds the device, and picks out the trigger wire.",
        "LARRY: Device found. Looking at the wires.",
        "LARRY: I have marked the red wire as the trigger wire. Approve to let me touch it."]},
    {"title": "HUMAN APPROVAL", "clips": [("desk", 86, 97)], "lines": [
        "Nothing moves without a human's approval, and the emergency stop is always one click away."]},
    {"title": "TEACH AND GRIP", "clips": [("teach", 0, 9), ("wide", 10, 24)], "lines": [
        "Teach him a position once, and Larry can return to the wire, grip it, hold it, and let go."]},
    {"card": "outro", "lines": ["Larry two point oh. Find it. Confirm it. Act safely.", "Guardians Autonomous."]},
]


def run(args):
    subprocess.run([FF, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


# =================================================================== narration
def synth(text: str, path: Path, larry: bool) -> float:
    from piper import PiperVoice, SynthesisConfig

    if not hasattr(synth, "voice"):
        synth.voice = PiperVoice.load(str(VOICE))
    raw = path.with_suffix(".raw.wav")
    cfg = SynthesisConfig(length_scale=1.0 if larry else 1.07, noise_scale=0.55, noise_w_scale=0.7)
    with wave.open(str(raw), "wb") as wf:
        synth.voice.synthesize_wav(text, wf, syn_config=cfg)
    if larry:   # Larry: a touch deeper and metallic, clearly 'the robot'
        af = ("asetrate=22050*0.93,aresample=22050,highpass=f=180,lowpass=f=6500,"
              "aecho=0.8:0.6:18:0.22,volume=1.1")
    else:       # narrator: warm and clean
        af = "highpass=f=70,acompressor=threshold=-18dB:ratio=3:attack=10:release=200,volume=1.25"
    run(["-i", raw, "-af", af, "-ar", SR, "-ac", 1, path])
    raw.unlink()
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def narrator_lines(sections) -> list[str]:
    """Narrator lines in film order; index + 1 is the recording number."""
    return [ln for s in sections for ln in s["lines"] if not ln.startswith("LARRY:")]


def recorded(n: int) -> Path | None:
    if VOICE_DIR is None:
        return None
    for ext in AUDIO_EXT:
        for name in (f"{n:02d}{ext}", f"{n}{ext}"):
            if (VOICE_DIR / name).exists():
                return VOICE_DIR / name
    return None


def use_recording(src: Path, path: Path) -> float:
    """Clean up a recorded line: trim leading/trailing silence, de-rumble, compress, normalise."""
    trim = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08"
    af = (f"{trim},areverse,{trim},areverse,highpass=f=80,"
          "acompressor=threshold=-20dB:ratio=3:attack=8:release=180,"
          "loudnorm=I=-20:TP=-2:LRA=9")
    run(["-i", src, "-vn", "-af", af, "-ar", SR, "-ac", 1, path])
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


# =================================================================== graphics (Pillow)
def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(draw, text, fnt, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur]


def png_title(title: str, path: Path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font(F_HEAD, 46)
    tw = d.textlength(title, font=f)
    d.rectangle([60, 56, 60 + tw + 80, 140], fill=NAVY + "e6")
    d.rectangle([60, 56, 72, 140], fill=BLUE)
    d.text((100, 70), title, font=f, fill=WHITE)
    d.text((100, 146), "LARRY 2.0", font=font(F_HEAD, 22), fill=BLUE)
    im.save(path)


def png_logo_bug(path: Path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    logo = Image.open(LOGO).convert("RGBA")
    logo = logo.crop((150, 160, 1300, 880))
    logo.thumbnail((210, 140))
    pad = 12
    card = Image.new("RGBA", (logo.width + 2 * pad, logo.height + 2 * pad), (248, 250, 251, 235))
    card.paste(logo, (pad, pad), logo)
    im.paste(card, (W - card.width - 50, 50))
    im.save(path)


def png_subtitle(text: str, path: Path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font(F_BODY, 40)
    lines = wrap(d, text, f, 1500)
    lh = 52
    h = lh * len(lines) + 30
    y0 = H - 70 - h
    wmax = max(d.textlength(l, font=f) for l in lines)
    d.rounded_rectangle([(W - wmax) / 2 - 30, y0, (W + wmax) / 2 + 30, y0 + h], 14, fill=(0, 32, 71, 200))
    for i, l in enumerate(lines):
        d.text(((W - d.textlength(l, font=f)) / 2, y0 + 14 + i * lh), l, font=f, fill=WHITE)
    im.save(path)


def png_larry(text: str, path: Path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = font(F_BOLD, 42)
    lines = wrap(d, text, f, 1300)
    lh = 56
    h = lh * len(lines) + 92
    x0, y0 = 260, H - 90 - h
    d.rounded_rectangle([x0, y0, W - 260, y0 + h], 18, fill=(10, 26, 57, 235), outline=BLUE, width=4)
    d.rounded_rectangle([x0 + 24, y0 - 26, x0 + 250, y0 + 26], 12, fill=BLUE)
    d.text((x0 + 44, y0 - 20), "LARRY SAYS", font=font(F_HEAD, 34), fill=WHITE)
    for i, l in enumerate(lines):
        d.text((x0 + 44, y0 + 44 + i * lh), l, font=f, fill=WHITE)
    im.save(path)


def png_card(kind: str, path: Path, light: bool):
    if light:
        im = Image.new("RGB", (W, H), LIGHT)
        logo = Image.open(LOGO).convert("RGB")
        logo.thumbnail((1100, 830))
        im.paste(logo, ((W - logo.width) // 2, (H - logo.height) // 2 - 20))
        im.save(path)
        return
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    for i in range(H):  # subtle vertical gradient
        c = int(0x20 * (1 - i / H) + 0x10 * (i / H))
        d.line([(0, i), (W, i)], fill=(0, c, 0x47 - (0x47 - 0x30) * i // H))
    d.rectangle([W / 2 - 220, 640, W / 2 + 220, 646], fill=BLUE)
    t = "LARRY 2.0"
    f = font(F_HEAD, 170)
    d.text(((W - d.textlength(t, font=f)) / 2, 380), t, font=f, fill=WHITE)
    sub = ("Human-supervised bomb defusal robot" if kind == "intro"
           else "Find it.   Confirm it.   Act safely.")
    f2 = font(F_HEAD, 52)
    d.text(((W - d.textlength(sub, font=f2)) / 2, 680), sub, font=f2, fill="#6fb3ff")
    f3 = font(F_HEAD, 30)
    foot = "GUARDIANS AUTONOMOUS  ·  inert test prop  ·  every move approved by a human"
    d.text(((W - d.textlength(foot, font=f3)) / 2, 120), foot, font=f3, fill="#9fb1c7")   # top: subtitles use the bottom
    im.save(path)


def png_stats_bg(path: Path):
    """Navy 'ops display' layer laid over the real footage: heavier on the left where the text sits,
    fine grid, range rings, corner brackets and the footage credit."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for x in range(W):
        a = int(235 - 150 * min(1, x / (W * 0.75)))
        d.line([(x, 0), (x, H)], fill=(10, 26, 57, a))
    for x in range(0, W, 60):
        d.line([(x, 0), (x, H)], fill=(40, 90, 160, 70))
    for y in range(0, H, 60):
        d.line([(0, y), (W, y)], fill=(40, 90, 160, 70))
    f = font(F_BODY, 24)
    d.text((W - 50 - d.textlength(CREDIT, font=f), 230), CREDIT, font=f, fill=(200, 214, 230, 220))
    cx, cy = W - 330, H // 2
    for r in (120, 220, 320, 420):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(0, 90, 190), width=2)
    d.line([(cx - 440, cy), (cx + 440, cy)], fill=(0, 90, 190), width=2)
    d.line([(cx, cy - 440), (cx, cy + 440)], fill=(0, 90, 190), width=2)
    for (x, y, sx, sy) in ((40, 40, 1, 1), (W - 40, 40, -1, 1), (40, H - 40, 1, -1), (W - 40, H - 40, -1, -1)):
        d.line([(x, y), (x + 70 * sx, y)], fill=BLUE, width=5)
        d.line([(x, y), (x, y + 70 * sy)], fill=BLUE, width=5)
    im.save(path)


def png_stat(big: str, l1: str, l2: str, n: int, of: int, path: Path):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x0, y0 = 150, 280
    d.rectangle([x0, y0, x0 + 12, y0 + 420], fill=BLUE)
    d.text((x0 + 50, y0 - 10), f"{n:02d} / {of:02d}", font=font(F_HEAD, 30), fill="#6fb3ff")
    fb = font(F_HEAD, 190 if len(big) <= 5 else 150)
    d.text((x0 + 44, y0 + 30), big, font=fb, fill=WHITE)
    d.text((x0 + 50, y0 + 270), l1, font=font(F_BODY, 46), fill="#c9d6e6")
    d.text((x0 + 50, y0 + 335), l2, font=font(F_BOLD, 50), fill="#6fb3ff")
    im.save(path)


def broll_clip(shots, dur: float, path: Path, tmp: Path, tag: str):
    """Real footage for one stat: shots at natural speed (slight slow-mo if short), filling `dur`."""
    total = sum(b - a for _, a, b in shots)
    k = min(max(total / dur, 0.6), 1.0)
    parts = []
    for i, (src, a, b) in enumerate(shots):
        p = tmp / f"{tag}_{i}.mp4"
        run(["-ss", a, "-to", b, "-i", SOURCES[src], "-an", "-vf",
             f"setpts=PTS/{k:.4f},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
             f"eq=saturation=0.75:contrast=1.05,fps={FPS},format=yuv420p,setsar=1",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, p])
        parts.append(p)
    lst = tmp / f"{tag}.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    joined = tmp / f"{tag}_joined.mp4"
    run(["-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", joined])
    run(["-i", joined, "-vf", f"tpad=stop_mode=clone:stop_duration=10,trim=duration={dur:.3f},setpts=PTS-STARTPTS",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, path])


def stats_clip(sec: dict, slots, dur: float, path: Path, tmp: Path):
    bg = tmp / "stats_bg.png"
    png_stats_bg(bg)
    segs = []
    for i, ((a, b), shots) in enumerate(zip(slots, sec["broll"])):
        p = tmp / f"broll_{i}.mp4"
        broll_clip(shots, b - a, p, tmp, f"b{i}")
        segs.append(p)
    lst = tmp / "broll.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in segs))
    footage = tmp / "footage.mp4"
    run(["-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", footage])
    # footage, slow push-in, navy ops layer and a sweeping scan line on top
    run(["-i", footage, "-loop", 1, "-t", dur, "-i", bg,
         "-f", "lavfi", "-i", f"color=c=0x0074fe@0.5:s={W}x4:r={FPS}:d={dur:.3f}",
         "-filter_complex",
         f"[0:v]scale={W}:{H},setsar=1,fps={FPS},"
         f"zoompan=z='min(zoom+0.0004,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}[ft];"
         f"[1:v]format=rgba,fps={FPS}[ov];[ft][ov]overlay=0:0[bg];"
         f"[2:v]format=rgba[ln];[bg][ln]overlay=0:'mod(t*240,{H})',format=yuv420p",
         "-t", dur, "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, path])


# =================================================================== music (synthesised, royalty-free)
def make_music(seconds: float, path: Path, sr: int = 44100):
    bpm = 92.0
    beat = 60 / bpm
    n = int(seconds * sr)
    t = np.arange(n) / sr
    out = np.zeros((n, 2))
    # A minor - F - C - G, one chord per bar (4 beats)
    chords = [[57, 60, 64], [53, 57, 60], [48, 55, 60], [55, 59, 62]]
    roots = [45, 41, 36, 43]
    hz = lambda m: 440 * 2 ** ((m - 69) / 12)
    bar = 4 * beat
    # pad: detuned saws, gently low-passed, slow swell per bar
    for b in range(int(seconds / bar) + 1):
        s, e = int(b * bar * sr), min(n, int((b + 1) * bar * sr) + int(0.3 * sr))
        if s >= n:
            break
        tt = t[s:e] - t[s]
        env = np.minimum(1, tt / 0.8) * np.exp(-0.15 * tt)
        ch = chords[b % 4]
        sig = np.zeros(e - s)
        for m in ch:
            for det in (-0.08, 0.08):
                f = hz(m + det)
                sig += 2 * ((tt * f) % 1) - 1
        from scipy.signal import lfilter
        a = 0.06   # one-pole low-pass (warm pad)
        sig = lfilter([a], [1, -(1 - a)], sig) * env * 0.05
        bass = np.sin(2 * np.pi * hz(roots[b % 4]) * tt) * env * 0.18
        out[s:e, 0] += sig * 0.9 + bass
        out[s:e, 1] += sig * 1.1 + bass
    # arpeggio pluck on 8ths, gentle
    step = beat / 2
    for k in range(int(seconds / step)):
        st = k * step
        if st < 4 * bar * 0.5:
            continue   # comes in after the intro
        ch = chords[int(st / bar) % 4]
        m = ch[k % 3] + 12
        s = int(st * sr)
        L = min(n - s, int(0.5 * sr))
        if L <= 0:
            break
        tt = np.arange(L) / sr
        tone = (2 * np.abs(2 * ((tt * hz(m)) % 1) - 1) - 1) * np.exp(-6 * tt) * 0.05
        pan = 0.3 + 0.4 * ((k % 4) / 3)
        out[s:s + L, 0] += tone * (1 - pan)
        out[s:s + L, 1] += tone * pan
    # soft kick on each beat + airy hat on off-beats after the intro
    for k in range(int(seconds / beat)):
        st = k * beat
        if st < 2 * bar:
            continue
        s = int(st * sr)
        L = min(n - s, int(0.25 * sr))
        if L <= 0:
            break
        tt = np.arange(L) / sr
        kick = np.sin(2 * np.pi * (50 + 60 * np.exp(-30 * tt)) * tt) * np.exp(-14 * tt) * 0.22
        out[s:s + L] += kick[:, None]
        s2 = int((st + beat / 2) * sr)
        L2 = min(n - s2, int(0.06 * sr))
        if L2 > 0:
            hat = np.random.default_rng(k).normal(0, 1, L2) * np.exp(-60 * np.arange(L2) / sr) * 0.025
            out[s2:s2 + L2] += hat[:, None]
    # fade in/out and normalise
    fade = np.minimum(1, np.minimum(t / 3.0, (seconds - t) / 4.0))[:, None]
    out *= fade
    out /= max(1e-9, np.abs(out).max()) / 0.7
    pcm = (out * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# =================================================================== video sections
def base_clip(sec: dict, dur: float, path: Path, tmp: Path):
    """Cut the section's clips, speed them to fill `dur` exactly, 1920x1080."""
    clips = sec["clips"]
    total_src = sum(b - a for _, a, b in clips)
    k = total_src / dur                       # playback speed for the whole section
    k = min(max(k, 0.5), 4.0)
    parts = []
    for i, (src, a, b) in enumerate(clips):
        p = tmp / f"part_{i}.mp4"
        fit = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x0a1a39"
               if src in SCREEN else
               f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}")
        run(["-ss", a, "-to", b, "-i", SOURCES[src], "-an",
             "-vf", f"setpts=PTS/{k:.4f},{fit},fps={FPS},format=yuv420p,setsar=1",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, p])
        parts.append(p)
    lst = tmp / "parts.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    joined = tmp / "joined.mp4"
    run(["-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", joined])
    # pad (freeze last frame) or trim to the exact section length
    run(["-i", joined, "-vf", f"tpad=stop_mode=clone:stop_duration=10,trim=duration={dur:.3f},setpts=PTS-STARTPTS",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, path])


def card_clip(kind: str, dur: float, path: Path, tmp: Path):
    light, dark = tmp / "light.png", tmp / "dark.png"
    png_card(kind, light, True)
    png_card(kind, dark, False)
    if kind == "intro":
        a, b, switch = light, dark, 3.2
    else:
        a, b, switch = dark, light, max(1.0, dur - 3.4)
    run(["-loop", 1, "-t", dur, "-i", a, "-loop", 1, "-t", dur, "-i", b, "-filter_complex",
         f"[0:v]scale={W}:{H},setsar=1,fps={FPS}[a];[1:v]scale={W}:{H},setsar=1,fps={FPS},"
         f"format=yuva420p,fade=t=in:st={switch}:d=0.8:alpha=1[b];[a][b]overlay,format=yuv420p,"
         f"zoompan=z='min(zoom+0.0004,1.06)':d=1:s={W}x{H}:fps={FPS}",
         "-t", dur, "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, path])


def section(idx: int, sec: dict, first_num: int = 1) -> tuple[Path, Path, float]:
    tmp = BUILD / f"s{idx:02d}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    # 1) narration for this section, with timings
    lead, gap, tail = 0.7, 0.35, 0.9
    t, cues, wavs, num = lead, [], [], first_num
    for i, line in enumerate(sec["lines"]):
        larry = line.startswith("LARRY:")
        text = line[6:].strip() if larry else line
        w = tmp / f"line_{i}.wav"
        rec = None if larry else recorded(num)
        if not larry:
            num += 1
        if rec:
            print(f"[film]   line {num - 1:02d}: your recording {rec.name}", flush=True)
            d = use_recording(rec, w)
            caps = VOICE_DIR / "captions.json"   # optional: caption text matching how the line was actually read
            if caps.exists():
                text = json.loads(caps.read_text(encoding="utf-8")).get(str(num - 1), text)
        else:
            d = synth(text, w, larry)
        cues.append((t, t + d, text, larry))
        wavs.append((w, t))
        t += d + gap
    dur = t - gap + tail
    # section audio: lines placed at their start times
    audio = tmp / "voice.wav"
    inputs, mixes = [], []
    for j, (w, st) in enumerate(wavs):
        inputs += ["-i", w]
        mixes.append(f"[{j}:a]adelay={int(st * 1000)}|{int(st * 1000)},apad[a{j}]")
    run([*inputs, "-filter_complex",
         ";".join(mixes) + ";" + "".join(f"[a{j}]" for j in range(len(wavs)))
         + f"amix=inputs={len(wavs)}:normalize=0,atrim=0:{dur:.3f}[out]",
         "-map", "[out]", "-ar", SR, "-ac", 1, audio])
    # 2) picture
    base = tmp / "base.mp4"
    if "card" in sec:
        card_clip(sec["card"], dur, base, tmp)
        overlays = []
    else:
        overlays = []
        if "stats" in sec:
            ends = [c[0] for c in cues[1:]] + [dur]
            starts = [0.0] + ends[:-1]
            stats_clip(sec, list(zip(starts, ends)), dur, base, tmp)
            for i, ((big, l1, l2), (a, _, _, _)) in enumerate(zip(sec["stats"], cues)):
                sp = tmp / f"stat_{i}.png"
                png_stat(big, l1, l2, i + 1, len(sec["stats"]), sp)
                overlays.append((sp, a - 0.25, ends[i] - 0.05))
        else:
            base_clip(sec, dur, base, tmp)
        tp = tmp / "title.png"
        png_title(sec["title"], tp)
        overlays.append((tp, 0.3, dur))
        lb = tmp / "logo.png"
        png_logo_bug(lb)
        overlays.append((lb, 0.0, dur))
    for i, (a, b, text, larry) in enumerate(cues):
        p = tmp / f"cue_{i}.png"
        (png_larry if larry else png_subtitle)(text, p)
        overlays.append((p, a - 0.1, b + (0.6 if larry else 0.15)))
    final = tmp / "section.mp4"
    ins = ["-i", base]
    chain, last = [], "[0:v]"
    for j, (p, a, b) in enumerate(overlays, start=1):
        ins += ["-loop", 1, "-t", dur, "-i", p]
        st = max(0.0, a)
        # every overlay fades in and out instead of popping
        chain.append(f"[{j}:v]format=rgba,fps={FPS},fade=t=in:st={st:.2f}:d=0.3:alpha=1,"
                     f"fade=t=out:st={max(st, b - 0.3):.2f}:d=0.3:alpha=1[o{j}]")
        chain.append(f"{last}[o{j}]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[v{j}]")
        last = f"[v{j}]"
    chain.append(f"{last}fade=t=in:st=0:d=0.4,fade=t=out:st={dur - 0.4:.2f}:d=0.4,format=yuv420p[vout]")
    run([*ins, "-filter_complex", ";".join(chain), "-map", "[vout]", "-t", dur,
         "-c:v", "libx264", "-preset", "medium", "-crf", 20, "-r", FPS, final])
    return final, audio, dur


def main() -> None:
    import sys
    global VOICE_DIR
    short = "--short" in sys.argv
    sections, out = (SHORT_SECTIONS, OUT_SHORT) if short else (SECTIONS, OUT)
    if "--voice" in sys.argv:
        VOICE_DIR = Path(sys.argv[sys.argv.index("--voice") + 1]).resolve()
        if not VOICE_DIR.is_dir():
            raise SystemExit(f"voice folder not found: {VOICE_DIR}")
        out = out.with_name(out.stem + "-my-voice.mp4")
        have = [n for n in range(1, len(narrator_lines(sections)) + 1) if recorded(n)]
        print(f"[film] using {len(have)}/{len(narrator_lines(sections))} recordings from {VOICE_DIR}", flush=True)
    missing = [str(p) for p in SOURCES.values() if not p.exists()] + ([str(VOICE)] if not VOICE.exists() else [])
    if missing:
        raise SystemExit("missing inputs:\n  " + "\n  ".join(missing))
    BUILD.mkdir(exist_ok=True)
    vids, auds, durs, num = [], [], [], 1
    for i, sec in enumerate(sections):
        print(f"[film] section {i + 1}/{len(sections)}: {sec.get('title', sec.get('card'))}", flush=True)
        v, a, d = section(i, sec, num)
        num += sum(not ln.startswith("LARRY:") for ln in sec["lines"])
        vids.append(v)
        auds.append(a)
        durs.append(d)
    total = sum(durs)
    # picture
    lst = BUILD / "sections.txt"
    lst.write_text("".join(f"file '{v.as_posix()}'\n" for v in vids))
    picture = BUILD / "picture.mp4"
    run(["-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", picture])
    # narration track
    alst = BUILD / "voice.txt"
    alst.write_text("".join(f"file '{a.as_posix()}'\n" for a in auds))
    voice = BUILD / "voice.wav"
    run(["-f", "concat", "-safe", 0, "-i", alst, "-c", "copy", voice])
    # music, ducked under the voice
    music = BUILD / "music.wav"
    print("[film] composing music", flush=True)
    make_music(total + 0.5, music)
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["-i", picture, "-i", voice, "-i", music, "-filter_complex",
         "[1:a]aresample=44100,asplit=2[v1][v2];"
         "[2:a]volume=0.55[m];[m][v2]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[duck];"
         "[v1][duck]amix=inputs=2:normalize=0,alimiter=limit=0.95[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
         "-shortest", "-movflags", "+faststart", out])
    (BUILD / "timeline.json").write_text(json.dumps(
        [{"section": s.get("title", s.get("card")), "seconds": round(d, 2)} for s, d in zip(sections, durs)], indent=2))
    print(f"[film] wrote {out}  {total:.1f}s  {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
