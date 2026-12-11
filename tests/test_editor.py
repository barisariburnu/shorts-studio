"""Exercise the prepared catalog, post-catalog editorial gate and safe local previews."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from engine import core,editor,video


class Catalog(unittest.TestCase):
    def setUp(self):
        self.slug="the-second-reply"
        self.cfg=core.profile(self.slug)
        self.first=core.read(core.CHANNELS/self.slug/"episodes/0001.json")

    def test_catalog(self):
        data=core.CHANNELS/self.slug
        topics=core.read(data/"topics.json")
        self.assertEqual(len(topics),30)
        history=[]
        for n,seed in enumerate(topics,1):
            with patch.object(editor,"ask",side_effect=AssertionError("Prepared script used Codex")):
                s=editor.produce(self.slug,n,self.cfg,history)
            self.assertEqual(s["title"],seed["title"])
            self.assertEqual(s["series"],seed["series"])
            history.append(s)

    def test_no_repeated_episode_or_wrong_roles(self):
        s=copy.deepcopy(self.first)
        s["title"]="Changed title, identical content"
        with self.assertRaises(ValueError):
            editor.validate(s,self.cfg,[self.first])
        s["lines"][2]["who"]="N"
        with self.assertRaises(ValueError):
            editor.validate(s,self.cfg)

    def test_post_catalog_needs_editorial_gate(self):
        with patch.object(editor,"ask",side_effect=[self.first,{"approve":False,"reason":"rewrite"},
                                                self.first,{"approve":True,"reason":"ok"}]) as ask:
            self.assertEqual(editor.produce(self.slug,31,self.cfg,[]),self.first)
        self.assertEqual(ask.call_count,4)
        with patch.object(editor,"ask",return_value=self.first) as ask:
            with self.assertRaises(RuntimeError):
                editor.produce(self.slug,31,self.cfg,[self.first])
            self.assertEqual(ask.call_count,3)

    def test_secrets_not_passed_to_codex(self):
        with patch.dict(os.environ,dict(OPENAI_API_KEY="dummy",POSTIZ_API_KEY="dummy",
                                        ELEVENLABS_API_KEY="dummy",CODEX_API_KEY="dummy")):
            self.assertNotIn("dummy",core.isolated_env().values())

    def test_generated_output_is_isolated(self):
        def run(args,**kw):
            self.assertEqual(args[args.index("--model")+1],"gpt-6.2-sol")
            self.assertIn('model_reasoning_effort="high"',args)
            self.assertIn("features.shell_tool=false",args)
            self.assertIn("read-only",args)
            self.assertIn("--ephemeral",args)
            self.assertIn("--output-schema",args)
            self.assertEqual(kw["input"],b"write")
            folder=Path(kw["cwd"])
            self.assertNotEqual(folder,core.ROOT)
            core.write(folder/"out.json",self.first)
            return type("Result",(),{"returncode":0})()
        with patch.object(core,"codex",return_value="dummy"),patch("subprocess.run",side_effect=run):
            self.assertEqual(editor.ask("write",editor.contract("Manager")),self.first)

    def test_free_preview_never_passes_as_production(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            core.write(folder/"qa.json",{"mode":"preview-flite","live":False})
            with self.assertRaises(RuntimeError):
                video.validated_video(folder,self.first)
            with self.assertRaises(ValueError):
                video.render(self.cfg,1,self.first,folder,{},live=True,quick=True)

    def test_invalid_channel_names(self):
        for name in ("..","A/../B","/absolute","aux","con","one\\two"):
            with self.assertRaises(ValueError):
                core.slug_id(name)

    def test_no_secret_in_notes(self):
        note=core.safe_error(RuntimeError("abcd and wxyz"),{"POSTIZ_API_KEY":"abcd","ELEVENLABS_API_KEY":"wxyz"})
        self.assertNotIn("abcd",note)
        self.assertNotIn("wxyz",note)

    def test_single_writer_releases_after_crash(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core,"VAR",Path(tmp)):
            with self.assertRaisesRegex(RuntimeError,"crash"):
                with core.single_writer():
                    with self.assertRaisesRegex(RuntimeError,"zaten"):
                        with core.single_writer():
                            self.fail("Two writers")
                    raise RuntimeError("crash")
            with core.single_writer():
                pass
