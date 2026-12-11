"""Compare publication windows using only seven-day provider observations."""
from collections import defaultdict
from datetime import datetime,timedelta,date
from statistics import median
import math

from . import core,queue

LABELS={"views":"views","video views":"views","plays":"plays","engaged views":"engaged",
        "likes":"likes","comments":"comments","shares":"shares","reactions":"reactions"}


LABELS.update({"estimated minutes watched":"watch_minutes","estimatedminuteswatched":"watch_minutes",
               "watch time (minutes)":"watch_minutes","minutes watched":"watch_minutes",
               "watch time (hours)":"watch_hours","watch time (seconds)":"watch_seconds",
               "video plays":"plays","total plays":"plays","engagedviews":"engaged",
               "total views":"views","media views":"views","reel plays":"plays",
               "post_video_view_time":"watch_ms","fb_reels_total_plays":"plays"})


def _finite(raw):
    if isinstance(raw,bool):
        raise ValueError
    value=float(raw)
    if not math.isfinite(value) or value<0:
        raise ValueError
    return value


def parse_metrics(payload):
    """Accept explicit totals or unique, additive, date-labelled daily points."""
    data=payload.get("data") if isinstance(payload,dict) else payload
    metrics={}
    for item in data if isinstance(data,list) else []:
        if not isinstance(item,dict) or item.get("average"):
            continue
        name=LABELS.get(str(item.get("label","")).strip().casefold())
        values=item.get("data")
        if not name:
            continue
        try:
            if item.get("total") is not None:
                total=_finite(item["total"])
            elif not isinstance(values,list) or not values:
                continue
            elif len(values)==1:
                total=_finite(values[0]["total"])
            else:
                days=[date.fromisoformat(row["date"]) for row in values]
                if len(set(days))!=len(days) or max(days)-min(days)>=timedelta(days=7):
                    continue
                total=_finite(sum(_finite(row["total"]) for row in values))
            if name in {"watch_hours","watch_seconds","watch_ms"}:
                total=_finite(total*{"watch_hours":60,"watch_seconds":1/60,"watch_ms":1/60000}[name])
                name="watch_minutes"
            metrics.setdefault(name,total)
        except (TypeError,ValueError,KeyError,OverflowError):
            continue
    return metrics


def record(slug,job,platform,entry,payload):
    """Exclude late readings and unknown series instead of inventing zeros."""
    age=core.now()-queue.when(entry)
    if not timedelta(days=7)<=age<timedelta(days=8):
        return
    metrics=parse_metrics(payload)
    path=queue.home(slug)/"measurements.json"
    cutoff=core.now()-timedelta(days=35)
    data=[row for row in core.read(path,[]) if datetime.fromisoformat(row["utc"])>=cutoff
          and (row["number"],row["platform"])!=(job["number"],platform)]
    if metrics:
        data.append(dict(number=job["number"],platform=platform,utc=entry["slot"],metrics=metrics))
    core.write(path,data)
    return bool(metrics)


def sample_published(slug,state,client,now,env=None):
    """Collect at most one seven-day measurement per platform and tick."""
    from .postiz import PostizError
    for name,route in state["routes"].items():
        if route not in ("postiz","meta") or (route=="meta" and not env):
            continue
        for job in state["jobs"]:
            row=queue.track(job,name)
            if (not row or row.get("state")!="published" or not row.get("post")
                    or not row.get("url") or row.get("metrics_done")
                    or not timedelta(days=7)<=now-queue.when(row)<timedelta(days=8)
                    or now<datetime.fromisoformat(row.get("metrics_after",row["slot"]))):
                continue
            try:
                if route=="meta":
                    from .direct import insights
                    payload=insights(env,row["post"])
                else:
                    payload=client.analytics(row["post"],days=7)
                if record(slug,job,name,row,payload):
                    row["metrics_done"]=True
            except (PostizError,ValueError,TypeError,OSError):
                pass
            if not row.get("metrics_done"):
                row["metrics_after"]=(now+timedelta(hours=6)).isoformat()
            break


def day_totals(slug,rows,clock):
    """Compare only complete local days with every published episode measured."""
    tz=core.zone(core.profile(slug))
    dates=defaultdict(list)
    measurements={(r["platform"],r["number"]):r for r in rows}
    for job in queue.load(slug)["jobs"]:
        for p in ("youtube","facebook","instagram"):
            entry=queue.track(job,p)
            if not entry or entry["state"]=="missed":
                continue
            moment=queue.when(entry)
            date=moment.astimezone(tz).date()
            age=clock.astimezone(tz).date()-date
            if not 8<=age.days<=35:
                continue
            row=measurements.get((p,job["number"]))
            if (entry["state"]!="published" or not row or row["utc"]!=entry["slot"]
                    or clock-moment>=timedelta(days=35)):
                dates[p,date].append({})
            else:
                dates[p,date].append(row["metrics"])
    totals=defaultdict(list)
    for (platform,date),group in dates.items():
        if len(group) not in (1,2,3):
            continue
        for metric in set.intersection(*(set(x) for x in group)):
            totals[platform,len(group),metric].append(sum(x[metric] for x in group))
    return totals


def report():
    """Display medians separately by platform, local time and metric."""
    bins=defaultdict(list)
    daily={}
    for slug in core.slugs():
        cfg=core.profile(slug)
        rows=core.read(queue.home(slug)/"measurements.json",[])
        for key,totals in day_totals(slug,rows,core.now()).items():
            daily[slug,*key]=totals
        for row in rows:
            moment=datetime.fromisoformat(row["utc"])
            age=core.now()-moment
            if not timedelta(days=7)<=age<timedelta(days=35):
                continue
            label=moment.astimezone(core.zone(cfg)).strftime("%H:%M")
            for name,value in row["metrics"].items():
                bins[(slug,row["platform"],label,name)].append(value)
    if not bins and not daily:
        print("Yedi günlük karşılaştırmaya uygun ölçüm yok.")
    for (slug,platform,n,metric),values in sorted(daily.items()):
        print(slug,platform,n,"videolu gün",metric,"toplam medyanı",median(values),
              "video başına",median(values)/n,"gün sayısı",len(values))
    for key,values in sorted(bins.items()):
        print(*key,"medyan",median(values),"video",len(values))

