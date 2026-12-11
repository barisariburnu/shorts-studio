"""Exercise paid failure cases without network I/O, plus local 40 s mix checks."""
import base64
import json
import shutil
import sqlite3
import tempfile
import unittest
import urllib.error
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch

from engine import audio, ayet, core


def script():
    return [
        dict(who=who, text=line, kind=kind, tr='Test')
        for who, line, kind in [
            ('N', 'Two deadlines. What do you say?', 'hook'),
            ('M', 'Can you finish these today?', 'talk'),
            ('Y', 'Which one needs to be final?', 'talk'),
            ('N', 'Ask what matters most.', 'close')
        ]
    ]


class AudioTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.cache = self.tmp / 'cache'
        self.lines = script()
        self.settings = {'model': 'eleven_multilingual_v2', 'monthly_chars': 500,
                         'voices': {who: 'voice_' + who for who in 'NMY'}, 'speed': 1.0}
        self.key = 'unit-test-only'

    def paid(self):
        return list(audio._paid(self.lines, self.settings, self.cache, self.key))

    def test_v4_models_omit_unsupported_speed_setting(self):
        for model in ('eleven_v4', 'eleven_v4_turbo'):
            with self.subTest(model=model):
                settings = dict(self.settings, model=model, speed=0.93)
                fingerprint, _, body, _ = audio._fingerprint(self.lines[0], settings)
                data = json.loads(body)
                self.assertEqual(data['model_id'], model)
                self.assertEqual(data['voice_settings'], {'stability': 0.5, 'similarity_boost': 0.78})
                self.assertEqual(fingerprint, audio._fingerprint(self.lines[0], dict(settings, speed=1.0))[0])

    @patch('engine.audio._request', return_value=b'payload')
    def test_preflight_shared_budget_and_cache(self, request):
        total = sum(len(r['text']) for r in self.lines)
        self.settings['monthly_chars'] = total - 1
        with self.assertRaisesRegex(audio.AudioError, 'monthly character limit'):
            self.paid()
        request.assert_not_called()
        self.settings['monthly_chars'] = total
        self.assertEqual(self.paid(), [b'payload'] * 4)
        self.paid()
        self.assertEqual(request.call_count, 4)
        self.lines[-1]['text'] += '!'
        with self.assertRaisesRegex(audio.AudioError, 'monthly character limit'):
            self.paid()
        self.assertEqual(request.call_count, 4)
        with patch('engine.audio._month', return_value='2030-01'):
            self.paid()
        self.assertEqual(request.call_count, 5)
        self.assertNotIn(self.key.encode(), (self.cache / 'elevenlabs.sqlite3').read_bytes())

    @patch('engine.audio._request', return_value=b'payload')
    def test_existing_ayet_charge_is_imported_once_into_english_budget(self, request):
        self.lines = [dict(who='N', text='First')]
        self.settings['monthly_chars'] = 15
        self.assertEqual(self.paid(), [b'payload'])
        legacy = self.tmp / 'ayet-audio'
        legacy.mkdir()
        path = legacy / 'elevenlabs.sqlite3'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE charges(id INTEGER PRIMARY KEY, month TEXT, fingerprint TEXT, '
                       'amount INTEGER, created REAL)')
            db.execute('INSERT INTO charges VALUES (1, ?, ?, 10, 1)', (audio._month(), 'old'))
        original = path.read_bytes()
        self.lines = [dict(who='N', text='One')]
        for _ in range(2):
            with self.assertRaisesRegex(audio.AudioError, 'Used 15, need 3'):
                self.paid()
        self.settings['monthly_chars'] = 18
        self.assertEqual(self.paid(), [b'payload'])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(request.call_count, 2)

    def test_english_inflight_reservation_counts_against_ayet(self):
        self.lines = [dict(who='N', text='First')]
        self.settings['monthly_chars'] = 8
        env = {'ELEVENLABS_API_KEY': self.key, 'ELEVENLABS_MONTHLY_CHARS': '8'}
        entered, finish = Event(), Event()

        def request(voice, body, key):
            if voice != ayet.VOICE:
                entered.set()
                if not finish.wait(timeout=5):
                    raise TimeoutError
            return b'{}'

        with patch.object(core, 'VAR', self.tmp), patch.object(ayet, '_authorized_key', return_value=self.key), \
                patch.object(audio, '_request', side_effect=request) as sent, ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.paid)
            try:
                self.assertTrue(entered.wait(timeout=5))
                with self.assertRaisesRegex(audio.AudioError, 'Used 5, need 5'):
                    ayet._voice('Örnek', self.tmp, env)
            finally:
                finish.set()
            self.assertEqual(first.result(timeout=5), [b'{}'])
            self.assertEqual(sent.call_count, 1)

    @patch('engine.audio.urllib.request.build_opener')
    def test_invalid_key_fails_before_network(self, opener):
        self.key = ''
        with self.assertRaises(audio.AudioError):
            self.paid()
        opener.assert_not_called()

    @patch('engine.audio.time.sleep')
    @patch('engine.audio.urllib.request.build_opener')
    def test_rate_limit_retries_without_extra_bookings(self, opener, sleep):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'ok'
        self.lines = self.lines[:1]
        opener.return_value.open.side_effect = [
            urllib.error.HTTPError('mock', 429, 'rate', {'Retry-After':'3'}, None), response]
        self.assertEqual(self.paid(), [b'ok'])
        sleep.assert_called_once_with(3)
        req = opener.return_value.open.call_args.args[0]
        self.assertIn('/v1/text-to-speech/voice_N/with-timestamps?', req.full_url)
        self.assertEqual(req.get_header('Xi-api-key'), self.key)
        self.assertEqual(json.loads(req.data)['text'], self.lines[0]['text'])

    @patch('engine.audio.urllib.request.build_opener')
    def test_no_immediate_retry_or_secret_disclosure_on_uncertain_status(self, opener):
        opener.return_value.open.side_effect = TimeoutError(self.key)
        with self.assertRaises(audio.AudioError) as caught:
            self.paid()
        self.assertNotIn(self.key, str(caught.exception))
        with self.assertRaisesRegex(audio.AudioError, 'retry guard'):
            self.paid()
        self.assertEqual(opener.return_value.open.call_count, 1)

    def test_real_word_offsets(self):
        row = {'who':'N','kind':'hook','text':'We go!'}
        spans = [(0,.1),(.1,.2),(.2,.7),(.7,.8),(.8,.9),(.9,1.)]
        self.assertEqual(audio._timing(row,1,3,spans,1)['w'], [['We',1],['go!',2.4]])
        with self.assertRaises(audio.AudioError):
            audio._decode(b'{}', row['text'])

    @patch('engine.audio._request', return_value=b'{}')
    def test_invalid_payload_blocked_then_refreshable(self, request):
        with self.assertRaisesRegex(audio.AudioError, 'alignment'):
            audio._live_takes(self.lines, self.settings, self.cache, self.key)
        with self.assertRaisesRegex(audio.AudioError, 'retry guard'):
            self.paid()
        request.assert_called_once()

    def test_unvoiced_preview_needs_no_external_service(self):
        pcm, spans = audio._preview('No voice installed.', 'N', self.tmp, False)
        self.assertIsNone(spans)
        self.assertFalse(any(pcm))
        self.assertGreater(len(pcm), 0)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg required')
    @patch('engine.audio._request')
    def test_preview_and_simulated_provider_end_to_end(self, request):
        def render(live):
            tl = audio.prepare_audio(self.lines, self.settings, self.tmp, self.cache,
                                     live=live, api_key=self.key)
            self.assertEqual([r['text'] for r in tl], [r['text'] for r in self.lines])
            self.assertTrue(all(a['en'] < b['st'] for a,b in zip(tl, tl[1:])))
            self.assertAlmostEqual(tl[-1]['en'], 39.24, places=2)
            for entry in tl:
                self.assertEqual([w[0] for w in entry['w']], entry['text'].split())
                self.assertTrue(all(entry['st'] <= t <= entry['en'] for _,t in entry['w']))
            with wave.open(str(self.tmp/'mix.wav'), 'rb') as f:
                self.assertEqual((f.getnchannels(),f.getframerate(),f.getnframes()),
                                 (2,48000,1920000))
        render(False)
        request.assert_not_called()
        if b'libmp3lame' not in audio._ff(['-encoders']):
            return
        tone = audio._ff(['-f','lavfi','-i','sine=frequency=420:duration=1.25',
                          '-c:a','libmp3lame','-f','mp3','pipe:1'])
        def fake(voice, body, key):
            txt = json.loads(body)['text']
            pos = [i * 1.25/len(txt) for i in range(len(txt)+1)]
            return json.dumps(dict(audio_base64=base64.b64encode(tone).decode(),
                                    alignment=dict(characters=list(txt),
                                      character_start_times_seconds=pos[:-1],
                                      character_end_times_seconds=pos[1:]))).encode()
        request.side_effect = fake
        render(True)
        self.assertEqual(request.call_count, 4)
