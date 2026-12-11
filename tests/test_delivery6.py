"""Offline checks for shared Ayet delivery and seven-day observations."""
from datetime import timedelta
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from engine import core, direct, spool, video


class AyetDelivery(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(core, "VAR", root))
        self.work = spool.folder(spool.AYET, 1)
        self.master = self.work / "video.mp4"
        self.work.mkdir(parents=True)
        self.master.write_bytes(b"master")
        self.meta = {"title": "Güzel Söz", "description": "İbrâhîm 14/24–25"}
        self.item = {"id": "test-item"}
        self.check = self.work / "ayet-check.json"
        self.qa = self.work / "qa.json"
        self.env = {"AYET_FACEBOOK_TOKEN": "offline"}
        self.job = {"script": self.meta, "digest": video.digest(self.master), "duration": 90}
        self.manifest = {"duration": 90, "mediaSha256": self.job["digest"]}
        core.write(self.check, self.manifest)
        self.seconds = 90

        # Exercise video.verify's real stream and digest checks, without encoding a long film.
        def probe(args, **kwargs):
            self.assertEqual(Path(args[-1]), self.master)
            seconds = self.seconds
            streams = [
                dict(codec_type="video", codec_name="h264", width=1080, height=1920,
                     pix_fmt="yuv420p", avg_frame_rate="30/1", nb_frames=seconds*30, duration=seconds),
                dict(codec_type="audio", codec_name="aac", channels=2, sample_rate=48000, duration=seconds)
            ]
            return CompletedProcess(args, 0, stdout=json.dumps({"streams": streams}))
        self.probe = self.enterContext(patch.object(video.subprocess, "run", side_effect=probe))
        self.account = self.enterContext(patch.object(direct, "verify_facebook"))
        self.send = self.enterContext(patch.object(direct, "send_facebook",
            return_value={"status": "planlandı", "id": "112"}))
        self.entry = {"slot": (core.now() + timedelta(hours=2)).isoformat(), "state": "uploaded"}

    def finish(self):
        spool.finish(spool.AYET, self.work, self.meta, self.item)

    def dispatch(self):
        direct.dispatch("facebook", direct.PAGE_ID, self.env, self.work, self.job, self.entry, lambda: None)

    def test_one_shared_file_receipt_and_cleanup(self):
        self.finish()
        self.probe.assert_called_once()
        qa = core.read(self.qa)
        self.assertEqual((qa["duration"], qa["sha256"]), (90, self.job["digest"]))
        self.assertEqual(spool.request(spool.AYET, 1, self.item, {}), qa)
        self.dispatch()
        self.assertEqual(self.send.call_args.args[1], self.master)
        self.assertEqual(self.entry["state"], "scheduled")
        self.assertEqual(list(self.work.rglob("*.mp4")), [self.master])
        spool.clear(spool.AYET, 1, qa["identity"])
        self.assertFalse(self.work.exists())

    def test_valid_durations_and_legacy_jobs_keep_the_master(self):
        for duration in (55, 89, 90, 40):
            self.seconds = self.job["duration"] = self.manifest["duration"] = duration
            core.write(self.check, self.manifest)
            self.finish()
            self.dispatch()
            self.assertEqual(self.send.call_args.args[1], self.master)
        self.job.pop("duration")
        receipt = core.read(self.qa)
        receipt.pop("duration")
        core.write(self.qa, receipt)
        self.assertEqual(spool.request(spool.AYET, 1, self.item, {})["duration"], 40)
        self.dispatch()
        self.assertEqual(self.send.call_args.args[1], self.master)

    def test_invalid_lengths_or_digests_never_commit(self):
        for key, value in [("duration", seconds) for seconds in (39, 91, 50.5, "90", True, 41)] + [
                ("mediaSha256", None), ("mediaSha256", "0"*64)]:
            with self.subTest(key=key, value=value), patch.dict(self.manifest, {key: value}):
                core.write(self.check, self.manifest)
                with self.assertRaises((ValueError, RuntimeError)):
                    self.finish()
                self.assertFalse(self.qa.exists())

    def test_resuming_does_not_bypass_the_duration_limit(self):
        self.finish()
        core.write(self.qa, dict(core.read(self.qa), duration=91))
        with self.assertRaises(ValueError):
            spool.request(spool.AYET, 1, self.item, {})

    def test_no_upload_for_oversize_missing_or_modified_file(self):
        for key, value in [("duration", 91), ("duration", "90"), ("duration", 39),
                           ("digest", None), ("digest", "0"*64)]:
            with self.subTest(key=key, value=value), patch.dict(self.job, {key: value}):
                with self.assertRaises(direct.ApiFailure):
                    self.dispatch()
        self.master.write_bytes(b"wrong content")
        with self.assertRaises(direct.ApiFailure):
            self.dispatch()
        self.master.unlink()
        with self.assertRaises(direct.ApiFailure):
            self.dispatch()
        self.account.assert_not_called()
        self.send.assert_not_called()

    def test_symlinks_never_use_matching_bytes_to_bypass_ownership(self):
        for path in (self.check, self.master, self.work):
            with self.subTest(path=path):
                other = path.with_name(path.name + ".actual")
                path.rename(other)
                path.symlink_to(other, target_is_directory=other.is_dir())
                try:
                    with self.assertRaises(ValueError):
                        self.finish()
                    if path != self.check:
                        with self.assertRaises(direct.ApiFailure):
                            self.dispatch()
                finally:
                    path.unlink()
                    other.rename(path)
        self.send.assert_not_called()

    def test_resumed_receipt_rejects_a_link(self):
        self.finish()
        other = self.work / "original.json"
        self.qa.rename(other)
        self.qa.symlink_to(other)
        with self.assertRaises(ValueError):
            spool.request(spool.AYET, 1, self.item, {})

    def test_uncertain_submission_checks_status_without_reading_or_sending_again(self):
        self.entry.update(remoteId="112", submissionStarted=True)
        self.master.unlink()
        with patch.object(direct, "facebook_receipt", return_value={"status": "planlandı", "id": "112"}):
            self.dispatch()
        self.send.assert_not_called()


class MetaInsights(TestCase):
    env = {"AYET_FACEBOOK_TOKEN": "offline"}
    watch = "post_video_view_time"
    plays = "fb_reels_total_plays"

    @staticmethod
    def metric(name, value, period="lifetime"):
        return {"name": name, "period": period, "values": [{"value": value}]}

    def test_one_request_preserves_real_zero_and_fractional_minutes(self):
        payload = {"data": [self.metric(self.plays, 0), self.metric(self.watch, 150000)]}
        with patch.object(direct, "graph", return_value=payload) as graph:
            self.assertEqual(direct.insights(self.env, "123"), [
                {"label": "Minutes watched", "data": [{"total": 2.5}]},
                {"label": "Plays", "data": [{"total": 0}]}])
            graph.assert_called_once_with("123/video_insights", "offline", metric=f"{self.watch},{self.plays}")

    def test_ambiguous_or_invalid_observations_are_absent(self):
        bad = [self.metric(self.plays, value)
               for value in (None, True, -1, float("nan"), float("inf"), 10**400, 1.5, {}, "missing")]
        bad.extend([self.metric(self.plays, 5, "day"), self.metric("unknown", 1),
                    dict(self.metric(self.plays, 5), values=[{"value": 1}, {"value": 2}]), None])
        for row in bad:
            with self.subTest(row=row), patch.object(direct, "graph",
                    return_value={"data": [row, self.metric(self.watch, 30000)]}):
                self.assertEqual(direct.insights(self.env, 123),
                                 [{"label": "Minutes watched", "data": [{"total": .5}]}])
        with patch.object(direct, "graph", return_value={"data": [self.metric(self.plays, 1)] * 2}):
            self.assertEqual(direct.insights(self.env, 123), [])

    def test_invalid_id_or_token_stops_locally_and_permission_errors_propagate(self):
        with patch.object(direct, "graph", side_effect=direct.ApiFailure("denied")) as graph:
            for env, post in [({}, "123"), (self.env, "123/other")]:
                with self.assertRaises(direct.ApiFailure):
                    direct.insights(env, post)
            graph.assert_not_called()
            with self.assertRaisesRegex(direct.ApiFailure, "denied"):
                direct.insights(self.env, "123")
