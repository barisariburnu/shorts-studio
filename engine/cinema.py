"""Stream a 40–90 second vertical film without writing individual frames to disk."""
import os
from pathlib import Path
import shutil
import subprocess

from . import core, video

FPS = 30
THEMES = ("tree", "ship", "night", "wheat", "mountain", "rain", "birds", "palm", "water")
# Original film cuts in the 24 fps edit. Round cumulative positions, never individual durations.
ANT = ((0, "macro", 0), (91, "vista", 0), (190, "vista", 1), (248, "macro", 1),
       (311, "macro", 2), (378, "macro", 3), (434, "macro", 6), (483, "macro", 4),
       (598, "vista", 3), (674, "macro", 7), (760, "vista", 2), (848, "macro", 5))


def _base(scene):
    """Keep the 40 second reference edit and its relative shot lengths."""
    if scene == "ant":
        cuts = [round(pos * FPS / 24) for pos, _, _ in ANT] + [40 * FPS]
        return [(name, shot, cuts[i+1] - cuts[i]) for i, (_, name, shot) in enumerate(ANT)]
    offset = THEMES.index(scene) * 12
    return [("nature", offset + i, frames) for i, frames in
            enumerate([106, 94, 101, 92, 104, 108, 93, 98, 99, 103, 93, 109])]


# Additional coverage for each four-shot act, in narrative order. A different
# lens and camera path accompany each return to a subject. The first three
# shots establish the act, and its original fourth shot always closes it.
_INSERTS = (
    (0, 3, 1, 2, 3),
    (1, 0, 3, 2, 0),
    (0, 1, 3, 2, 1),
)
_STRIDE = {"macro": 8, "vista": 4, "nature": len(THEMES) * 12}


def shots(scene, duration=40):
    """Return (renderer, composition, frames) with exact frame totals at 30 fps."""
    if type(duration) is not int or not 40 <= duration <= 90:
        raise ValueError("Film süresi 40–90 arasında tam saniye olmalı.")
    base = _base(scene)
    # About one new shot per 3⅓ seconds, favouring the middle act.
    per_act, remainder = divmod(round((duration - 40) * 3 / 10), 3)
    counts = (per_act + (remainder == 2), per_act + (remainder >= 1), per_act)
    edit = []
    for act, (inserts, count) in enumerate(zip(_INSERTS, counts)):
        views = [0, 1, 2, *inserts[:count]]
        if views[-1] == 3:
            views[-2], views[-1] = views[-1], views[-2]
        passes = [0, 0, 0, 1]  # Reserve the last view's original pass for the cut.
        for view in views:
            name, index, frames = base[4 * act + view]
            edit.append((name, index + passes[view] * _STRIDE[name], frames))
            passes[view] += 1
        edit.append(base[4 * act + 3])

    # Round cumulative boundaries so fractional frames never accumulate.
    weight = sum(frames for _, _, frames in edit)
    elapsed = start = 0
    plan = []
    for name, index, frames in edit:
        elapsed += frames
        end = round(elapsed * duration * FPS / weight)
        plan.append((name, index, end - start))
        start = end
    return plan


def binaries():
    return Path(os.environ.get("CINEMA_BIN", "/opt/shorts-cinema")).resolve()


def preflight(scene):
    """Reject missing local render dependencies before a metered voice request."""
    names = {"overlay"} | {name for name, _, _ in shots(scene)}
    if any(not (binaries()/name).is_file() or not os.access(binaries()/name, os.X_OK)
           for name in names) or not all(shutil.which(x) for x in ("node","ffmpeg","ffprobe")):
        raise RuntimeError("3B motorları eksik. Docker görüntüsünü yeniden oluştur.")


def encoder(folder):
    return ["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", "1080x1920", "-r", str(FPS), "-i", "pipe:0", "-i", str(folder/"mix.wav"),
            "-map", "0:v:0", "-map", "1:a:0", "-filter_threads", "2", "-vf",
            "scale=out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:v", "libx264", "-threads", "4", "-crf", "16", "-preset", "veryfast",
            "-maxrate", "8M", "-bufsize", "10M", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", "-metadata:s:a:0", "language=tur", str(folder/"building.mp4")]


def render(job_path):
    """Pipe the complete edit to the encoder, then validate it before committing."""
    data = core.read(job_path)
    duration = data.get("duration", 40)
    plan = shots(data["scene"], duration)
    work = job_path.parent
    plates = work / "captions"
    draft = work / "building.mp4"
    if plates.is_symlink() or draft.is_symlink():
        raise ValueError("Üretim hedefi güvenli değil.")
    if plates.exists():
        shutil.rmtree(plates)
    env = dict(core.isolated_env(), NODE_PATH=os.getenv("NODE_PATH", ""),
               OMP_NUM_THREADS=str(min(8, os.cpu_count() or 2)))
    overlay = export = None
    try:
        subprocess.run(["node", str(core.ROOT/"renderer/ayet.cjs"), str(job_path)],
                       cwd=work, env=env, check=True, timeout=90)
        overlay = subprocess.Popen([str(binaries()/"overlay"), str(plates)], cwd=work, env=env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        export = subprocess.Popen(encoder(work), stdin=overlay.stdout, cwd=work, env=env)
        overlay.stdout.close()
        for name, composition, count in plan:
            subprocess.run([str(binaries()/name), str(composition), "1080", "1920", str(count),
                            str(data["seed"])], stdout=overlay.stdin, cwd=work, env=env,
                           check=True, timeout=900)
        overlay.stdin.close()
        if overlay.wait(timeout=120) or export.wait(timeout=120):
            raise RuntimeError("3B film tamamlanamadı.")
        result = video.verify(draft, duration=duration)
        draft.replace(work/"video.mp4")
        return result["sha256"]
    finally:
        for child in (overlay, export):
            if child is not None:
                if child.poll() is None:
                    child.kill()
                child.wait()
                for pipe in (child.stdin, child.stdout):
                    if pipe is not None:
                        pipe.close()
        draft.unlink(missing_ok=True)
        if plates.is_dir():
            shutil.rmtree(plates)
