"""Exercise hourly analytics with local snapshots and synthetic provider counts only."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from engine import core, direct, hourly, performance, queue


class HourlyTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for mock in (patch.object(core, "VAR", Path(temp.name)),
                     patch.object(performance, "parse_metrics", lambda payload: payload, create=True)):
            mock.start()
            self.addCleanup(mock.stop)
        self.slug = "daybreak-prayer"
        self.path = queue.home(self.slug) / "hourly.json"
        self.now = datetime(2026, 12, 10, 12, 0, tzinfo=core.UTC)
        self.job = dict(state="published", post="private-post", slot=self.now.isoformat())
        self.state = dict(enabled=True, integration="private-account", jobs=[self.job])
        self.client = Mock()

    def measure(self, offset, value, key="views"):
        self.client.analytics.return_value = {key: value}
        now = self.now + timedelta(hours=offset)
        hourly.sample(self.slug, self.state, self.client, {}, now)
        return hourly.profile(self.slug, now)

    def test_latest_per_platform_once_per_utc_hour_even_after_failure(self):
        self.state["jobs"].extend([dict(self.job, post="old", slot=(self.now-timedelta(hours=1)).isoformat()),
                                   dict(self.job, post="future", slot=(self.now+timedelta(minutes=10)).isoformat()),
                                   dict(self.job, post="pending", state="scheduled")])
        self.client.analytics.side_effect = RuntimeError("provider secret")
        self.measure(0, 0)
        self.measure(0.5, 50)
        self.client.analytics.assert_called_once_with("private-post", days=7)
        self.client.analytics.side_effect = None
        self.measure(1, 1)
        self.client.analytics.assert_called_with("future", days=7)
        for token in ("provider secret", "private-account", "future", "private-post"):
            self.assertNotIn(token, self.path.read_text())

    def test_english_channel_local_hour_and_equal_day_weight(self):
        self.assertFalse(self.measure(0, 0))
        self.assertFalse(self.measure(1, 10))
        self.assertEqual(self.measure(2, 30), {"youtube": {"7": {"days": 1, "median": 10},
                                                         "8": {"days": 1, "median": 20}}})
        self.measure(24, 100)
        self.measure(25, 130)
        stats = self.measure(26, 145)
        self.assertEqual(stats["youtube"]["7"], {"days": 2, "median": 20})
        self.assertEqual(stats["youtube"]["8"], {"days": 2, "median": 17.5})
        self.assertFalse(self.measure(24 * 31, 1000))
        self.assertEqual(self.client.analytics.call_count, 6)

    def test_stale_daily_refreshes_resets_and_gaps_do_not_make_peaks(self):
        for offset, total in [(0, 1), (1, 1), (2, 99), (3, 99), (4, 100), (5, 5), (6, 9),
                              (8, 44), (9, 56), (10.5, 80), (11, 81), (12, 90)]:
            self.assertEqual(self.measure(offset, total), {})

    def test_counter_and_post_must_stay_constant(self):
        self.measure(0, 10)
        self.measure(1, 11)
        self.assertFalse(self.measure(2, 45, "plays"))
        self.assertFalse(self.measure(3, 49, "plays"))
        self.job["post"] = "other"
        self.assertFalse(self.measure(4, 99, "plays"))
        self.assertFalse(self.measure(5, 102, "plays"))
        self.assertFalse(self.measure(6, 200, "watch_minutes"))
        self.assertFalse(self.measure(7, None))
        self.assertFalse(self.measure(8, float("nan")))

    def test_direct_facebook_and_postiz_are_independent(self):
        self.state.update(routes={"youtube": "postiz", "facebook": "meta"},
                          targets={"youtube": "yt", "facebook": "fb"})
        self.job["facebook"] = dict(self.job, post="12")
        self.client.analytics.side_effect = TimeoutError()
        readings = [dict(plays=n) for n in (6, 11, 19)]
        with patch.object(direct, "insights", side_effect=readings, create=True) as read:
            self.measure(0, 0)
            self.measure(0, 4)
            self.measure(1, 8)
            result = self.measure(2, 9)
            self.assertEqual(read.call_count, 3)
            read.assert_called_with({}, "12")
        self.assertEqual(result, {"facebook": {"7": {"days": 1, "median": 5},
                                               "8": {"days": 1, "median": 8}}})

    def test_dst_repeated_hour_is_one_day(self):
        self.now = datetime(2026, 11, 1, 5, tzinfo=core.UTC)
        self.job["slot"] = self.now.isoformat()
        self.measure(0, 1)
        self.measure(1, 11)
        result = self.measure(2, 31)
        self.assertEqual(result, {"youtube": {"1": {"days": 1, "median": 15}}})

    def test_no_calls_on_expired_or_disabled_posts(self):
        self.measure(48, 5)
        self.state["endpoint"] = "https://unexpected.invalid"
        self.measure(0, 6)
        self.state.pop("endpoint")
        self.state["enabled"] = False
        self.measure(0, 9)
        self.client.analytics.assert_not_called()
