"""Durable per-channel queues. A lost HTTP response never causes a blind re-post."""
from datetime import datetime, timedelta
from . import core, editor, video
from .metadata import description as search_description
from .postiz import Postiz, PostizError, Rejected

PENDING = {"planned","rendered","uploaded","submitting"}
LOAD_AHEAD = timedelta(hours=1)


def home(slug):
    return core.VAR/"channels"/core.slug_id(slug)


def load(slug):
    return core.read(home(slug)/"state.json", {"enabled":False,"jobs":[]})


def save(slug, state):
    core.write(home(slug)/"state.json",state)


def api(env):
    return Postiz(env["POSTIZ_BASE_URL"],env["POSTIZ_API_KEY"])


def activate(slug, env, target=None, facebook_id=None):
    """Bind one active YouTube integration. Never silently repoint an existing channel."""
    cfg = core.profile(slug)
    if cfg.get("routes"):
        raise ValueError("Çoklu hesap bağlantısı için engine.server arm kullan.")
    core.limit(env)
    state = load(slug)
    client = api(env)
    target = target or state.get("integration")
    if not target:
        candidates = [i for i in client.integrations() if i["provider"]=="youtube" and
                      not i["disabled"] and str(i["name"]).strip().casefold()==cfg["name"].strip().casefold()]
        if len(candidates)!=1:
            raise ValueError("Tek ve kesin kanal eşleşmesi yok. 'accounts' ile kontrol et ve --id kullan.")
        target = candidates[0]["id"]
    current = client.require_youtube(target)
    if state.get("integration",target)!=target:
        raise ValueError("Kanal önceden başka bir YouTube hesabına bağlanmış.")
    page=facebook_id or state.get("facebook_id")
    if cfg.get("schedule",{}).get("synchronized") and not page:
        raise ValueError("Bu takvim için etkin bir Facebook Sayfası gerekli.")
    if page:
        if page==target or state.get("facebook_id",page)!=page:
            raise ValueError("Facebook sayfası önceden başka bir hesaba bağlı.")
        if cfg["visibility"]!="public":
            raise ValueError("Facebook otomasyonu yalnızca herkese açık profillerle kullanılabilir.")
        client.require_facebook(page)
    for file in (core.VAR/"channels").glob("*/state.json"):
        if file.parent.name==slug:
            continue
        other=core.read(file)
        if other.get("integration")==target or (page and other.get("facebook_id")==page):
            raise ValueError("Bu hesap başka bir kanala bağlı.")
    if page:
        if not state.get("facebook_id"):
            for job in state["jobs"]:
                if "facebook" not in job:
                    job["youtube_only"] = True
        state["facebook_id"]=page
    state.update(integration=target,account=current["name"],enabled=True,error=None,
                 approved_visibility=cfg["visibility"],endpoint=env["POSTIZ_BASE_URL"].rstrip("/"))
    save(slug,state)
    return current["name"]


def pause(slug):
    core.profile(slug)
    data = load(slug)
    data["enabled"] = False
    save(slug,data)


def when(job):
    return datetime.fromisoformat(job["slot"])


def slot(cfg, jobs, clock):
    """Skip missed days and nonexistent spring-forward times. Choose the first fold once."""
    tz = core.zone(cfg)
    stamp = clock + LOAD_AHEAD
    day = stamp.astimezone(tz).date()
    if jobs:
        last = max(when(j) for j in jobs)
        day = max(day,last.astimezone(tz).date()+timedelta(days=1))
    hour,minute = map(int,cfg["time"].split(":"))
    for _ in range(8):
        wall = datetime(day.year,day.month,day.day,hour,minute,tzinfo=tz,fold=0)
        event = wall.astimezone(core.UTC)
        if event >= stamp and event.astimezone(tz).replace(tzinfo=None)==wall.replace(tzinfo=None):
            return event.isoformat()
        day += timedelta(days=1)
    raise RuntimeError("Gelecek yayın saati hesaplanamadı.")


def history(slug):
    """Do not repeat published or queued dialogue, even from a sister channel."""
    data = []
    for candidate in core.slugs():
        if slug==candidate:
            continue
        try:
            data.extend(j["script"] for j in load(candidate)["jobs"] if "item_id" not in j)
        except (OSError,ValueError,KeyError):
            continue
    return data + [j["script"] for j in load(slug)["jobs"]]


def destinations(state):
    """Use stable account IDs, never a fuzzy channel-name match."""
    if "targets" in state:
        yield from state["targets"].items()
        return
    yield "youtube",state["integration"]
    if state.get("facebook_id"):
        yield "facebook",state["facebook_id"]


def track(job,platform):
    """Keep the original YouTube shape for v1 state files."""
    return job if platform=="youtube" else job.get(platform)


def new_slots(cfg,jobs,state,now):
    """Keep new cross-posts on a common New York calendar date."""
    if not state.get("facebook_id"):
        return {"slot":slot(cfg,jobs,now)}
    if cfg.get("schedule"):
        from .calendar import paired
        return paired(cfg,jobs,now,LOAD_AHEAD)
    yt=slot(cfg,jobs,now)
    fb_cfg=dict(cfg,time=cfg.get("facebook_time","09:00"))
    fb=slot(fb_cfg,[j["facebook"] for j in jobs if j.get("facebook")],now)
    tz=core.zone(cfg)
    for _ in range(4):
        days=[datetime.fromisoformat(t).astimezone(tz).date() for t in (yt,fb)]
        if days[0]==days[1]:
            return {"slot":yt,"facebook":{"slot":fb,"state":"uploaded"}}
        midnight=datetime.combine(max(days),datetime.min.time(),tzinfo=tz)
        yt=slot(cfg,[],midnight-LOAD_AHEAD)
        fb=slot(fb_cfg,[],midnight-LOAD_AHEAD)
    raise RuntimeError("Platform günleri eşleştirilemedi.")


def refresh(slug,state,client,env,clock):
    """Read delivery by platform. An unavailable analytics endpoint is non-fatal."""
    for platform,target in destinations(state):
        metrics_checked=False
        for job in state["jobs"]:
            entry=track(job,platform)
            if not entry:
                continue
            # A provider-side retry can later succeed under the same post ID.
            if (entry["state"] in ("scheduled","failed") and entry.get("post")
                    and when(entry)+timedelta(minutes=5)<=clock):
                if entry.get("next_check") and datetime.fromisoformat(entry["next_check"])>clock:
                    continue
                try:
                    post=client.get(entry["post"],when(entry))
                    if post["integrationId"]!=target:
                        raise PostizError("Postiz kanal kimliği değişmiş.")
                    if post["state"]=="PUBLISHED":
                        from .programs import valid_link
                        if job.get("strict") and not valid_link(platform,post.get("releaseURL")):
                            entry["warning"]="Platform bağlantısının doğrulanması bekleniyor."
                        else:
                            entry.update(state="published",url=post.get("releaseURL"),warning=None)
                    elif post["state"] in {"ERROR","FAILED","DELETED","CANCELLED","DRAFT"}:
                        entry.update(state="failed",warning=f"Postiz durumu {post['state']}. Tekrar gönderilmedi.")
                    else:
                        entry["warning"]="Postiz henüz yayını doğrulamadı."
                except PostizError as exc:
                    entry["warning"]=core.safe_error(exc,env)
                hours=24 if entry["state"]=="failed" or clock-when(entry)>timedelta(days=1) else 1
                entry["next_check"]=(clock+timedelta(hours=hours)).isoformat()
                save(slug,state)
            if (not metrics_checked and entry["state"]=="published" and not entry.get("metrics_done")
                and clock>=when(entry)+timedelta(days=7)
                and clock>=datetime.fromisoformat(entry.get("metrics_after",entry["slot"]))):
                try:
                    payload=client.analytics(entry["post"],days=7)
                    name="analytics.json" if platform=="youtube" else "facebook-analytics.json"
                    if job["script"].get("retired"):
                        core.write(home(slug)/("latest-"+name),
                                   {"number":job["number"],"post":entry["post"],"data":payload})
                    else:
                        core.write(home(slug)/f'{job["number"]:04d}'/name,payload)
                    if job.get("strict"):
                        from .performance import record
                        measured=record(slug,job,platform,entry,payload)
                        entry["metrics_done"]=bool(measured) or clock-when(entry)>=timedelta(days=8)
                        if not entry["metrics_done"]:
                            entry["metrics_after"]=(clock+timedelta(hours=6)).isoformat()
                    else:
                        entry["metrics_done"]=True
                except PostizError:
                    retry=timedelta(hours=6) if job.get("strict") else timedelta(days=1)
                    entry["metrics_after"]=(clock+retry).isoformat()
                    entry["metrics_done"]=clock-when(entry)>timedelta(days=10)
                save(slug,state)
                metrics_checked=True


def prepare(slug,cfg,state,job,client,env):
    """Render one master and persist its media ID before either destination is posted."""
    n=job["number"]
    folder=home(slug)/f"{n:04d}"
    if job["state"]=="planned":
        core.require_space()
        editor.validate(job["script"],cfg)
        video.render(cfg,n,job["script"],folder,env,live=True)
        job.update(state="rendered")
        save(slug,state)
    if job["state"]=="rendered":
        from .retention import owned_upload
        path=video.validated_video(folder,job["script"])
        ownership=owned_upload(env,path)
        job.update(media=client.upload(path),state="uploaded")
        if ownership:
            job["owned_upload"]=ownership
        save(slug,state)


def _public_description(slug,cfg,job):
    if cfg.get("routes"):
        return job["script"]["description"]
    footer=("Original prayer with a synthetic narrator." if cfg.get("format")=="prayer"
            else "Fictional dialogue. Animated with synthetic voices.")
    return (search_description(slug,cfg,job["script"])+"\n\n"+cfg["name"]
            +f" · Episode {job['number']:03d}\n"+footer)


def submit(slug,cfg,state,job,client,platform,target):
    entry=track(job,platform)
    title=job["script"]["title"]
    n=job["number"]
    if entry["state"]=="submitting":
        matches=client.find(target,when(entry),title)
        if cfg.get("schedule",{}).get("synchronized"):
            matches=[post for post in matches if datetime.fromisoformat(post["publishDate"])==when(entry)]
        if len(matches)!=1:
            raise RuntimeError(f"Bölüm {n} için {platform} planlaması belirsiz. Yeni istek gönderilmedi.")
        entry.update(post=matches[0]["id"],state="scheduled",warning=None)
        save(slug,state)
        return
    if when(entry)<core.now()+timedelta(minutes=10):
        entry.update(state="failed",warning="Yayın saati kaçtı. Geçmiş bölüm toplu gönderilmedi.")
        save(slug,state)
        return
    if client.find(target,when(entry),title):
        raise RuntimeError(f"Bölüm {n} için {platform} üzerinde aynı başlık ve saatte bir kayıt var.")
    description=_public_description(slug,cfg,job)
    entry.update(state="submitting",attempted=core.now().isoformat())
    save(slug,state)
    try:
        args=(target,job["media"],title,description,when(entry))
        if platform=="instagram":
            post=client.schedule_instagram(*args,made_with_ai=cfg["made_with_ai"])
        elif platform=="facebook":
            post=client.schedule_facebook(*args,made_with_ai=cfg["made_with_ai"])
        else:
            post=client.schedule(*args,visibility=cfg["visibility"],made_with_ai=cfg["made_with_ai"])
    except Rejected:
        entry["state"]="uploaded"
        save(slug,state)
        raise
    entry.update(post=post,state="scheduled",warning=None)
    save(slug,state)


def _submit_pair(slug,cfg,state,job,client,targets):
    """Persist a common attempt before sending one request for both targets."""
    title=job["script"]["title"]
    due=when(job)
    if due<core.now()+timedelta(minutes=10):
        raise RuntimeError("İki platform için ortak yayın saati geçti.")
    if any(client.find(target,due,title) for target in targets.values()):
        raise RuntimeError("Ortak saatte aynı başlıkla mevcut bir plan var.")
    attempted=core.now().isoformat()
    for platform in targets:
        track(job,platform).update(state="submitting",attempted=attempted)
    save(slug,state)
    try:
        posts=client.schedule_pair(targets,job["media"],title,_public_description(slug,cfg,job),due,
                                   visibility=cfg["visibility"],made_with_ai=cfg["made_with_ai"])
    except Rejected:
        for platform in targets:
            track(job,platform)["state"]="uploaded"
        save(slug,state)
        raise
    for platform,post in posts.items():
        track(job,platform).update(state="scheduled",post=post,warning=None)
    save(slug,state)


def fill(slug,env):
    state=load(slug)
    if not state["enabled"]:
        return
    state.update(last_run=core.now().isoformat(),error=None)
    try:
        from .weekly import effective
        cfg=effective(slug,core.profile(slug))
        if (cfg["visibility"]!=state["approved_visibility"] or
            state["endpoint"]!=env["POSTIZ_BASE_URL"].rstrip("/")):
            raise ValueError("Postiz adresi veya görünürlük değişti. Kanalı tekrar etkinleştir.")
        client=api(env)
        targets=dict(destinations(state))
        errors={}
        for platform,target in targets.items():
            try:
                getattr(client,"require_"+platform)(target)
            except PostizError as exc:
                errors[platform]=exc
        refresh(slug,state,client,env,core.now())
        if len(errors)==len(targets):
            raise next(iter(errors.values()))
        core.limit(env)
        jobs=state["jobs"]

        def remaining(j):
            return [track(j,p) for p in targets if track(j,p) and track(j,p)["state"] in PENDING]

        def earliest(j):
            return min(when(track(j,p)) for p in targets if track(j,p))

        def deliver(j):
            entries=[track(j,p) for p in targets if track(j,p)]
            paired=(cfg.get("schedule",{}).get("synchronized") and len(entries)==2)
            if paired and when(entries[0])!=when(entries[1]):
                raise RuntimeError("Mevcut bölümün YouTube ve Facebook saatleri farklı.")
            if paired and all(e["state"] in ("planned","rendered","uploaded") for e in entries) and errors:
                raise next(iter(errors.values()))
            prepare(slug,cfg,state,j,client,env)
            if ((paired or j is jobs[-1]) and all(e["state"]=="uploaded" for e in entries)
                    and earliest(j)<core.now()+timedelta(minutes=15)):
                j.update(new_slots(cfg,[other for other in jobs if other is not j],state,core.now()))
                save(slug,state)
                entries=[track(j,p) for p in targets if track(j,p)]
            if paired and all(e["state"]=="uploaded" for e in entries):
                _submit_pair(slug,cfg,state,j,client,targets)
                return
            for platform,target in targets.items():
                entry=track(j,platform)
                if not entry or entry["state"] not in PENDING or platform in errors:
                    continue
                try:
                    submit(slug,cfg,state,j,client,platform,target)
                except Exception as exc:
                    errors[platform]=exc
                    entry["warning"]=core.safe_error(exc,env)
                    save(slug,state)
            if len(errors)==len(targets):
                raise next(iter(errors.values()))

        for job in jobs:
            if remaining(job):
                deliver(job)
        late = core.now() - timedelta(days=1)
        unresolved = sum(any(track(j,p) and track(j,p)["state"]!="published"
                             and when(track(j,p)) < late for p in targets) for j in jobs)
        if unresolved >= 7:
            raise RuntimeError("Yedi veya daha fazla bölümün yayın onayı gecikti. Yeni üretim beklemede.")
        if errors and cfg.get("schedule",{}).get("synchronized"):
            raise next(iter(errors.values()))
        for _ in range(1 if cfg.get("schedule") else cfg["queue_depth"]):
            if sum(earliest(j)>core.now() for j in jobs)>=cfg["queue_depth"]:
                break
            core.require_space()
            n=jobs[-1]["number"]+1 if jobs else 1
            script=editor.produce(slug,n,cfg,history(slug))
            job=dict(number=n,script=script,state="planned",**new_slots(cfg,jobs,state,core.now()))
            if cfg.get("schedule"):
                job["strict"]=True
            jobs.append(job)
            save(slug,state)
            deliver(job)
        if errors:
            raise next(iter(errors.values()))
        state["last_success"]=core.now().isoformat()
    except Exception as exc:
        state["error"]=core.safe_error(exc,env)
        raise
    finally:
        save(slug,state)


def run(env, slugs=None, *, lane=None):
    """Run each active channel independently. Preserve a machine-readable heartbeat."""
    result = {}
    for slug in core.slugs() if slugs is None else slugs:
        try:
            state=load(slug)
            if state.get("routes"):
                from .programs import tick
                result[slug]=tick(slug,state,env)
                continue
            if not state["enabled"]:
                if slugs is not None and state.get("jobs") and state.get("endpoint")==env["POSTIZ_BASE_URL"].rstrip("/"):
                    refresh(slug,state,api(env),env,core.now())
                continue
            if (slugs is not None and core.profile(slug).get("schedule") and state.get("last_run")
                and core.now()-datetime.fromisoformat(state["last_run"]) < timedelta(minutes=15)):
                result[slug]=state.get("error")
                continue
            fill(slug,env)
            result[slug]=None
        except Exception as exc:
            result[slug]=core.safe_error(exc,env)
    from .worker import paths
    core.write(paths("last-run",lane), {"time":core.now().isoformat(),"channels":result})
    return result


def recover(slug,env,post_id=None,confirmed_absent=False,*,platform="youtube"):
    """Handle only an ambiguous request on the explicitly selected destination."""
    state=load(slug)
    targets=dict(destinations(state)) if state.get("integration") else {}
    if state.get("routes",{}).get(platform,"postiz")!="postiz":
        raise ValueError("Bu hesap doğrudan sağlayıcıyla doğrulanır.")
    if platform not in targets:
        raise ValueError("Platform bağlı değil.")
    affected=[j for j in state["jobs"] if (track(j,platform) or {}).get("state")=="submitting"]
    if len(affected)!=1:
        raise ValueError("Tek bir belirsiz planlama kaydı gerekli.")
    job=affected[0]
    entry=track(job,platform)
    client=api(env)
    target=targets[platform]
    if state["endpoint"]!=env["POSTIZ_BASE_URL"].rstrip("/"):
        raise ValueError("Postiz sunucusu değişti.")
    getattr(client,"require_"+platform)(target)
    if post_id:
        post=client.get(post_id,when(entry))
        tolerance=timedelta(0) if core.profile(slug).get("schedule",{}).get("synchronized") else timedelta(minutes=3)
        if (post["integrationId"]!=target or post["title"] not in (None,job["script"]["title"])
            or abs(datetime.fromisoformat(post["publishDate"])-when(entry))>tolerance):
            raise ValueError("Postiz kaydı uyuşmuyor.")
        entry.update(state="scheduled",post=post_id,warning=None)
    elif confirmed_absent and not client.find(target,when(entry),job["script"]["title"]):
        entry.update(state="uploaded",warning=None)
    else:
        raise ValueError("Postiz'deki kaydın durumu doğrulanmalı.")
    state["error"]=None
    save(slug,state)
