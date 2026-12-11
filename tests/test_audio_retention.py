"""Test bounded speech storage without real voices, billing or external services."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from engine import audio


class AudioRetentionTests(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())) / 'shared cache'
        self.db = self.folder / 'elevenlabs.sqlite3'
        self.month = self.enterContext(patch.object(audio, '_month', return_value='2030-01'))
        self.request = self.enterContext(patch.object(audio, '_request', return_value=b'v' * 256000))
        self.cfg = dict(voices={'N': 'narrator_1'}, monthly_chars=20000)
        self.first = {'who': 'N', 'text': 'First morning.'}
        self.next = {'who': 'N', 'text': 'Another morning.'}

    def synthesize(self, lines, cfg=None):
        return list(audio._paid(lines, cfg or self.cfg, self.folder, 'mock-only'))

    def read(self, query):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(query).fetchall()

    def test_keys_track_synthesis_parameters_without_exposing_credentials(self):
        script = {'lines': [self.first, self.first]}
        keys = audio.take_ids(script, self.cfg)
        self.assertEqual(keys, {audio._fingerprint(self.first, self.cfg)[0]})
        self.assertEqual(keys, audio.take_ids(script, dict(self.cfg, monthly_chars=500)))
        for option in ({'speed': 0.9}, {'voices': {'N': 'another_narrator'}}, {'model': 'other'}):
            self.assertFalse(keys & audio.take_ids(script, dict(self.cfg, **option)))
        for bad in ({}, {'lines': []}, {'lines': [{'who': 'unknown'}]}):
            with self.assertRaises(audio.AudioError):
                audio.take_ids(bad, self.cfg)
        self.request.assert_not_called()

    def test_shared_cache_keeps_pending_voices_and_releases_disk(self):
        alternate = dict(self.cfg, voices={'N': 'narrator_2'})
        self.synthesize([self.first, self.next])
        self.synthesize([self.first, self.next], alternate)
        before = self.db.stat().st_size
        charges = self.read('SELECT * FROM charges ORDER BY id')
        keep = audio.take_ids({'lines': [self.first]}, self.cfg)
        keep |= audio.take_ids({'lines': [self.next]}, alternate)
        self.assertEqual(audio.retain_takes(self.folder, keep), 2)
        self.assertLess(self.db.stat().st_size, before)
        self.assertEqual({r[0] for r in self.read('SELECT fingerprint FROM takes')}, keep)
        self.assertEqual(self.read('SELECT * FROM charges ORDER BY id'), charges)
        self.assertEqual(audio.retain_takes(self.folder, keep), 0)
        self.synthesize([self.first])
        self.synthesize([self.next], alternate)
        self.assertEqual(self.request.call_count, 4)
        self.assertEqual(self.read('PRAGMA integrity_check'), [('ok',)])

    def test_purge_does_not_restore_budget_or_erase_future_reservations(self):
        self.month.return_value = '2029-12'
        self.synthesize([self.first])
        self.month.return_value = '2030-02'
        self.synthesize([dict(self.first, text='Future charge')])
        self.month.return_value = '2030-01'
        self.synthesize([self.next])
        self.assertEqual(audio.retain_takes(self.folder, set()), 3)
        self.assertEqual(self.read('SELECT month FROM charges ORDER BY month'),
                         [('2030-01',), ('2030-02',)])
        self.assertEqual(self.read('SELECT count(*) FROM takes'), [(0,)])
        exhausted = dict(self.cfg, monthly_chars=len(self.next['text']))
        with self.assertRaisesRegex(audio.AudioError, 'monthly character limit'):
            self.synthesize([self.first], exhausted)
        self.assertEqual(self.request.call_count, 3)

    def test_ambiguous_request_is_still_guarded_after_cleanup(self):
        self.request.side_effect = audio.AudioError('Request may have been billed.')
        with self.assertRaises(audio.AudioError):
            self.synthesize([self.first])
        audio.retain_takes(self.folder, set())
        with self.assertRaisesRegex(audio.AudioError, 'retry guard'):
            self.synthesize([self.first])
        self.request.assert_called_once()

    def test_recurring_completed_line_can_be_resynthesized_but_is_still_charged(self):
        cfg = dict(self.cfg, monthly_chars=5 * len(self.first['text']))
        for cycle in range(5):
            self.synthesize([self.first], cfg)
            self.assertEqual(audio.retain_takes(self.folder, set()), 1)
            self.assertEqual(self.read('SELECT count(*) FROM charges'), [(cycle + 1,)])
            self.assertEqual(self.read('SELECT count(*) FROM evicted'), [(1,)])
        with self.assertRaisesRegex(audio.AudioError, 'monthly character limit'):
            self.synthesize([self.first], cfg)
        self.assertEqual(self.request.call_count, 5)
        self.month.return_value = '2030-02'
        audio.retain_takes(self.folder, set())
        self.assertEqual(self.read('SELECT count(*) FROM evicted'), [(0,)])
        self.synthesize([self.first], cfg)
        self.assertEqual(self.request.call_count, 6)

    def test_previous_success_does_not_clear_new_uncertain_attempts(self):
        self.synthesize([self.first])
        audio.retain_takes(self.folder, set())
        self.request.side_effect = audio.AudioError('Uncertain.')
        for attempt in range(3):
            with patch.object(audio.time, 'time', return_value=10000 + attempt * 1000):
                with self.assertRaisesRegex(audio.AudioError, 'Uncertain'):
                    self.synthesize([self.first])
                audio.retain_takes(self.folder, set())
                with self.assertRaisesRegex(audio.AudioError, 'retry guard'):
                    self.synthesize([self.first])
        with patch.object(audio.time, 'time', return_value=20000):
            with self.assertRaisesRegex(audio.AudioError, 'retry guard'):
                self.synthesize([self.first])
        self.assertEqual(self.request.call_count, 4)
        self.assertEqual(self.read('SELECT count(*) FROM charges'), [(4,)])

    def test_migration_of_existing_ledger_preserves_prior_charges(self):
        self.synthesize([self.first, self.next])
        rows = self.read('SELECT * FROM charges ORDER BY id')
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('DROP TABLE evicted')
        keep = audio.take_ids({'lines': [self.next]}, self.cfg)
        self.assertEqual(audio.retain_takes(self.folder, keep), 1)
        self.assertEqual(self.read('SELECT * FROM charges ORDER BY id'), rows)
        self.synthesize([self.first, self.next])
        self.assertEqual(self.request.call_count, 3)

    def test_unavailable_or_invalid_keep_set_cannot_wipe_a_cache(self):
        self.assertEqual(audio.retain_takes(self.folder, set()), 0)
        self.assertFalse(self.folder.exists())
        self.synthesize([self.first])
        for keep in (None, [], {'unknown'}):
            with self.assertRaises(audio.AudioError):
                audio.retain_takes(self.folder, keep)
        self.assertEqual(self.read('SELECT count(*) FROM takes'), [(1,)])

    def test_many_protected_fingerprints_are_not_sql_parameters(self):
        self.synthesize([self.first, self.next])
        keep = audio.take_ids({'lines': [self.next]}, self.cfg)
        keep.update(f'{i:064x}' for i in range(5000))
        self.assertEqual(audio.retain_takes(self.folder, keep), 1)

    def test_failed_transaction_rolls_back_both_tables(self):
        self.synthesize([self.first])
        self.month.return_value = '2030-02'
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TRIGGER protect BEFORE DELETE ON charges BEGIN "
                       "SELECT RAISE(ABORT, 'private detail'); END")
        with self.assertRaises(audio.AudioError) as error:
            audio.retain_takes(self.folder, set())
        self.assertNotIn('private detail', str(error.exception))
        self.assertEqual(self.read('SELECT count(*) FROM takes'), [(1,)])
        self.assertEqual(self.read('SELECT count(*) FROM charges'), [(1,)])
