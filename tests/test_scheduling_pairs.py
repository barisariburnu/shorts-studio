"""Exercise synchronized platform timing and independent channel frequency."""
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

from engine import ayet, calendar, core, history, matchday, programs, queue, weekly


class SchedulingPairs(TestCase):
    def test_shared_schedule_rejects_drift(self):
        cfg = core.profile("the-second-reply")
        with self.assertRaises(ValueError):
            calendar.validate(dict(cfg["schedule"],synchronized=True,slots=[
                {"youtube":"08:30","facebook":"09:00"},
            ]))

    def test_common_slot_can_fill_earlier_opening_before_tomorrow(self):
        cfg = core.profile("daybreak-prayer")
        clock = datetime.fromisoformat("2026-12-11T18:00:00+00:00")
        tomorrow = "2026-12-12T12:00:00+00:00"
        jobs=[{"slot":tomorrow,"facebook":{"slot":tomorrow}}]
        pair=calendar.paired(cfg,jobs,clock,timedelta(hours=1))
        self.assertEqual(pair["slot"],"2026-12-11T20:00:00+00:00")
        self.assertEqual(pair["slot"],pair["facebook"]["slot"])

    def test_weekly_keeps_both_tracks_at_equal_times(self):
        cfg=core.profile("the-second-reply")
        adjusted=weekly._apply(cfg,{"shared":["09:00","13:00","19:30"]})
        slots=adjusted["schedule"]["slots"]
        self.assertEqual([p["youtube"] for p in slots],["09:00","13:00","19:30"])
        self.assertTrue(all(p["facebook"]==p["youtube"] for p in slots))

    def test_ayet_uses_three_shared_postiz_windows(self):
        cfg=core.profile(history.AH)
        self.assertEqual(len(cfg["windows"]),3)
        self.assertEqual(cfg["daily_max"],3)
        self.assertEqual(set(cfg["routes"].values()),{"postiz"})

    def test_ayet_awaiting_approval_advances_existing_receipts_without_production(self):
        slug=history.AH
        env={"POSTIZ_BASE_URL":"https://postiz.invalid/api/public/v1"}
        cfg=core.profile(slug)
        state={"enabled":True,"routes":cfg["routes"],"endpoint":env["POSTIZ_BASE_URL"],
               "jobs":[{"slot":core.now().isoformat(),"script":{}}]}
        with patch.object(queue,"api"),patch.object(queue,"save"), \
             patch.object(programs,"plan") as plan,patch.object(programs,"advance") as advance, \
             patch.object(ayet,"require_production_approval",side_effect=RuntimeError("Awaiting approval"),create=True):
            programs.tick(slug,state,env)
        plan.assert_not_called()
        self.assertIs(advance.call_args.args[-1],False)

    def test_matchday_accepts_more_than_three_legacy_slots(self):
        cfg=core.profile(history.MA)
        day="2026-12-12"
        at=datetime.fromisoformat(day+"T09:30:00+03:00")
        items=[{"id":str(i),"title":str(i),"kickoff":day+"T18:00:00+03:00","publish_at":stamp}
               for i,stamp in enumerate(("11:00","11:15","11:30","11:45"),1)]
        state={"jobs":[]}
        baseline=dict(ids=[],taken=[],count=0)
        with patch.object(matchday,"select",return_value=items), \
             patch.object(history,"snapshot",return_value=baseline), patch.object(queue,"save"):
            programs.plan(history.MA,cfg,state,at)
        self.assertEqual(len(state["jobs"]),4)
        self.assertEqual([queue.when(x).astimezone(core.zone(cfg)).strftime("%H:%M") for x in state["jobs"]],
                         ["11:00","11:15","11:30","11:45"])
