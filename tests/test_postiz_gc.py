"""Check the offline collector against private temporary mounts."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import SkipTest, TestCase
from unittest.mock import patch

if os.name != "posix":
    raise SkipTest("The local Postiz cleaner runs in a Linux container.")
from engine import postiz_gc as gc

ORIGIN = "https://social.example.org"
NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)


class CollectorTests(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.receipts = base / "receipts"
        self.uploads = base / "uploads"
        self.receipts.mkdir()
        self.name = "a" * 33 + ".mp4"
        self.video = self.uploads / "2026/11/06" / self.name
        self.video.parent.mkdir(parents=True)
        self.video.write_bytes(b"video")
        self.receipt = self.receipts / ("b" * 64 + ".json")
        self.record = dict(path="/uploads/2026/11/06/" + self.name,
                           sha256=hashlib.sha256(b"video").hexdigest(), size=5,
                           after=NOW.isoformat(), published=True)
        self.write()

    def write(self, **overrides):
        self.receipt.write_text(json.dumps(self.record | overrides))

    def sweep(self):
        return gc.collect(self.receipts, self.uploads, ORIGIN, NOW)

    def reject(self):
        with self.assertLogs(gc.LOG, level="WARNING") as logs:
            self.assertEqual(self.sweep()["skipped"], 1)
        self.assertNotIn(self.name, str(logs.output))
        self.assertNotIn(ORIGIN, str(logs.output))
        self.assertTrue(self.receipt.exists())
        self.assertTrue(self.video.exists())

    def test_grace_and_matching_content(self):
        sibling = self.video.with_suffix(".jpg")
        sibling.write_bytes(b"logo")
        self.write(after="2030-01-01T00:00:01+00:00")
        self.assertEqual(self.sweep()["pending"], 1)
        self.assertTrue(self.video.exists())
        self.write(path=ORIGIN + self.record["path"])
        self.assertEqual(self.sweep()["deleted"], 1)
        self.assertFalse(self.video.exists())
        self.assertFalse(self.receipt.exists())
        self.assertEqual(sibling.read_bytes(), b"logo")
        self.assertFalse(any(self.sweep().values()))

    def test_missing_is_complete_only_for_a_due_known_path(self):
        self.video.unlink()
        self.assertEqual(self.sweep()["missing"], 1)
        self.assertFalse(self.receipt.exists())
        self.write(path="/uploads/my-video.mp4")
        with self.assertLogs(gc.LOG):
            self.assertEqual(self.sweep()["skipped"], 1)
        self.assertTrue(self.receipt.exists())

    def test_reject_bad_receipts_paths_and_content(self):
        path = self.record["path"]
        for bad in (ORIGIN + ".evil" + path, "//evil/" + path, "/uploads/../" + path,
                    path.replace("/11/", "/13/"), path + "?secret", path + ".jpg",
                    path.replace("/11/", "/%2e%2e/"), path.replace("/11/", "/../")):
            self.write(path=bad)
            self.reject()
        for change in (dict(published=1), dict(published=False), dict(size=5.0),
                       dict(size=4), dict(sha256="a" * 64), dict(after="2020-01-01"),
                       dict(after="2000-01-01T00:00:00+01:00"), dict(extra=1)):
            self.write(**change)
            self.reject()
        for raw in ("{", "x" * 4097, '{"published":false,' + json.dumps(self.record)[1:]):
            self.receipt.write_text(raw)
            self.reject()
        self.write()
        self.video.write_bytes(b"other")
        self.reject()

    def test_symlinks_and_hardlinks(self):
        for item in (self.receipt, self.video, self.video.parent, self.video.parents[2]):
            backup = item.rename(item.with_name("aside"))
            item.symlink_to(backup)
            self.reject()
            item.unlink()
            backup.rename(item)
            if item.is_file():
                os.link(item, backup)
                self.reject()
                backup.unlink()

    def test_swap_during_hash_is_rejected(self):
        digest = hashlib.file_digest

        def swap(stream, algorithm):
            value = digest(stream, algorithm)
            self.video.unlink()
            self.video.write_bytes(b"other")
            return value

        with patch.object(hashlib, "file_digest", swap):
            self.reject()
        self.assertEqual(self.video.read_bytes(), b"other")

    def test_reject_special_files_without_opening(self):
        self.video.unlink()
        os.mkfifo(self.video)
        self.reject()
        self.video.unlink()
        self.video.mkdir()
        self.reject()

    def test_unrelated_files_and_default_off(self):
        self.receipt.rename(self.receipts / "wrong.json")
        self.assertFalse(any(self.sweep().values()))
        self.assertTrue(self.video.exists())
        with patch.object(gc, "collect") as collect, patch("sys.argv", ["gc", "--once"]), \
                patch.dict(os.environ, {}, clear=True):
            self.assertEqual(gc.main(), 0)
            collect.assert_not_called()
            os.environ.update(STUDIO_POSTIZ_GC="true", POSTIZ_PUBLIC_URL=ORIGIN)
            with self.assertLogs(gc.LOG, level="INFO"):
                self.assertEqual(gc.main(), 0)
            collect.assert_called_once_with("/receipts", "/uploads", ORIGIN)
