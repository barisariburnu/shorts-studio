"""Exercise devotional sound generation without network access or a paid account."""
import base64
import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from engine import audio, prayer_audio as sound


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class PrayerAudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cache = self.folder / "cache"
        self.cfg = {"voices": {"N": "voice_narrator"}, "speed": .93, "monthly_chars": 1800}
        self.lines = [{"who": "N", "kind": line["kind"], "text": line["text"]}
                      for line in json.loads(sound.PREVIEW.with_suffix(".json").read_text("utf-8"))]

    def run_mix(self, live):
        timeline = sound.prepare_audio(self.lines, self.cfg, self.folder, self.cache,
                                       live=live, api_key="test-key" if live else None)
        with wave.open(str(self.folder/"mix.wav"), "rb") as file:
            self.assertEqual((file.getnframes(), file.getframerate(), file.getnchannels()),
                             (1920000, 48000, 2))
        self.assertTrue(all(a["en"] < b["st"] for a, b in zip(timeline, timeline[1:])))
        for row in timeline:
            self.assertEqual([word for word, t in row["w"]], row["text"].split())
            self.assertTrue(all(row["st"] <= t <= row["en"] for word, t in row["w"]))
        self.assertGreater(timeline[-1]["en"], 38)
        self.assertLess(timeline[-1]["en"], 40)
        return json.loads((self.folder/"audio.json").read_text("utf-8"))

    @patch.object(audio, "_request", side_effect=AssertionError("External network"))
    def test_bundled_preview_and_alignment(self, _):
        meta = self.run_mix(False)
        self.assertEqual(meta["mode"], "preview-flite")
        self.assertEqual(meta["timing"], "native-word-times")
        self.assertFalse(self.cache.exists())
        self.lines[-1]["text"] = "A different closing line. Amen."
        self.assertIsNone(sound._reference(self.lines))

    def test_live_never_falls_back_to_the_identical_demo(self):
        with self.assertRaisesRegex(audio.AudioError, "API key"):
            sound.prepare_audio(self.lines, self.cfg, self.folder, self.cache,
                                live=True, api_key=None)
        self.assertFalse((self.folder/"mix.wav").exists())

    def test_different_preview_has_caption_only_fallback(self):
        self.lines[0]["text"] = "When you wake up overwhelmed by the bills,"
        real = audio._ff

        def no_flite(args, *pos, **kw):
            body = real(args, *pos, **kw)
            if args == ["-filters"]:
                return body.replace(b" flite ", b" ----- ")
            return body

        with patch.object(audio, "_ff", side_effect=no_flite):
            self.assertEqual(self.run_mix(False)["mode"], "preview-captions")

    def test_paid_mode_uses_same_ledger_and_voice_id(self):
        if b"libmp3lame" not in audio._ff(["-encoders"]):
            self.skipTest("libmp3lame required")
        tone = audio._ff(["-f", "lavfi", "-i", "sine=frequency=280:duration=3.14",
                          "-c:a", "libmp3lame", "-f", "mp3", "pipe:1"])

        def response(voice, body, key):
            self.assertEqual(voice, self.cfg["voices"]["N"])
            text = json.loads(body)["text"]
            edges = [i*3.14/len(text) for i in range(len(text)+1)]
            fake = dict(audio_base64=base64.b64encode(tone).decode(),
                        alignment=dict(characters=list(text),
                                       character_start_times_seconds=edges[:-1],
                                       character_end_times_seconds=edges[1:]))
            return json.dumps(fake).encode()

        with patch.object(audio, "_request", side_effect=response) as network:
            self.assertEqual(self.run_mix(True)["mode"], "elevenlabs")
            self.assertEqual(network.call_count, len(self.lines))
            list(audio._paid(self.lines, self.cfg, self.cache, "test-key"))
            self.assertEqual(network.call_count, len(self.lines))
            self.assertTrue((self.cache/"elevenlabs.sqlite3").is_file())
