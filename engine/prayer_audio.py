"""Narrated, 40-second devotional mix. Paid voices share the studio audio ledger."""
from __future__ import annotations

import json
import math
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from . import audio

ASSETS = Path(__file__).resolve().parents[1] / "assets"
SCORE = ASSETS / "daybreak.wav"
PREVIEW = ASSETS / "daybreak-preview.wav"
RATE = audio.RATE
DURATION = 40


def _reference(lines):
    """Use the word-aligned offline reading only when every source line matches."""
    path = PREVIEW.with_suffix(".json")
    if not PREVIEW.is_file() or not path.is_file():
        return None
    source = json.loads(path.read_text(encoding="utf-8"))
    if len(source) != len(lines):
        return None
    if any(a[key] != b[key] for a, b in zip(source, lines)
           for key in ("text", "kind", "who")):
        return None
    return source


def _pause(before, after):
    """Keep the breath before the final response longer than a comma break."""
    if after["kind"] == "close":
        return .96
    if before["kind"] != after["kind"]:
        return .91
    return .44 if before["text"].endswith((",", "—", "-")) else .76


def _fit(lines, takes, muted):
    """Distribute silence by phrase boundary and retain timing after tempo adjustment."""
    gaps = [_pause(a, b) for a, b in zip(lines, lines[1:])]
    active = DURATION - .22 - 1.05
    original = sum(len(pcm) for pcm, _ in takes) / (2*RATE)
    desired = active - min(sum(gaps), 9.5)
    # Preserve natural timbre on an unusually long or short performance.
    tempo = max(.86, original/desired)
    if tempo > 1.35:
        tempo = max(1.35, original/(active - .36*len(gaps)))
    if tempo > 1.35 or original > 47:
        raise audio.AudioError("Prayer reading too long to fit naturally in 40 seconds")
    clips = []
    for pcm, _ in takes:
        if muted:
            clips.append(bytes(2*round(len(pcm)/(2*tempo))))
            continue
        samples = audio._samples(pcm)
        rms = math.sqrt(sum(x*x for x in samples)/len(samples))
        level = min(10, 3220/max(1, rms))
        adjust = (f"atempo={tempo:.7f},volume={level:.6f},"
                  "alimiter=limit=0.84:level=0:latency=1")
        clips.append(audio._ff([*audio.FORMAT, "-i", "pipe:0", "-af", adjust,
                                *audio.FORMAT, "pipe:1"], data=pcm))
    rest = active - sum(map(len, clips))/(2*RATE)
    if rest < len(gaps)*.15:
        raise audio.AudioError("Prayer reading has insufficient breathing room")
    track = bytearray(2*RATE*DURATION)
    offset = round(.22*RATE)
    timeline = []
    for i, (row, (pcm, spans), clip) in enumerate(zip(lines, takes, clips, strict=True)):
        end = offset + len(clip)//2
        if not clip or end > DURATION*RATE:
            raise audio.AudioError("Invalid prayer timing")
        track[2*offset:2*end] = clip
        timeline.append(audio._timing(row, offset/RATE, end/RATE, spans, len(pcm)/(2*RATE)))
        if i < len(gaps):
            offset = end + round(RATE*rest*gaps[i]/sum(gaps))
    return bytes(track), timeline


def _mix(folder, voice, mode, output):
    """Use a warm, centered narrator above a gently ducked piano bed."""
    if mode == "preview-captions":
        # A voice-free export is a preview only. Do not synthesize mock speech sounds.
        args = ["-i", str(SCORE)]
        start = "[0:a]"
    else:
        args = ["-i", str(voice), "-i", str(SCORE)]
        tone = ("equalizer=f=190:t=q:w=1:g=1.25,equalizer=f=950:t=q:w=1:g=-1.7,"
                "equalizer=f=3140:t=q:w=1:g=2.3,lowpass=f=7180,"
                if mode == "preview-flite" else "")
        start = (
            "[0:a]aresample=48000,highpass=f=69," + tone +
            "acompressor=threshold=0.16:ratio=2.25:attack=12:release=112:makeup=1.08,"
            "aecho=0.96:1.0:41|87|143:0.047|0.022|0.009,"
            "pan=stereo|c0=c0|c1=c0,asplit[voice][control];"
            "[1:a]volume=0.241[bed];"
            "[bed][control]sidechaincompress=threshold=0.062:ratio=1.55:"
            "attack=35:release=450[duck];"
            "[voice][duck]amix=inputs=2:normalize=0,"
        )
    graph = (start + "loudnorm=I=-15.5:LRA=7:TP=-1.8,aresample=48000,"
             "apad,atrim=end_sample=1920000,afade=t=in:d=0.035,"
             "afade=t=out:st=39.18:d=0.82[out]")
    path = folder / "mix.wav"
    audio._ff([*args, "-filter_complex", graph, "-map", "[out]", "-ac", "2", "-ar",
               "48000", "-c:a", "pcm_s16le", str(path)])
    with wave.open(str(path), "rb") as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getnframes()) != (48000, 2, 1920000):
            raise audio.AudioError("Invalid prayer mix")
    path.replace(output)


def prepare_audio(lines, settings, workdir, cache, *, live, api_key):
    """Return English caption timings and render mix.wav without leaving temporary stems."""
    if type(live) is not bool or not 2 <= len(lines) <= 22:
        raise audio.AudioError("An explicit audio mode and 2–22 prayer lines are required")
    if any(row.get("who") != "N" or not row.get("text", "").strip()
           or len(row["text"]) > 500 or not row.get("kind") for row in lines):
        raise audio.AudioError("Prayer audio requires one narrator and non-empty lines")
    if not SCORE.is_file():
        raise audio.AudioError("Missing daybreak.wav")
    workdir = Path(workdir).resolve()
    workdir.mkdir(exist_ok=True, parents=True)
    filters = audio._ff(["-filters"])
    for name in ("highpass", "atempo", "alimiter", "acompressor", "aecho",
                 "loudnorm", "sidechaincompress", "pan", "equalizer"):
        if (" " + name + " ").encode() not in filters:
            raise audio.AudioError("Missing FFmpeg filter: " + name)
    with TemporaryDirectory(dir=workdir, prefix="prayer-") as tmp:
        folder = Path(tmp)
        timeline = None if live else _reference(lines)
        if timeline is not None:
            voice, mode, timestamps = PREVIEW, "preview-flite", "native-word-times"
        else:
            flite = b" flite " in filters
            muted = not live and not flite
            if live:
                takes = audio._live_takes(lines, settings, Path(cache), api_key)
                mode, timestamps = "elevenlabs", "character-to-word"
            else:
                takes = [audio._trim(*audio._preview(row["text"], "M", folder, flite), muted)
                         for row in lines]
                mode = "preview-captions" if muted else "preview-flite"
                timestamps = "estimated"
            track, timeline = _fit(lines, takes, muted)
            voice = folder / "narrator.wav"
            with wave.open(str(voice), "wb") as stream:
                stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                stream.writeframes(track)
        _mix(folder, voice, mode, workdir / "mix.wav")
    (workdir / "audio.json").write_text(json.dumps({
        "mode": mode, "duration": DURATION, "timing": timestamps, "music": SCORE.name,
        "words": sum(len(row["w"]) for row in timeline),
    }, indent=2), encoding="utf-8")
    return timeline
