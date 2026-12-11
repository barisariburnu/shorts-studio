"""Offline crash/restart, calendar and channel-isolation checks for the local queue."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError, ZoneInfo

from engine import audio, core, editor, queue, video
from engine.postiz import Postiz, PostizError, Rejected


class Remote:
    """Emulate only the transport. Keep the real Postiz payload and matching logic."""

    def __init__(self):
        self.accounts = [dict(id="yt-a", name="Alpha", identifier="youtube", disabled=False)]
        self.posts = []
        self.uploads = self.creates = 0
        self.outcome = "accepted"
        self.failed_accounts = set()
        self.metrics = [{"label": "Views", "data": [{"total": "330"}]}]

    def request(self, method, endpoint, body=None, **kwargs):
        if (method, endpoint) == ("GET", "/integrations"):
            return self.accounts
        if method == "GET" and endpoint.startswith("/posts?"):
            return {"posts": self.posts}
        if method == "GET" and endpoint.startswith("/analytics/post/"):
            return self.metrics
        if (method, endpoint) == ("POST", "/upload"):
            self.uploads += 1
            return {"id": f"media-{self.uploads}", "path": f"/uploads/{self.uploads}.mp4"}
        if (method, endpoint) != ("POST", "/posts"):
            raise AssertionError(f"Unexpected route {method} {endpoint}")
        payload = json.loads(body)
        results=[]
        for post in payload["posts"]:
            self.creates += 1
            target = post["integration"]["id"]
            if self.outcome == "reject" or target in self.failed_accounts:
                raise Rejected("HTTP 429")
            if self.outcome == "unknown":
                raise PostizError("No HTTP response")
            item = dict(post, id=f"post-{self.creates}", publishDate=payload["date"], state="QUEUE")
            self.posts.append(item)
            results.append({"postId": item["id"], "integration": target})
        if self.outcome == "lost":
            raise PostizError("Connection closed after commit")
        return results


class QueueTests(unittest.TestCase):
    """Use fresh paths, script copies, a fixed UTC clock and no external processes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.original = core.ROOT / "channels" / "the-second-reply"
        self.enterContext(patch.object(core, "VAR", self.root / "var"))
        self.enterContext(patch.object(core, "CHANNELS", self.root / "channels"))
        self.clock = datetime(2030, 7, 1, 10, tzinfo=core.UTC)
        self.enterContext(patch.object(core, "now", side_effect=lambda: self.clock))
        self.env = dict(POSTIZ_BASE_URL="https://postiz.invalid/public/v1",
                        POSTIZ_API_KEY="fake-post-key", ELEVENLABS_API_KEY="fake-voice-key",
                        ELEVENLABS_MONTHLY_CHARS="20000")
        self.remote = Remote()
        self.http = self.enterContext(patch.object(Postiz, "_request", side_effect=self.remote.request))
        self.render = self.enterContext(patch.object(video, "render", side_effect=self.fake_render))
        self.enterContext(patch.object(editor, "ask", side_effect=AssertionError("Unexpected Codex request")))
        self.tts = self.enterContext(patch.object(audio, "_request", return_value=b"fake-take"))
        self.enterContext(patch.object(audio, "_month", side_effect=lambda: self.clock.strftime("%Y-%m")))
        self.channel("alpha", 1, queue_depth=3)

    def channel(self, slug, first, queue_depth=1):
        folder = core.CHANNELS / slug
        profile = core.read(self.original / "channel.json")
        profile.update(name=slug.title(), timezone="UTC", time="14:00", queue_depth=queue_depth,
                       series=["Client", "Coworker", "Manager"], visibility="public")
        core.write(folder / "channel.json", profile)
        (folder / "episodes").mkdir(exist_ok=True)
        for n in range(1, 9):
            shutil.copyfile(self.original / f"episodes/{first+n-1:04d}.json",
                            folder / f"episodes/{n:04d}.json")

    def configure(self, slug="alpha", **changes):
        core.write(core.CHANNELS / slug / "channel.json", dict(core.profile(slug), **changes))

    def fake_render(self, cfg, n, script, folder, env, *, live):
        """Keep the real shared billing ledger and video integrity gate in the test."""
        self.assertIs(live, True)
        settings = dict(cfg, monthly_chars=core.limit(env))
        list(audio._paid(script["lines"], settings, core.VAR / "cache", env["ELEVENLABS_API_KEY"]))
        core.write(folder / "script.json", script)
        path = folder / "video.mp4"
        path.write_bytes(f"{cfg['name']}-{n}".encode())
        core.write(folder / "qa.json", dict(live=True, mode="elevenlabs", width=1080,
                   sha256=video.digest(path), script=video.digest(folder / "script.json")))
        return path

    def activate_one(self):
        self.configure(queue_depth=1)
        queue.activate("alpha", self.env)

    def jobs(self, slug="alpha"):
        return queue.load(slug)["jobs"]

    def test_three_slots_idempotent_and_paused(self):
        self.assertEqual(queue.run(self.env), {})
        self.http.assert_not_called()
        self.assertEqual(queue.activate("alpha", self.env), "Alpha")
        for _ in range(2):
            self.assertEqual(queue.run(self.env), {"alpha": None})
        expected = [self.clock.replace(hour=14) + timedelta(days=n) for n in range(3)]
        self.assertEqual([queue.when(j) for j in self.jobs()], expected)
        self.assertEqual([j["state"] for j in self.jobs()], ["scheduled"] * 3)
        self.assertEqual((self.render.call_count, self.remote.uploads, self.remote.creates), (3, 3, 3))
        queue.pause("alpha")
        before = self.http.call_count
        self.clock += timedelta(days=5)
        self.assertEqual(queue.run(self.env), {})
        self.assertEqual(self.http.call_count, before)
        self.assertEqual(len(self.remote.posts), 3)

    def test_skips_missed_days_while_recording_success_and_failure(self):
        queue.activate("alpha", self.env)
        queue.fill("alpha", self.env)
        url = "https://youtube.com/shorts/ABCDEFGHIJK"
        self.remote.posts[0].update(state="PUBLISHED", releaseURL=url)
        self.remote.posts[1].update(state="FAILED")
        self.remote.posts[2].update(state="PUBLISHED")
        self.clock += timedelta(days=8, hours=4)
        queue.fill("alpha", self.env)
        items = self.jobs()
        self.assertEqual([j["state"] for j in items[:3]], ["published", "failed", "published"])
        self.assertEqual(items[0]["url"], url)
        self.assertEqual(core.read(queue.home("alpha") / "0001/analytics.json"), self.remote.metrics)
        self.assertEqual([queue.when(j) for j in items[3:]],
                         [self.clock + timedelta(days=n) for n in (1, 2, 3)])
        self.assertEqual([j["number"] for j in items], list(range(1, 7)))
        self.assertEqual(self.remote.creates, 6)

    def test_lost_response_recovers_by_exact_match_without_second_post(self):
        self.activate_one()
        self.remote.outcome = "lost"
        with self.assertRaises(PostizError):
            queue.fill("alpha", self.env)
        self.assertEqual(self.jobs()[0]["state"], "submitting")
        queue.fill("alpha", self.env)
        item, = self.jobs()
        self.assertEqual((item["state"], item["post"]), ("scheduled", "post-1"))
        self.assertEqual((self.render.call_count, self.remote.uploads, self.remote.creates), (1, 1, 1))

    def test_unconfirmed_submission_needs_explicit_recovery(self):
        self.activate_one()
        self.remote.outcome = "unknown"
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                queue.fill("alpha", self.env)
        self.assertEqual(self.remote.creates, 1)
        with self.assertRaises(ValueError):
            queue.recover("alpha", self.env)
        queue.recover("alpha", self.env, confirmed_absent=True)
        self.remote.outcome = "accepted"
        queue.fill("alpha", self.env)
        self.assertEqual((self.remote.uploads, self.remote.creates, len(self.remote.posts)), (1, 2, 1))

    def test_conflicting_matches_do_not_authorize_reposting(self):
        self.activate_one()
        self.remote.outcome = "lost"
        with self.assertRaises(PostizError):
            queue.fill("alpha", self.env)
        original, = self.remote.posts
        self.remote.posts.extend([dict(original, id="another"),
                                  dict(original, id="foreign", integration={"id": "other"})])
        with self.assertRaises(RuntimeError):
            queue.fill("alpha", self.env)
        for kwargs in (dict(confirmed_absent=True), dict(post_id="foreign")):
            with self.assertRaises(ValueError):
                queue.recover("alpha", self.env, **kwargs)
        queue.recover("alpha", self.env, post_id="post-1")
        self.assertEqual(self.jobs()[0]["state"], "scheduled")
        self.assertEqual(self.remote.creates, 1)

    def test_definite_rejection_reuses_upload_and_moves_expired_slot(self):
        self.activate_one()
        self.remote.outcome = "reject"
        with self.assertRaises(Rejected):
            queue.fill("alpha", self.env)
        self.assertEqual(self.jobs()[0]["state"], "uploaded")
        self.clock += timedelta(days=2, hours=6)
        self.remote.outcome = "accepted"
        queue.fill("alpha", self.env)
        self.assertEqual(queue.when(self.jobs()[0]), self.clock.replace(hour=14) + timedelta(days=1))
        self.assertEqual((self.render.call_count, self.remote.uploads, self.remote.creates), (1, 1, 2))

    def test_retry_blocks_modified_media_and_resumes_after_restoration(self):
        self.activate_one()
        with patch.object(Postiz, "upload", side_effect=PostizError("Upload timeout")):
            with self.assertRaises(PostizError):
                queue.fill("alpha", self.env)
        self.assertEqual(self.jobs()[0]["state"], "rendered")
        path = queue.home("alpha") / "0001/video.mp4"
        clean = path.read_bytes()
        path.write_bytes(b"replaced")
        with self.assertRaises(RuntimeError):
            queue.fill("alpha", self.env)
        self.assertEqual(self.remote.uploads, 0)
        path.write_bytes(clean)
        queue.fill("alpha", self.env)
        self.assertEqual((self.render.call_count, self.remote.uploads, self.remote.creates), (1, 1, 1))

    def test_heartbeat_and_channel_error_redact_secrets(self):
        self.activate_one()
        keys = (self.env["POSTIZ_API_KEY"], self.env["ELEVENLABS_API_KEY"])
        self.render.side_effect = RuntimeError("Provider error\n" + " ".join(keys))
        status = queue.run(self.env)
        self.assertTrue(status["alpha"])
        for data in (status, queue.load("alpha"), core.read(core.VAR / "last-run.json")):
            for key in keys:
                self.assertNotIn(key, json.dumps(data))

    def test_existing_post_at_target_time_blocks_creation(self):
        self.activate_one()
        source = core.read(core.CHANNELS / "alpha/episodes/0001.json")
        self.remote.posts.append(dict(id="already-there", title=source["title"],
            integrationId="yt-a", publishDate=self.clock.replace(hour=14).isoformat()))
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                queue.fill("alpha", self.env)
        self.assertEqual(self.remote.creates, 0)
        self.assertEqual(self.remote.uploads, 1)

    def test_activation_requires_one_active_match_and_valid_budget(self):
        source, = self.remote.accounts
        for rows in ([], [dict(source, name="Similar")], [source, dict(source, id="other")],
                     [dict(source, disabled=True)], [dict(source, identifier="x")]):
            with self.subTest(rows=rows):
                self.remote.accounts = rows
                with self.assertRaises((Rejected, ValueError)):
                    queue.activate("alpha", self.env)
                self.assertFalse(queue.load("alpha")["enabled"])
        self.remote.accounts = [source]
        for bad in ("0", "", "-2", "100.5"):
            with self.assertRaises(ValueError):
                queue.activate("alpha", dict(self.env, ELEVENLABS_MONTHLY_CHARS=bad))
        self.assertFalse(queue.load("alpha")["enabled"])
        self.render.assert_not_called()

    def test_endpoint_visibility_and_disabled_integration_are_rechecked(self):
        self.activate_one()
        with self.assertRaises(ValueError):
            queue.fill("alpha", dict(self.env, POSTIZ_BASE_URL="https://other.invalid/public/v1"))
        self.configure(visibility="private")
        with self.assertRaises(ValueError):
            queue.fill("alpha", self.env)
        self.configure(visibility="public")
        self.remote.accounts[0]["refreshNeeded"] = True
        with self.assertRaises(Rejected):
            queue.fill("alpha", self.env)
        self.assertEqual(self.jobs(), [])
        self.render.assert_not_called()

    def add_second(self):
        self.channel("beta", 10)
        self.remote.accounts.append(dict(id="yt-b", name="Beta", identifier="youtube"))
        self.activate_one()
        with self.assertRaises(ValueError):
            queue.activate("beta", self.env, target="yt-a")
        with self.assertRaises(ValueError):
            queue.activate("alpha", self.env, target="yt-b")
        queue.activate("beta", self.env)

    def test_channels_fail_and_resume_independently(self):
        self.add_second()
        self.remote.failed_accounts.add("yt-a")
        status = queue.run(self.env)
        self.assertTrue(status["alpha"])
        self.assertIsNone(status["beta"])
        self.assertEqual(core.read(core.VAR / "last-run.json")["channels"], status)
        self.assertEqual(self.jobs()[0]["state"], "uploaded")
        self.assertEqual(self.jobs("beta")[0]["state"], "scheduled")
        self.remote.failed_accounts.clear()
        self.assertEqual(queue.run(self.env), {"alpha": None, "beta": None})
        self.assertEqual([p["integration"]["id"] for p in self.remote.posts], ["yt-b", "yt-a"])
        self.assertEqual(self.remote.uploads, 2)
        self.assertNotEqual(self.jobs()[0]["script"], self.jobs("beta")[0]["script"])

    def test_spending_guard_shared_across_channels_resets_monthly(self):
        self.add_second()
        # Either episode fits by itself. The two cannot fit in one month.
        scripts = [core.read(core.CHANNELS / slug / "episodes/0001.json") for slug in ("alpha","beta")]
        costs = [sum(len(row["text"]) for row in s["lines"]) for s in scripts]
        self.env["ELEVENLABS_MONTHLY_CHARS"] = str(max(costs))
        queue.fill("alpha", self.env)
        before = self.tts.call_count
        self.assertGreater(before, 0)
        for _ in range(2):
            with self.assertRaises(audio.AudioError):
                queue.fill("beta", self.env)
        self.assertEqual(self.jobs("beta")[0]["state"], "planned")
        self.assertEqual(self.tts.call_count, before)
        self.assertEqual(len(self.remote.posts), 1)
        self.clock = self.clock.replace(month=8)
        queue.fill("beta", self.env)
        self.assertEqual(self.jobs("beta")[0]["state"], "scheduled")
        self.assertGreater(self.tts.call_count, before)

    def test_different_channel_cannot_republish_sibling_script(self):
        self.add_second()
        shutil.copyfile(core.CHANNELS / "alpha/episodes/0001.json",
                        core.CHANNELS / "beta/episodes/0001.json")
        queue.fill("alpha", self.env)
        with self.assertRaises(ValueError):
            queue.fill("beta", self.env)
        self.assertEqual(self.jobs("beta"), [])
        self.assertEqual(self.remote.creates, 1)

    def test_second_writer_is_rejected_and_lock_is_released(self):
        with core.single_writer():
            with self.assertRaises(RuntimeError):
                with core.single_writer():
                    self.fail("Two workers acquired the same lock")
        with core.single_writer():
            self.assertTrue((core.VAR / "worker.lock").is_file())

    def test_new_york_skips_clock_gap_and_uses_first_fold(self):
        try:
            ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            self.skipTest("Local time zone database unavailable")
        cfg = dict(timezone="America/New_York", time="02:30")
        spring = datetime(2026, 3, 8, 5, tzinfo=core.UTC)
        self.assertEqual(queue.slot(cfg, [], spring), "2026-03-09T06:30:00+00:00")
        fall = datetime(2026, 11, 1, 4, tzinfo=core.UTC)
        cfg["time"] = "01:30"
        first = queue.slot(cfg, [], fall)
        self.assertEqual(first, "2026-11-01T05:30:00+00:00")
        self.assertEqual(queue.slot(cfg, [{"slot": first}], fall), "2026-11-02T06:30:00+00:00")

