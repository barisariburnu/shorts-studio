"""Estimate active viewing hours from adjacent cumulative counts, without storing raw payloads."""
from collections import defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
import math
from statistics import median

from . import core, queue

COUNTERS = ("views", "plays", "engaged")
WINDOW = timedelta(days=28)


def _latest(state, platform, now):
    """Pick one confirmed per-platform publication, independent of queue order."""
    recent = []
    for job in state.get("jobs", []):
        entry = queue.track(job, platform)
        if entry and entry.get("state") == "published" and entry.get("post"):
            when = queue.when(entry)
            if now - timedelta(hours=48) < when <= now:
                recent.append(entry)
    return max(recent, key=queue.when, default=None)


def _lookup(client, env, route, platform, post):
    """Keep only a usable count, never minutes, reactions, provider IDs or credentials."""
    from .performance import parse_metrics
    if route == "postiz":
        payload = client.analytics(post, days=7)
    elif route == "meta" and platform == "facebook":
        from .direct import insights
        payload = insights(env, post)
    else:
        return None
    metrics = parse_metrics(payload)
    for key in COUNTERS:
        value = metrics.get(key)
        if type(value) in (float, int) and math.isfinite(value) and value >= 0:
            return key, value
    return None


def sample(slug, state, client, env, now):
    """Reserve the UTC hour before I/O under the scheduler's single-writer lock."""
    if (not state.get("enabled", True) or now.tzinfo is None or
            (state.get("endpoint") and state["endpoint"] != env.get("POSTIZ_BASE_URL", "").rstrip("/"))):
        return
    try:
        path = queue.home(slug) / "hourly.json"
        data = core.read(path, {})
        now = now.astimezone(core.UTC)
        hour = now.replace(minute=0, second=0, microsecond=0).isoformat()
        targets = dict(queue.destinations(state))
    except (KeyError, TypeError, ValueError, OSError):
        return
    for platform, target in targets.items():
        if not target or platform not in ("youtube", "facebook", "instagram"):
            continue
        try:
            group = data.setdefault(platform, {"samples": []})
            if group.get("attempt", "") >= hour:
                continue
            rows = group["samples"]
            old_length = len(rows)
            while rows and datetime.fromisoformat(rows[0]["utc"]) < now - WINDOW:
                rows.pop(0)
            entry = _latest(state, platform, now)
            if not entry:
                if len(rows) != old_length:
                    core.write(path, data)
                continue
            group["attempt"] = hour
            core.write(path, data)
            route = state.get("routes", {}).get(platform, "postiz")
            result = _lookup(client, env, route, platform, entry["post"])
            if result:
                key, count = result
                identity = f'{route}/{target}/{entry["post"]}'
                rows.append(dict(utc=now.isoformat(), ref=sha256(identity.encode()).hexdigest()[:24],
                                 metric=key, total=count))
                core.write(path, data)
        except Exception:
            # A missing observation breaks the series. Never retry this hour or block a delivery.
            continue


def _changes(rows, now):
    """Require two successive positive hour changes to reject isolated daily refreshes."""
    previous = pending = None
    confirmed = False
    for row in rows:
        stamp = datetime.fromisoformat(row["utc"])
        if not now - WINDOW <= stamp <= now:
            continue
        if previous:
            prior, old = previous
            elapsed = (stamp - prior).total_seconds()
            change = row["total"] - old["total"]
            adjacent = int(stamp.timestamp() // 3600) - int(prior.timestamp() // 3600) == 1
            if (adjacent and 3000 <= elapsed <= 4200 and change > 0
                    and row["ref"] == old["ref"] and row["metric"] == old["metric"]):
                current = (row["metric"], prior + (stamp - prior) / 2, change * 3600 / elapsed)
                if pending:
                    if not confirmed:
                        yield pending
                    yield current
                    confirmed = True
                pending = current
            else:
                pending, confirmed = None, False
        previous = stamp, row


def profile(slug, now):
    """Return one median rate per local hour, with each calendar day weighted once."""
    output = {}
    try:
        data = core.read(queue.home(slug) / "hourly.json", {})
        zone = core.zone(core.profile(slug))
        now = now.astimezone(core.UTC)
        for platform, group in data.items():
            buckets = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
            for metric, stamp, rate in _changes(group["samples"], now):
                local = stamp.astimezone(zone)
                buckets[metric][str(local.hour)][local.date()].append(rate)
            if not buckets:
                continue
            # Never mix different kinds of counters, even across publication days.
            metric = max(COUNTERS, key=lambda key: sum(map(len, buckets.get(key, {}).values())))
            output[platform] = {
                hour: {"days": len(days), "median": median(median(v) for v in days.values())}
                for hour, days in buckets[metric].items()
            }
    except (ValueError, OSError, KeyError, TypeError, AttributeError, OverflowError):
        return {}
    return output
