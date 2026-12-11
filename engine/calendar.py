"""Map one unique episode to a pair of local calendar slots, across DST changes."""
from datetime import datetime, time, timedelta
from . import core


def validate(schedule):
    """Keep target times unique and enforce caps before rendering anything."""
    slots = schedule["slots"]
    if schedule.get("synchronized") and any(row["youtube"] != row["facebook"] for row in slots):
        raise ValueError("YouTube ve Facebook yayın saatleri aynı olmalı.")
    for p in ("youtube", "facebook"):
        cap = schedule["daily_max"][p]
        if type(cap) is not int or not 1 <= len(slots) <= cap:
            raise ValueError("Kanaldaki yayın sayısı günlük sınırı aşıyor.")
        times = [time.fromisoformat(row[p]) for row in slots]
        if sorted(set(times)) != times or any(t.tzinfo or t.second or t.microsecond for t in times):
            raise ValueError("Saatler yerel, sıralı ve benzersiz olmalı.")
        if schedule.get("synchronized") and any(
            (b.hour-a.hour)*60+b.minute-a.minute < 240 for a,b in zip(times,times[1:])
        ):
            raise ValueError("Günlük yayınlar arasında en az dört saat olmalı.")
    return schedule


def utc(day, hhmm, tz):
    """Select the first fold and skip a non-existent local minute."""
    wall = datetime.combine(day, time.fromisoformat(hhmm), tzinfo=tz)
    event = wall.astimezone(core.UTC)
    if event.astimezone(tz).replace(tzinfo=None) == wall.replace(tzinfo=None):
        return event


def paired(cfg, jobs, clock, lead):
    """Avoid backfilling, including when a previous schedule used other times."""
    plan = validate(cfg["schedule"])
    tz = core.zone(cfg)
    threshold = clock + lead
    occupied = {"youtube": [], "facebook": []}
    for job in jobs:
        for p, row in (("youtube", job), ("facebook", job.get("facebook"))):
            if row:
                occupied[p].append(datetime.fromisoformat(row["slot"]))
    last = {} if plan.get("synchronized") else {p: max(v) for p, v in occupied.items() if v}
    day = max([threshold.astimezone(tz).date()] + [t.astimezone(tz).date() for t in last.values()])
    for _ in range(8):
        for pair in plan["slots"]:
            events = {p: utc(day,pair[p],tz) for p in occupied}
            if any(t is None or t < threshold or (p in last and t <= last[p])
                   or any(abs(old-t)<timedelta(hours=4) for old in occupied[p])
                   or sum(old.astimezone(tz).date()==day for old in occupied[p]) >= plan["daily_max"][p]
                   for p,t in events.items()):
                continue
            return dict(slot=events["youtube"].isoformat(),
                        facebook=dict(slot=events["facebook"].isoformat(),state="uploaded"))
        day += timedelta(days=1)
    raise RuntimeError("İki platform için uygun tarih bulunamadı.")

