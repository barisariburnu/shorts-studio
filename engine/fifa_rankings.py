"""Read a published FIFA men's football ranking by its official schedule ID."""
from datetime import date
import json
import math
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen


SOURCE="https://inside.fifa.com/fifa-rankings/world-ranking/men"
TABLE="https://api.fifa.com/api/v3/fifarankings/rankings/rankingsbyschedule"
SIZE_LIMIT=4*1024*1024


def _read(url):
    with urlopen(Request(url,headers={"User-Agent":"ShortsStudio/6"}),timeout=12) as opened:
        body=opened.read(SIZE_LIMIT+1)
    if len(body)>SIZE_LIMIT:
        raise ValueError("FIFA sıralama yanıtı çok büyük.")
    return body.decode("utf-8-sig")


def _schedule_id(edition):
    if not isinstance(edition,str) or not re.fullmatch(r"(?:FRS_Male_Football_\d{8}|id\d{1,12})",edition):
        raise ValueError("Geçersiz FIFA sıralama edisyonu.")
    return edition


def _name(text):
    value=unicodedata.normalize("NFKD",text.casefold().replace("ø","o").replace("ł","l"))
    return " ".join(re.findall(r"[^\W_]+","".join(c for c in value if not unicodedata.combining(c))))


def parse(page, day):
    """Validate a dated snapshot of the top twenty men's country rows."""
    try:
        source=json.loads(page)
        schedule=source["schedule"]
        _schedule_id(schedule["id"])
        stamp=date.fromisoformat(schedule["date"])
        if stamp>day:
            raise ValueError("FIFA verisi fikstür gününden sonra yayımlandı.")
        names,codes,positions={},{},set()
        for row in source["table"]["Results"]:
            rank=row["Rank"]
            if type(rank) is not int or rank<1:
                raise ValueError("FIFA sıra numarası geçersiz.")
            if rank>20:
                continue
            if type(row["Gender"]) is not int or row["Gender"]!=1:
                raise ValueError("FIFA erkek futbolu sıralaması doğrulanamadı.")
            code=row["IdCountry"]
            team=next(name["Description"] for name in row["TeamName"] if name["Locale"].lower().startswith("en"))
            key=_name(team)
            points=row["TotalPoints"]
            if (not re.fullmatch(r"[A-Z]{3}",code) or not key or key in names or code in codes or rank in positions
                    or type(points) not in (int,float) or not math.isfinite(points) or points<=0):
                raise ValueError("FIFA sıralamasında ülke, puan veya sıra geçersiz.")
            names[key]=codes[code]=rank
            positions.add(rank)
        if positions!=set(range(1,21)):
            raise ValueError("FIFA ilk 20 sırası eksik.")
    except (KeyError,TypeError,AttributeError,StopIteration,OverflowError) as exc:
        raise ValueError("FIFA sıralama verisi doğrulanamadı.") from exc
    return {"date":stamp.isoformat(),"ranks":{**names,**codes}}


def fetch(day):
    """Resolve the latest published edition at the fixture date, then query its table."""
    data=re.search(r'<script\b[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>',_read(SOURCE),re.S)
    if not data:
        raise ValueError("FIFA sıralama takvimi bulunamadı.")
    try:
        ranking=json.loads(data[1])["props"]["pageProps"]["pageData"]["ranking"]
        if type(ranking["gender"]) is not int or ranking["gender"]!=1:
            raise ValueError("FIFA erkek futbolu takvimi doğrulanamadı.")
        editions=[row for row in ranking["allAvailableDates"] if date.fromisoformat(row["date"])<=day]
        schedule=max(editions,key=lambda row:row["date"])
        edition=_schedule_id(schedule["id"])
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError("FIFA sıralama takvimi doğrulanamadı.") from exc
    url=TABLE+"?"+urlencode({"rankingScheduleId":edition,"count":20,"language":"en"})
    return parse(json.dumps({"schedule":schedule,"table":json.loads(_read(url))}),day)
