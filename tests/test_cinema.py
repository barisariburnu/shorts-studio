"""Keep frame cadence, story order and renderer arguments consistent."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from engine import cinema, core


class CinemaTests(unittest.TestCase):
    def test_original_ant_edit(self):
        self.assertEqual(cinema.shots("ant"), [
            ("macro", 0, 114), ("vista", 0, 124), ("vista", 1, 72),
            ("macro", 1, 79), ("macro", 2, 83), ("macro", 3, 70),
            ("macro", 6, 62), ("macro", 4, 144), ("vista", 3, 94),
            ("macro", 7, 108), ("vista", 2, 110), ("macro", 5, 140),
        ])

    def test_all_durations_and_themes(self):
        strides = {"macro": 8, "vista": 4, "nature": 108}
        for scene in ("ant", *cinema.THEMES):
            base = [cut[:2] for cut in cinema.shots(scene)]
            for duration in range(40, 91):
                with self.subTest(scene=scene, duration=duration):
                    plan = cinema.shots(scene, duration)
                    self.assertEqual(sum(n for _, _, n in plan), duration * 30)
                    self.assertTrue(all(55 <= n <= 155 for _, _, n in plan))
                    self.assertEqual(len(set(cut[:2] for cut in plan)), len(plan))
                    self.assertEqual([c[:2] for c in plan if c[1] < strides[c[0]]], base)
                    self.assertEqual(plan[0][:2], base[0])
                    self.assertEqual(plan[-1][:2], base[-1])
                    prev = None
                    for name, view, _ in plan:
                        self.assertIn(view, range(3 * strides[name]))
                        shot = name, view % strides[name]
                        self.assertIn(shot, base)
                        self.assertNotEqual(shot, prev)
                        prev = shot

    def test_invalid_durations(self):
        for value in (39, 91, 90.0, 40.25, "60", True, None):
            with self.assertRaises(ValueError):
                cinema.shots("ant", value)

    def test_overlong_job_rejected_before_starting_renderer(self):
        data = {"scene": "ant", "seed": 73, "duration": 91}
        with patch.object(core, "read", return_value=data), patch.object(subprocess, "run") as launch:
            with self.assertRaises(ValueError):
                cinema.render(Path("job.json"))
            launch.assert_not_called()

    def test_job_duration_reaches_renderer_and_verifier(self):
        data = {"scene": "ant", "seed": 73, "duration": 90}
        overlay, encoder = MagicMock(), MagicMock()
        overlay.wait.return_value = encoder.wait.return_value = 0
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "read", return_value=data), \
                patch.object(subprocess, "run") as launch, \
                patch.object(subprocess, "Popen", side_effect=[overlay, encoder]) as start, \
                patch.object(cinema.video, "verify", return_value={"sha256": "ok"}) as verify:
            folder = Path(tmp)
            draft = folder / "building.mp4"
            draft.touch()
            self.assertEqual(cinema.render(folder / "job.json"), "ok")
            verify.assert_called_once_with(draft, duration=90)
            commands = [call.args[0] for call in launch.call_args_list[1:]]
            self.assertEqual(commands, [
                [str(cinema.binaries() / name), str(view), "1080", "1920", str(n), "73"]
                for name, view, n in cinema.shots("ant", 90)
            ])
            self.assertEqual(start.call_args_list[1].args[0], cinema.encoder(folder))
            self.assertTrue((folder / "video.mp4").exists())

    @unittest.skipUnless(os.getenv("CINEMA_BIN"), "Native renderers require CINEMA_BIN")
    def test_new_camera_passes_have_distinct_reproducible_motion(self):
        for binary, stride in (("macro", 8), ("vista", 4), ("nature", 108)):
            def frames(index, seed=73):
                args = [str(cinema.binaries() / binary), str(index), "90", "160", "2", str(seed)]
                return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=45,
                                               env=dict(core.isolated_env(), OMP_NUM_THREADS="2"))

            with self.subTest(binary=binary):
                old, new = frames(0), frames(2 * stride)
                self.assertEqual(len(new), 86400)
                self.assertNotEqual(new[:43200], new[43200:])
                self.assertNotEqual(old, new)
                self.assertEqual(new, frames(2 * stride))
                self.assertNotEqual(new, frames(2 * stride, 74))
