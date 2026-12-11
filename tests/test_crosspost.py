"""Offline two-provider scenarios with real queue, binding, receipts and date logic."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from engine import core, editor, queue, video
from engine.postiz import Postiz, PostizError, Rejected
from tests.test_queue import Remote

WORK = "the-second-reply"
FAITH = "daybreak-prayer"
TR = timezone(timedelta(hours=3))


class CrossPost(TestCase):
    """Only the rendering and network boundaries are fake. All paths are temporary."""

    def setUp(self):
        try:
            self.eastern = core.zone({"timezone":"America/New_York"})
        except ZoneInfoNotFoundError:
            self.skipTest("America/New_York requires tzdata")
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.multiple(core, VAR=root / "var", CHANNELS=root / "channels"))
        self.clock = datetime(2027, 3, 13, 8, 0, tzinfo=core.UTC)
        self.enterContext(patch.object(core, "now", side_effect=lambda: self.clock))
        self.env = dict(POSTIZ_BASE_URL="https://postiz.invalid/public/v1",
                        POSTIZ_API_KEY="not-a-real-key", ELEVENLABS_API_KEY="no-tts",
                        ELEVENLABS_MONTHLY_CHARS="50000")
        self.remote = Remote()
        self.remote.accounts = []
        self.behavior = {}
        self.enterContext(patch.object(Postiz, "_request", side_effect=self.route))
        self.render = self.enterContext(patch.object(video, "render", side_effect=self.fake_video))
        self.enterContext(patch.object(editor, "ask", side_effect=AssertionError("Unexpected request")))
        for slug, key, yt, fb, nums in ((WORK, "w", "19:00", "09:00", (1, 2, 3, 4)),
                                        (FAITH, "f", "07:00", "08:30", (1, 21, 22, 23))):
            template = core.ROOT / "channels" / slug
            cfg = core.read(template / "channel.json")
            cfg.update(timezone="America/New_York", time=yt, facebook_time=fb,
                       queue_depth=1, visibility="public")
            core.write(core.CHANNELS / slug / "channel.json", cfg)
            core.write(core.CHANNELS / slug / "topics.json", core.read(template / "topics.json"))
            for number, original in enumerate(nums, 1):
                story = core.read(template / f"episodes/{original:04}.json")
                core.write(core.CHANNELS / slug / f"episodes/{number:04}.json", story)
            for provider in ["youtube", "facebook"]:
                self.remote.accounts.append(dict(id=provider+"-"+key, name=cfg["name"],
                                                 disabled=False, identifier=provider))

    def route(self, method, endpoint, body=None, **kwargs):
        """Simulate one interrupted POST independently of other providers."""
        self.remote.outcome = "accepted"
        if (method, endpoint) == ("POST", "/posts"):
            post, = json.loads(body)["posts"]
            target = post["integration"]["id"]
            self.remote.outcome = self.behavior.pop(target, "accepted")
        return self.remote.request(method, endpoint, body, **kwargs)

    def fake_video(self, cfg, number, script, folder, env, *, live):
        self.assertIs(live, True)
        core.write(folder / "script.json", script)
        media = folder / "video.mp4"
        media.write_bytes(f'{cfg["name"]}-{number}'.encode())
        core.write(folder / "qa.json", dict(live=True, mode="elevenlabs", width=1080,
                   sha256=video.digest(media), script=video.digest(folder / "script.json")))
        return media

    def bind(self, slug=WORK, count=1):
        cfg = core.profile(slug)
        core.write(core.CHANNELS / slug / "channel.json", dict(cfg, queue_depth=count))
        key = "f" if slug == FAITH else "w"
        queue.activate(slug, self.env, "youtube-"+key, facebook_id="facebook-"+key)

    def entries(self, slug=WORK):
        return queue.load(slug)["jobs"]

    def test_lost_facebook_response_with_old_titleless_postiz(self):
        self.bind()
        self.behavior["facebook-w"] = "lost"
        with self.assertRaises(PostizError):
            queue.fill(WORK, self.env)
        job, = self.entries()
        self.assertEqual((job["state"], job["facebook"]["state"]), ("scheduled", "submitting"))
        yt, fb = self.remote.posts
        self.assertEqual(yt["value"][0]["image"], fb["value"][0]["image"])
        self.assertEqual(yt["integration"]["id"], "youtube-w")
        self.assertEqual(fb["integration"]["id"], "facebook-w")
        self.assertEqual(fb["settings"]["post_type"], "post")
        fb["content"] = fb.pop("value")[0]["content"]
        fb["settings"] = {"__type":"facebook"}
        for _ in range(2):
            self.assertEqual(queue.run(self.env), {WORK: None})
        job, = self.entries()
        self.assertEqual((job["post"], job["facebook"]["post"]), (yt["id"], fb["id"]))
        self.assertEqual(job["facebook"]["state"], "scheduled")
        self.assertEqual((self.render.call_count, self.remote.uploads, self.remote.creates), (1,1,2))

    def test_facebook_keeps_its_first_receipt_when_youtube_response_is_lost(self):
        self.bind(FAITH)
        self.behavior["youtube-f"] = "lost"
        self.assertTrue(queue.run(self.env)[FAITH])
        job, = self.entries(FAITH)
        self.assertEqual((job["state"], job["facebook"]["state"]), ("submitting","scheduled"))
        fb_id = job["facebook"]["post"]
        queue.fill(FAITH, self.env)
        job, = self.entries(FAITH)
        self.assertEqual(job["state"], "scheduled")
        self.assertEqual(job["facebook"]["post"], fb_id)
        self.assertEqual((self.render.call_count, self.remote.uploads, self.remote.creates), (1,1,2))

    def test_recover_never_binds_an_uncertain_page_to_a_youtube_post(self):
        self.bind()
        self.behavior["facebook-w"] = "unknown"
        for _ in range(2):
            self.assertTrue(queue.run(self.env)[WORK])
        job, = self.entries()
        self.assertEqual(self.remote.creates, 2)
        with self.assertRaises(ValueError):
            queue.recover(WORK, self.env, post_id=job["post"], platform="facebook")
        with self.assertRaises(ValueError):
            queue.recover(WORK, self.env, confirmed_absent=True, platform="youtube")
        queue.recover(WORK, self.env, confirmed_absent=True, platform="facebook")
        queue.fill(WORK, self.env)
        self.assertEqual(self.entries()[0]["post"], job["post"])
        self.assertEqual([p["integration"]["id"] for p in self.remote.posts],
                         ["youtube-w", "facebook-w"])
        self.assertEqual(self.remote.uploads, 1)

    def test_two_channels_one_page_temporarily_rejected(self):
        self.bind(WORK, count=2)
        self.bind(FAITH, count=2)
        self.remote.failed_accounts.add("facebook-f")
        result = queue.run(self.env)
        self.assertTrue(result[FAITH])
        self.assertIsNone(result[WORK])
        self.assertEqual(self.remote.uploads, 4)
        self.assertEqual(len(self.remote.posts), 6)
        self.remote.failed_accounts.clear()
        for _ in range(2):
            self.assertEqual(queue.run(self.env), {WORK: None, FAITH: None})
        self.assertEqual((self.render.call_count, self.remote.uploads, len(self.remote.posts)), (4,4,8))
        expected = {}
        for slug,key in [(WORK,"w"), (FAITH,"f")]:
            for job in self.entries(slug):
                for provider,entry in (("youtube",job), ("facebook",job["facebook"])):
                    expected[entry["post"]] = (provider+"-"+key, job["media"]["id"], job["script"]["title"])
        actual = {p["id"]:(p["integration"]["id"], p["value"][0]["image"][0]["id"],
                          p["settings"]["title"]) for p in self.remote.posts}
        self.assertEqual(actual, expected)

    def test_account_rebinding_duplicate_pages_and_private_crosspost_blocked(self):
        with self.assertRaises(Rejected):
            queue.activate(WORK, self.env, "youtube-w", facebook_id="youtube-f")
        self.bind(WORK)
        with self.assertRaises(ValueError):
            queue.activate(FAITH, self.env, "youtube-f", facebook_id="facebook-w")
        with self.assertRaises(ValueError):
            queue.activate(WORK, self.env, "youtube-w", facebook_id="facebook-f")
        core.write(core.CHANNELS/FAITH/"channel.json", dict(core.profile(FAITH), visibility="private"))
        with self.assertRaises(ValueError):
            queue.activate(FAITH, self.env, "youtube-f", facebook_id="facebook-f")
        self.assertEqual(queue.load(WORK)["facebook_id"], "facebook-w")
        self.assertFalse(queue.load(FAITH)["enabled"])
        self.render.assert_not_called()

    def test_new_page_is_not_assigned_retroactively_to_committed_jobs(self):
        queue.activate(WORK, self.env, "youtube-w")
        queue.fill(WORK, self.env)
        self.bind(WORK, count=2)
        queue.fill(WORK, self.env)
        original, new = self.entries()
        self.assertNotIn("facebook", original)
        self.assertEqual(new["facebook"]["state"], "scheduled")
        self.assertEqual([p["integration"]["id"] for p in self.remote.posts],
                          ["youtube-w","youtube-w","facebook-w"])

    def test_v1_profile_can_acquire_a_page_without_facebook_time(self):
        path = core.CHANNELS / WORK / "channel.json"
        cfg = core.read(path)
        del cfg["facebook_time"]
        core.write(path, cfg)
        queue.activate(WORK, self.env, "youtube-w", facebook_id="facebook-w")
        queue.fill(WORK, self.env)
        job, = self.entries()
        self.assertEqual(queue.when(job["facebook"]).astimezone(self.eastern).strftime("%H:%M"), "09:00")

    def test_same_us_day_and_seasonal_turkish_wall_times(self):
        # Facebook precedes YouTube on the work account and follows it on the prayer account.
        periods = ((datetime(2027,3,13,8,tzinfo=core.UTC), ("winter","summer")),
                   (datetime(2027,11,6,8,tzinfo=core.UTC), ("summer","winter")))
        wall = {WORK: {"winter":("03:00","17:00"), "summer":("02:00","16:00")},
                FAITH: {"winter":("15:00","16:30"), "summer":("14:00","15:30")}}
        for slug in [WORK,FAITH]:
            cfg = core.profile(slug)
            for start,seasons in periods:
                jobs = []
                for offset,season in enumerate(seasons):
                    row = queue.new_slots(cfg, jobs, {"facebook_id":"active"}, start)
                    jobs.append(row)
                    yt,fb = queue.when(row),queue.when(row["facebook"])
                    expected = start.astimezone(self.eastern).date()+timedelta(days=offset)
                    self.assertEqual(yt.astimezone(self.eastern).date(), expected)
                    self.assertEqual(fb.astimezone(self.eastern).date(), expected)
                    self.assertEqual(yt.astimezone(TR).date(), expected+timedelta(days=int(slug==WORK)))
                    self.assertEqual(fb.astimezone(TR).date(), expected)
                    self.assertEqual(tuple(t.astimezone(TR).strftime("%H:%M") for t in (yt,fb)),
                                     wall[slug][season])

    def test_if_one_slot_is_already_past_both_start_next_eastern_day(self):
        self.clock = datetime(2027,7,1,14,tzinfo=core.UTC)
        self.bind()
        queue.fill(WORK, self.env)
        row, = self.entries()
        self.assertEqual(queue.when(row), datetime(2027,7,2,23,tzinfo=core.UTC))
        self.assertEqual(queue.when(row["facebook"]), datetime(2027,7,2,13,tzinfo=core.UTC))

    def test_published_facebook_and_failed_youtube_are_independently_recorded(self):
        self.bind()
        queue.fill(WORK, self.env)
        yt,fb = self.remote.posts
        yt.update(state="FAILED")
        url = "https://www.facebook.com/reel/321456987"
        fb.update(state="PUBLISHED", releaseURL=url)
        self.clock += timedelta(days=9)
        queue.fill(WORK, self.env)
        job = self.entries()[0]
        self.assertEqual((job["state"],job["facebook"]["state"]), ("failed","published"))
        self.assertEqual(job["facebook"]["url"], url)
        folder = queue.home(WORK) / "0001"
        self.assertEqual(core.read(folder / "facebook-analytics.json"), self.remote.metrics)
        self.assertFalse((folder / "analytics.json").exists())
