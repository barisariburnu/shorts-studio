"""Date-driven Turkish channels, time-sensitive sports, and price comparisons."""
from datetime import datetime, timedelta
import importlib
from urllib.parse import urlsplit,parse_qs
import re
from . import calendar,core,history,queue,retention,spool,video

LEAD=timedelta(minutes=11)
NEXT_CHECK=timedelta(minutes=10)


def _match_time(day,item,tz):
    """Check the dynamic slot independently before any job can reach a renderer."""
    stamp=item.get("publish_at","")
    if not re.fullmatch(r"(?:1[1-9]|2[0-3]):(?:00|15|30|45)",stamp):
        return None
    due=calendar.utc(day,stamp,tz)
    kickoff=datetime.fromisoformat(item["kickoff"])
    if kickoff.tzinfo and kickoff.astimezone(tz).date()==day:
        return due
    return None


def plan(slug,cfg,state,clock):
    """Reserve a daily budget across imports, retries, and all publication platforms."""
    tz=core.zone(cfg)
    day=clock.astimezone(tz).date()
    date_key=day.isoformat()
    old=history.snapshot(slug)
    jobs=state["jobs"]
    used=set(old["ids"])|{j["item_id"] for j in jobs}
    state.setdefault("windows",{})
    for k in list(state["windows"]):
        if k[:10] < date_key:
            del state["windows"][k]
    if date_key in old["taken"]:
        return
    reserved={calendar.utc(day,t[11:],tz) for t in old["taken"] if t.startswith(date_key+"T")}
    today=[j for j in jobs if queue.when(j).astimezone(tz).date()==day]
    reserved.update(queue.when(j) for j in today)
    cap=None if slug==history.MA else cfg["daily_max"]
    gap=timedelta(minutes=cfg["minimum_gap_minutes"])
    for row in cfg["windows"]:
        begin=calendar.utc(day,row["start"],tz)
        first=calendar.utc(day,row["publish"],tz)
        key=date_key+"T"+row["publish"]
        if cap is not None and len(reserved)>=cap:
            return
        if not first or not begin or clock<begin or key in state["windows"]:
            continue
        latest=calendar.utc(day,"23:45",tz) if slug==history.MA else first
        if clock+LEAD>=latest:
            state["windows"][key]="expired"
            continue
        if slug!=history.MA and any(abs(first-slot)<gap for slot in reserved):
            continue
        producer=importlib.import_module("."+cfg["format"],__package__)
        options={}
        if slug==history.RR:
            options["avoid"]={j["provider"] for j in today if j.get("provider")}
        items=producer.select(day,set(used),**options)
        count=0
        for item in items:
            if cap is not None and len(reserved)>=cap:
                break
            ident=item["id"]
            if not isinstance(ident,str) or not ident or ident in used:
                continue
            due=_match_time(day,item,tz) if slug==history.MA else first
            if not due or due<=clock+LEAD or any(abs(due-slot)<gap for slot in reserved):
                continue
            at=due.isoformat()
            n=jobs[-1]["number"]+1 if jobs else old["count"]+1
            job=dict(number=n,item_id=ident,item=item,slot=at,state="planned",policy=6,
                     destinations=list(cfg["routes"]),script=dict(title=item["title"],lines=[]))
            if slug==history.RR:
                job["provider"]=item["provider"]
            if slug==history.MA:
                job["selection"]=item.get("reason",{})
            for name in cfg["routes"]:
                if name!="youtube":
                    job[name]=dict(slot=at,state="planned")
            jobs.append(job)
            used.add(ident)
            reserved.add(due)
            count+=1
            if slug!=history.MA:
                break
        state["windows"][key]=count
        queue.save(slug,state)


def _legacy_hold(slug,cfg,state,job):
    """Do not drain an unsubmitted v4 batch on upgrade or repeat an external request."""
    old_ant=(slug==history.AH and job.get("policy")!=6 and
             job.get("item_id")=="ah-027-017-019-01")
    if (job.get("policy") in (5,6) and not old_ant) or job["state"] not in ("planned","rendered","uploaded"):
        return False
    if any(queue.track(job,p).get("post") or queue.track(job,p).get("submissionStarted")
           or queue.track(job,p)["state"] not in ("planned","rendered","uploaded") for p in state["targets"]):
        return False
    when=queue.when(job).astimezone(core.zone(cfg))
    return old_ant or slug==history.MA or when.strftime("%H:%M") not in {w["publish"] for w in cfg["windows"]}


def stage(slug,state,job,client,env):
    """Run no editor for data videos, and wait for a fully checked render."""
    work=spool.folder(slug,job["number"])
    if job["state"]=="planned":
        core.require_space()
        if slug==history.MA:
            from .matchday import prepare_crests
            prepare_crests(job["item"],work)
        output=spool.request(slug,job["number"],job["item"],env)
        if not output:
            return False
        job.update(script=dict(output["metadata"],lines=[]),item_hash=output["identity"],
                   digest=output["sha256"],state="rendered")
        if slug==history.AH:
            job["duration"]=output["duration"]
        queue.save(slug,state)
    if job["state"]=="rendered":
        # Hold a rendered evening fixture locally until the upload window.
        if slug==history.MA and queue.when(job)>core.now()+timedelta(minutes=95):
            return False
        path=work/"video.mp4"
        if slug==history.AH:
            spool.ayet_duration(job.get("duration",40))
        if path.is_symlink() or job["digest"]!=video.digest(path):
            raise RuntimeError("Üretim dosyası değişti.")
        ownership=retention.owned_upload(env,path)
        job.update(media=client.upload(path),state="uploaded")
        if ownership:
            job["owned_upload"]=ownership
        for name in state["routes"]:
            if name!="youtube":
                job[name].update(state="uploaded")
        queue.save(slug,state)
    return True


def valid_link(platform,url):
    try:
        ref=urlsplit(url or "")
        if ref.scheme!="https" or ref.username or ref.password:
            return False
        if platform=="youtube":
            from .postiz import _youtube_id
            return bool(_youtube_id(url))
        if platform=="instagram":
            return ref.hostname in ("instagram.com","www.instagram.com") and bool(
                re.fullmatch(r"/(?:[\w.]+/)?(?:reel|reels|p)/[\w-]+/?",ref.path))
        if ref.hostname=="fb.watch":
            return bool(re.fullmatch(r"/[\w-]+/?",ref.path))
        return ref.hostname in ("facebook.com","www.facebook.com","m.facebook.com") and bool(
            re.fullmatch(r"/(?:[\w.\-]+/)?(?:video|videos|posts|reel|reels)/[\w-]+/?",ref.path)
            or re.fullmatch(r"/\d+_\d+/?",ref.path)
            or (ref.path.rstrip("/")=="/watch" and parse_qs(ref.query).get("v",[""])[0].isdigit()))
    except (ValueError,TypeError):
        return False


def check(client,target,entry,platform):
    """Require both the original account and a matching provider release link."""
    result=client.get(entry["post"],queue.when(entry))
    if result["integrationId"]!=target:
        raise ValueError("Sağlayıcı hedefi eşleşmiyor.")
    url=result.get("releaseURL")
    if result["state"]=="PUBLISHED" and valid_link(platform,url):
        entry.update(state="published",url=url,warning=None)
    elif result["state"] in {"ERROR","FAILED","DELETED","CANCELLED","DRAFT"}:
        entry.update(state="failed",warning="Sağlayıcı yayını doğrulamadı. Yeniden gönderilmedi.")


def advance(slug,cfg,state,job,client,env,errors,active):
    """One failing destination may neither repeat nor block the others."""
    if job["script"].get("retired"):
        return
    def save():
        queue.save(slug,state)
    if _legacy_hold(slug,cfg,state,job):
        for p in state["targets"]:
            queue.track(job,p).update(state="missed",warning="Eski takvimdeki gönderilmemiş plan durduruldu.")
        save()
    if job["state"]=="missed" and not job.get("media") and job.get("item"):
        spool.abandon(slug,job["number"],job["item"])
        job.pop("item")
        save()
        return
    if job["state"] in ("planned","rendered"):
        if not active:
            return
        if queue.when(job)<=core.now()+LEAD:
            for p in state["targets"]:
                queue.track(job,p).update(state="missed",warning="Yayın saati geçti.")
            save()
            return
        if not stage(slug,state,job,client,env):
            return
    for platform,target in state["targets"].items():
        row=queue.track(job,platform)
        flag=row["state"]
        when=queue.when(row)
        now=core.now()
        if flag in ("published","missed") or (not active and flag=="uploaded"):
            continue
        if row.get("next_check") and now<datetime.fromisoformat(row["next_check"]):
            continue
        if flag=="uploaded" and when<=now+LEAD:
            row.update(state="missed",warning="Yayın saati geçti.")
            save()
            continue
        if flag in ("scheduled","failed") and (not row.get("post") or now<when+timedelta(minutes=3)):
            continue
        try:
            if state["routes"][platform]=="postiz":
                if flag in ("scheduled","failed"):
                    check(client,target,row,platform)
                else:
                    queue.submit(slug,cfg,state,job,client,platform,target)
            else:
                from .direct import dispatch
                work=spool.folder(slug,job["number"])
                if flag=="uploaded" and (work.joinpath("video.mp4").is_symlink() or
                        video.digest(work/"video.mp4")!=job["digest"]):
                    raise ValueError("Yayın dosyası değişti.")
                dispatch(platform,target,env,work,job,row,save)
            if row["state"]!="published":
                delay=timedelta(hours=6) if now>when+timedelta(days=1) else NEXT_CHECK
                row["next_check"]=(now+delay).isoformat()
        except Exception as exc:
            row.update(warning=core.safe_error(exc,env),next_check=(now+timedelta(minutes=4)).isoformat())
            errors.append(row["warning"])
        save()


def tick(slug,state,env):
    """Persist one day of selection and poll only due jobs."""
    from .weekly import effective
    cfg=effective(slug,core.profile(slug))
    if cfg["routes"]!=state["routes"] or state["endpoint"]!=env["POSTIZ_BASE_URL"].rstrip("/"):
        raise ValueError("Kanal hedefleri değişti.")
    active=state.get("enabled")
    if active and slug==history.AH:
        from .ayet import require_production_approval
        try:
            require_production_approval(cfg)
        except RuntimeError:
            active=False
    client=queue.api(env)
    now=core.now()
    errors=[]
    stuck=sum(1 for j in state["jobs"] if not j["script"].get("retired") and
              queue.when(j)<now-timedelta(days=1) and (j["state"]!="missed" or j.get("media")))
    if active and stuck<7:
        try:
            plan(slug,cfg,state,now)
        except Exception as exc:
            errors.append(core.safe_error(exc,env))
    elif active:
        errors.append("Yedi veya daha fazla bölümün onayı bekleniyor.")
    for job in state["jobs"]:
        if job.get("retry") and datetime.fromisoformat(job["retry"])>now:
            continue
        try:
            advance(slug,cfg,state,job,client,env,errors,active)
        except Exception as exc:
            job.update(retry=(core.now()+timedelta(minutes=4)).isoformat())
            errors.append(core.safe_error(exc,env))
    if active:
        from .performance import sample_published
        sample_published(slug,state,client,now,env)
    state.update(last_run=now.isoformat(),error=errors[0] if errors else None)
    queue.save(slug,state)
    return state["error"]

