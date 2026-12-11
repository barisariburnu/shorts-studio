"""Convert two JSON queues and an offline SQLite snapshot to a publication denylist."""
import json
import sqlite3
from datetime import date, time
from pathlib import Path
from . import core

AH="ayetlerden-hikayeler"
RR="returnreplay"
MA="matchday-arcade"


def read_source(root):
    """Read only stable snapshots, never media, accounts, cookies or credentials."""
    source=Path(root).resolve()/"channels"
    data={slug:{"ids":[],"taken":[],"count":0} for slug in (AH,RR,MA)}
    for slug in (AH,RR):
        ay=slug==AH
        src=source/slug/("yayin-kuyrugu.json" if ay else "queue.json")
        rows=core.read(src)["episodes" if ay else "items"]
        if not rows:
            raise ValueError("Geçmiş boş.")
        for row in rows:
            key=row["id"] if ay else "-".join(sorted(a.strip().upper() for a in row["assets"]))
            if not key:
                raise ValueError("Geçmiş kaydının kimliği eksik.")
            data[slug]["ids"].append(key)
            day=row.get("date" if ay else "publish_date")
            if day:
                for slot in ([row.get("publicationTime"),row.get("makeupPublicationTime")] if ay else [row.get("publish_time") or "12:00"]):
                    if slot:
                        data[slug]["taken"].append(date.fromisoformat(day).isoformat()+"T"+time.fromisoformat(slot).strftime("%H:%M"))
        data[slug]["count"]=len(rows)
    path=source/MA/"tools/automation/data/production.sqlite3"
    for ext in ("-wal","-journal"):
        side=Path(str(path)+ext)
        if side.exists() and side.stat().st_size:
            raise ValueError("Etkin SQLite günlüğü var. Tutarlı anlık görüntü gerekli.")
    before=path.stat()
    db=sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:
            raise ValueError("Veritabanı bozuk.")
        ids={str(x[0]) for x in db.execute("SELECT key FROM match UNION SELECT fixture FROM daily_selection UNION SELECT fixture FROM daily_publication")}
        if not ids or not all(ids):
            raise ValueError("Maç geçmişi boş.")
        data[MA].update(count=db.execute("SELECT count(*) FROM match").fetchone()[0],ids=sorted(ids))
        data[MA]["taken"]=[str(x[0]) for x in db.execute("SELECT DISTINCT day FROM daily_selection ORDER BY day")]
    finally:
        db.close()
    if path.stat().st_mtime_ns!=before.st_mtime_ns or path.stat().st_size!=before.st_size:
        raise ValueError("Taşıma sırasında veri değişti.")
    return data


def snapshot(slug):
    """Merge immutable initial safeguards with subsequent cutover imports."""
    seed=core.read(core.CHANNELS/slug/"history.json",{"ids":[],"taken":[],"count":0})
    more=core.read(core.VAR/"cutover.json",{}).get(slug,{})
    return merged(seed,more)


def merged(a,b):
    out={k:sorted(set(a.get(k,[])) | set(b.get(k,[]))) for k in ("ids","taken")}
    out["count"]=max(a.get("count",0),b.get("count",0))
    return out


def ingest(path):
    """No import may release a slot, change a job, or authorize a submission."""
    staged=Path(path)/"cutover.json" if path else None
    if staged and staged.is_file():
        data=core.read(staged)
        if set(data)!={AH,RR,MA}:
            raise ValueError("Geçiş dosyası eksik.")
        for row in data.values():
            if (set(row)!={"ids","taken","count"} or type(row["count"]) is not int
                    or not 0<row["count"]<1000000 or not isinstance(row["ids"],list) or not row["ids"]
                    or not isinstance(row["taken"],list)
                    or not all(isinstance(v,str) and len(v)<256 for v in row["ids"]+row["taken"])):
                raise ValueError("Geçiş kaydı doğrulanamadı.")
    else:
        data=read_source(path)
    with core.single_writer():
        combined={key:merged(snapshot(key),row) for key,row in data.items()}
        core.write(core.VAR/"cutover.json",combined)
    return {s:len(v["ids"]) for s,v in combined.items()}


if __name__=="__main__":
    import os,sys
    if os.getenv("STUDIO_LIVE","false")!="false":
        raise SystemExit("Taşımada STUDIO_LIVE=false kullan.")
    if "--stdin" in sys.argv:
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            seed=json.loads(sys.stdin.buffer.read(8*1024*1024).decode("utf-8-sig"))
            core.write(Path(d)/"cutover.json",seed)
            print("Tekrar gönderime kapalı kimlikler",ingest(d))
    else:
        print("Tekrar gönderime kapalı kimlikler",ingest("/migration"))

