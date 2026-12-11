"""Local command line entry point for a multi-channel Shorts studio."""
import argparse
import logging.handlers
import os
import sys
from engine import core, editor, queue, video, retention, server


def parser():
    p=argparse.ArgumentParser(description="Shorts Studio • Yerel çok kanallı üretim ve yayın")
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("weekly",help="Son haftalık değerlendirmeyi ve yeni yayın saatlerini göster")
    sub.add_parser("performance",help="Son 28 günün tamamlanmış yedi günlük ölçümleri")
    sub.add_parser("doctor",help="Bağımlılıkları ve yerel senaryoları denetle")
    sub.add_parser("status",help="Kanal durumlarını listele")
    q=sub.add_parser("run",help="Etkin kanalların canlı kuyruğunu tamamla")
    q.add_argument("--lane",choices=["data","tr","en","analysis"],help=argparse.SUPPRESS)
    sub.add_parser("cleanup",help="Yayını doğrulanmış bölümlerin çalışma dosyalarını temizle")
    sub.add_parser("accounts",help="Postiz üzerindeki yayın hesaplarını listele")
    q=sub.add_parser("pause",help="Yeni üretimi ve planlamayı durdur")
    q.add_argument("slug")
    q=sub.add_parser("recover",help="Planlama yanıtı kaybolan gönderiyi eşleştir")
    q.add_argument("slug")
    q.add_argument("--platform",choices=("youtube","facebook","instagram"),default="youtube")
    choice=q.add_mutually_exclusive_group(required=True)
    choice.add_argument("--post-id")
    choice.add_argument("--confirmed-absent",action="store_true")
    q=sub.add_parser("preview",help="Canlı ses ve yayın kullanmadan yerel video oluştur")
    q.add_argument("slug")
    q.add_argument("--number",type=int,default=1)
    q.add_argument("--quick",action="store_true")
    q.add_argument("--frames",action="store_true")
    q=sub.add_parser("add",help="Kapalı durumda bir diyalog kanalı ekle")
    q.add_argument("slug")
    q.add_argument("--name",required=True)
    q.add_argument("--brief",required=True)
    q.add_argument("--series",nargs="+",required=True)
    q.add_argument("--time",default="19:00")
    q.add_argument("--timezone",default="America/New_York")
    return p


def add(args):
    """Clone only technical settings. Never copy a channel's accounts or episodes."""
    folder=core.CHANNELS/core.slug_id(args.slug)
    if folder.exists() or queue.home(args.slug).exists():
        raise ValueError("Kanal kodu kullanımda.")
    cfg=core.profile("the-second-reply")
    cfg.pop("schedule",None)
    cfg.update(name=args.name,brief=args.brief,series=args.series,time=args.time,
               timezone=args.timezone,visibility="public",made_with_ai=True)
    core.validate_profile(cfg)
    if any(core.profile(ch)["name"].casefold()==args.name.strip().casefold() for ch in core.slugs()):
        raise ValueError("Kanal adı kullanımda.")
    (folder/"episodes").mkdir(parents=True)
    core.write(folder/"channel.json",cfg)
    core.write(folder/"topics.json",[])
    print("Yeni kanal hazır, otomatik yayın kapalı.",args.slug)


def status(env):
    for slug in core.slugs():
        try:
            data=queue.load(slug)
            live="ETKİN" if data["enabled"] else "KAPALI"
            print(f'{slug}  {live}   {len(data["jobs"])} bölüm')
            if data.get("external_review"):
                print("  Eski sağlayıcıya iletilen, dışarıdan kontrol gerektiren kayıt",len(data["external_review"]))
            for item in data["jobs"][-4:]:
                print("  ",item["number"],item["slot"],item["state"],item["script"]["title"])
                if item.get("selection"):
                    why=item["selection"]
                    print("    Toplam puan",why["score"],"takımlar",why["pair"],
                          "turnuva",why["tournament"],"tur alt sınırı",why["stage_floor"],
                          "arama",why["trend"],"ülkeler",",".join(why["markets"]) or "—")
                for p in ("facebook","instagram"):
                    if item.get(p): print("  ",p,item[p]["slot"],item[p]["state"])
            if data.get("error"):
                print("  ",data["error"])
        except Exception as exc:
            print(slug,core.safe_error(exc,env))


def doctor(env):
    core.preflight()
    print("Görüntü ve ses araçları hazır.")
    from engine import cinema
    try:
        for scene in ("ant","tree"):
            cinema.preflight(scene)
        print("Ayetlerden Hikayeler 3B motorları kurulu.")
    except RuntimeError as exc:
        print(str(exc))
    for slug,count,chars in editor.inventory():
        print(slug, count, "hazır bölüm,",chars,"İngilizce konuşma karakteri")
    for key in core.KEYS:
        print(key, "tanımlı" if env.get(key) else "eksik")
    try:
        core.codex()
        print("Codex CLI ChatGPT oturumu bulundu.")
    except RuntimeError as exc:
        print(exc, "Hazır senaryolar çevrimdışı denenebilir.")


def execute(args, env, log):
    if args.cmd=="weekly":
        from engine.weekly import status as weekly_status
        weekly_status()
    elif args.cmd=="performance":
        from engine.performance import report
        report()
    elif args.cmd=="doctor":
        doctor(env)
    elif args.cmd=="status":
        status(env)
    elif args.cmd=="accounts":
        for item in queue.api(env).integrations():
            if item["provider"] in ("youtube","facebook","instagram","instagram-standalone"):
                print(item["provider"],item["name"],item["id"],"kapalı" if item["disabled"] else "etkin")
    elif args.cmd=="add":
        add(args)
    elif args.cmd=="pause":
        queue.pause(args.slug)
        print("Yeni işler durduruldu. Postiz'e önceden iletilen planlar korunuyor.")
    elif args.cmd=="recover":
        queue.recover(args.slug,env,args.post_id,args.confirmed_absent,platform=args.platform)
    elif args.cmd=="cleanup":
        print("Temizlik",retention.collect())
    elif args.cmd=="preview":
        core.preflight()
        if args.number<1:
            raise ValueError("Bölüm numarası pozitif olmalı.")
        cfg=core.profile(args.slug)
        if cfg.get("routes"):
            raise ValueError("Bu format için ilgili çevrimdışı motor testini kullan.")
        folder=core.VAR/"preview"/args.slug/f"{args.number:04d}"
        if args.frames:
            folder=folder/"frames"
        existing=next((j["script"] for j in queue.load(args.slug)["jobs"]
                       if j["number"]==args.number),None)
        if existing and existing.get("retired"):
            raise ValueError("Yayımlanan bölümün üretim dosyaları kaldırılmış.")
        script=existing or editor.produce(args.slug,args.number,cfg,[])
        path=video.render(cfg,args.number,script,folder,{},live=False,quick=args.quick,frames=args.frames)
        print(core.read(folder/"audio.json")["mode"],path)
    elif args.cmd=="run":
        selected=server.permitted(env)
        if args.lane=="analysis":
            from engine import weekly
            return 2 if weekly.task(selected,env,core.now()) else 0
        if args.lane:
            from engine.worker import lane_for
            selected=[s for s in selected if lane_for(s)==args.lane]
        if selected == []:
            log.info("STUDIO_LIVE=false")
            return 0
        core.preflight(check_disk=False)
        if not args.lane:
            from engine import weekly
            weekly.task(selected,env,core.now())
        results=queue.run(env,selected,lane=args.lane)
        log.info("worker %s",results)
        log.info("cleanup %s",retention.collect(lane=args.lane))
        status(env)
        if any(results.values()):
            return 2 if args.lane else 1
    return 0


def main():
    if sys.version_info < (3,11):
        raise SystemExit("Python 3.11 veya üstü gerekli.")
    for stream in (sys.stdout,sys.stderr):
        if stream and hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="replace")
    args=parser().parse_args()
    core.VAR.mkdir(exist_ok=True,parents=True)
    log=logging.getLogger("shorts")
    log.setLevel(logging.INFO)
    suffix="-"+args.lane if getattr(args,"lane",None) else ""
    handler=logging.handlers.RotatingFileHandler(core.VAR/("studio"+suffix+".log"),maxBytes=2_000_000,
                                                backupCount=3,encoding="utf-8",delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    env={}
    try:
        env=core.settings()
        if args.cmd in ("status","doctor","accounts","performance","weekly"):
            return execute(args,env,log)
        with core.single_writer(getattr(args,"lane",None)):
            return execute(args,env,log)
    except Exception as exc:
        note=core.safe_error(exc,env)
        log.error("%s %s",args.cmd,note)
        print(note,file=sys.stderr)
        return 1
    finally:
        handler.close()
        log.removeHandler(handler)


if __name__=="__main__":
    raise SystemExit(main())
