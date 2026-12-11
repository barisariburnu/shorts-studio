"""Local paths, settings, atomic snapshots and an interprocess lock."""
import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
VAR = ROOT / "var"
CHANNELS = ROOT / "channels"
UTC = timezone.utc
KEYS = ("POSTIZ_BASE_URL", "POSTIZ_API_KEY", "ELEVENLABS_API_KEY", "ELEVENLABS_MONTHLY_CHARS")


def read(path, default=None):
    if not path.is_file() and default is not None:
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    """Atomically replace a UTF-8 file, keeping the previous version on failure."""
    path.parent.mkdir(exist_ok=True, parents=True)
    if not isinstance(data, str):
        data = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8",
                                     newline="\n") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


@contextlib.contextmanager
def single_writer(lane=None):
    """Drop the lock automatically on process termination, including crashes."""
    VAR.mkdir(parents=True, exist_ok=True)
    with (VAR / "worker.lock").open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                mode=fcntl.LOCK_SH if lane else fcntl.LOCK_EX
                fcntl.flock(f.fileno(), mode | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Stüdyo zaten çalışıyor. Bu tur atlandı.") from None
        if lane and os.name=="posix":
            with (VAR / ("worker-"+slug_id(lane)+".lock")).open("a+b") as own:
                fcntl.flock(own.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                yield
        else:
            yield


def settings():
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() in KEYS:
                env[k.strip()] = v.strip().strip('"').strip("'")
    return {k: os.environ.get(k, env.get(k, "")).strip() for k in KEYS}


def safe_error(exc, env):
    """Do not log arbitrary server responses or secrets."""
    note = str(exc) if isinstance(exc, (ValueError, RuntimeError, OSError)) else type(exc).__name__
    for key in KEYS:
        if env.get(key):
            note = note.replace(env[key], "[gizli]")
    return " ".join(note.split())[:360]


def slug_id(slug):
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", slug) or re.fullmatch(
            r"con|aux|prn|nul|com[0-9]|lpt[0-9]", slug):
        raise ValueError("Kanal kodu 2-48 küçük İngilizce harf, rakam veya tire içermeli ve harfle başlamalı.")
    return slug


def zone(cfg):
    try:
        return UTC if cfg["timezone"] == "UTC" else ZoneInfo(cfg["timezone"])
    except ZoneInfoNotFoundError:
        fallback=Path(__file__).resolve().parents[1]/"assets/New_York.tzif"
        if cfg["timezone"]=="America/New_York" and fallback.is_file():
            with fallback.open("rb") as src:
                return ZoneInfo.from_file(src,key="America/New_York")
        raise ValueError("Saat dilimi bulunamadı. IANA adını ve tzdata kurulumunu denetle.") from None


def validate_profile(cfg):
    if (cfg.get("format","dialogue") not in ("prayer","dialogue")
        or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cfg.get("facebook_time","09:00"))
        or not 1 <= len(cfg["name"].strip()) <= 40 or not cfg["brief"].strip()
        or not isinstance(cfg["series"], list) or not cfg["series"]
        or any(not isinstance(s, str) or not 1 <= len(s.strip()) <= 22 for s in cfg["series"])
        or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cfg["time"])
        or type(cfg["queue_depth"]) is not int or not 1 <= cfg["queue_depth"] <= 7
        or cfg["visibility"] not in ("public", "unlisted", "private")
        or type(cfg["made_with_ai"]) is not bool
        or not all(re.fullmatch("[a-zA-Z0-9_-]{6,80}", cfg["voices"][k]) for k in ("N" if cfg.get("format")=="prayer" else "NMY"))
        or not 0.7 <= float(cfg["speed"]) <= 1.2 or not cfg["model"]):
        raise ValueError("Geçersiz kanal ayarları. channel.json dosyasını incele.")
    zone(cfg)
    return cfg


def profile(slug):
    folder=CHANNELS / slug_id(slug)
    cfg=read(folder / "channel.json")
    if (folder / "schedule.json").exists():
        from .calendar import validate
        cfg["schedule"]=validate(read(folder / "schedule.json"))
    if cfg.get("format") in ("matchday","returnreplay","ayet"):
        zone(cfg)
        matchday=cfg["format"]=="matchday"
        daily_limit=3 if cfg["format"]=="ayet" else 2
        gap=cfg.get("minimum_gap_minutes")
        cap=cfg.get("daily_max")
        if (type(gap) is not int or gap<(15 if matchday else 240)
                or (not matchday and (type(cap) is not int or not 1<=cap<=daily_limit))):
            raise ValueError("Günlük üst sınır veya asgari aralık geçersiz.")
        if not cfg.get("routes") or cfg["visibility"]!="public":
            raise ValueError("Kanal hedefleri veya görünürlük geçersiz.")
        return cfg
    return validate_profile(cfg)


def slugs():
    return sorted(p.parent.name for p in CHANNELS.glob("*/channel.json"))


def limit(env):
    value = env.get("ELEVENLABS_MONTHLY_CHARS", "")
    if not value.isdecimal() or int(value) <= 0 or not env.get("ELEVENLABS_API_KEY"):
        raise ValueError("ElevenLabs anahtarı ve pozitif aylık karakter sınırı gerekli.")
    return int(value)


def isolated_env():
    """Allow a local Codex login, but never inject studio secrets or an API key."""
    allowed = {"HOME", "USERPROFILE", "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP",
               "TMPDIR", "LANG", "LC_ALL", "APPDATA", "LOCALAPPDATA", "COMSPEC",
               "PATHEXT", "HOMEDRIVE", "HOMEPATH", "PROGRAMFILES", "PROGRAMFILES(X86)",
               "USERNAME", "USER", "SHELL", "CODEX_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
               "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "SYSTEMDRIVE", "TERM", "TZ"}
    return {k:v for k,v in os.environ.items() if k.upper() in allowed}


def codex():
    binary = shutil.which("codex")
    if not binary:
        raise RuntimeError("Codex CLI bulunamadı.")
    r = subprocess.run([binary, "login", "status"], env=isolated_env(), timeout=25,
                       capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode or b"chatgpt" not in (r.stderr + r.stdout).lower():
        raise RuntimeError("Görevi çalıştıran kullanıcı için codex login ile ChatGPT oturumu aç.")
    return binary


def preflight(*, check_disk=True):
    for name in ("node", "ffmpeg", "ffprobe"):
        if not shutil.which(name):
            raise RuntimeError(f"{name} PATH içinde bulunamadı.")
    commands = [(["node", "-e", "require('@napi-rs/canvas').createCanvas(4,4)"], []),
                (["ffmpeg", "-hide_banner", "-encoders"], [b"libx264", b" aac "]),
                (["ffmpeg", "-hide_banner", "-filters"],
                 [b"noise ", b"loudnorm ", b"highpass ", b"atempo ", b"alimiter ", b"sidechaincompress "]),
                (["ffprobe", "-version"], [])]
    for cmd, needed in commands:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=25)
        if proc.returncode or not all(t in proc.stdout for t in needed):
            raise RuntimeError(f"{cmd[0]} bağımlılık kontrolü başarısız. BASLA.md dosyasına bak.")
    if not (ROOT / "assets/groove.wav").is_file():
        raise RuntimeError("Müzik dosyası eksik.")
    VAR.mkdir(exist_ok=True)
    if check_disk:
        require_space()


def require_space():
    """Keep room for confirmations and cleanup even when rendering must stop."""
    if shutil.disk_usage(VAR).free < 512*1024**2:
        raise RuntimeError("Diskte en az 512 MB boş alan gerekli.")


def now():
    return datetime.now(UTC).replace(microsecond=0)
