"""Reclaim verified, single-use Studio MP4s on a dedicated local Postiz volume."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import stat
import time
from contextlib import ExitStack
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

LOG = logging.getLogger("postiz_gc")
RECEIPT = re.compile(r"[a-f0-9]{64}\.json")
MEDIA = re.compile(r"/uploads/([0-9]{4})/([0-9]{2})/([0-9]{2})/([0-9a-f]{32,34}\.mp4)")
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def _parts(path: str, public_url: str) -> tuple[str, ...]:
    """Accept only known, dated local upload paths, without normalizing input."""
    if not isinstance(path, str):
        raise ValueError
    if not path.startswith("/uploads/"):
        origin = public_url.removesuffix("/")
        url = urlsplit(origin)
        if (not origin.isascii() or any(ord(c) <= 32 for c in origin)
                or url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or origin != f"{url.scheme}://{url.netloc}"
                or not path.startswith(origin + "/uploads/")):
            raise ValueError
        path = path[len(origin):]
    match = MEDIA.fullmatch(path)
    if not match:
        raise ValueError
    parts = match.groups()
    date(*map(int, parts[:3]))
    return parts


def _directory(stack: ExitStack, path, parent=None) -> int:
    """Pin a real directory for descriptor-relative lookups."""
    fd = os.open(path, READ | os.O_DIRECTORY, dir_fd=parent)
    stack.callback(os.close, fd)
    return fd


def _identity(info):
    """Reject non-regular files and extra links, including changes during hashing."""
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _check(parent, name, identity):
    """Check that an entry still names the file we inspected."""
    if _identity(os.stat(name, dir_fd=parent, follow_symlinks=False)) != identity:
        raise ValueError


def _open_file(parent, name):
    """Avoid opening special files and close the descriptor if wrapping fails."""
    _identity(os.stat(name, dir_fd=parent, follow_symlinks=False))
    fd = os.open(name, READ, dir_fd=parent)
    try:
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _unique(pairs):
    """Reject ambiguous JSON fields."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _process(receipts, uploads, name, public_url, now):
    """Consume a due receipt only after matching content is removed or absent."""
    with _open_file(receipts, name) as receipt:
        original = _identity(os.fstat(receipt.fileno()))
        if original[2] > 4096:
            raise ValueError
        data = json.loads(receipt.read(4097).decode("utf-8"), object_pairs_hook=_unique)
        if (not isinstance(data, dict)
                or data.keys() != {"path", "after", "published", "size", "sha256"}
                or data["published"] is not True
                or type(data["size"]) is not int or data["size"] <= 0
                or not isinstance(data["sha256"], str)
                or not re.fullmatch("[0-9a-f]{64}", data["sha256"])
                or not isinstance(data["after"], str)
                or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:\+00:00|Z)", data["after"])):
            raise ValueError
        *folders, filename = _parts(data["path"], public_url)
        if datetime.fromisoformat(data["after"]) > now:
            return "pending"
        with ExitStack() as stack:
            parent = uploads
            try:
                for folder in folders:
                    parent = _directory(stack, folder, parent)
                video = _open_file(parent, filename)
            except FileNotFoundError:
                result = "missing"
            else:
                with video:
                    identity = _identity(os.fstat(video.fileno()))
                    if identity[2] != data["size"]:
                        raise ValueError
                    if hashlib.file_digest(video, "sha256").hexdigest() != data["sha256"]:
                        raise ValueError
                    _check(receipts, name, original)
                    _check(parent, filename, identity)
                    os.unlink(filename, dir_fd=parent)
                    result = "deleted"
        _check(receipts, name, original)
        os.unlink(name, dir_fd=receipts)
        return result


def collect(receipts, uploads, public_url, now=None) -> dict[str, int]:
    """Inspect independent receipts without exposing names or URLs in logs."""
    now = now or datetime.now(timezone.utc)
    counts = dict(deleted=0, missing=0, pending=0, skipped=0)
    with ExitStack() as stack:
        source = _directory(stack, receipts)
        target = _directory(stack, uploads)
        for name in os.listdir(source):
            if not RECEIPT.fullmatch(name):
                continue
            try:
                result = _process(source, target, name, public_url, now)
            except (OSError, ValueError, RecursionError):
                LOG.warning("Skipped an invalid, unsafe, changed or inaccessible receipt or upload.")
                result = "skipped"
            counts[result] += 1
    return counts


def main():
    """Run an opt-in hourly sweep, or one check for diagnostics."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    while True:
        if os.getenv("STUDIO_POSTIZ_GC") == "true":
            try:
                LOG.info("Postiz cleanup %s", collect("/receipts", "/uploads", os.getenv("POSTIZ_PUBLIC_URL", "")))
            except OSError:
                LOG.error("Postiz cleanup volumes unavailable.")
                if args.once:
                    return 1
        if args.once:
            return 0
        time.sleep(3600)


if __name__ == "__main__":
    raise SystemExit(main())
