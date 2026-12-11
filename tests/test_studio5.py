"""Offline end-to-end routing, cutover, cancellation and frequency guarantees."""
from base64 import b64decode
from io import BytesIO
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from engine import calendar,core,direct,editor,history,matchday,programs,queue,retention,server,spool,video,worker
from engine.postiz import Postiz
from tests.test_queue import Remote
from tests.test_matchday import sample

EN=["the-second-reply","daybreak-prayer"]
SLUGS=[history.MA,history.RR,history.AH]+EN


def morning():
    return dict(sample(), publish_at="11:00", kickoff="2026-12-11T13:00:00+03:00")


class Studio(TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(core,"VAR",self.tmp/"data"))
        self.enterContext(patch.dict(os.environ,{"STUDIO_CHANNELS":",".join(SLUGS),
            "STUDIO_LIVE":"false","STUDIO_RENDER_ROOT":str(self.tmp/"render")},clear=True))
        self.clock=datetime(2026,12,11,6,30,tzinfo=core.UTC)
        self.enterContext(patch.object(core,"now",side_effect=lambda:self.clock))
        self.env=dict(POSTIZ_BASE_URL="https://demo.invalid/api/public/v1",POSTIZ_API_KEY="demo",
                      ELEVENLABS_API_KEY="demo",ELEVENLABS_MONTHLY_CHARS="32000")
        self.r=Remote()
        self.r.accounts=[]
        for slug in SLUGS:
            cfg=core.profile(slug)
            for p,route in cfg.get("routes",dict(youtube="postiz",facebook="postiz")).items():
                if route=="postiz":
                    self.r.accounts.append(dict(id=p+"-"+slug,name=cfg["name"],identifier=p))
        self.enterContext(patch.object(Postiz,"_request",side_effect=self.r.request))
        self.enterContext(patch.object(core,"preflight"))
        self.enterContext(patch.object(editor,"ask",return_value={"ok":True}))

    def test_arm_all_targets_then_missing_disk(self):
        bindings=server.arm(self.env)
        self.assertEqual(sum(map(len,bindings.values())),13)
        self.assertEqual(self.r.creates,0)
        os.environ["STUDIO_LIVE"]="true"
        self.assertEqual(server.permitted(self.env),SLUGS)
        (queue.home(history.RR)/"state.json").unlink()
        with self.assertRaises(RuntimeError):
            server.permitted(self.env)

    def test_schedule(self):
        for name in EN:
            cfg=core.profile(name)
            tz=core.zone(cfg)
            for month,day in [(3,12),(11,5)]:
                clock=datetime(2027,month,day,7,0,tzinfo=core.UTC)
                jobs=[]
                for _ in range(12):
                    row=queue.new_slots(cfg,jobs,{"facebook_id":"fb"},clock)
                    jobs.append(row)
                for p in ["youtube","facebook"]:
                    times=[queue.when(queue.track(j,p)).astimezone(tz) for j in jobs]
                    self.assertEqual(len(set(times)),12)
                    self.assertEqual(len({t.date() for t in times}),4)
                    self.assertEqual(len({t.utcoffset() for t in times}),2)
                    for date in {t.date() for t in times}:
                        self.assertEqual([t.strftime("%H:%M") for t in times if t.date()==date],
                                         [x[p] for x in cfg["schedule"]["slots"]])
        cfg["schedule"]["daily_max"]["facebook"]=1
        with self.assertRaises(ValueError):
            calendar.validate(cfg["schedule"])

    def test_first_missed_pair_is_not_republished(self):
        clock=datetime(2026,12,11,15,0,tzinfo=core.UTC)
        cfg=core.profile(EN[0])
        first=queue.new_slots(cfg,[],{"facebook_id":"fb"},clock)
        self.assertEqual(queue.when(first).astimezone(core.zone(cfg)).strftime("%H:%M"),"12:30")
        self.assertEqual(queue.when(first),queue.when(first["facebook"]))

    def test_synchronized_posts_share_one_request_and_recover_without_repeating(self):
        bindings=server.arm(self.env)
        slug=EN[0]
        cfg=core.profile(slug)
        client=queue.api(self.env)
        state=queue.load(slug)
        job=dict(number=1,script=core.read(core.CHANNELS/slug/"episodes/0001.json"),state="uploaded",
                 media={"id":"common","path":"/uploads/common.mp4"},
                 **queue.new_slots(cfg,[],state,self.clock))
        state["jobs"].append(job)
        queue.save(slug,state)
        self.r.outcome="lost"
        with patch.object(client,"_request",wraps=client._request) as requests:
            with self.assertRaises(RuntimeError):
                queue._submit_pair(slug,cfg,state,job,client,bindings[slug])
            sent=[c for c in requests.call_args_list if c.args[:2]==("POST","/posts")]
        self.assertEqual(len(sent),1)
        self.assertEqual(len(self.r.posts),2)
        first,second=self.r.posts
        self.assertEqual(first["publishDate"],second["publishDate"])
        self.assertEqual(first["value"][0]["image"],second["value"][0]["image"])
        for platform,target in bindings[slug].items():
            queue.submit(slug,cfg,state,job,client,platform,target)
            self.assertEqual(queue.track(job,platform)["state"],"scheduled")
        self.assertEqual(self.r.creates,2)

    def test_all_legacy_slots_restart_and_idempotence(self):
        server.arm(self.env)
        slug=history.AH
        cfg=core.profile(slug)
        for hour in (7,9,12,15):
            self.clock=self.clock.replace(hour=hour,minute=0)
            for _ in range(2):
                programs.plan(slug,cfg,queue.load(slug),self.clock)
        jobs=queue.load(slug)["jobs"]
        self.assertEqual([queue.when(j).astimezone(core.zone(cfg)).hour for j in jobs],[12,16,20])
        self.assertEqual(len({j["item_id"] for j in jobs}),3)
        self.assertEqual(jobs[0]["number"],12)
        self.assertEqual(self.r.creates,0)
        self.assertIn("BTC-ETH",history.snapshot(history.RR)["ids"])
        self.assertEqual(len(history.snapshot(history.MA)["ids"]),88)

    def test_independent_spool_and_publication_receipts(self):
        slug=history.MA
        server.arm(self.env)
        item=morning()
        def tick():
            return programs.tick(slug,queue.load(slug),self.env)
        crest=b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lZkAAAAASUVORK5CYII=")
        with patch.object(matchday,"select",return_value=[item,item]) as select, \
             patch.object(matchday,"urlopen",side_effect=lambda *a,**kw:BytesIO(crest)) as fetch:
            tick()
            tick()
            select.assert_called_once()
            self.assertEqual(fetch.call_count,2)
        job,=queue.load(slug)["jobs"]
        work=spool.folder(slug,job["number"])
        self.assertTrue((work/"request.json").is_file())
        self.assertTrue(all((work/(side+"-crest.png")).read_bytes()==crest for side in ("home","away")))
        self.assertEqual(self.r.creates,0)

        def fake(data,path,env):
            self.assertEqual(env,{})
            (path/"video.mp4").write_bytes(b"local-fixture")
            return dict(title=item["title"],description="A simulation.")
        with patch.object(matchday,"render",side_effect=fake) as render, \
             patch.object(video,"verify",side_effect=lambda path,duration:dict(sha256=video.digest(path))):
            self.assertTrue(spool.one(slug))
            self.assertFalse(spool.one(slug))
            render.assert_called_once()
        self.r.outcome="lost"
        self.assertTrue(tick())
        self.assertEqual(self.r.creates,3)
        self.assertEqual(queue.load(slug)["jobs"][0]["state"],"submitting")
        self.clock+=timedelta(minutes=6)
        tick()
        self.assertEqual((self.r.uploads,self.r.creates),(1,3))
        self.assertEqual(self.r.posts[-1]["settings"]["__type"],"instagram")
        for post,url in zip(self.r.posts,["https://youtu.be/abcdefghijk","https://www.facebook.com/reel/555/",""]):
            post.update(state="PUBLISHED",releaseURL=url)
        self.clock+=timedelta(hours=2)
        tick()
        self.assertEqual(retention.collect()["episodes"],0)
        self.assertTrue((work/"video.mp4").exists())
        self.r.posts[-1]["releaseURL"]="https://www.instagram.com/reel/abc123/"
        self.clock+=timedelta(minutes=12)
        tick()
        self.assertEqual(retention.collect(lane="tr")["episodes"],0)
        self.assertEqual(retention.collect(lane="data")["episodes"],1)
        self.assertFalse(work.exists())
        tick()
        self.assertEqual(self.r.creates,3)
        self.assertEqual(retention.collect()["episodes"],0)

    def test_missed_render_retires_only_unsubmitted_job(self):
        server.arm(self.env)
        slug=history.MA
        with patch.object(matchday,"select",return_value=[morning()]):
            programs.tick(slug,queue.load(slug),self.env)
        job,=queue.load(slug)["jobs"]
        path=spool.folder(slug,job["number"])
        self.clock+=timedelta(hours=2)
        for _ in range(2):
            programs.tick(slug,queue.load(slug),self.env)
        self.assertFalse(path.exists())
        self.assertFalse(spool.one(slug))
        self.assertEqual(self.r.creates,0)

    def test_unknown_direct_endpoint_cannot_publish(self):
        with patch.object(direct,"send_facebook") as send, self.assertRaises(direct.ApiFailure):
            direct.dispatch("foreign","123",{},self.tmp,
                {"script":{"title":"Story","description":"First"}},
                {"slot":self.clock.isoformat()},lambda:None)
        send.assert_not_called()

    def test_release_urls(self):
        self.assertTrue(programs.valid_link("instagram","https://www.instagram.com/reel/abc-123/"))
        for link in ["https://www.facebook.com/login","https://example.com/reel/abcd","http://facebook.com/reel/555"]:
            self.assertFalse(programs.valid_link("facebook",link))

    def test_repeating_an_import_never_unlocks_history(self):
        more={history.RR:{"ids":["BTC-ETH","A-B"],"taken":["2026-12-11T12:00"],"count":6}}
        with patch.object(history,"read_source",return_value=more):
            self.assertEqual(history.ingest(None),history.ingest(None))
        self.assertIn("CORN-WHEAT",history.snapshot(history.RR)["ids"])
        self.assertIn("A-B",history.snapshot(history.RR)["ids"])
        self.assertEqual(queue.load(history.RR)["jobs"],[])
        self.assertEqual(self.r.creates,0)

    def test_exclusive_per_lane_and_global_lock(self):
        if os.name!="posix":
            self.skipTest("Linux")
        with core.single_writer("en"),core.single_writer("data"):
            with self.assertRaises(BlockingIOError),core.single_writer("en"):
                pass
            with self.assertRaises(RuntimeError),core.single_writer():
                pass
        self.assertEqual({worker.lane_for(name) for name in SLUGS},set(worker.LANES))


    def test_scheduled_meta_lost_finish_does_not_repeat(self):
        entry={"slot":(self.clock+timedelta(hours=2)).isoformat(),"state":"uploaded"}
        job={"script":{"title":"Başlık","description":"Metin"}}
        env={"AYET_FACEBOOK_TOKEN":"f"}
        def submit():
            direct.dispatch("facebook",direct.PAGE_ID,env,self.tmp,job,entry,lambda:None)
        with patch.object(direct,"verify_facebook"),patch.object(direct,"facebook_upload") as upload, \
             patch.object(direct,"graph",side_effect=[
                {"video_id":"332"},direct.ApiFailure("lost"),
                {"status":{"video_status":"ready","publishing_phase":{"status":"complete",
                 "publish_status":"published"}},"permalink_url":"/reel/332/"}]) as graph:
            with self.assertRaises(direct.ApiFailure):
                submit()
            self.assertEqual(entry["state"],"submitting")
            submit()
            self.assertEqual(entry["state"],"published")
            self.assertEqual(entry["post"],"332")
            self.assertEqual(graph.call_count,3)
            self.assertEqual(upload.call_count,1)

    def test_v4_authorization_upgrade_retains_all_other_accounts(self):
        slug=history.AH
        pair=server.arm(self.env)[slug]
        state=queue.load(slug)
        state["routes"]["tiktok"]="buffer"
        state["targets"]["tiktok"]="legacy"
        state["org"]="unused"
        state["jobs"].append(dict(number=1,slot=self.clock.isoformat(),
            destinations=list(state["targets"]),tiktok=dict(state="scheduled",post="123")))
        queue.save(slug,state)
        for _ in range(2):
            self.assertEqual(server.arm(self.env)[slug],pair)
        state=queue.load(slug)
        self.assertEqual(state["targets"],pair)
        self.assertEqual(state["jobs"][0]["destinations"],list(pair))
        self.assertNotIn("tiktok",state["jobs"][0])
        self.assertNotIn("org",state)
        self.assertEqual(len(state["external_review"]),1)
        self.assertEqual(self.r.creates,0)

    def test_returnreplay_daily_second_preference_and_no_restart_repeats(self):
        from engine import returnreplay
        server.arm(self.env)
        slug=history.RR
        cfg=core.profile(slug)
        items=[[dict(id=k,title="Pair",provider=p)] for k,p in [("A-B","ecb"),("C-D","bls")]]
        with patch.object(returnreplay,"select",side_effect=items) as pick:
            for hour in (8,8,16,16):
                self.clock=self.clock.replace(hour=hour)
                programs.plan(slug,cfg,queue.load(slug),self.clock)
            self.assertEqual(pick.call_count,2)
            self.assertEqual(pick.call_args.kwargs["avoid"],{"ecb"})
        jobs=queue.load(slug)["jobs"]
        self.assertEqual([queue.when(j).astimezone(core.zone(cfg)).hour for j in jobs],[12,20])
        self.assertIn("A-B",pick.call_args.args[1])

    def test_matchday_accepts_legacy_quarter_hours_even_with_late_kickoffs(self):
        server.arm(self.env)
        slug=history.MA
        cfg=core.profile(slug)
        fixtures=[dict(morning(),id=str(i),publish_at=hour+":00",
                       kickoff="2026-12-11T"+start+":00:00+03:00")
                  for i,(hour,start) in enumerate([("11","13"),("12","16"),("15","15"),
                                                   ("16","18"),("21","23")])]
        with patch.object(matchday,"select",return_value=fixtures) as pick:
            for _ in range(2):
                programs.plan(slug,cfg,queue.load(slug),self.clock)
            pick.assert_called_once()
        jobs=queue.load(slug)["jobs"]
        self.assertEqual([j["item_id"] for j in jobs],["0","1","2","3","4"])
        self.assertEqual([queue.when(j).astimezone(core.zone(cfg)).hour for j in jobs],[11,12,15,16,21])

    def test_zero_matches_finalizes_the_day_once_without_a_render(self):
        server.arm(self.env)
        slug=history.MA
        with patch.object(matchday,"select",return_value=[]) as select, patch.object(spool,"request") as request:
            for hr in (6,8,12,18):
                self.clock=self.clock.replace(hour=hr)
                programs.tick(slug,queue.load(slug),self.env)
            select.assert_called_once()
            request.assert_not_called()
        self.assertEqual(queue.load(slug)["jobs"],[])
        self.assertEqual(self.r.creates,0)

    def test_legacy_batch_unsubmitted_held(self):
        server.arm(self.env)
        slug=history.MA
        cfg=core.profile(slug)
        state=queue.load(slug)
        with patch.object(matchday,"select",return_value=[morning()]):
            programs.plan(slug,cfg,state,self.clock)
        job,=state["jobs"]
        del job["policy"]
        programs.advance(slug,cfg,state,job,None,self.env,[],True)
        self.assertEqual(job["state"],"missed")
        self.assertEqual(self.r.creates,0)

    def test_late_start_skips_morning_but_keeps_evening(self):
        server.arm(self.env)
        slug=history.MA
        self.clock=self.clock.replace(hour=10)
        with patch.object(matchday,"select",return_value=[morning(),dict(sample(),id="77",publish_at="18:00")]):
            programs.plan(slug,core.profile(slug),queue.load(slug),self.clock)
        self.assertEqual([j["item_id"] for j in queue.load(slug)["jobs"]],["77"])

    def test_imported_day_and_gap_never_unlock_extra_uploads(self):
        server.arm(self.env)
        slug=history.AH
        cfg=core.profile(slug)
        for taken in [["2026-12-11T09:00","2026-12-11T15:00"],["2026-12-11"],["2026-12-11T13:00"]]:
            state=queue.load(slug)
            with patch.object(history,"snapshot",return_value={"ids":[],"taken":taken,"count":14}):
                programs.plan(slug,cfg,state,self.clock.replace(hour=7))
            self.assertEqual(state["jobs"],[])

    def test_weekly_metrics_after_cleanup_no_duplicate_or_missing_zeros(self):
        from engine import performance
        from unittest.mock import Mock
        client=Mock()
        client.analytics.return_value=[{"label":"Views","data":[{"total":"23"}]}]
        entry=dict(slot=(self.clock-timedelta(days=7)).isoformat(),number=1,
                   script={"retired":True},state="published",post="p",url="u")
        state=dict(routes={"youtube":"postiz","facebook":"meta"},jobs=[entry])
        for _ in range(2):
            performance.sample_published(history.MA,state,client,self.clock)
        client.analytics.assert_called_once_with("p",days=7)
        row,=core.read(queue.home(history.MA)/"measurements.json")
        self.assertEqual(row["metrics"]["views"],23)

    def test_daily_metrics_exclude_partial_days_and_mixed_metrics(self):
        from engine import performance
        slug=history.MA
        jobs=[]
        rows=[]
        for i,days in enumerate([8,9,9,10,10]):
            at=(self.clock-timedelta(days=days)+timedelta(hours=i)).isoformat()
            jobs.append(dict(number=i,slot=at,state="published"))
            if i!=4:
                rows.append(dict(number=i,platform="youtube",utc=at,metrics={"views":10+i}))
        rows[1]["metrics"]["likes"]=7
        queue.save(slug,dict(jobs=jobs))
        totals=performance.day_totals(slug,rows,self.clock)
        self.assertEqual(totals,{("youtube",1,"views"):[10],("youtube",2,"views"):[23]})

    def test_performance_excludes_unknown_or_duplicate_values(self):
        from engine import performance
        entry={"slot":(self.clock-timedelta(days=7)).isoformat()}
        values=[{"label":"Views","data":[{"total":"55"}]},
                {"label":"Comments","data":[{"total":"3"},{"total":"4"}]}]
        for _ in range(2):
            performance.record(EN[0],{"number":5},"youtube",entry,values)
        row,=core.read(queue.home(EN[0])/"measurements.json")
        self.assertEqual(row["metrics"],{"views":55})

    def test_new_channels_have_distinct_scripts_and_require_urls(self):
        server.arm(self.env)
        def fake(cfg,n,script,folder,env,live):
            core.write(folder/"script.json",script)
            path=folder/"video.mp4"
            path.write_bytes(b"media")
            core.write(folder/"qa.json",dict(live=True,mode="elevenlabs",width=1080,
                       sha256=video.digest(path),script=video.digest(folder/"script.json")))
        with patch.object(video,"render",side_effect=fake):
            for _ in range(2):
                for slug in EN:
                    queue.fill(slug,self.env)
        self.assertEqual((self.r.uploads,self.r.creates),(4,8))
        for slug in EN:
            a,b=queue.load(slug)["jobs"]
            self.assertNotEqual(a["script"]["title"],b["script"]["title"])
            self.assertEqual(queue.when(a).astimezone(core.zone(core.profile(slug))).date(),
                             queue.when(b).astimezone(core.zone(core.profile(slug))).date())
        for row in self.r.posts:
            row.update(state="PUBLISHED")
        self.clock+=timedelta(days=2)
        for slug in EN:
            queue.refresh(slug,queue.load(slug),queue.api(self.env),self.env,self.clock)
        self.assertEqual(retention.collect()["episodes"],0)
        for row in self.r.posts:
            row.update(releaseURL="https://youtu.be/abcdefghijk" if row["settings"]["__type"]=="youtube"
                       else "https://www.facebook.com/reel/2222/")
        self.clock+=timedelta(hours=25)
        for slug in EN:
            queue.refresh(slug,queue.load(slug),queue.api(self.env),self.env,self.clock)
        self.assertEqual(retention.collect()["episodes"],4)

