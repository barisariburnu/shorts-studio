"""Exercise the foreground scheduler without using an account or starting live jobs."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from engine import core, worker


class SchedulerTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.multiple(core, ROOT=root, VAR=root / "var"))
        self.logs = self.enterContext(redirect_stdout(StringIO()))
        self.popen = self.enterContext(patch.object(worker.subprocess, "Popen"))
        self.process = self.popen.return_value
        self.process.wait.return_value = 0
        self.origin = datetime(2027, 1, 1, tzinfo=core.UTC)
        self.elapsed = 0
        self.enterContext(patch.object(core, "now", side_effect=self.clock))
        self.enterContext(patch.object(worker.time, "monotonic", side_effect=lambda: self.elapsed))
        self.enterContext(patch.object(worker.time, "sleep", side_effect=self.sleep))
        self.service = worker.Worker()

    def clock(self):
        return self.origin + timedelta(seconds=self.elapsed)

    def sleep(self, seconds):
        self.elapsed += seconds

    def snapshot(self):
        return core.read(core.VAR / "worker.json")

    def test_disabled_or_successful_start_runs_once_and_returns_cleanly(self):
        self.assertEqual(self.service.run(once=True), 0)
        args, kwargs = self.popen.call_args
        self.assertEqual(args[0], [sys.executable, "-X", "utf8", "studio.py", "run"])
        self.assertEqual(kwargs["cwd"], core.ROOT)
        self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.popen.assert_called_once()
        self.assertEqual(self.snapshot()["phase"], "stopped")
        self.assertEqual(self.snapshot()["last_exit_code"], 0)
        self.assertFalse(worker.healthy())

    def test_failure_recovers_at_next_tick_without_parallel_children(self):
        sequence = []

        def cycle():
            sequence.append(self.elapsed)
            if len(sequence) == 1:
                self.elapsed += 12
                return 1
            if len(sequence) == 2:
                self.assertFalse(worker.healthy())
                return 0
            self.assertTrue(worker.healthy())
            self.service.stop(signal.SIGTERM, None)
            return 0

        with patch.object(self.service, "run_child", side_effect=cycle):
            self.assertEqual(self.service.run(), 0)
        self.assertEqual(sequence, [0, 60, 120])
        self.assertEqual(self.snapshot()["last_exit_code"], 0)

    def test_slow_pass_skips_missed_ticks_and_refreshes_heartbeat(self):
        times = []

        def wait(*, timeout):
            if not times or self.elapsed >= 3720:
                times.append(self.elapsed)
            if self.elapsed >= 3720:
                self.service.stop(signal.SIGTERM, None)
                return 0
            if self.elapsed < 3660:
                self.assertTrue(worker.healthy())
                self.elapsed += timeout
                raise subprocess.TimeoutExpired("studio.py", timeout)
            return 0

        self.process.wait.side_effect = wait
        self.service.run()
        self.assertEqual(times, [0, 3720])
        self.assertEqual(self.popen.call_count, 2)

    def test_sigterm_during_pass_drains_before_stopping(self):
        def wait(*, timeout):
            if not self.service.stopping:
                self.service.stop(signal.SIGTERM, None)
                raise subprocess.TimeoutExpired("studio.py", timeout)
            self.assertEqual(self.snapshot()["phase"], "draining")
            return 0

        self.process.wait.side_effect = wait
        self.assertEqual(self.service.run(), 0)
        self.popen.assert_called_once()
        self.process.terminate.assert_not_called()
        self.process.kill.assert_not_called()
        self.assertEqual(self.snapshot()["phase"], "stopped")

    def test_idle_shutdown_prevents_a_second_pass(self):
        def stop(seconds):
            self.assertLessEqual(seconds, 1)
            self.assertEqual(self.snapshot()["phase"], "waiting")
            self.assertTrue(worker.healthy())
            self.service.stop(signal.SIGINT, None)

        with patch.object(worker.time, "sleep", side_effect=stop):
            self.service.run()
        self.popen.assert_called_once()

    def test_health_fails_closed_on_stale_future_and_broken_heartbeats(self):
        self.assertEqual(worker.main(["--health"]), 1)
        self.assertFalse(core.VAR.exists())
        self.service.beat("running")
        self.assertEqual(worker.main(["--health"]), 0)
        self.elapsed += 121
        self.assertFalse(worker.healthy())
        self.elapsed = -60
        self.assertFalse(worker.healthy())
        core.write(core.VAR / "worker.json", "incomplete")
        self.assertFalse(worker.healthy())
        core.write(core.VAR / "worker.json", {"heartbeat": "2027-01-01T00:00:00"})
        self.assertFalse(worker.healthy())
        self.popen.assert_not_called()

    def test_spawn_failure_does_not_echo_sensitive_values(self):
        self.popen.side_effect = OSError("sensitive-text")
        self.assertEqual(self.service.run(once=True), 127)
        self.assertNotIn("sensitive-text", self.logs.getvalue())
        self.assertNotIn("sensitive-text", str(self.snapshot()))
        self.assertEqual(self.snapshot()["last_exit_code"], 127)

    @skipUnless(os.name == "posix", "Compose worker runs on Linux")
    def test_second_scheduler_rejected_without_overwriting_heartbeat(self):
        with worker.owner():
            self.service.beat("running")
            before = self.snapshot()
            with patch.object(worker.signal, "signal"):
                self.assertEqual(worker.main(["--once"]), 75)
            self.assertEqual(self.snapshot(), before)
            self.popen.assert_not_called()
            with core.single_writer():
                pass
        with worker.owner():
            pass
