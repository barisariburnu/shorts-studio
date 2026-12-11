"""Choose an unused market pair, freeze the primary data and render one episode."""
from __future__ import annotations

import csv
import io
import json
import math
import runpy
import shutil
import subprocess
import zipfile
from datetime import date, datetime, timezone
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from urllib.request import Request, urlopen

from . import core, video

KLINES = "https://data-api.binance.vision/api/v3/klines?symbol={}USDT&interval=1M&limit=1000"
CRYPTO = {
    "BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana", "XRP": "XRP",
    "ADA": "Cardano", "BNB": "BNB", "DOGE": "Dogecoin", "AVAX": "Avalanche",
    "LTC": "Litecoin", "LINK": "Chainlink", "DOT": "Polkadot", "BCH": "Bitcoin Cash",
}
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
# The ECB quotes units per EUR. Every value plotted is USD per unit.
FX = "EUR GBP JPY CHF CAD AUD NZD MXN BRL INR KRW CNY SEK DKK NOK ZAR TRY PLN SGD CZK HUF IDR ILS MYR PHP THB".split()
# BLS U.S. city average, unadjusted monthly prices. Item codes from ap.item.
FOOD = {
    "EGGS": ("708111", "Eggs", "large grade A eggs, USD/dozen"),
    "BREAD": ("702111", "Bread", "white pan bread, USD/lb"),
    "MILK": ("709112", "Milk", "fortified whole milk, USD/gallon"),
    "COFFEE": ("717311", "Coffee", "ground roast coffee, USD/lb"),
    "CHICKEN": ("706111", "Chicken", "fresh whole chicken, USD/lb"),
    "BEEF": ("703112", "Ground beef", "100% ground beef, USD/lb"),
    "BACON": ("704111", "Bacon", "sliced bacon, USD/lb"),
    "SUGAR": ("715211", "Sugar", "white sugar, USD/lb"),
    "FLOUR": ("701111", "Flour", "all-purpose white flour, USD/lb"),
    "BANANAS": ("711211", "Bananas", "bananas, USD/lb"),
    "RICE": ("701312", "Rice", "uncooked long grain white rice, USD/lb"),
    "PASTA": ("701322", "Pasta", "spaghetti and macaroni, USD/lb"),
    "ICECREAM": ("710411", "Ice cream", "regular bulk ice cream, USD/half gallon"),
    "COOKIES": ("702421", "Cookies", "chocolate chip cookies, USD/lb"),
    "CHEDDAR": ("710212", "Cheddar", "natural cheddar cheese, USD/lb"),
    "BUTTER": ("710111", "Butter", "salted grade AA stick butter, USD/lb"),
}
BLS_IDS = {"APU0000" + value[0]: key for key, value in FOOD.items()}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def pair_id(a: str, b: str) -> str:
    """Use the same key when the order or comparison window changes."""
    return "-".join(sorted((a.upper(), b.upper())))


def _read(url, *, payload=None):
    headers = {"User-Agent": "ShortsStudio/6 (ReturnReplay, daily data retrieval)"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    req = Request(url, data=body, headers=headers)
    with urlopen(req, timeout=25) as reply:
        data = reply.read(16_000_001)
    if not data or len(data) > 16_000_000:
        raise ValueError("Veri kaynağının boyutu beklenen aralıkta değil.")
    return data


def _positive(value):
    x = float(value)
    if not math.isfinite(x) or x <= 0:
        raise ValueError("Geçersiz piyasa gözlemi.")
    return x


def _ecb(data: bytes, day: date):
    """Retain actual dates so both quotes use the same trading day."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry, = [e for e in archive.infolist() if e.filename.lower().endswith(".csv")]
        if entry.file_size > 16_000_000:
            raise ValueError("ECB CSV boyutu beklenen aralıkta değil.")
        source = archive.read(entry).decode("utf-8-sig")
    result = {code: {} for code in FX}
    for row in csv.DictReader(io.StringIO(source), skipinitialspace=True):
        d = date.fromisoformat(row["Date"].strip())
        if d >= day.replace(day=1) or row["USD"].strip() in ("N/A", ""):
            continue
        usd = _positive(row["USD"])
        for code in FX:
            val = "1" if code == "EUR" else (row.get(code) or "").strip()
            if val not in ("N/A", ""):
                result[code][d] = usd / _positive(val)
    return result


def _bls(data: bytes, day: date):
    """Read reference months from the public BLS API."""
    response = json.loads(data)
    if not isinstance(response, dict) or response.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError("BLS veri sorgusu tamamlanmadı.")
    block = response.get("Results")
    if isinstance(block, list) and len(block) == 1:
        block = block[0]
    series = block.get("series") if isinstance(block, dict) else None
    if not isinstance(series, list):
        raise ValueError("BLS seri yanıtı doğrulanamadı.")
    result = {code: {} for code in FOOD}
    for record in series:
        if not isinstance(record, dict) or not (code := BLS_IDS.get(record.get("seriesID"))):
            continue
        rows = record.get("data")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("BLS gözlemleri doğrulanamadı.")
        for row in rows:
            period, value = row["period"], row["value"]
            if not (isinstance(period, str) and len(period) == 3 and period.startswith("M")
                    and period[1:].isascii() and period[1:].isdigit() and "01" <= period[1:] <= "12"
                    and isinstance(value, str) and value.strip() not in ("", "-", ".")):
                continue
            observed = date(int(row["year"]), int(period[1:]), 1)
            if observed < day.replace(day=1):
                if observed in result[code]:
                    raise ValueError("BLS aynı ayı birden fazla döndürdü.")
                result[code][observed] = _positive(value)
    return result


def _spot(data: bytes, day: date):
    """Accept closed UTC calendar months only, never a partial spot candle."""
    candles = json.loads(data)
    if not isinstance(candles, list):
        raise ValueError("Aylık fiyat kaynağı beklenmeyen yanıt verdi.")
    prices = {}
    for row in candles:
        if (not isinstance(row, list) or len(row) < 7 or type(row[0]) is not int
                or type(row[6]) is not int or not 0 < row[0] < row[6] < 4_102_444_800_000):
            raise ValueError("Aylık mum biçimi hatalı.")
        start = datetime.fromtimestamp(row[0] / 1000, timezone.utc)
        end = datetime.fromtimestamp((row[6] + 1) / 1000, timezone.utc)
        if (start.day != 1 or end.day != 1 or start.time() != datetime.min.time()
                or end.time() != datetime.min.time() or _ordinal(end) - _ordinal(start) != 1):
            raise ValueError("UTC takvim ayı doğrulanamadı.")
        if end.date() > day.replace(day=1):
            continue
        last = datetime.fromtimestamp(row[6] / 1000, timezone.utc).date()
        if last in prices or not isinstance(row[4], str) or not isinstance(row[5], str):
            raise ValueError("Mükerrer veya geçersiz spot fiyatı.")
        if float(row[5]) > 0:
            prices[last] = _positive(row[4])
    return prices


@lru_cache(maxsize=3)
def _dataset(provider: str, day: date):
    """Reuse the same public response for selection and rendering in one process."""
    if provider == "binance":
        result = {code: _spot(_read(KLINES.format(code)), day) for code in CRYPTO}
    elif provider == "ecb":
        result = _ecb(_read(ECB), day)
    elif provider == "bls":
        payload = dict(seriesid=list(BLS_IDS), startyear=str(day.year - 9), endyear=str(day.year))
        result = _bls(_read(BLS, payload=payload), day)
    else:
        raise ValueError("Bilinmeyen piyasa veri kaynağı.")
    if sum(bool(history) for history in result.values()) < 2:
        raise ValueError("Beklenen iki piyasa serisi bulunamadı.")
    return result


def _ordinal(d):
    return d.year * 12 + d.month


def _common(first, second, day, provider):
    monthly = {}
    for d in first.keys() & second.keys():
        if d < day.replace(day=1):
            key = _ordinal(d)
            if key not in monthly or monthly[key] < d:
                monthly[key] = d
    dates = sorted(monthly.values())
    if len(dates) < 36 or _ordinal(day) - _ordinal(dates[-1]) > (2 if provider == "bls" else 1):
        return []
    if provider == "ecb" and (day.replace(day=1) - dates[-1]).days > 6:
        return []
    if _ordinal(dates[-1]) - _ordinal(dates[-2]) != 1:
        return []
    if provider == "binance" and len(dates) != _ordinal(dates[-1]) - _ordinal(dates[0]) + 1:
        return []
    if len(dates) < 0.94 * (_ordinal(dates[-1]) - _ordinal(dates[0]) + 1):
        return []
    return dates


def _name(code):
    if code in CRYPTO:
        return CRYPTO[code]
    return code if code in FX else FOOD[code][1]


def select(day: date, used: set[str], *, avoid=frozenset()) -> list[dict]:
    """Rank by divergence in the most recent completed common month."""
    sources = core.read(core.CHANNELS / "returnreplay" / "sources.json")
    if (not isinstance(sources, list) or not sources
            or any(s not in ("ecb", "binance", "bls") for s in sources)):
        raise ValueError("ReturnReplay kaynak listesi hatalı.")
    offset = day.toordinal() % len(sources)
    preferred = sorted(sources[offset:] + sources[:offset], key=lambda provider: provider in avoid)
    failures = []
    for provider in preferred:
        try:
            source = _dataset(provider, day)
        except (OSError, ValueError, KeyError, csv.Error, zipfile.BadZipFile) as exc:
            failures.append(type(exc).__name__)
            continue
        best = None
        for a, b in combinations(source, 2):
            if pair_id(a, b) in used or f"{a}-{b}" in used or f"{b}-{a}" in used:
                continue
            x, y = source[a], source[b]
            dates = _common(x, y, day, provider)
            if not dates:
                continue
            prev, last = dates[-2:]
            spread = abs(x[last] / x[prev] - y[last] / y[prev])
            if best is None or spread > best[0]:
                best = spread, a, b, last
        if best:
            _, a, b, last = best
            return [dict(id=pair_id(a, b), title=f"{_name(a)} vs {_name(b)}",
                         provider=provider, assets=[a, b], day=day.isoformat(),
                         signal_month=last.isoformat()[:7])]
    if failures:
        raise RuntimeError("ReturnReplay kaynaklarına erişilemedi. " + ", ".join(failures))
    return []


def _month(d):
    return f"{MONTHS[d.month - 1]} {d.year}"


def _story(item, data):
    """Prepare verifiable copy, indexed observations, labels and source links."""
    day = date.fromisoformat(item["day"])
    a, b = item["assets"]
    fx = item["provider"] == "ecb"
    crypto = item["provider"] == "binance"
    allowed = CRYPTO if crypto else FX if fx else FOOD
    if a == b or a not in allowed or b not in allowed or pair_id(a, b) != item["id"]:
        raise ValueError("ReturnReplay ürün kimliği uyuşmuyor.")
    x, y = data[a], data[b]
    dates = _common(x, y, day, item["provider"])
    if not dates or dates[-1].isoformat()[:7] != item["signal_month"]:
        raise ValueError("Ortak gözlem dönemi güncel veya yeterli değil.")
    start, end = dates[0], dates[-1]
    names = [_name(a), _name(b)]
    rows = [[d.isoformat() if fx or crypto else d.isoformat()[:7], _ordinal(d) - _ordinal(start),
             _positive(x[d]), _positive(y[d]), _positive(100*x[d]/_positive(x[start])),
             _positive(100*y[d]/_positive(y[start]))] for d in dates]
    widest = max(range(len(rows)), key=lambda i: abs(rows[i][4] - rows[i][5]))
    peak = abs(rows[widest][4] - rows[widest][5])
    gap = rows[-1][4] - rows[-1][5]
    lead = names[int(gap < 0)]
    outcome = (f"{lead} led by {abs(gap):.1f} pp" if abs(gap) >= .05 else "Within 0.05 pp")
    if crypto:
        metric = "Spot Prices in USDT"
        source = "Binance Spot"
        method = (f"{names[0]} ({a}) and {names[1]} ({b}), quoted in USDT per coin. "
                  "Monthly closing prices use completed UTC months on Binance Spot.")
        links = [KLINES.format(code) for code in (a, b)]
    elif fx:
        metric = "Exchange Rates in USD"
        source = "European Central Bank"
        method = (f"USD per unit of {a} and {b} on the last shared ECB observation date each month. "
                  "USD per EUR is divided by each currency's units per EUR.")
        links = [f"https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.{code}.EUR.SP00.A"
                 for code in dict.fromkeys(["USD", a, b]) if code != "EUR"]
    else:
        metric = "U.S. Retail Prices"
        source = "U.S. Bureau of Labor Statistics"
        method = f"U.S. city average prices for {FOOD[a][2]} and {FOOD[b][2]}, matched by reference month."
        links = [f"https://data.bls.gov/timeseries/APU0000{FOOD[k][0]}" for k in (a, b)]
    missing = rows[-1][1] + 1 - len(rows)
    period = f"{_month(start)} – {_month(end)}"
    title = f"{names[0]} vs {names[1]}: {metric}, {start.year}–{end.year}"
    desc = (f"{method} {period}, {len(rows)} common monthly observations. "
            "Each series starts at 100 by dividing by its first value and multiplying by 100. "
            "These are price changes and exclude income.")
    if missing:
        desc += f" Missing shared months omitted: {missing}."
    desc += (f"\n\nThe widest gap was {peak:.1f} percentage points in {_month(dates[widest])}. "
             f"Final changes: {names[0]} {rows[-1][4]-100:+.1f}% and {names[1]} {rows[-1][5]-100:+.1f}%."
             f"\n\nSource: {source}. Calculations by ReturnReplay.\n" + "\n".join(links))
    return dict(id=item["id"], day=item["day"], title=title, description=desc, names=names,
                signal_month=item["signal_month"], dataset=links if crypto else ECB if fx else BLS,
                source=source, links=links, rows=rows, period=period, metric=metric,
                note=f"{_month(dates[widest])}   /   Widest gap: {peak:.1f} pp",
                widest=widest, outcome=outcome, leader=int(gap < 0))


def _original_chart(item, story, work):
    """Adapt verified monthly observations to the original chart and closing hold."""
    template = core.ROOT / "renderer/returnreplay"
    logo = core.ROOT / "brand-assets/returnreplay/logo.png"
    labels = [f"{code}/{('USDT' if item['provider']=='binance' else 'INDEX')}" for code in item["assets"]]
    core.write(work/"labels.txt","\n".join([*labels,story["source"]])+"\n")
    months = [r[0][:7] for r in story["rows"]]
    rows = [f"{stamp if len(stamp)==10 else stamp+'-01'}|{first}|{second}"
            for stamp,_,_,_,first,second in story["rows"]]
    core.write(work/"monthly.txt","\n".join(rows)+"\n")
    ffmpeg=shutil.which("ffmpeg")
    subprocess.run(["mono",str(core.ROOT/"renderer/LegacyRender.exe"),"returnreplay",
                    str(work),ffmpeg,str(logo)],
                   check=True,timeout=1200)
    end=int(50.3*(len(months)-1)/(58-1/30))
    peak=max(story["rows"][1:end+1],key=lambda r:abs(r[4]-r[5]))
    gap=peak[4]-peak[5]
    filters=["setpts=PTS*55.5/58","fps=30","tpad=stop_mode=clone:stop_duration=2.5"]
    if abs(gap)>=.5:
        leader=int(gap<0)
        note=dict(month=peak[0][:7],text=f"{story['names'][leader]} led by {abs(gap):.0f} index points",
                  style=("Gold","Lavender")[leader])
        subtitles=runpy.run_path(str(template/"annotate.py"))["subtitle_script"]([note],months)
        core.write(work/"notes.ass",subtitles.replace("Segoe UI","Liberation Sans"))
        filters.insert(0,"ass=notes.ass")
    return ffmpeg,",".join(filters)


def render(item: dict, work: Path, env: dict) -> dict:
    """Freeze input for restarts, encode and fully decode before accepting output."""
    work=work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    path, target = work / "series.json", work / "video.mp4"
    if not path.exists():
        data = _dataset(item["provider"], date.fromisoformat(item["day"]))
        core.write(path, _story(item, data))
    story = core.read(path)
    if (story["id"] != item["id"] or story["day"] != item["day"]
            or story["signal_month"] != item["signal_month"]):
        raise ValueError("İşin piyasa verileri farklı bir bölüme ait.")
    staging = work / "building.mp4"
    ffmpeg,filters=_original_chart(item,story,work)
    music=core.ROOT/"assets/returnreplay/background-music.m4a"
    subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i","chart.mp4","-i",str(music),
                    "-map","0:v","-map","1:a","-vf",filters,"-t","58","-c:v","libx264","-threads","3",
                    "-preset","fast","-crf","15","-pix_fmt","yuv420p","-colorspace","bt709",
                    "-color_primaries","bt709","-color_trc","bt709","-c:a","copy","-movflags","+faststart",str(staging)],
                   check=True,timeout=1200,cwd=work)
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(staging),
                    "-f", "null", "-"], check=True, timeout=180)
    video.verify(staging,duration=58)
    staging.replace(target)
    return {"title": story["title"], "description": story["description"]}

