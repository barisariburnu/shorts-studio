"""Optional full H.264 smoke test with generated tones, no real credentials or network."""
from datetime import timedelta
import base64
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import core, audio, video, queue, retention
from engine.postiz import Postiz
from tests.test_queue import Remote


def fixture(voice, body, key):
    """Synthesize short MP3 tones and a matching provider-shaped alignment."""
    text = json.loads(body)["text"]
    seconds = max(0.7, len(text.split())*.34)
    tone = audio._ff(["-f","lavfi","-i",f"sine=frequency=330:duration={seconds}",
                      "-c:a","libmp3lame","-f","mp3","pipe:1"])
    t = [i*seconds/len(text) for i in range(len(text)+1)]
    return json.dumps(dict(audio_base64=base64.b64encode(tone).decode(),
                           alignment=dict(characters=list(text),
                                          character_start_times_seconds=t[:-1],
                                          character_end_times_seconds=t[1:]))).encode()


def main():
    core.preflight()
    slug = "the-second-reply"
    cfg = core.profile(slug)
    env = dict(POSTIZ_BASE_URL="https://invalid.invalid/public/v1",POSTIZ_API_KEY="sample",
               ELEVENLABS_API_KEY="demo",ELEVENLABS_MONTHLY_CHARS="24000")
    remote = Remote()
    remote.accounts[0]["name"]=cfg["name"]
    remote.accounts.append(dict(id="fb-a",name=cfg["name"],identifier="facebook",disabled=False))
    cfg.update(queue_depth=1)
    with (tempfile.TemporaryDirectory() as tmp, patch.object(core,"VAR",Path(tmp)),
          patch.object(core,"profile",return_value=cfg), patch.object(audio,"_request",side_effect=fixture),
          patch.object(Postiz,"_request",side_effect=remote.request)):
        queue.activate(slug,env,"yt-a","fb-a")
        queue.fill(slug,env)
        queue.fill(slug,env)
        state=queue.load(slug)
        assert len(state["jobs"])==1 and state["jobs"][0]["state"]=="scheduled"
        assert remote.creates==2 and remote.uploads==1
        assert len({p["publishDate"] for p in remote.posts})==1
        assert remote.posts[0]["value"][0]["image"]==remote.posts[1]["value"][0]["image"]
        path=video.validated_video(queue.home(slug)/"0001",state["jobs"][0]["script"])
        print("MP4 doğrulandı.",video.verify(path))
        job=state["jobs"][0]
        later=max(queue.when(job),queue.when(job["facebook"]))+timedelta(minutes=10)
        remote.posts[0].update(state="PUBLISHED",releaseURL="https://www.youtube.com/shorts/abcdefghijk")
        queue.refresh(slug,state,queue.api(env),env,later)
        assert retention.collect()["episodes"]==0 and path.exists()
        remote.posts[1].update(state="PUBLISHED",releaseURL="https://www.facebook.com/reel/12345")
        queue.refresh(slug,state,queue.api(env),env,later+timedelta(hours=2))
        stats=retention.collect()
        assert stats["episodes"]==1 and stats["takes"]>0 and not path.exists()
        assert queue.load(slug)["jobs"][0]["script"]["retired"]
        assert retention.collect()["episodes"]==0
        print("Tek yükleme, iki temsili yayın, arada dosya koruma ve son temizlik doğrulandı.",stats)


if __name__=="__main__":
    main()
