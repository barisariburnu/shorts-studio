"""Bind a persistent Linux worker to its approved Postiz workspace exactly once."""
import argparse
import os
import sys

from . import core, editor, queue

PREFIXES = {"the-second-reply": "REPLY", "daybreak-prayer": "PRAYER",
            "ayetlerden-hikayeler":"AYET", "matchday-arcade":"MATCH", "returnreplay":"REPLAY"}


def selection():
    """Support additional versioned channel profiles without activating new ones silently."""
    names = [core.slug_id(x.strip()) for x in os.getenv("STUDIO_CHANNELS", "the-second-reply,daybreak-prayer").split(",")]
    if len(set(names)) != len(names) or not set(names).issubset(core.slugs()):
        raise ValueError("STUDIO_CHANNELS içinde bilinmeyen veya yinelenen kanal var.")
    return names


def variable(slug, platform):
    prefix = PREFIXES.get(slug, slug.replace("-", "_").upper())
    return prefix + "_" + platform.upper() + "_ID"


def requested(slug, platform):
    return os.getenv(variable(slug, platform), "").strip()


def resolve(slug, platform, rows):
    """Permit one exact label or an explicit provider integration ID."""
    expected = requested(slug, platform)
    name = core.profile(slug)["name"].casefold().strip()
    matches = [r for r in rows if (r["provider"] == platform or (platform=="instagram" and r["provider"]=="instagram-standalone")) and not r["disabled"] and r["id"]
               and (r["id"] == expected if expected else str(r["name"]).strip().casefold() == name)]
    if len(matches) != 1:
        raise ValueError(f'{slug} için tek ve etkin hedef bulunamadı. {variable(slug, platform)} değerini kontrol et.')
    return matches[0]["id"]


def _upgrade(slug, state, cfg):
    """Retire only the discontinued v4 route. Never delete or resubmit a remote post."""
    if slug != "ayetlerden-hikayeler":
        return state
    removed = "tiktok"
    if state.get("routes") == {**cfg["routes"], removed: "buffer"}:
        state["routes"].pop(removed)
        state.get("targets", {}).pop(removed, None)
        for job in state["jobs"]:
            row = job.pop(removed, {})
            if "destinations" in job:
                job["destinations"] = [p for p in job["destinations"] if p != removed]
            if row.get("state") != "published" and (row.get("post") or row.get("remoteId")
                    or row.get("submissionStarted") or row.get("state") in ("scheduled","submitting")):
                state.setdefault("external_review", []).append({
                    "number": job["number"], "slot": row.get("slot"),
                    "post": row.get("post") or row.get("remoteId")})
        state.pop("org", None)
    return state


def arm(env):
    """Validate real model entitlement and account pairs without publishing or using TTS."""
    if os.getenv("STUDIO_LIVE", "false") != "false":
        raise ValueError("İlk doğrulamada STUDIO_LIVE=false kullan.")
    core.preflight()
    slugs=selection()
    accounts=queue.api(env).integrations()
    profiles={s:core.profile(s) for s in slugs}
    bindings={}
    spoken=False
    for slug,cfg in profiles.items():
        routes=cfg.get("routes",dict(youtube="postiz",facebook="postiz"))
        pair={p:resolve(slug,p,accounts) for p,v in routes.items() if v=="postiz"}
        if cfg.get("format")=="ayet" or not cfg.get("routes"):
            core.limit(env)
            spoken=True
        if set(pair)!=set(routes):
            raise ValueError("Yayın hedefi eksik.")
        bindings[slug]=pair
    ids=[t for pair in bindings.values() for t in pair.values()]
    if len(set(ids))!=len(ids):
        raise ValueError("Aynı hesap birden fazla kez seçildi.")
    prepared={}
    for slug,pair in bindings.items():
        state=prepared[slug]=_upgrade(slug,queue.load(slug),profiles[slug])
        if state.get("integration") and dict(queue.destinations(state))!=pair:
            raise ValueError("Kayıtlı hesap değişti. Otomatik geçiş yapılmadı.")
        if state.get("endpoint") not in (None,env["POSTIZ_BASE_URL"].rstrip("/")):
            raise ValueError("Eski sağlayıcı adresi değişmiş.")
        if state.get("routes")!=profiles[slug].get("routes") and state.get("jobs"):
            raise ValueError("Bekleyen kayıtların sağlayıcısı değiştirilemez.")
    if spoken:
        result=editor.ask("Use no tools. Return a JSON object with ok set to true.",
                          editor.schema({"ok":{"type":"boolean"}}))
        if result.get("ok") is not True:
            raise RuntimeError("GPT-6.2 Sol High denetimi başarısız.")
    for slug,pair in bindings.items():
        cfg=profiles[slug]
        if cfg.get("routes"):
            state=prepared[slug]
            if state.get("external_review"):
                print("Önceki dağıtımda dışarıya iletilmiş planlar var. Eski sağlayıcının takvimini kontrol et.")
            state.update(enabled=True,targets=pair,routes=cfg["routes"],integration=pair["youtube"],
                         facebook_id=pair["facebook"],error=None,approved_visibility="public",
                         endpoint=env["POSTIZ_BASE_URL"].rstrip("/"))
            queue.save(slug,state)
        else:
            queue.activate(slug,env,pair["youtube"],pair["facebook"])
    core.write(core.VAR / "bindings.json", {"endpoint":env["POSTIZ_BASE_URL"].rstrip("/"),
                                             "channels":bindings})
    return bindings


def permitted(env):
    """A new, incomplete or repointed volume may never launch production by itself."""
    live = os.getenv("STUDIO_LIVE","false")
    if live == "false":
        return []
    if live != "true":
        raise ValueError("STUDIO_LIVE yalnızca true veya false olabilir.")
    marker = core.read(core.VAR / "bindings.json", {})
    slugs = selection()
    if (marker.get("endpoint") != env["POSTIZ_BASE_URL"].rstrip("/") or
            set(marker.get("channels", {})) != set(slugs)):
        raise RuntimeError("Sunucu eşleştirmesi yok veya değişmiş. Önce kalıcı diski ve arm kaydını kontrol et.")
    for slug in slugs:
        state = queue.load(slug)
        pair = marker["channels"][slug]
        if (not state.get("integration") or not state.get("facebook_id") or
                state.get("routes")!=core.profile(slug).get("routes") or
                state.get("endpoint")!=marker["endpoint"] or
                dict(queue.destinations(state)) != pair or
                any(requested(slug, p) not in ("", target) for p,target in pair.items())):
            raise RuntimeError(f"{slug} hesap eşleştirmesi değişmiş. Otomatik yayın durduruldu.")
    return slugs


def main():
    parser = argparse.ArgumentParser(description="Sunucu kimlik ve hedef denetimi")
    parser.add_argument("action", choices=["arm"])
    parser.parse_args()
    env = core.settings()
    try:
        with core.single_writer():
            bindings = arm(env)
        print("Bağlantılar doğrulandı. Henüz paylaşım yapılmadı.")
        for slug, pair in bindings.items():
            print(slug, *pair.keys())
        print("Hedefler doğruysa Coolify içinde STUDIO_LIVE=true ayarla ve yeniden dağıt.")
        return 0
    except Exception as exc:
        print(core.safe_error(exc, env), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
