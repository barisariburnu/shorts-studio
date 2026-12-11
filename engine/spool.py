"""One private disk per renderer. Only the scheduler has publication credentials."""
import argparse
from contextlib import contextmanager
from datetime import datetime,timedelta
import hashlib
import importlib
import json
import os
from pathlib import Path
import signal
import shutil
import time

from . import core,video

REMOTE={"matchday-arcade":"matchday","returnreplay":"returnreplay"}
AYET = "ayetlerden-hikayeler"
DURATIONS = {"matchday-arcade": 52, "returnreplay": 58, AYET: 90}


def folder(slug,number):
    """Never derive directory names from untrusted match titles or external IDs."""
    if slug not in DURATIONS or type(number) is not int or number<1:
        raise ValueError("Üretim kimliği geçersiz.")
    root=Path(os.environ.get("STUDIO_RENDER_ROOT",core.VAR/"render")) if slug in REMOTE else core.VAR/"render"
    dst=root/slug/f"{number:08d}"
    if any(p.is_symlink() for p in (dst,dst.parent,root)):
        raise ValueError("Bağlantılı üretim dizini kullanılmaz.")
    return dst


def fingerprint(content):
    return hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()


def ayet_duration(seconds):
    """Validate the shared Ayet film duration before scheduling any destination."""
    if type(seconds) is not int or not 40 <= seconds <= DURATIONS[AYET]:
        raise ValueError("Ayet videosunun süresi geçersiz.")
    return seconds


def finish(slug, work, media, content):
    """Bind a single verified MP4 to all destinations and commit one receipt."""
    path = work / "video.mp4"
    if (work.is_symlink() or path.is_symlink() or not path.is_file()
            or not isinstance(media["title"], str) or not 2 <= len(media["title"]) <= 100):
        raise ValueError("Görüntü veya başlık doğrulanamadı.")
    seconds = DURATIONS[slug]
    if slug == AYET:
        receipt = work / "ayet-check.json"
        if receipt.is_symlink() or not receipt.is_file():
            raise ValueError("Ayet videosu üretim kaydı doğrulanamadı.")
        check = core.read(receipt)
        if not isinstance(check, dict):
            raise ValueError("Ayet videosu üretim kaydı geçersiz.")
        seconds = ayet_duration(check.get("duration"))
    result = video.verify(path, duration=seconds)
    if slug == AYET and (result["sha256"] != check.get("mediaSha256") or result["duration"] != seconds):
        raise ValueError("Ayet videosu üretim kaydıyla eşleşmiyor.")
    result.update(identity=fingerprint(content), metadata=media)
    core.write(work / "qa.json", result)


def request(slug,number,item,env):
    """Issue one durable render request, or consume a receipt after a restart."""
    work=folder(slug,number)
    work.mkdir(exist_ok=True,parents=True)
    req=work/"request.json"
    if req.is_symlink() or (work/"qa.json").is_symlink():
        raise ValueError("Bağlantılı üretim kaydı kullanılmaz.")
    if not req.exists():
        core.write(req,item)
    elif core.read(req)!=item:
        raise RuntimeError("Üretim işi değişmiş. Disk ve kuyruk kimliklerini denetle.")
    if not (work/"qa.json").exists():
        if slug in REMOTE:
            if (work/"retry.json").exists():
                raise RuntimeError("Video motoru işlemi tekrar deneyecek. "+slug)
            return None
        from . import ayet
        finish(slug,work,ayet.render(item,work,env),item)
    result=core.read(work/"qa.json")
    if result["identity"]!=fingerprint(item):
        raise RuntimeError("Üretim makbuzu eşleşmiyor.")
    if slug == AYET:
        # Jobs already committed with the v5 profile used a fixed forty seconds.
        result["duration"] = ayet_duration(result.get("duration", 40))
    return result


def clear(slug,number,item_hash):
    """Remove only a completed, correctly owned job's private staging directory."""
    work=folder(slug,number)
    if not work.exists():
        return 0,0
    if not (work/"qa.json").is_file() or core.read(work/"qa.json").get("identity")!=item_hash:
        raise RuntimeError("Geçici dosyaların sahipliği kanıtlanamadı.")
    files=list(work.rglob("*"))
    if any(p.is_symlink() for p in files):
        raise RuntimeError("İş dizininde sembolik bağlantı var.")
    size=sum(f.stat().st_size for f in files if f.is_file())
    for f in files:
        if f.is_file() and f.name!="qa.json":
            f.unlink()
    shutil.rmtree(work)
    return len(files),size


def abandon(slug,number,item):
    """Retire only expired requests never uploaded or submitted by the scheduler."""
    work=folder(slug,number)
    if not work.exists():
        return
    with exclusive(work):
        if (work/"request.json").exists() and core.read(work/"request.json")!=item:
            raise ValueError("Atlanan iş kimliği eşleşmiyor.")
        if any(obj.is_symlink() for obj in work.rglob("*")):
            raise ValueError("Bağlantılı iş dizini korunuyor.")
        shutil.rmtree(work)


def one(slug):
    """Pick the oldest uncommitted request. A crashed render is re-creatable."""
    root=folder(slug,1).parent
    for job in sorted(root.glob("[0-9]*/request.json")):
        work=job.parent
        if not work.name.isdigit() or job.is_symlink() or folder(slug,int(work.name))!=work:
            continue
        if (work/"qa.json").exists():
            continue
        retry=work/"retry.json"
        if retry.exists() and datetime.fromisoformat(core.read(retry)["after"])>core.now():
            continue
        try:
            if shutil.disk_usage(root).free<512*1024**2:
                raise RuntimeError("Disk dolu.")
            with exclusive(work):
                if not job.exists() or (work/"qa.json").exists():
                    continue
                item=core.read(job)
                producer=importlib.import_module("."+REMOTE[slug],__package__)
                data=producer.render(item,work,{})
                retry.unlink(missing_ok=True)
                finish(slug,work,data,item)
        except (BlockingIOError, FileNotFoundError):
            continue
        except Exception as exc:
            core.write(retry,dict(error=type(exc).__name__,after=(core.now()+timedelta(minutes=5)).isoformat()))
            print(slug,work.name,type(exc).__name__,"üretim bekliyor",flush=True)
        return True
    return False


@contextmanager
def exclusive(root):
    """A kernel lock also prevents overlap during a rolling redeploy."""
    import fcntl
    root.mkdir(exist_ok=True,parents=True)
    with (root/".owner").open("a+b") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def main():
    p=argparse.ArgumentParser()
    p.add_argument("slug",choices=tuple(REMOTE))
    p.add_argument("--once",action="store_true")
    args=p.parse_args()
    stop=False
    def drain(*_):
        nonlocal stop
        stop=True
    signal.signal(signal.SIGTERM,drain)
    signal.signal(signal.SIGINT,drain)
    root=folder(args.slug,1).parent
    with exclusive(root):
        while not stop:
            done=os.getenv("STUDIO_LIVE")=="true" and one(args.slug)
            if args.once:
                return
            if not done:
                time.sleep(3)


if __name__=="__main__":
    main()

