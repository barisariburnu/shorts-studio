"""Run one foreground scheduler for all enabled channels in a Linux container."""
import argparse
from contextlib import contextmanager
from datetime import datetime
import os
import signal
import subprocess
import sys
import time

from . import core

LANES=("data","tr","en")
ALL_LANES=(*LANES,"analysis")


def lane_for(slug):
    if slug in ("matchday-arcade","returnreplay"):
        return "data"
    return "tr" if slug=="ayetlerden-hikayeler" else "en"


def paths(base,lane):
    return core.VAR/(base+("-"+lane if lane else "")+".json")


INTERVAL = 60
HEARTBEAT = 30
MAX_AGE = 120


def log(message):
    """Log scheduler events only. Keep child details in the studio's local logs."""
    print(f"{core.now().isoformat()}  {message}", flush=True)


@contextmanager
def owner():
    """Keep a second container from claiming the same mounted scheduler state."""
    core.VAR.mkdir(parents=True, exist_ok=True)
    with (core.VAR / "scheduler.lock").open("a+b") as stream:
        if os.name == "posix":
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # The CLI takes its own, separate single-writer lock on all platforms.
        yield


def healthy(lane=None):
    """Inspect a status snapshot without reading configuration or starting jobs."""
    try:
        snapshot = core.read(paths("worker",lane))
        age = (core.now() - datetime.fromisoformat(snapshot["heartbeat"])).total_seconds()
        code = snapshot["last_exit_code"]
        phase = snapshot["phase"]
        return (-5 <= age <= MAX_AGE and phase in ("running", "waiting")
                and ((type(code) is int and (code == 0 or (lane and code==2))) or (code is None and phase == "running")))
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        return False


class Worker:
    """Keep a fixed cadence, never overlapping or catching up missed ticks."""

    def __init__(self,lane=None):
        self.lane=lane
        self.stopping = False
        self.status = {"last_started": None, "last_finished": None, "last_exit_code": None}

    def stop(self, signum, frame):
        """Allow the current render and its remote receipts to finish safely."""
        self.stopping = True

    def beat(self, phase):
        self.status.update(phase=phase, heartbeat=core.now().isoformat())
        core.write(paths("worker",self.lane), self.status)

    def run_child(self):
        """Avoid inherited console output or a signal interrupting the child group."""
        cmd = [sys.executable, "-X", "utf8", "studio.py", "run"]
        if self.lane:
            cmd.extend(["--lane",self.lane])
        try:
            child = subprocess.Popen(
                cmd, cwd=core.ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=(os.name == "posix"),
            )
        except OSError:
            log("Üretim süreci başlatılamadı.")
            return 127
        with child:
            while True:
                try:
                    return child.wait(timeout=HEARTBEAT)
                except subprocess.TimeoutExpired:
                    self.beat("draining" if self.stopping else "running")

    def run(self, once=False):
        due = time.monotonic()
        result = 0
        while not self.stopping:
            self.status["last_started"] = core.now().isoformat()
            self.beat("running")
            if not self.lane:
                log("Kuyruk kontrolü başladı.")
            if self.stopping:
                break
            result = self.run_child()
            self.status.update(last_exit_code=result, last_finished=core.now().isoformat())
            if result:
                log(f"{self.lane or 'studio'} turunda sorun var (çıkış {result}). Kanal durumlarını incele.")
            elif not self.lane:
                log("Kuyruk kontrolü tamamlandı.")
            if once or self.stopping:
                break
            due += INTERVAL
            now = time.monotonic()
            if due <= now:
                due += (1 + int((now - due) // INTERVAL)) * INTERVAL
            while not self.stopping:
                self.beat("waiting")
                remaining = due - time.monotonic()
                if remaining <= 0:
                    break
                # Keep idle shutdown latency under a second without busy waiting.
                until = min(due, time.monotonic() + HEARTBEAT)
                while not self.stopping and (delay := until - time.monotonic()) > 0:
                    time.sleep(min(delay, 1.0))
        self.beat("stopped")
        log("Zamanlayıcı durdu.")
        return result if once else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shorts Studio sunucu zamanlayıcısı")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="Tek bir canlı tur çalıştır")
    mode.add_argument("--health", action="store_true", help="Son durum kaydını denetle")
    args = parser.parse_args(argv)
    parallel=os.getenv("STUDIO_SERVER")=="1" and os.getenv("STUDIO_LIVE")=="true" and os.name=="posix"
    if args.health:
        ok=all(healthy(name) for name in ALL_LANES) if parallel else healthy()
        return 0 if ok else 1
    worker = Worker()
    signal.signal(signal.SIGTERM, worker.stop)
    signal.signal(signal.SIGINT, worker.stop)
    try:
        with owner():
            if not parallel or args.once:
                return worker.run(once=args.once)
            from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
            workers=[Worker(name) for name in ALL_LANES]
            def drain(*args):
                for w in workers:
                    w.stop(*args)
            signal.signal(signal.SIGTERM,drain)
            signal.signal(signal.SIGINT,drain)
            with ThreadPoolExecutor(max_workers=len(workers)) as pool:
                tasks=[pool.submit(w.run) for w in workers]
                try:
                    wait(tasks,return_when=FIRST_COMPLETED)
                finally:
                    drain(None,None)
                return max(t.result() for t in tasks)
    except BlockingIOError:
        log("Bu veri dizini için başka bir zamanlayıcı çalışıyor.")
        return 75
    except OSError:
        log("Zamanlayıcı kayıt dizinine yazamadı. Disk alanını ve izinleri kontrol et.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
