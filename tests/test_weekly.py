"""Exercise weekly idempotence, data quality, publication constraints and integration."""
from datetime import datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from engine import core, weekly, hourly, queue, programs, matchday, worker, performance, history, ayet
from engine.postiz import Postiz


class Weekly(TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(core,"VAR",self.tmp))
        self.now=datetime(2026,12,14,1,15,tzinfo=core.UTC)
        self.enterContext(patch.object(core,"now",return_value=self.now))
        self.state=dict(jobs=[],enabled=True,targets={"youtube":"yt","facebook":"fb","instagram":"ig"})
        self.en="the-second-reply"
        self.read=lambda slug:core.read(queue.home(slug)/"weekly.json")
        self.slot=lambda slug:weekly.effective(slug,core.profile(slug))
        self.seeds={"youtube":{"12":{"median":100,"days":8},"13":{"median":141,"days":6}}}

    def test_catch_up_latest_monday_once_with_no_stack_of_missed_weeks(self):
        self.assertEqual(weekly.cycle(self.now-timedelta(minutes=1)),"2026-12-07")
        self.assertEqual(weekly.cycle(self.now),"2026-12-14")
        self.assertFalse(weekly.review(history.AH,self.state,self.now-timedelta(minutes=1)))
        self.assertTrue(weekly.review(history.AH,self.state,self.now))
        self.assertFalse(weekly.review(history.AH,self.state,self.now+timedelta(days=6)))
        self.assertTrue(weekly.review(history.AH,self.state,self.now+timedelta(days=23)))
        rows=self.read(history.AH)
        self.assertEqual([x["week"] for x in rows["log"]],["2026-12-14","2027-01-04"])
        self.assertEqual(rows["times"]["shared"],["12:00","16:00","20:00"])

    def test_worker_processes_every_enabled_channel_and_no_posts(self):
        self.assertIn("analysis",worker.ALL_LANES)
        for s in core.slugs():
            queue.save(s,self.state)
        with patch.object(Postiz,"_request") as send:
            errors=weekly.task(core.slugs(),{"POSTIZ_BASE_URL":"https://test.invalid/api/public/v1",
                "POSTIZ_API_KEY":"key"},self.now)
            self.assertFalse(errors)
            send.assert_not_called()
        for s in core.slugs():
            self.assertEqual(self.read(s)["week"],"2026-12-14")
            self.assertEqual(queue.load(s),self.state)

    def test_istanbul_joint_decision_preserves_production_lead_and_old_posts(self):
        self.state["jobs"]=[{"slot":"2026-12-14T09:00:00+00:00","state":"scheduled","post":"kept"}]
        with patch.object(hourly,"profile",return_value=self.seeds):
            for slug,start,publish in [(history.AH,"10:00","12:00"),(history.RR,"12:00","12:30")]:
                original=core.profile(slug)
                self.assertTrue(weekly.review(slug,self.state,self.now))
                self.assertEqual(self.slot(slug)["windows"][0],{"start":start,"publish":publish})
                self.assertEqual(original,core.profile(slug))
        self.assertEqual(self.state["jobs"][0]["slot"],"2026-12-14T09:00:00+00:00")

    def test_hourly_data_is_not_needed_if_mature_watch_time_is_available(self):
        rows=[]
        for i in range(8):
            local=self.now.astimezone(core.zone(core.profile(self.en))).replace(hour=12+i%2,minute=30)
            rows.append(dict(number=i,utc=(local-timedelta(days=10+i)).isoformat(),platform="youtube",
                             metrics={"watch_minutes":35 if i%2 else 20,"views":50 if i%2 else 1000}))
        core.write(queue.home(self.en)/"measurements.json",rows)
        weekly.review(self.en,self.state,self.now)
        cfg=self.slot(self.en)
        self.assertEqual(cfg["schedule"]["slots"][1],dict(youtube="13:00",facebook="13:00"))
        first=queue.new_slots(cfg,[],{"facebook_id":"fb"},self.now+timedelta(hours=13))
        self.assertEqual(queue.when(first).astimezone(core.zone(cfg)).strftime("%H:%M"),"13:00")
        self.assertEqual(queue.when(first["facebook"]).astimezone(core.zone(cfg)).strftime("%H:%M"),"13:00")

    def test_too_little_evidence_or_conflicting_data_no_change(self):
        for samples in ({"youtube":{"12":{"days":10,"median":4},"13":{"days":3,"median":99}}},
                        {"youtube":{"12":{"days":10,"median":10},"13":{"days":10,"median":11}}},
                        {**self.seeds,"facebook":{"12":{"days":10,"median":7},"11":{"days":10,"median":18}}}):
            new,_=weekly._adjust(["12:00","20:00"],["12:00","20:00"],self.state["targets"],samples,{})
            self.assertEqual(new,["12:00","20:00"])

    def test_four_hour_gap_survives_shifts_and_previous_schedule(self):
        cfg=core.profile("daybreak-prayer")
        inputs={"youtube":{"7":{"days":6,"median":8},"8":{"days":7,"median":30}}}
        with patch.object(hourly,"profile",return_value=inputs):
            weekly.review("daybreak-prayer",self.state,self.now)
        self.assertEqual(self.slot("daybreak-prayer")["schedule"],cfg["schedule"])
        before=queue.new_slots(cfg,[],{"facebook_id":"fb"},self.now+timedelta(hours=5))
        cfg["schedule"]["slots"][0].update(youtube="06:30",facebook="06:30")
        after=queue.new_slots(cfg,[before],{"facebook_id":"fb"},self.now+timedelta(hours=5))
        self.assertGreaterEqual(queue.when(after)-queue.when(before),timedelta(hours=4))

    def test_changed_profile_does_not_inherit_stale_hours(self):
        with patch.object(hourly,"profile",return_value=self.seeds):
            weekly.review(history.AH,self.state,self.now)
        cfg=core.profile(history.AH)
        cfg["windows"][0].update(start="08:00",publish="10:00")
        self.assertEqual(weekly.effective(history.AH,cfg),cfg)

    def test_matchday_analytics_preserves_legacy_calendar(self):
        signals={"youtube":{"17":{"median":4,"days":9},"21":{"median":17,"days":5}}}
        with patch.object(hourly,"profile",return_value=signals):
            weekly.review(history.MA,self.state,self.now)
        cfg=self.slot(history.MA)
        self.assertEqual(cfg,core.profile(history.MA))
        self.assertFalse(self.read(history.MA)["times"])
        with patch.object(matchday,"select",return_value=[]) as pick:
            programs.plan(history.MA,cfg,self.state,self.now.replace(hour=7))
            self.assertFalse(pick.call_args.kwargs)

    def test_invalid_metrics_and_ambiguous_curves_not_summed(self):
        payload=[{"label":"Views","data":[{"total":"23","date":"2026-12-10"},
                                           {"total":"24","date":"2026-12-11"}]},
                 {"label":"Watch time (hours)","data":[{"total":"1.5"}]},
                 {"label":"Estimated minutes watched","average":True,"data":[{"total":"777"}]},
                 {"label":"Likes","data":[{"total":True}]},
                 {"label":"Shares","data":[{"total":"2"},{"total":"4"}]}]
        self.assertEqual(performance.parse_metrics(payload),{"views":47,"watch_minutes":90})

    def test_meta_and_instagram_in_seven_day_sample(self):
        moment=(self.now-timedelta(days=7)).isoformat()
        item=lambda ref:dict(slot=moment,state="published",url="https://example.invalid",post=ref)
        self.state.update(routes={"facebook":"meta","instagram":"postiz"},
            jobs=[dict(item("yt"),number=10,facebook=item("123"),instagram=item("ig"))])
        client=Mock()
        client.analytics.return_value=[{"label":"views","total":122}]
        with patch("engine.direct.insights",return_value=[{"label":"Minutes watched","total":3}]):
            performance.sample_published(history.AH,self.state,client,self.now,{"AYET_FACEBOOK_TOKEN":"f"})
        data=core.read(queue.home(history.AH)/"measurements.json")
        self.assertEqual({r["platform"] for r in data},{"facebook","instagram"})

    def test_withdrawn_ant_script_not_drained_from_v5(self):
        job=dict(item_id="ah-027-017-019-01",policy=5,state="planned",slot=self.now.isoformat(),
                 facebook=dict(state="planned"),instagram=dict(state="planned"))
        self.assertTrue(programs._legacy_hold(history.AH,core.profile(history.AH),self.state,job))
        self.assertFalse(programs._legacy_hold(history.AH,core.profile(history.AH),self.state,dict(job,policy=6)))
        self.assertNotEqual(ayet.select(None,set())[0]["scene"],"ant")

    def test_invalid_or_excessive_speech_does_not_fall_back_to_a_truncated_master(self):
        with self.assertRaises(ValueError):
            ayet._mix(bytes(102*48000),[],self.tmp,None,90)
        with self.assertRaises(ValueError):
            ayet._mix(bytes(60*48000),[],self.tmp,None,91)
