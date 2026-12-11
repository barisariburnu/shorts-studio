"""Discover Turkish matchdays and render portable, deterministic football simulations."""

import datetime as dt
import hashlib
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from . import core, fifa_rankings, video


RULES = core.read(core.CHANNELS / "matchday-arcade/selection.json")
ZONE = ZoneInfo("Europe/Istanbul")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer"
COEFFICIENTS = "https://coefficientranking.com/en/clubs/"
FIRST_PUBLISH = dt.time(11)
PUBLISH_INTERVAL = dt.timedelta(minutes=15)
LOG = logging.getLogger(__name__)
RENDERER = core.ROOT / "renderer/matchday-arcade"
ASSETS = core.ROOT / "assets/matchday-arcade"
CREST_CDN = "https://a.espncdn.com/i/teamlogos/soccer/500/{}.png"
SENIOR_EXCLUSIONS = re.compile(
    r"\b(?:(?:u(?:nder)?|sub)[- ]?\d{1,2}|reserves?|academy|youth|II|III|B|women|ladies)\b", re.I)
EXCLUDED_STATUS = {
    "STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_CANCELLED", "STATUS_ABANDONED",
    "STATUS_DELAYED", "STATUS_SUSPENDED", "STATUS_FORFEIT",
}
NATIONAL = {"uefa.euro", "fifa.world"}
UEFA_CLUB = {"uefa.champions", "uefa.europa", "uefa.europa.conf"}
CLUB = UEFA_CLUB | {"eng.1", "esp.1", "ger.1", "ita.1", "fra.1"}
COUNTRY_ALIASES = {
    "czech republic": "czechia",
    "iran": "ir iran",
    "ivory coast": "cote d ivoire",
    "south korea": "korea republic",
    "turkey": "turkiye",
    "united states": "usa",
}


def _fetch(url):
    """Read a bounded provider payload; never use a URL supplied by a feed."""
    with urlopen(Request(url, headers={"User-Agent": "ShortsStudio/6"}), timeout=12) as response:
        data = response.read(8_000_001)
        if len(data) > 8_000_000:
            raise ValueError("Fikstür kaynağı çok büyük.")
        return data.decode("utf-8-sig")


def _plain(value):
    normalized = unicodedata.normalize("NFKD", value.casefold().replace("ø", "o").replace("ł", "l"))
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in normalized if not unicodedata.combining(c))))


def _club(name):
    words = _plain(name).split()
    short = {"ac", "afc", "as", "cf", "fc", "fk", "sc", "sk"}
    if len(words) > 1 and words[0] in short:
        words.pop(0)
    if len(words) > 1 and words[-1] in short:
        words.pop()
    value = " ".join(words)
    return RULES["aliases"].get(value, value)


def _ranking(day):
    return _parse_ranking(_fetch(COEFFICIENTS), day)


def _parse_ranking(page, day):
    """Require all 50 unique ranks and a recent, dated coefficient table."""
    stamp = re.search(r'<time\b[^>]*datetime="(\d{4}-\d{2}-\d{2})"', page)
    if not stamp or not 0 <= (day - dt.date.fromisoformat(stamp[1])).days <= 60:
        raise ValueError("Kulüp katsayı tarihi uygun değil.")
    ranks = {}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', page, re.S):
        pos = re.search(r'<td\b[^>]*ranking-table__pos[^>]*>\s*(\d+)\s*</td>', row)
        name = re.search(r'<th\b[^>]*ranking-table__team[^>]*>(.*?)</th>', row, re.S)
        if not (pos and name and 1 <= int(pos[1]) <= 50):
            continue
        text = re.sub(r'<span class="visually-hidden">.*?</span>', "", name[1], flags=re.S)
        key = _club(html.unescape(re.sub(r'<[^>]*>', '', text)))
        if not key or key in ranks:
            raise ValueError("Kulüp katsayı listesi yineleniyor.")
        ranks[key] = int(pos[1])
    if len(ranks) != 50 or set(ranks.values()) != set(range(1, 51)):
        raise ValueError("İlk 50 kulüp doğrulanamadı.")
    return {"date": stamp[1], "ranks": ranks}


def _country_rank(team, ranks):
    """Try a FIFA code before matching the normalized country name."""
    name = _plain(team["name"])
    for key in (team.get("abbr", "").upper(), name, COUNTRY_ALIASES.get(name, name)):
        if key in ranks:
            return ranks[key]
    return None


def _selection_reason(item, club_ranking, national_ranking):
    code = item["league"]
    if code in CLUB and club_ranking:
        ranking, limit, kind, source = club_ranking, 50, "uefa_top_50", COEFFICIENTS
    elif code in NATIONAL and national_ranking:
        ranking, limit, kind, source = national_ranking, 20, "fifa_top_20", fifa_rankings.SOURCE
    else:
        return None

    ranks = ranking["ranks"]
    ranked = []
    for side in ("home", "away"):
        team = item[side]
        rank = _country_rank(team, ranks) if code in NATIONAL else ranks.get(_club(team["name"]))
        if rank is not None and 1 <= rank <= limit:
            ranked.append({"team": team["name"], "rank": rank})
    if ranked:
        return {"type": kind, "teams": ranked, "updated": ranking["date"], "source": source}
    return None


def _stage(event, game, code):
    """Accept only explicit late knockout stages from continental or national tournaments."""
    if code not in NATIONAL and not code.startswith("uefa."):
        return None
    labels = [event.get("season", {}).get("slug", "")]
    labels.extend(note.get("headline", "") for note in game.get("notes") or [] if isinstance(note, dict))
    for label in labels:
        match = re.fullmatch(r"(?:(?:uefa |fifa )?(?:champions league|europa league|conference league|"
                             r"world cup|euro) )?((?:quarter ?|semi ?)?final)s?", _plain(label or ""))
        if match and not (match[1] == "final" and match[0].endswith("finals")):
            return match[1].replace(" ", "")
    return None


def _team(raw):
    name = " ".join(raw["displayName"].split())
    if not name or len(name) > 64 or not re.fullmatch(r"[0-9]+", str(raw["id"])) or re.search(r"[<>]", name):
        raise ValueError("Takım bilgisi doğrulanamadı.")
    short = " ".join((raw.get("shortDisplayName") or name).split())[:24]
    abbr = re.sub("[^A-Z0-9]", "", (raw.get("abbreviation") or _plain(name)).upper())[:4]
    color = str(raw.get("color") or "")
    return {"id": str(raw["id"]), "name": name, "short": short, "abbr": abbr or short[:3].upper(),
            "color": color if re.fullmatch(r"[a-fA-F0-9]{6}", color) else ""}


def _event(event, code, day):
    """Only accept precise senior fixtures scheduled for this Istanbul calendar day."""
    kickoff = dt.datetime.fromisoformat(event["date"].replace("Z", "+00:00"))
    if not kickoff.tzinfo or kickoff.astimezone(ZONE).date() != day:
        return None
    game = event["competitions"][0]
    status = (game.get("status") or event.get("status") or {}).get("type", {})
    name = status.get("name")
    if not name or name in EXCLUDED_STATUS or game.get("timeValid") is False:
        return None
    season = event.get("season") or {}
    labels = [season.get("slug"), season.get("name"), event.get("name"), event.get("shortName")]
    labels.extend(note.get("headline") for note in game.get("notes") or [] if isinstance(note, dict))
    if any(re.search(r"qualif|preliminar", str(label or ""), re.I) for label in labels):
        return None
    entries = {r["homeAway"]: _team(r["team"]) for r in game["competitors"]}
    home, away = entries["home"], entries["away"]
    key = str(event["id"])
    if len(key) > 24 or not key.isascii() or not key.isdecimal() or home["id"] == away["id"]:
        return None
    if any(SENIOR_EXCLUSIONS.search(team["name"]) for team in (home, away)):
        return None
    teams = f"{home['name']} vs {away['name']}"
    venue = " ".join(str((game.get("venue") or {}).get("fullName") or "").split())[:70]
    return {"id": key, "date": day.isoformat(), "kickoff": kickoff.astimezone(ZONE).isoformat(),
            "venue": venue,
            "stage": _stage(event, game, code),
            "league": code, "competition": RULES["competitions"][code], "home": home, "away": away,
            "title": teams[:77].rstrip() + " | Match Simulation"}


def _league(code, day):
    unique = {}
    for date in [day - dt.timedelta(days=1), day]:
        url = f"{ESPN}/{code}/scoreboard?dates={date:%Y%m%d}&limit=100"
        events = json.loads(_fetch(url))["events"]
        if not isinstance(events, list) or len(events) >= 100:
            raise ValueError("Fikstür sayfası eksik.")
        for event in events:
            unique[str(event["id"])] = event
    result = []
    for raw in unique.values():
        try:
            item = _event(raw, code, day)
            if item:
                result.append(item)
        except (KeyError, ValueError, TypeError, IndexError, AttributeError):
            LOG.warning("Eksik fikstür kaydı atlandı: %s", code)
    return result


def _pick(events, club_ranking, national_ranking, day):
    """Apply the league-specific filters and assign the available same-day slots."""
    selected = {}
    for item in sorted(events, key=lambda row: (dt.datetime.fromisoformat(row["kickoff"]), int(row["id"]))):
        if item["id"] in selected:
            continue
        reason = _selection_reason(item, club_ranking, national_ranking)
        if reason:
            selected[item["id"]] = dict(item, reason=reason)
    time = dt.datetime.combine(day, FIRST_PUBLISH, ZONE)
    scheduled = []
    for item in selected.values():
        if time.date() != day:
            break
        scheduled.append(dict(item, publish_at=time.strftime("%H:%M")))
        time += PUBLISH_INTERVAL
    return scheduled


def select(day: dt.date, used: set[str]) -> list[dict]:
    """Select unused Istanbul-day fixtures under independently verified rankings."""
    events, feeds = {}, 0
    rankings = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {code: pool.submit(_league, code, day) for code in RULES["competitions"]}
        for code, future in jobs.items():
            try:
                rows = future.result()
                feeds += 1
                events.update((row["id"], row) for row in rows if row["id"] not in used)
            except (OSError, ValueError, KeyError, TypeError):
                LOG.warning("Matchday fikstür kaynağı kullanılamadı: %s", code)
        if not feeds:
            raise RuntimeError("ESPN fikstürü alınamadı.")

        competitions = {item["league"] for item in events.values()}
        ranking_jobs = {}
        if competitions & CLUB:
            ranking_jobs["UEFA"] = pool.submit(_ranking, day)
        if competitions & NATIONAL:
            ranking_jobs["FIFA"] = pool.submit(fifa_rankings.fetch, day)
        for label, future in ranking_jobs.items():
            try:
                rankings[label] = future.result()
            except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                LOG.warning("%s sıralaması doğrulanamadı. İlgili maçlar bekletildi.", label)

    return _pick(events.values(), rankings.get("UEFA"), rankings.get("FIFA"), day)


def prepare_crests(item, work):
    """Resolve the ESPN crests before an offline renderer claims the request."""
    work.mkdir(parents=True, exist_ok=True)
    for side in ("home","away"):
        identifier = item[side]["id"]
        if not re.fullmatch(r"[0-9]{1,24}", identifier):
            raise ValueError("Arma takım kimliği geçersiz.")
        path = work / (side + "-crest.png")
        if path.is_symlink():
            raise ValueError("Bağlantılı arma dosyası kullanılmaz.")
        if path.is_file():
            continue
        request = Request(CREST_CDN.format(identifier), headers={"User-Agent": "ShortsStudio/6"})
        with urlopen(request, timeout=12) as response:
            data = response.read(3_000_001)
        if (not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data)>3_000_000 or len(data)<24
                or any(not 1<=int.from_bytes(data[i:i+4],"big")<=1024 for i in (16,20))):
            raise ValueError("ESPN takım arması doğrulanamadı.")
        with tempfile.NamedTemporaryFile(dir=work, delete=False) as temporary:
            staged = Path(temporary.name)
            temporary.write(data)
        try:
            os.replace(staged,path)
        finally:
            staged.unlink(missing_ok=True)


def _accent(value, default):
    if not re.fullmatch(r"[a-fA-F0-9]{6}", value):
        return default
    colors = [int(value[i:i+2], 16) for i in (0,2,4)]
    if max(colors)<126:
        colors = [128+c//2 for c in colors]
    return "#" + "".join(f"{c:02X}" for c in colors)


def _render_input(item, work):
    """Use the original production labels, palette, imagery and simulation seed."""
    day = dt.date.fromisoformat(item["date"])
    month = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()[day.month-1]
    date_label = f"{day.day:02d} {month} {day.year:04d}"
    kickoff = dt.datetime.fromisoformat(item["kickoff"]).astimezone(ZONE).strftime("%H:%M TRT")
    competition, stage = item["competition"].upper(), str(item.get("stage") or "").upper()
    node = ET.Element("DerbyMatch")
    fields = {
        "Competition":competition, "Stage":stage, "Header":"   /   ".join(filter(None,(stage,date_label))),
        "Footer":"   /   ".join(filter(None,(date_label,kickoff,item.get("venue","").upper()))),
        "StadiumPhoto":str(ASSETS/"stadium-wide.jpg"),
        "Watermark":str(core.ROOT/"brand-assets/matchday-arcade/watermark.png"),
    }
    for side, default in (("home","#FF5A81"),("away","#85DDFF")):
        team = item[side]
        prefix = side.title()
        crest = work / (side+"-crest.png")
        if crest.is_symlink() or not crest.is_file():
            raise ValueError("Özgün maç şablonu için takım arması eksik.")
        fields.update({prefix+"Name":team["name"].upper(),prefix+"Label":team["short"][:22].upper(),
                       prefix+"Logo":str(crest),prefix+"Color":_accent(team.get("color",""),default)})
    for key,value in fields.items():
        ET.SubElement(node,key).text=value
    ET.SubElement(ET.SubElement(node,"Opening"),"string").text="Who wins this matchup?"
    ET.SubElement(node,"Context")
    ET.ElementTree(node).write(work/"match.xml",encoding="utf-8",xml_declaration=True)
    identity = [fields["HomeName"],fields["AwayName"],competition,stage,item["date"]]
    digest = hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).digest()
    return 1+int.from_bytes(digest[:8],"big")%2_147_483_647


def render(item: dict, work: Path, env: dict) -> dict:
    """Produce a verified 52-second portrait MP4 without using any account credentials."""
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    key = item["id"]
    date = item["date"]
    if not re.fullmatch(r"[0-9]+", key) or dt.datetime.fromisoformat(item["kickoff"]).astimezone(
            ZONE).date().isoformat() != date or item["competition"] != RULES["competitions"][item["league"]]:
        raise ValueError("Maç kimliği, turnuvası veya tarihi değişmiş.")
    teams = f"{item['home']['name']} vs {item['away']['name']}"
    if item["title"] != teams[:77].rstrip() + " | Match Simulation":
        raise ValueError("Maç başlığı doğrulanamadı.")
    seed = _render_input(item,work)
    ffmpeg = shutil.which("ffmpeg")
    subprocess.run(["mono", str(core.ROOT/"renderer/LegacyRender.exe"),"matchday",str(work),ffmpeg,str(seed)],
                   check=True,timeout=1200)
    subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i",str(ASSETS/"cheer.mp3"),
                    "-ar","48000","-ac","2","-c:a","pcm_s16le",str(work/"cheer.wav")],check=True,timeout=60)
    subprocess.run([sys.executable,str(RENDERER/"Audio.py"),str(work)],check=True,timeout=120)
    temporary=work/"building.mp4"
    subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i",str(work/"picture.mp4"),
                    "-i",str(work/"soundtrack.wav"),"-map","0:v","-map","1:a","-c:v","copy",
                    "-c:a","aac","-b:a","192k","-movflags","+faststart","-metadata",f"title={item['title']}",
                    "-metadata","comment=Stadium photo: Eslam Mohammed Abdelmaksoud (Pexels); crowd audio: Mixkit.",
                    str(temporary)],check=True,timeout=180)
    subprocess.run([ffmpeg,"-nostdin","-v","error","-xerror","-i",str(temporary),"-f","null","-"],check=True,timeout=180)
    video.verify(temporary,duration=52)
    temporary.replace(work/"video.mp4")
    return {"title": item["title"], "description": (
        f"{teams} • {item['competition']} • {date}\n\n"
        "An original Matchday Arcade simulation with a rotating goal and real rebound rules. "
        "Call your score before kickoff. The score shown is the simulated result.\n\n"
        f"#FootballShorts #MatchSimulation\n\nMatchday Arcade fixture ID: {key}")}
