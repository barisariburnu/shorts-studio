"""Review publishing hours once per Istanbul week without mutating existing jobs or Git."""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, time
from statistics import median
from zoneinfo import ZoneInfo
import hashlib
import json
import logging

from . import core, queue, hourly

TRT = ZoneInfo("Europe/Istanbul")
MIN_DAYS = 4
LIFT = 1.20
STEP = 30
MAX_DRIFT = 120
METRICS = ("watch_minutes","engaged","views","plays")
LOG = logging.getLogger("shorts")


def cycle(now):
    """Identify the last Monday 04:15 in Istanbul, catching up only the latest review."""
    local = now.astimezone(TRT)
    monday = local.date() - timedelta(days=local.weekday())
    if local < datetime.combine(monday,time(4,15),TRT):
        monday -= timedelta(weeks=1)
    return monday.isoformat()


def minute(value):
    hhmm = time.fromisoformat(value)
    if hhmm.tzinfo or hhmm.second or hhmm.microsecond:
        raise ValueError("Yerel saat bekleniyor.")
    return hhmm.hour * 60 + hhmm.minute


def clock(value):
    if not 0 <= value < 1440:
        raise ValueError("Gün sınırı aşıldı.")
    return f"{value//60:02d}:{value%60:02d}"


def _base(cfg):
    if cfg.get("schedule"):
        if cfg["schedule"].get("synchronized"):
            return {"shared":[x["youtube"] for x in cfg["schedule"]["slots"]]}
        return {p:[x[p] for x in cfg["schedule"]["slots"]] for p in ("youtube","facebook")}
    if cfg["format"]=="matchday":
        return {}
    return {"shared":[x["publish"] for x in cfg["windows"]]}


def _signature(cfg):
    fields = {k:cfg.get(k) for k in ("timezone","schedule","windows","routes","daily_max","format")}
    return hashlib.sha256(json.dumps(fields,sort_keys=True).encode()).hexdigest()


def _table(slug, cfg, now):
    """Use one daily value per platform, local slot and metric. Never pool raw platforms."""
    tz = core.zone(cfg)
    buckets = defaultdict(lambda:defaultdict(lambda:defaultdict(dict)))
    for row in core.read(queue.home(slug)/"measurements.json",[]):
        stamp = datetime.fromisoformat(row["utc"])
        if not timedelta(days=7) <= now-stamp < timedelta(days=35):
            continue
        local = stamp.astimezone(tz)
        for metric in METRICS:
            value=row["metrics"].get(metric)
            if type(value) in (float,int) and 0<=value<1e15:
                buckets[row["platform"]][metric][local.strftime("%H:%M")][local.date()]=value
    return {p:{m:{at:dict(days=len(days),median=median(days.values()))
                 for at,days in slots.items()} for m,slots in metrics.items()}
            for p,metrics in buckets.items()}


def _best(values, current, lo, hi):
    """Compare the same measurement at two times with adequate independent dates."""
    viable = {at:row for at,row in values.items()
              if lo<=minute(at)<=hi and row["days"]>=MIN_DAYS and row["median"]>=0}
    if len(viable)<2:
        return None
    nearest=min(viable,key=lambda at:(abs(minute(at)-current),minute(at)//60!=current//60))
    if abs(minute(nearest)-current)>30:
        return None
    best=max(viable,key=lambda at:(viable[at]["median"],-abs(minute(at)-current)))
    base=viable[nearest]["median"]
    if best==nearest or viable[best]["median"]<max(1,base*LIFT):
        return 0
    return 1 if minute(best)>current else -1


def _direction(platform, current, anchor, views, results):
    """Prefer mature watch-time evidence; use sustained count changes as a secondary signal."""
    lo,hi=anchor-MAX_DRIFT,anchor+MAX_DRIFT
    for metric in METRICS:
        value=_best(results.get(platform,{}).get(metric,{}),current,lo,hi)
        if value is not None:
            return value,metric
    profile={clock(int(h)*60+30):row for h,row in views.get(platform,{}).items()}
    return _best(profile,current,lo,hi),"hourly"


def _adjust(base, previous, platforms, views, results):
    proposed=[]
    notes=[]
    for target,original in zip(previous,base,strict=True):
        current=minute(target)
        anchor=minute(original)
        votes={p:_direction(p,current,anchor,views,results) for p in platforms}
        counted=[v for v,_ in votes.values() if v is not None]
        # A tie, contradictory votes or insufficient observations preserves the hour.
        direction=0
        if counted and min(counted)>=0 and sum(counted)>len(counted)/2:
            direction=1
        if counted and max(counted)<=0 and sum(counted)<-len(counted)/2:
            direction=-1
        candidate=max(anchor-MAX_DRIFT,min(anchor+MAX_DRIFT,current+direction*STEP))
        proposed.append(clock(candidate))
        notes.append(dict(before=target,votes=votes))
    if any(minute(b)-minute(a)<240 for a,b in zip(proposed,proposed[1:])):
        return previous,dict(reason="minimum_gap",slots=notes)
    return proposed,dict(reason="changed" if proposed!=previous else "hold",slots=notes)


def _apply(cfg, settings):
    """Keep production lead times, daily caps and platform pairings intact."""
    from . import calendar
    result=deepcopy(cfg)
    base=_base(cfg)
    if set(settings)!=set(base):
        raise ValueError("Takvim anahtarları değişti.")
    for key,original in base.items():
        adjusted=settings[key]
        if (len(adjusted)!=len(original) or any(abs(minute(a)-minute(b))>MAX_DRIFT
                for a,b in zip(adjusted,original))
                or any(minute(b)-minute(a)<240 for a,b in zip(adjusted,adjusted[1:]))):
            raise ValueError("Saat kaydırma sınırı aşıldı.")
        if key=="shared" and result.get("schedule"):
            for row,stamp in zip(result["schedule"]["slots"],adjusted):
                row.update(youtube=stamp,facebook=stamp)
        elif key=="shared":
            for window,stamp in zip(result["windows"],adjusted):
                lead=minute(window["publish"])-minute(window["start"])
                window.update(start=clock(minute(stamp)-lead),publish=stamp)
        else:
            for row,stamp in zip(result["schedule"]["slots"],adjusted):
                row[key]=stamp
    if result.get("schedule"):
        calendar.validate(result["schedule"])
    return result


def effective(slug,cfg):
    """Use validated persistent decisions only for newly reserved windows."""
    if cfg["format"]=="matchday":
        return cfg
    try:
        report=core.read(queue.home(slug)/"weekly.json",{})
        if report.get("signature")==_signature(cfg):
            return _apply(cfg,report["times"])
    except (ValueError,TypeError,OSError,AttributeError,KeyError):
        LOG.warning("%s haftalık kayıt okunamadı. Profil saatleri geçerli.",slug)
    return cfg


def review(slug,state,now):
    """Commit policy and audit entry together under the dedicated analysis lock."""
    cfg=core.profile(slug)
    if not state.get("enabled") or not (cfg.get("schedule") or cfg.get("windows")):
        return False
    path=queue.home(slug)/"weekly.json"
    prior=core.read(path,{})
    week=cycle(now)
    if prior.get("week","")>=week or (not prior and now.astimezone(TRT).weekday()==0 and now.astimezone(TRT).time()<time(4,15)):
        return False
    base=_base(cfg)
    old=prior.get("times",base) if prior.get("signature")==_signature(cfg) else base
    _apply(cfg,old)
    platforms=tuple(dict(queue.destinations(state)))
    signals=hourly.profile(slug,now)
    results=_table(slug,cfg,now)
    settings,notes={},{}
    for key,anchors in base.items():
        group=platforms if key=="shared" else (key,)
        settings[key],notes[key]=_adjust(anchors,old[key],group,signals,results)
    _apply(cfg,settings)
    log=prior.get("log",[])[-11:]
    log.append(dict(week=week,before=old,after=settings))
    core.write(path,dict(week=week,checked=now.isoformat(),timezone=cfg["timezone"],
                         signature=_signature(cfg),times=settings,notes=notes,
                         hourly=signals,publication=results,log=log))
    return True


def task(slugs,env,now):
    """Collect observations independently of the publishing process."""
    failures=[]
    for slug in slugs:
        try:
            state=queue.load(slug)
            if not state.get("enabled"):
                continue
            if review(slug,state,now):
                LOG.info("Haftalık saat kararı kaydedildi %s",slug)
            hourly.sample(slug,state,queue.api(env),env,core.now())
        except Exception as exc:
            failures.append(slug)
            LOG.error("Saat analizi %s %s",slug,type(exc).__name__)
    return failures


def status():
    """Print the latest review without calling a provider or changing any schedule."""
    for slug in core.slugs():
        report=core.read(queue.home(slug)/"weekly.json",{})
        cfg=core.profile(slug)
        applied=report.get("signature")==_signature(cfg)
        print(slug, cfg["timezone"], report.get("week","henüz ölçüm yok"))
        print("  Saatler",report["times"] if applied else _base(cfg))
        if applied:
            for key,detail in report.get("notes",{}).items():
                print(" ",key,detail["reason"])
            for platform,data in report.get("hourly",{}).items():
                print(" ",platform,"yeterli örnek olan saat",sum(v["days"]>=MIN_DAYS for v in data.values()))
