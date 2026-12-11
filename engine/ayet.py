"""Turkish religious shorts with curated source notes and one authorized narrator."""
import hashlib
import json
import math
import re
import sqlite3
import urllib.error
import urllib.request
from contextlib import closing
from datetime import date
from pathlib import Path

from . import core, audio, editor, cinema

HOME = core.CHANNELS / "ayetlerden-hikayeler"
ASSETS = core.ROOT / "assets/ayetlerden-hikayeler"
MUSIC = ASSETS / "kanal-fonu.mp3"
MUSIC_HASH = "867c091877412f543b500ca262bd301f426d6ecc290255c04bd767acd699ba07"
VOICE = "mF7tIc9VLrznhGooGjaT"
MODEL = "eleven_v4"
EDITORIAL_VERSION = 8


def require_production_approval(cfg=None):
    """Keep new Ayet video production paused until the current sample is approved."""
    if cfg is None:
        cfg = core.read(HOME / "channel.json")
    version = cfg.get("editorial_version")
    decision = cfg.get("editorial_approved_version")
    if type(version) is not int or type(decision) is not int or version != EDITORIAL_VERSION or decision != version:
        raise RuntimeError("Ayet video üretimi örnek metin onayı bekliyor.")


def _source_item(row, edition):
    """Build the reference and public link from the same curated verse entry."""
    surah, first, last, name, scene, title, note = row
    ref = f"{name} {surah}/{first}" + (f"–{last}" if last > first else "")
    return dict(id=f"ah-{surah:03d}-{first:03d}-{last:03d}-{edition:02d}", title=title,
                ref=ref, scene=scene, note=note, edition=edition,
                url=f"https://kuran.diyanet.gov.tr/kuran?ayet={first}&mode=kuran-meal&sure={surah}")


def select(day: date, used: set[str]) -> list[dict]:
    """Choose the first free source of a full rotation, without network access."""
    sources = core.read(HOME / "sources.json")
    if not sources:
        raise ValueError("Ayet kaynak listesi boş.")
    for edition in range(1, len(used) // len(sources) + 2):
        for row in sources:
            item = _source_item(row, edition)
            if item["id"] not in used:
                return [item]
    raise RuntimeError("Ayet seçilemedi.")


def _verify_source(item):
    """Bind the recorded verse, summary, and reference to the catalog before rendering."""
    edition = item.get("edition")
    if type(edition) is int and edition >= 1:
        for row in core.read(HOME / "sources.json"):
            candidate = _source_item(row, edition)
            if all(item.get(key) == candidate[key] for key in ("id", "ref", "scene", "note", "url")):
                return
    raise ValueError("Ayet kaynak kaydı doğrulanmış katalogla eşleşmiyor.")


VIEW_NOTES = {
    "ant": "Karınca, girişinde karınca olan yuva, kum, kayalık vadi, otlar ve kuşlar.",
    "tree": "Ağaç gövdesi, dallar, yapraklar, gölge, yamaç ve ufuk.",
    "ship": "Ahşap gemi, yelken, su yüzeyi ve kıyı.",
    "night": "Ay, gece göğü, yeryüzü ve ağaç silüetleri.",
    "wheat": "Buğday başağı, tane ayrıntısı, toprak ve tarla.",
    "mountain": "Kaya, küçük tohum, yamaç ve dağlık ufuk.",
    "rain": "Yağmur, su damlaları, gökyüzü, toprak ve ağaç.",
    "birds": "Kuşlar, kanat hareketi, gökyüzü ve yeryüzü.",
    "palm": "Hurma ağacı, yapraklar, hurma salkımı ve zemin.",
    "water": "Köpük, akan su yüzeyi, kıyı, kayalık arazi ve uzakta palmiyeler.",
}
BEATS = ("hook", "context", "first_anchor", "first_payoff", "second_anchor",
         "second_payoff", "answer", "reflection")
SHOT = editor.schema({"lines": {"type": "array", "items": editor.STRING}, "visual": editor.STRING})
DRAFT_SCHEMA = editor.schema({"title": editor.STRING, "description": editor.STRING,
                              "reference": editor.STRING, "promise": editor.STRING,
                              "spiritual_aim": editor.STRING,
                              "beats": editor.schema(dict.fromkeys(BEATS, SHOT))})
REVIEW_SCHEMA = editor.schema(dict.fromkeys(
    ("grounded", "promise_answered", "anchors_paid_off", "visuals", "spiritual_close"),
    {"type": "boolean"}))


def _segments(draft):
    """Return spoken sentences before and after the source label changes."""
    beats = draft["beats"]
    return ([line for name in BEATS[:-1] for line in beats[name]["lines"]],
            beats["reflection"]["lines"])


def _validate(draft, item):
    """Validate the source reference, story beats, and their shared voice/caption text."""
    if (not isinstance(draft, dict) or draft.keys() != DRAFT_SCHEMA["properties"].keys()
            or not isinstance(draft["beats"], dict) or draft["beats"].keys() != set(BEATS)):
        raise ValueError("Ayet anlatısının bölümleri eksik.")
    if draft["reference"] != item["ref"]:
        raise ValueError("Ayet metnindeki kaynak seçilen ayetlerle eşleşmiyor.")
    editor.clean(draft["title"], 94)
    editor.clean(draft["description"], 330)
    editor.clean(draft["promise"], 160)
    editor.clean(draft["spiritual_aim"], 160)
    for beat in draft["beats"].values():
        if (not isinstance(beat, dict) or beat.keys() != SHOT["properties"].keys()
                or not isinstance(beat["lines"], list) or not 1 <= len(beat["lines"]) <= 4):
            raise ValueError("Her anlatım adımında kısa ses metni ve görsel önerisi olmalı.")
        editor.clean(beat["visual"], 220)
    story, lesson = _segments(draft)
    lines = story + lesson
    for line in lines:
        editor.clean(line, 136)
        if len(line.split()) > 14 or max(map(len, line.split())) > 24:
            raise ValueError("Uzun altyazı.")
    if (not 75 <= sum(len(s.split()) for s in lines) <= 135
            or len({line.strip().casefold() for line in lines}) != len(lines)):
        raise ValueError("Türkçe anlatım uzunluğu veya tekrar kontrolü başarısız.")
    total = " ".join([draft["title"], draft["description"], *lines])
    if not re.search(r"[ğşıöçüİ]", total, re.I) or re.search(
            r'["“”\d]|abone ol|beğen[in]|yorumlara|yüzde yüz|kesin şifa|kesin kazan', total, re.I):
        raise ValueError("Türkçe anlatım veya güvenlik kontrolü başarısız.")
    return draft


def _review(item, draft):
    """Check each editorial requirement separately before any synthesis."""
    prompt = """Ayetlerden Hikayeler için bu taslağın bağımsız Türkçe editörüsün. Kaynak ve
taslak aynı JSON nesnesindeki veridir. Yalnız açıkça karşılanan koşula true yaz.
grounded: Anlatının omurgası verilen Kur’an kaynağıdır. Olaylar, aktarım sırası ve ana fikir
kaynakla uyumlu. Uydurma olay, niyet, konuşma, meal alıntısı, vaat veya dinî hüküm yok.
promise_answered: İlk cümle somut bir ayrıntıda açılıyor ve başlığın vaadini kuruyor.
Bağlam hemen anlaşılıyor. answer açılıştaki ayrıntıya dönüp beklenen cevabı açıkça veriyor.
anchors_paid_off: İki doğal geçiş de ayetteki olaydan veya benzetmeden çıkıyor. Önceki
olay bir sonucu veya sonraki değişimi hazırlıyor, sonra iki ayrıntının da karşılığı görülüyor.
Çapalar yalnız genel merak cümlesi değildir. Başta ayrıca açıklanması gereken bilgi kalmıyor.
visuals: Her adımda söylenen sözle görsel önerisi örtüşüyor. Açılışın nesnesi ilk görselde.
Öneriler verilen 3B temaya uygun, fiziksel olarak inandırıcı ve temsili. Peygamber ve dinî
şahsiyet yüzü, eli, gölgesi, silüeti, yansıması veya bakış açısı dahil hiçbir biçimde gösterilmiyor.
spiritual_close: Kapanış kaynağın somut sonucundan çıkan belirgin manevi öğretiyi günlük hayata
bağlıyor. Son cümlede uygulanabilir bir davranış veya tek doğal düşünme sorusu var.
Kişisel yorum Kur’an aktarımından açıkça ayrı. İkinci bir kurgu, gevşek benzetme veya genel öğüt yok.
"""
    context = {"source": item, "available_visuals": VIEW_NOTES.get(item.get("scene")), "draft": draft}
    result = editor.ask(prompt + json.dumps(context, ensure_ascii=False), REVIEW_SCHEMA)
    return [name for name in REVIEW_SCHEMA["properties"] if result.get(name) is not True]


def _compose(item):
    """Commission one story for a single master shared by all three accounts."""
    profile = (HOME / "editorial.md").read_text(encoding="utf-8")
    prompt = """Ayetlerden Hikayeler için tek bir özgün Türkçe kısa film metni yaz.
Önce şu kanal standardını uygula. Başlık, açıklama ve meta alanları seslendirilmez.
""" + profile + "\nKaynak ve varsa önceki denemede başarısız olan ölçütler:\n"
    issues = []
    for _ in range(3):
        try:
            context = json.dumps({"source": item, "available_visuals": VIEW_NOTES.get(item.get("scene")),
                                  "review_issues": issues}, ensure_ascii=False)
            result = _validate(editor.ask(prompt + context, DRAFT_SCHEMA), item)
        except (ValueError, TypeError, KeyError):
            issues = ["uzunluk, altyazı veya alan kuralları"]
            continue
        issues = _review(item, result)
        if not issues:
            return result
    raise RuntimeError("Ayet metni incelemeyi geçemedi.")


def _authorized_key(env, size):
    """Check the shared account's voice and remaining subscription allowance."""
    key = env.get("ELEVENLABS_API_KEY", "").strip()
    if key:
        opener = urllib.request.build_opener(audio._NoRedirect)

        def fetch(resource):
            request = urllib.request.Request("https://api.elevenlabs.io/v1/" + resource,
                                             headers={"xi-api-key": key})
            with opener.open(request, timeout=15) as handle:
                return json.loads(handle.read(1024 * 1024))

        try:
            if fetch("voices/" + VOICE).get("voice_id") != VOICE:
                raise RuntimeError("Ayet ses erişimi veya kota bekleniyor.")
            sub = fetch("user/subscription")
            if sub["character_limit"] - sub["character_count"] >= size:
                return key
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code not in {401, 403, 404}:
                raise RuntimeError("Ayet ses profili denetlenemedi.") from None
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            raise RuntimeError("Ayet ses profili denetlenemedi.") from None
    raise RuntimeError("Ayet ses erişimi veya kota bekleniyor.")


def _voice(text, work, env):
    """Reserve in the shared ledger and keep the response with its active job."""
    raw_file = work / "take.json"
    take_info = work / "tts.json"
    body = json.dumps(dict(text=text, model_id=MODEL, language_code="tr"),
                      ensure_ascii=False).encode()
    fp = hashlib.sha256(VOICE.encode() + body).hexdigest()
    if (take_info.exists() or raw_file.exists()) and core.read(take_info).get("hash") != fp:
        raise RuntimeError("Bekleyen ses metni değişti.")
    if raw_file.is_file():
        return raw_file.read_bytes()
    cap = core.limit(env)
    cache = core.VAR / "cache"
    cache.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(cache / "elevenlabs.sqlite3", timeout=15)) as db:
        audio._shared_ledger(db, cache)

        def check(month):
            if db.execute("SELECT 1 FROM ayet_charges WHERE fingerprint=?", (fp,)).fetchone():
                raise RuntimeError("Önceki ses isteği belirsiz, ikinci ücretli istek durduruldu.")
            audio._check_budget(db, len(text), cap, month)

        check(audio._month())
        key = _authorized_key(env, len(text))
        with db:
            db.execute("BEGIN IMMEDIATE")
            month = audio._month()
            check(month)
            core.write(take_info, dict(hash=fp, language="tr", voice=VOICE, model=MODEL))
            ticket = audio._reserve_ayet(db, month, fp, len(text), core.now().timestamp())
        try:
            data = audio._request(VOICE, body, key)
        except audio.AudioError as err:
            if str(err) in audio.UNBILLED:
                with db:
                    db.execute("DELETE FROM ayet_charges WHERE charge_id=?", (ticket,))
                    db.execute("DELETE FROM charges WHERE id=?", (ticket,))
            raise
        core.write(raw_file, data.decode("utf-8"))
        return data


def _take(draft, work, env):
    """Obtain a single timestamped performance."""
    story, lesson = _segments(draft)
    lines = story + lesson
    text = " ".join(lines)
    spoken = text.translate(str.maketrans("âîûÂÎÛ", "aiuAİU"))
    pcm, spans = audio._trim(*audio._decode(_voice(spoken, work, env), spoken, max_seconds=105), False)
    start = 0
    cues = []
    for i,line in enumerate(lines):
        words = [(match.group(), spans[start + match.start()][0]) for match in re.finditer(r"\S+",line)]
        cues.append(dict(words=words, lesson=i>=len(story)))
        start += len(line)+1
    return pcm, cues


def _mix(pcm, cues, work, fx, limit):
    """Fit the voice to whole seconds without cutting speech or filling to the maximum."""
    if type(limit) is not int or not 40<=limit<=90:
        raise ValueError("Geçersiz süre sınırı.")
    seconds=len(pcm)/(2*audio.RATE)
    duration=max(40,min(limit,math.ceil(seconds+1.4)))
    speed=max(1.0,seconds/(duration-1.4))
    if speed>1.12 or seconds<32:
        raise ValueError("Anlatım doğal hızla süre sınırına sığmıyor.")
    graph=(f"[0:a]atempo={speed:.8f},aresample=48000,highpass=f=68,adelay=240,"
           f"pan=stereo|c0=c0|c1=c0,apad,atrim=duration={duration},asplit[v][c];"
           f"[1:a]aresample=48000,atrim=duration={duration},volume=0.17,afade=t=in:d=0.4[m];"
           "[m][c]sidechaincompress=threshold=0.04:ratio=2:release=400[duck];"
           f"[2:a]aresample=48000,atrim=duration={duration}[fx];"
           "[v][duck][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-15:LRA=7:TP=-2,"
           f"aresample=48000,apad,atrim=duration={duration},afade=t=out:st={duration-1}:d=1[out]")
    audio._ff([*audio.FORMAT,"-i","pipe:0","-stream_loop","-1","-i",str(MUSIC),
               "-stream_loop","-1","-i",str(fx),"-filter_complex",graph,"-map","[out]",
               "-ac","2","-t",str(duration),str(work/"mix.wav")],data=pcm)
    lines=[dict(words=[[word, max(0,round(.24+sec/speed,3))] for word,sec in cue["words"]],
                lesson=cue["lesson"]) for cue in cues]
    if lines[-1]["words"][-1][1]>=duration-.4:
        raise ValueError("Son kelimenin zamanlaması hatalı.")
    return duration, lines


def _film(item, work, fx, take, limit):
    """Render one master with speech-aligned captions."""
    if work.is_symlink():
        raise RuntimeError("Geçersiz kurgu dizini.")
    work.mkdir(exist_ok=True,parents=True)
    duration,lines=_mix(*take,work,fx,limit)
    path=work/"ayet-job.json"
    core.write(path,dict(lines=lines,scene=item["scene"],ref=item["ref"],duration=duration,
                         seed=int(hashlib.sha256(item["id"].encode()).hexdigest()[:7],16)))
    digest=cinema.render(path)
    return dict(duration=duration,mediaSha256=digest,cuts=len(cinema.shots(item["scene"],duration)))


def _work_script(item, work):
    """Bind an approved script to the job without replacing a legacy paid take."""
    script = work / f"ayet-script-v{EDITORIAL_VERSION}.json"
    if not script.exists():
        if (work / "tts.json").exists() or (work / "take.json").exists():
            raise RuntimeError("Ayet metin onayı yenilenirken önceki ses kaydı korunuyor.")
        core.write(script, dict(id=item["id"], draft=_compose(item), approved=True))
    stored = core.read(script)
    if stored["id"] != item["id"]:
        raise RuntimeError("Bekleyen bölüm kimliği değişti.")
    if stored.get("approved") is not True:
        raise RuntimeError("Bekleyen Ayet metni incelemeyi geçemedi.")
    return _validate(stored["draft"], item)


def render(item: dict, work: Path, env: dict) -> dict:
    """Render one verified 40–90 second film for every destination."""
    cfg = core.read(HOME / "channel.json")
    require_production_approval(cfg)
    _verify_source(item)
    work=Path(work).resolve()
    work.mkdir(exist_ok=True,parents=True)
    if hashlib.sha256(MUSIC.read_bytes()).hexdigest()!=MUSIC_HASH:
        raise RuntimeError("Onaylı ney fonu eşleşmiyor.")
    if (cfg.get("visual_style")!="cinematic-3d" or cfg.get("duration")!=90):
        raise ValueError("Ayet süre veya görsel profili geçersiz.")
    cinema.preflight(item["scene"])
    fx=ASSETS/"sound"/("ant.flac" if item["scene"]=="ant" else "air.flac")
    if not fx.is_file():
        raise RuntimeError("Ortam sesi bulunamadı.")
    draft = _work_script(item, work)
    take=_take(draft,work,env)
    check=_film(item,work,fx,take,cfg["duration"])
    check.update(track=MUSIC.name,musicSha256=MUSIC_HASH,source=item["url"],scene=item["scene"],
                 renderer="cinematic-3d")
    core.write(work/"ayet-check.json",check)
    desc=(draft["description"]
          +"\n\nKaynak — "+item["ref"]+", Diyanet Kur’an Portalı\n"+item["url"]
          +"\n\nÖzgün anlatım. Temsili 3B animasyon ve yapay zekâyla üretilen ses içerir. Son bölüm kişisel yorumdur."
          +"\n\n#AyetlerdenHikayeler #Kuran")
    return dict(title=draft["title"],description=desc)
