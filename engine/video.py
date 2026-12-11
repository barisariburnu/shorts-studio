"""Produce a local English edit and verify the exact exported streams."""
from fractions import Fraction
import hashlib
import json
import subprocess
from . import core, audio


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stamp(seconds):
    s, ms = divmod(round(seconds * 1000), 1000)
    return f"00:{s//60:02d}:{s%60:02d},{ms:03d}"


def transcript(folder, script, timeline):
    """Write only the English transcript and English subtitle sidecar."""
    roles = {"N":"Narrator", "M":script["series"], "Y":"You"}
    table = [script["title"], script.get("verse",""), ""]
    srt = []
    for i,(line, time) in enumerate(zip(script["lines"], timeline, strict=True), 1):
        table.extend([f'{stamp(time["st"])[3:8]}  {roles[line["who"]]}',line["text"],""])
        srt.extend([str(i),f'{stamp(time["st"])} --> {stamp(time["en"])}',line["text"],""])
    core.write(folder / "en.srt", "\n".join(srt)+"\n")
    core.write(folder / "diyalog.txt", "\n".join(table)+"\n")


def verify(path, quick=False, *, duration=40):
    """Only a complete 9:16 H.264 + stereo AAC file may leave the studio."""
    proc = subprocess.run(["ffprobe","-v","error","-show_streams","-of","json",str(path)],
                          capture_output=True, timeout=90)
    if proc.returncode:
        raise RuntimeError("MP4 okunamadı.")
    streams = json.loads(proc.stdout)["streams"]
    v = next((s for s in streams if s["codec_type"]=="video"), {})
    a = next((s for s in streams if s["codec_type"]=="audio"), {})
    w,h,fps = (540,960,15) if quick else (1080,1920,30)
    if (len(streams)!=2 or v.get("codec_name")!="h264" or a.get("codec_name")!="aac"
        or (v.get("width"),v.get("height")) != (w,h) or v.get("pix_fmt")!="yuv420p"
        or Fraction(v.get("avg_frame_rate","0"))!=fps or int(v.get("nb_frames",0))!=duration*fps
        or a.get("channels")!=2 or int(a.get("sample_rate",0))!=48000
        or any(abs(float(s.get("duration",0))-duration)>.08 for s in (v,a))
        or (duration==90 and any(float(s["duration"])>90 for s in (v,a)))):
        raise RuntimeError("Görüntü, ses veya süre doğrulanamadı.")
    return {"width":w,"height":h,"fps":fps,"duration":duration,"sha256":digest(path)}


def render(cfg, number, script, folder, env, *, live, quick=False, frames=False):
    if live and (quick or frames):
        raise ValueError("Önizleme ayarlarıyla yayın yapılamaz.")
    folder.mkdir(exist_ok=True, parents=True)
    out = folder / "video.mp4"
    report = folder / "qa.json"
    report.unlink(missing_ok=True)
    core.write(folder / "script.json",script)
    settings = dict(cfg, monthly_chars=core.limit(env) if live else 0)
    provider = audio
    if cfg.get("format") == "prayer":
        from . import prayer_audio as provider
    tl = provider.prepare_audio(script["lines"],settings,folder,core.VAR / "cache",
                            live=live,api_key=env.get("ELEVENLABS_API_KEY") if live else None)
    mode = core.read(folder / "audio.json")["mode"]
    if live and mode != "elevenlabs":
        raise RuntimeError("Önizleme sesi yayımlanamaz.")
    transcript(folder,script,tl)
    job = dict(channel=cfg["name"], number=number, series=script["series"], visual=script["visual"],
               duration=40, fps=15 if quick else 30, width=540 if quick else 1080,
               height=960 if quick else 1920, timeline=tl, audio=str(folder / "mix.wav"),
               out=str(out),cover=str(folder / "cover.jpg"),framesOnly=frames)
    job.update(format=cfg.get("format","dialogue"),verse=script.get("verse",""))
    job.update({k:cfg[k] for k in ("youLabel","otherLabel","replyLabel") if k in cfg})
    core.write(folder / "job.json",job)
    proc = subprocess.run(["node",str(core.ROOT / "renderer/render.cjs"),str(folder / "job.json")],
                          cwd=core.ROOT, capture_output=True, timeout=1800)
    if proc.returncode:
        raise RuntimeError("Görüntü oluşturulamadı. "+proc.stderr.decode("utf-8","replace")[-240:])
    if frames:
        return folder / "contact.jpg"
    core.write(report,dict(verify(out,quick),mode=mode,live=live,script=digest(folder/"script.json")))
    return out


def validated_video(folder, script):
    """Reconnect a resumed job only to its original verified production file."""
    path = folder/"video.mp4"
    qa = core.read(folder/"qa.json")
    if (qa.get("mode")!="elevenlabs" or qa.get("live") is not True
        or qa["script"]!=digest(folder/"script.json") or core.read(folder/"script.json")!=script
        or qa["sha256"]!=digest(path) or qa["width"]!=1080):
        raise RuntimeError("Dosya doğrulaması başarısız, yükleme durduruldu.")
    return path
