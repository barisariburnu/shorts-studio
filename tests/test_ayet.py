"""Protect editorial provenance, paid retries, and the approved score."""
import hashlib
import json
import tempfile
import os
import sqlite3
import subprocess
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch
from engine import ayet, core, audio


def draft_fixture():
    # These lines come from the legacy Yetimlerin Hazinesi episode.
    def beat(visual, *lines):
        return dict(visual=visual, lines=list(lines))

    return dict(title='Hz. Musa ve Yetimlerin Hazinesi', description='Onarılan duvarın ardındaki emanet.',
                reference='Kehf 18/77–82', promise='Duvar neden onarıldı?', spiritual_aim='Emanet bilinci',
                beats=dict(
                    hook=beat('Çatlak taş duvar.', 'Yıkılmak üzere olan bir duvar düşün.'),
                    context=beat('Boş taş sokak.', 'Kasaba halkı, kendilerine yiyecek vermemişti.'),
                    first_anchor=beat('Duvar taşlarının görünüşü.',
                                      'Hz. Musa’nın yol arkadaşı, o duvarı onardı.'),
                    first_payoff=beat('Duvar sırasına yakın plan.',
                                      'Hz. Musa, bu onarım için ücret alınabileceğini söyledi.'),
                    second_anchor=beat('Onarılmış duvardan ayrılan kamera.',
                                       'Duvarın neden onarıldığı, ayrılırken anlaşıldı.'),
                    second_payoff=beat('Duvarın temeli.', 'Duvar iki yetim çocuğa aitti.',
                                       'Altında, yine bu çocuklara ait bir hazine vardı.'),
                    answer=beat('Onarılmış duvarın temeli.',
                                'Allah, büyüdüklerinde hazinelerini çıkarmalarını murat etmişti.'),
                    reflection=beat('Onarılmış taş duvar.', 'Bu kıssanın bugüne bıraktığı derslerden biri emanet bilinci.',
                                    'Sana bırakılan bir eşyayı, sahibi yanında yokken de kendi eşyan gibi koru.',
                                    'Zamanı geldiğinde de özenle geri ver.')))


def review_fixture(**checks):
    return dict(dict.fromkeys(('grounded', 'promise_answered', 'anchors_paid_off', 'visuals', 'spiritual_close'),
                              True), **checks)


class AyetTests(unittest.TestCase):
    def test_edit_boundaries_and_all_shot_numbers(self):
        from engine import cinema
        scenes={row[4] for row in core.read(ayet.HOME/"sources.json")}
        self.assertEqual(scenes,{"ant",*cinema.THEMES})
        for scene in scenes:
            edit=cinema.shots(scene)
            self.assertEqual(len(edit),12)
            self.assertEqual(sum(length for _,_,length in edit),1200)
            if scene!="ant":
                self.assertEqual(len({idx for _,idx,_ in edit}),12)
                self.assertTrue(all(0<=idx<108 for _,idx,_ in edit))
        self.assertEqual(cinema.shots("ant")[0],("macro",0,114))
        with self.assertRaises(ValueError):
            cinema.shots("../escape")

    def test_missing_renderer_stops_before_voice(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ",{"CINEMA_BIN":tmp}), \
                patch.object(ayet,"_voice") as voice, patch.object(ayet, 'require_production_approval'):
            with self.assertRaisesRegex(RuntimeError,"3B"):
                ayet.render(ayet.select(date.today(),set())[0],Path(tmp),{})
            voice.assert_not_called()

    def test_sample_approval_pending_stops_video_before_any_processing(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(ayet.cinema, 'preflight') as preflight, \
                patch.object(ayet.editor, 'ask') as ask, patch.object(ayet, '_voice') as voice:
            work = Path(directory) / 'job'
            with self.assertRaisesRegex(RuntimeError, 'örnek metin onayı'):
                ayet.render(ayet.select(date.today(), set())[0], work, {})
            self.assertFalse(work.exists())
            preflight.assert_not_called()
            ask.assert_not_called()
            voice.assert_not_called()

    def test_source_link_must_match_the_selected_catalog_entry(self):
        first = ayet.select(date.today(), set())[0]
        first['url'] = 'https://kuran.diyanet.gov.tr/kuran?ayet=1&mode=kuran-meal&sure=1'
        with tempfile.TemporaryDirectory() as directory, patch.object(ayet, 'require_production_approval'), \
                patch.object(ayet, '_work_script') as script:
            with self.assertRaisesRegex(ValueError, 'kayn[a-zçğıöşü]*.*eşleşmiyor'):
                ayet.render(first, Path(directory) / 'job', {})
            script.assert_not_called()

    @unittest.skipUnless(os.getenv("CINEMA_BIN"), "Native engines are tested during Docker build")
    def test_all_native_renderers_run_in_the_final_environment(self):
        from engine import cinema
        for scene in ("ant",*cinema.THEMES):
            cinema.preflight(scene)
            for name,idx,_ in cinema.shots(scene)[:(2 if scene=="ant" else 1)]:
                with self.subTest(scene=scene,name=name):
                    view=subprocess.check_output([str(cinema.binaries()/name),str(idx),"90","160","2","73"],
                        stderr=subprocess.PIPE,timeout=45,env=dict(core.isolated_env(),OMP_NUM_THREADS="2"))
                    count=90*160*3
                    self.assertEqual(len(view),2*count)
                    self.assertNotEqual(view[:count],view[count:])

    def test_rotation(self):
        today = date(2026, 12, 11)
        used = {"011-gizli-sadaka"}
        refs = set()
        for _ in range(25):
            item, = ayet.select(today, used)
            self.assertNotIn(item["ref"], refs)
            self.assertNotIn(item["id"], used)
            self.assertTrue(item["url"].startswith("https://kuran.diyanet.gov.tr/"))
            self.assertIn(item["scene"], ["ant","tree","ship","night","wheat","mountain","rain",
                                          "birds","palm","water"])
            refs.add(item["ref"])
            used.add(item["id"])
        self.assertEqual(ayet.select(today, used)[0]["edition"], 2)

    def test_source_and_music(self):
        first = ayet.select(date.today(), set())[0]
        self.assertEqual(first["ref"], "Ra‘d 13/17")
        self.assertEqual(hashlib.sha256(ayet.MUSIC.read_bytes()).hexdigest(), ayet.MUSIC_HASH)
        with self.assertRaises(ValueError):
            ayet._validate(dict(draft_fixture(), title="Hemen abone ol"), {"ref": "Kehf 18/77–82"})

    def test_source_story_requires_both_anchors_to_be_paid_off(self):
        draft = draft_fixture()
        source = {"ref": "Kehf 18/77–82"}
        reviews = [draft, review_fixture(anchors_paid_off=False)] * 3
        with patch.object(ayet.editor, "ask", side_effect=reviews) as ask:
            with self.assertRaisesRegex(RuntimeError, "incelemeyi geçemedi"):
                ayet._compose(source)
        self.assertEqual(ask.call_count, 6)
        with patch.object(ayet.editor, "ask", side_effect=[draft, review_fixture()]):
            result = ayet._compose(source)
        story, lesson = ayet._segments(result)
        self.assertEqual(story[0], 'Yıkılmak üzere olan bir duvar düşün.')
        self.assertIn('Altında, yine bu çocuklara ait bir hazine vardı.', story)
        self.assertTrue(story[-1].startswith('Allah, büyüdüklerinde'))
        self.assertTrue(lesson[0].startswith('Bu kıssanın bugüne'))
        self.assertEqual(lesson[-1], 'Zamanı geldiğinde de özenle geri ver.')

    def test_draft_with_a_different_reference_is_not_reviewed(self):
        source = {"ref": "Kehf 18/32–44"}
        with patch.object(ayet.editor, "ask", return_value=draft_fixture()) as ask:
            with self.assertRaisesRegex(RuntimeError, "incelemeyi geçemedi"):
                ayet._compose(source)
        self.assertEqual(ask.call_count, 3)

    def test_rejected_legacy_take_stays_on_disk_without_new_voice(self):
        first = ayet.select(date.today(), set())[0]
        old = dict(title='Önceki bölüm', description='Önceki anlatım.', story=[], lesson=[])
        with tempfile.TemporaryDirectory() as directory, patch.object(ayet.cinema, 'preflight'), \
                patch.object(ayet.editor, 'ask') as review, patch.object(ayet, 'require_production_approval'), \
                patch.object(ayet, '_voice') as voice:
            work = Path(directory)
            core.write(work / 'ayet-script.json', dict(id=first['id'], draft=old, version=6))
            (work / 'take.json').write_bytes(b'{}')
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, 'önceki ses kaydı korunuyor'):
                    ayet.render(first, work, {})
            self.assertEqual((work / 'take.json').read_bytes(), b'{}')
            self.assertEqual(core.read(work / 'ayet-script.json')['draft'], old)
            review.assert_not_called()
            voice.assert_not_called()

    def test_missing_profile_blocks_charge(self):
        with patch.object(audio, "_request") as call:
            with self.assertRaisesRegex(RuntimeError, "kota"):
                ayet._authorized_key({}, 400)
            call.assert_not_called()

    def test_charge_uncertainty(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(core, "VAR", Path(directory)), \
                patch.object(ayet, "_authorized_key", return_value="mock"), \
                patch.object(audio, "_request", side_effect=audio.AudioError("unknown")) as call:
            env = {"ELEVENLABS_API_KEY": "unit-test-only", "ELEVENLABS_MONTHLY_CHARS": "100"}
            with self.assertRaisesRegex(audio.AudioError, "unknown"):
                ayet._voice("Örnek", Path(directory), env)
            with self.assertRaisesRegex(RuntimeError, "belirsiz"):
                ayet._voice("Örnek", Path(directory), env)
            self.assertEqual(call.call_count, 1)
            self.assertEqual(json.loads(call.call_args.args[1])["language_code"], "tr")

    def test_take_reuse_and_cap(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(core, "VAR", Path(directory)), \
                patch.object(ayet, "_authorized_key", return_value="mock"), \
                patch.object(audio, "_request", return_value=b"{}") as call:
            env = {"ELEVENLABS_API_KEY": "unit-test-only", "ELEVENLABS_MONTHLY_CHARS": "7"}
            work = Path(directory)
            for _ in range(2):
                self.assertEqual(ayet._voice("Örnek", work, env), b"{}")
            self.assertEqual(call.call_count, 1)
            with self.assertRaisesRegex(RuntimeError, "değişti"):
                ayet._voice("Değişti", work, env)
            other = work / "other"
            other.mkdir()
            with self.assertRaisesRegex(audio.AudioError, "limit"):
                ayet._voice("Yeni", other, env)
            self.assertEqual(call.call_count, 1)

    def test_old_ayet_uncertainty_survives_shared_cache_retention(self):
        text = 'Örnek'
        body = json.dumps(dict(text=text, model_id=ayet.MODEL, language_code='tr'), ensure_ascii=False).encode()
        fingerprint = hashlib.sha256(ayet.VOICE.encode() + body).hexdigest()
        env = {'ELEVENLABS_API_KEY': 'unit-test-only', 'ELEVENLABS_MONTHLY_CHARS': '100'}
        with tempfile.TemporaryDirectory() as directory, patch.object(core, 'VAR', Path(directory)), \
                patch.object(ayet, '_authorized_key', return_value='unit-test-only'), \
                patch.object(audio, '_request') as call:
            work = Path(directory)
            legacy = work / 'ayet-audio'
            legacy.mkdir()
            with closing(sqlite3.connect(legacy / 'elevenlabs.sqlite3')) as db, db:
                db.execute('CREATE TABLE charges(id INTEGER PRIMARY KEY, month TEXT, fingerprint TEXT, '
                           'amount INTEGER, created REAL)')
                db.execute("INSERT INTO charges VALUES (1, '2017-01', ?, 5, 1)", (fingerprint,))
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, 'belirsiz'):
                    ayet._voice(text, work, env)
                self.assertEqual(audio.retain_takes(work / 'cache', set()), 0)
            call.assert_not_called()

