"""Put short, dated English observations onto a rendered ReturnReplay MP4."""

import argparse
import json
import re
import subprocess
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


HEADER = r"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Gold,Segoe UI,29,&H0079CBFF,&H0079CBFF,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,7,0,0,0,1
Style: Lavender,Segoe UI,29,&H00FFB2AE,&H00FFB2AE,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,7,0,0,0,1
Style: Note,Segoe UI,34,&H00FFF7F4,&H00FFF7F4,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""


def timestamp(seconds: float) -> str:
    units = round(seconds * 100)
    return f"0:{units // 6000:02}:{units // 100 % 60:02}.{units % 100:02}"


def event(style: str, start: float, end: float, x: int, y: int, text: str) -> str:
    return f"Dialogue: 0,{timestamp(start)},{timestamp(end)},{style},,0,0,0,,{{\\pos({x},{y})\\fad(160,260)}}{text}\n"


def subtitle_script(notes: list[dict], months: list[str]) -> str:
    if not 1 <= len(notes) <= 2:
        raise ValueError("Provide one or two consecutive or distinct observations.")
    result = HEADER
    for n, note in enumerate(sorted(notes, key=lambda item: item["month"])):
        month, text = note["month"], note["text"].strip()
        if not re.fullmatch(r"[^{}\\\r\n]{1,53}", text):
            raise ValueError("Use a short, single-line text of at most 53 characters.")
        moment = months.index(month) * (58 - 1 / 30) / (len(months) - 1)
        if moment > 50.3:
            raise ValueError("Choose an earlier event so the note stays clear of the closing result.")
        end = min(53.5, moment + 5.35)
        label = date.fromisoformat(month + "-01").strftime("%b %Y").upper()
        style = note.get("style", ("Gold", "Lavender")[n])
        if style not in ("Gold", "Lavender"):
            raise ValueError("Use one of the existing series colours.")
        result += event(style, moment, end, 82, 1643 + n * 44, label)
        result += event("Note", moment, end, 251, 1639 + n * 44, text)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--prices", type=Path, required=True)
    parser.add_argument("--notes", type=Path, required=True, help="JSON array of month (YYYY-MM) and text objects")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output.exists() or output.suffix.lower() != ".mp4":
            raise ValueError("Provide a new .mp4 output path.")
        data = json.loads(args.prices.read_text(encoding="utf-8"))
        notes = json.loads(args.notes.read_text(encoding="utf-8"))
        subtitles = subtitle_script(notes, [row[0][:7] for row in data["closes"]])
        with TemporaryDirectory(prefix=".notes-", dir=output.parent) as temp:
            work = Path(temp)
            (work / "notes.ass").write_text(subtitles, encoding="utf-8")
            finished = work / "finished.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(args.video.resolve()),
                            "-vf", "ass=notes.ass", "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264",
                            "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                            "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "copy", "-movflags",
                            "+faststart", str(finished)], cwd=work, check=True)
            finished.rename(output)
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Note rendering failed: {error}\n")
    print(output)


if __name__ == "__main__":
    main()
