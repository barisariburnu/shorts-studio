"""Reclaim only known render outputs after confirmed delivery, under single_writer."""
import errno
import hashlib
import os
import re
from datetime import timedelta
from pathlib import Path

from . import audio, core, editor, queue

RECEIPTS = Path("/receipts")
INTERNAL = "http://postiz:5000/api/public/v1"
ARTIFACTS = frozenset(("video.mp4", "cover.jpg", "contact.jpg", "mix.wav",
                       "audio.json", "script.json", "diyalog.txt", "en.srt", "tr.srt",
                       "job.json", "qa.json", "analytics.json", "facebook-analytics.json"))


def owned_upload(env, path):
    """Record a checksum only for new uploads to an explicitly dedicated server."""
    if not (os.getenv("STUDIO_INTERNAL_POSTIZ") == "1" and
            os.getenv("STUDIO_POSTIZ_GC") == "true" and
            env["POSTIZ_BASE_URL"].rstrip("/") == INTERNAL):
        return None
    return dict(size=path.stat().st_size, sha256=core.read(path.parent/"qa.json")["sha256"])


def _receipt(job, state, protected):
    """Give the offline cleaner a delay after the LAST confirmed destination."""
    ownership = job.get("owned_upload")
    if not ownership or state.get("endpoint") != INTERNAL:
        return
    if os.getenv("STUDIO_INTERNAL_POSTIZ") != "1" or os.getenv("STUDIO_POSTIZ_GC") != "true":
        return
    media = job["media"]
    if media["path"] in protected or media["id"] in protected:
        return
    if not RECEIPTS.is_dir() or RECEIPTS.is_symlink():
        raise RuntimeError("Postiz temizlik diski bağlanmamış.")
    digest = hashlib.sha256((media["path"] + "\n" + ownership["sha256"]).encode()).hexdigest()
    after = (core.now() + timedelta(hours=24)).isoformat()
    core.write(RECEIPTS/(digest+".json"), dict(ownership, path=media["path"], published=True, after=after))


def complete(state, job):
    """A plan, a failed track, or a missing expected destination is never enough."""
    if not state.get("integration"):
        return False
    if "targets" in state or "item_id" in job:
        targets=set(state.get("targets",{}))
        if not targets or set(job.get("destinations",[]))!=targets or set(state.get("routes",{}))!=targets:
            return False
        return all(row and row.get("state")=="published" and row.get("post") and row.get("url")
                   for row in (queue.track(job,p) for p in targets))
    entries = [job]
    if (state.get("facebook_id") and not job.get("youtube_only")) or "facebook" in job:
        entries.append(job.get("facebook"))
    if job.get("strict") and not all(e and e.get("url") for e in entries):
        return False
    return all(isinstance(e, dict) and e.get("state") == "published" and
               isinstance(e.get("post"), str) and e["post"].strip() for e in entries)


def _clear(folder, *, scratch=False):
    """Remove only the renderer's own files. Leave user material and links alone."""
    count = size = 0
    if any(p.is_symlink() for p in (folder, *folder.parents) if p.is_relative_to(core.VAR)):
        raise RuntimeError("Bağlantılı üretim klasörü korunuyor.")
    if not folder.is_dir():
        return count, size
    for path in folder.iterdir():
        if not scratch and re.fullmatch(r"(audio|prayer)-[a-z0-9_]{8}", path.name) and not path.is_symlink():
            extra, amount = _clear(path, scratch=True)
            count += extra
            size += amount
            continue
        if scratch:
            if path.name not in {"voice.wav","fx.wav","mix.wav","line.txt","narrator.wav"}:
                continue
        elif path.name not in ARTIFACTS and not re.fullmatch(r"video\.mp4\.\d+\.tmp\.mp4", path.name):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        n = path.stat().st_size
        path.unlink()
        count += 1
        size += n
    try:
        folder.rmdir()
    except OSError as exc:
        if exc.errno not in (errno.ENOTEMPTY, errno.EEXIST):
            raise
    return count, size


def _snapshot():
    """Fail closed if any queue or paused channel cannot be interpreted."""
    root = core.VAR / "channels"
    states, keep, used = {}, set(), set()
    if core.VAR.is_symlink() or root.is_symlink():
        raise RuntimeError("Kuyruk veri dizini sembolik bağlantı olamaz.")
    for folder in root.iterdir() if root.is_dir() else ():
        file = folder / "state.json"
        if folder.is_symlink() or file.is_symlink():
            raise RuntimeError("Bağlantılı kanal defteri korunuyor.")
        if not file.is_file():
            if folder.is_dir() and any(f.is_dir() and f.name.isdecimal() for f in folder.iterdir()):
                raise RuntimeError("Bölüme ait kuyruk defteri eksik. Temizlik durdu.")
            continue
        slug = core.slug_id(folder.name)
        data = states[slug] = core.read(file)
        numbers = set()
        for job in data["jobs"]:
            n = job["number"]
            if type(n) is not int or n < 1 or n in numbers:
                raise RuntimeError("Bölüm defterindeki numaralar geçersiz.")
            numbers.add(n)
            if not complete(data, job):
                if job["script"].get("retired"):
                    raise RuntimeError("Temizlenmiş bölümün yayın kaydı tutarsız.")
                if not data.get("targets"):
                    keep.update(audio.take_ids(job["script"], core.profile(slug)))
                if job.get("media"):
                    used.update((job["media"]["id"], job["media"]["path"]))
    return states, keep, used


def collect(*, lane=None):
    """Retire scripts, previews and unshared audio. Safe to repeat after a crash."""
    states, keep, used = _snapshot()
    report = dict(episodes=0, files=0, bytes=0, takes=0)
    from .worker import lane_for,paths
    for slug, state in states.items():
        if lane and lane_for(slug)!=lane:
            continue
        changed = False
        for job in state["jobs"]:
            if not complete(state, job) or job["script"].get("retired"):
                continue
            number = f'{job["number"]:04d}'
            preview = core.VAR / "preview" / slug / number
            script = job["script"]
            compact = dict(title=script["title"], series=script.get("series"), lines=[],
                           retired=True, fingerprints=sorted(editor.triples(script)))
            _receipt(job, state, used)
            if state.get("targets"):
                from .spool import clear
                amount,size=clear(slug,job["number"],job["item_hash"])
                report["files"]+=amount
                report["bytes"]+=size
                job.pop("item",None)
            for folder in (queue.home(slug)/number, preview/"frames", preview):
                amount, size = _clear(folder)
                report["files"] += amount
                report["bytes"] += size
            job["script"] = compact
            for entry in (job, job.get("facebook", {}),job.get("instagram", {})):
                for key in ("owned_upload", "media", "attempted", "warning", "next_check","retry"):
                    entry.pop(key, None)
            report["episodes"] += 1
            changed = True
        # Keep recent similarity comparisons and preserve public titles for all older jobs.
        retired = [j["script"] for j in state["jobs"] if j["script"].get("retired")]
        for script in retired[:-120]:
            if script.pop("fingerprints", None) is not None:
                changed = True
        if changed:
            queue.save(slug, state)
    if states and lane in (None,"en"):
        report["takes"] = audio.retain_takes(core.VAR/"cache", keep)
    core.write(paths("last-cleanup",lane), dict(report, at=core.now().isoformat()))
    return report
