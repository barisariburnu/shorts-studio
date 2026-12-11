"""Exercise headless startup, migration, cleanup and recovery with no external accounts."""
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import studio
from engine import audio, core, editor, queue, retention, server
from engine.postiz import Postiz, PostizError
from tests.test_queue import Remote

WORK = "the-second-reply"
PRAYER = "daybreak-prayer"


class Server(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(core, "VAR", self.root/"var"))
        self.enterContext(patch.dict(os.environ, {"STUDIO_SERVER":"1", "STUDIO_LIVE":"false"}, clear=True))
        self.env = dict(POSTIZ_BASE_URL="https://example.invalid/api/public/v1", POSTIZ_API_KEY="demo-postiz",
                        ELEVENLABS_API_KEY="demo-voice", ELEVENLABS_MONTHLY_CHARS="10000")
        self.remote = Remote()
        self.remote.accounts = [dict(id=platform+"-"+slug, name=core.profile(slug)["name"],
                                     identifier=platform, disabled=False)
                                for platform in ("youtube","facebook") for slug in (WORK,PRAYER)]
        self.enterContext(patch.object(Postiz, "_request", side_effect=self.remote.request))
        self.check = self.enterContext(patch.object(core,"preflight"))
        self.ask = self.enterContext(patch.object(editor,"ask",return_value={"ok":True}))
        self.original = core.read(core.CHANNELS/WORK/"episodes/0001.json")
        self.folder = queue.home(WORK)/"0001"
        self.receipts = self.root/"receipts"
        self.receipts.mkdir()
        self.enterContext(patch.object(retention,"RECEIPTS", self.receipts))

    def seed(self, yt="published", fb="published"):
        slot=(core.now()-timedelta(days=2)).isoformat()
        job=dict(number=1,slot=slot,state=yt,script=self.original,media=dict(id="media-1",path="/uploads/test.mp4"),
                 post="post-1",facebook=dict(slot=slot,post="post-2",state=fb))
        queue.save(WORK, dict(integration="youtube-"+WORK,facebook_id="facebook-"+WORK,
                              approved_visibility="public",endpoint=self.env["POSTIZ_BASE_URL"],
                              enabled=True,jobs=[job]))
        for name in ("video.mp4","script.json","video.mp4.123.tmp.mp4","en.srt",
                     "audio.json","mix.wav","diyalog.txt","job.json","cover.jpg","audio-1a2b3c4d/fx.wav"):
            core.write(self.folder/name, "studio")
        return job

    def tick(self):
        with redirect_stdout(StringIO()):
            return studio.execute(studio.parser().parse_args(["run"]),self.env,logging.getLogger("test"))

    def test_switch_and_persistent_authorization(self):
        self.assertEqual(self.tick(),0)
        self.ask.assert_not_called()
        self.assertEqual(server.permitted(self.env),[])
        bindings = server.arm(self.env)
        self.ask.assert_called_once()
        self.assertEqual(len(bindings),2)
        self.assertEqual(self.remote.creates,0)
        self.assertNotIn("demo-", (core.VAR/"bindings.json").read_text())
        os.environ["STUDIO_LIVE"]="true"
        self.assertEqual(server.permitted(self.env),[WORK,PRAYER])
        queue.pause(WORK)
        with patch.object(queue,"fill") as fill:
            self.tick()
            fill.assert_called_once_with(PRAYER,self.env)
        os.environ["REPLY_YOUTUBE_ID"]="other"
        with self.assertRaises(RuntimeError):
            server.permitted(self.env)
        del os.environ["REPLY_YOUTUBE_ID"]
        (core.VAR/"bindings.json").unlink()
        with self.assertRaises(RuntimeError):
            self.tick()

    def test_model_and_mismatch_fail_before_production(self):
        self.remote.accounts.append(dict(self.remote.accounts[0],id="second-id"))
        with self.assertRaises(ValueError):
            server.arm(self.env)
        os.environ["REPLY_YOUTUBE_ID"]="youtube-"+WORK
        self.ask.return_value={"ok":False}
        with self.assertRaises(RuntimeError):
            server.arm(self.env)
        self.assertFalse(queue.load(WORK)["enabled"])
        self.assertEqual(self.remote.creates,0)

    def test_private_network_is_explicit_and_exact(self):
        with self.assertRaises(PostizError):
            Postiz(retention.INTERNAL,"key")
        os.environ["STUDIO_INTERNAL_POSTIZ"]="1"
        Postiz(retention.INTERNAL,"key")
        for url in ("http://postiz:5001/api/public/v1", "http://other:5000/api/public/v1"):
            with self.assertRaises(PostizError):
                Postiz(url,"key")

    def test_cleanup_keeps_receipts_and_blocks_similar_content(self):
        self.seed()
        demo=core.VAR/"preview"/WORK/"0001"/"frames"/"contact.jpg"
        core.write(demo, "preview")
        personal = self.folder/"personal.txt"
        core.write(personal,"mine")
        result=retention.collect()
        self.assertEqual(result["episodes"],1)
        self.assertEqual(result["files"],11)
        self.assertFalse(demo.exists())
        self.assertEqual(list(self.folder.iterdir()),[personal])
        job=queue.load(WORK)["jobs"][0]
        self.assertEqual(job["post"],"post-1")
        self.assertEqual(job["facebook"]["post"],"post-2")
        self.assertNotIn("media",job)
        self.assertNotIn(self.original["lines"][1]["text"],(self.folder.parent/"state.json").read_text())
        other = dict(self.original,title="New title with identical dialogue")
        with self.assertRaisesRegex(ValueError,"benzer"):
            editor.validate(other,core.profile(WORK),queue.history(WORK))
        self.assertEqual(retention.collect()["episodes"],0)
        self.assertEqual(list(self.receipts.iterdir()),[])

    def test_both_destinations_required_and_shared_audio_retained(self):
        for flag in ("scheduled","submitting","uploaded","failed","unknown","planned"):
            job=self.seed(fb=flag)
            with patch.object(audio,"retain_takes",return_value=0) as prune:
                self.assertEqual(retention.collect()["files"],0)
                prune.assert_called_once_with(core.VAR/"cache",audio.take_ids(job["script"],core.profile(WORK)))
            self.assertTrue((self.folder/"video.mp4").is_file())
        state=queue.load(WORK)
        del state["jobs"][0]["facebook"]
        queue.save(WORK,state)
        self.assertEqual(retention.collect()["episodes"],0)

    def test_legacy_youtube_job_gets_no_retroactive_facebook_requirement(self):
        self.seed()
        state=queue.load(WORK)
        del state["facebook_id"], state["jobs"][0]["facebook"]
        queue.save(WORK,state)
        self.assertEqual(retention.collect()["episodes"],1)
        queue.activate(WORK,self.env,"youtube-"+WORK,"facebook-"+WORK)
        self.assertEqual(retention.collect()["episodes"],0)

    def test_remote_delivery_reclaims_space_when_new_renders_blocked(self):
        os.environ["STUDIO_CHANNELS"]=WORK
        server.arm(self.env)
        os.environ["STUDIO_LIVE"]="true"
        job=self.seed("scheduled","scheduled")
        self.remote.posts=[dict(id=f"post-{n}",state="PUBLISHED",publishDate=job["slot"],integration=p+"-"+WORK)
                           for n,p in enumerate(("youtube","facebook"),1)]
        with patch.object(core,"require_space",side_effect=RuntimeError("Disk")):
            self.assertEqual(self.tick(),1)
        self.assertFalse(self.folder.exists())
        self.assertTrue(queue.load(WORK)["jobs"][0]["script"]["retired"])
        self.assertEqual(self.remote.creates,0)
        state=queue.load(WORK)
        queue.refresh(WORK,state,queue.api(self.env),self.env,core.now()+timedelta(days=8))
        self.assertTrue((self.folder.parent/"latest-analytics.json").exists())
        self.assertFalse(self.folder.exists())

    def test_corrupt_state_never_prunes_cache(self):
        self.seed()
        core.write(queue.home(PRAYER)/"state.json","{")
        with patch.object(audio,"retain_takes") as prune, self.assertRaises(ValueError):
            retention.collect()
        prune.assert_not_called()
        self.assertTrue((self.folder/"video.mp4").exists())

    def test_paused_channel_checks_the_same_failed_post_without_reposting(self):
        job=self.seed(fb="failed")
        queue.pause(WORK)
        self.remote.posts=[dict(id="post-2",state="PUBLISHED",publishDate=job["slot"],
                                integration="facebook-"+WORK)]
        self.assertEqual(queue.run(self.env,[WORK]),{})
        self.assertEqual(self.remote.creates,0)
        self.assertEqual(retention.collect()["episodes"],1)
        self.assertFalse(self.folder.exists())

    def test_long_outage_does_not_build_unbounded_new_files(self):
        self.seed(fb="failed")
        state=queue.load(WORK)
        state["jobs"]=[dict(state["jobs"][0],number=i) for i in range(1,8)]
        queue.save(WORK,state)
        with patch.object(editor,"produce") as create, self.assertRaisesRegex(RuntimeError,"Yedi"):
            queue.fill(WORK,self.env)
        create.assert_not_called()
        self.assertEqual(self.remote.uploads,0)
        self.assertTrue((self.folder/"video.mp4").exists())

    @skipUnless(os.name=="posix","Unix directory safety")
    def test_linked_directory_and_linked_file_never_followed(self):
        self.seed()
        other = self.root/"unrelated"
        self.folder.rename(other)
        self.folder.symlink_to(other,target_is_directory=True)
        with self.assertRaises(RuntimeError):
            retention.collect()
        self.assertTrue((other/"video.mp4").is_file())
        self.folder.unlink()
        self.folder.mkdir()
        (self.folder/"video.mp4").symlink_to(other/"video.mp4")
        self.assertEqual(retention.collect()["files"],0)
        self.assertTrue((other/"video.mp4").is_file())

    @skipUnless(os.name=="posix","Linux-only Postiz service")
    def test_full_stack_receipt_protects_other_files_until_24_hours(self):
        from engine import postiz_gc
        os.environ.update(STUDIO_POSTIZ_GC="true",STUDIO_INTERNAL_POSTIZ="1")
        self.seed(fb="scheduled")
        self.assertIsNone(retention.owned_upload(self.env,self.folder/"video.mp4"))
        self.env["POSTIZ_BASE_URL"]=retention.INTERNAL
        state=queue.load(WORK)
        state["endpoint"]=retention.INTERNAL
        job=state["jobs"][0]
        from engine import video
        video_path=self.folder/"video.mp4"
        core.write(self.folder/"qa.json", {"sha256":video.digest(video_path)})
        job["owned_upload"]=retention.owned_upload(self.env,video_path)
        uploads=self.root/"uploads"
        remote=uploads/"2026/04/12"/("d"*33+".mp4")
        core.write(remote,video_path.read_text())
        core.write(remote.parent/"other.mp4","mine")
        job["media"]["path"]="/uploads/"+remote.relative_to(uploads).as_posix()
        queue.save(WORK,state)
        self.assertEqual(retention.collect()["episodes"],0)
        self.assertEqual(list(self.receipts.iterdir()),[])
        job["facebook"]["state"]="published"
        queue.save(WORK,state)
        self.assertEqual(retention.collect()["episodes"],1)
        self.assertFalse(video_path.exists())
        self.assertEqual(postiz_gc.collect(self.receipts,uploads,"",core.now())["pending"],1)
        after=core.now()+timedelta(hours=25)
        self.assertEqual(postiz_gc.collect(self.receipts,uploads,"",after)["deleted"],1)
        self.assertFalse(remote.exists())
        self.assertTrue((remote.parent/"other.mp4").exists())
        self.assertEqual(list(self.receipts.iterdir()),[])
