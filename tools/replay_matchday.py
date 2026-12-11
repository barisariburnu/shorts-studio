"""Replay a closed legacy matchday database offline without accounts, writes or future data."""
import argparse
from contextlib import closing
from datetime import datetime, date
from pathlib import Path
import sys
import json
import sqlite3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import fifa_rankings, matchday


def replay(db, day, club_ranking=None, national_ranking=None):
    """Use archived fixtures with optional dated UEFA and FIFA ranking snapshots."""
    codes = {v:k for k,v in matchday.RULES["competitions"].items()}
    items = []
    rows = db.execute("""SELECT m.key,m.kickoff,m.payload,d.reason FROM match AS m
                         JOIN daily_selection AS d ON d.fixture=m.key AND d.day=m.day
                         WHERE d.day=? ORDER BY m.key""", (day.isoformat(),)).fetchall()
    for key, kickoff, raw, _ in rows:
        game = json.loads(raw)
        if game["competition"] not in codes or not (key.isascii() and key.isdecimal()):
            continue
        kick = datetime.fromisoformat(kickoff)
        if not kick.tzinfo or kick.astimezone(matchday.ZONE).date() != day:
            continue
        item = dict(id=key, date=day.isoformat(), kickoff=kick.isoformat(), competition=game["competition"],
                    league=codes[game["competition"]])
        for side in ("home","away"):
            team = game[side]
            item[side] = dict(id=str(team["id"]), name=team["name"], abbr=team.get("abbr", ""))
        if not any(matchday.SENIOR_EXCLUSIONS.search(item[s]["name"]) for s in ("home","away")):
            items.append(item)
    chosen = matchday._pick(items, club_ranking, national_ranking, day)
    return {"day":day.isoformat(), "legacy":len(rows), "eligible_leagues":len(items),
            "competition_only":sum(json.loads(x[3]).get("type")=="competition" for x in rows),
            "coefficient_date":club_ranking["date"] if club_ranking else None,
            "fifa_ranking_date":national_ranking["date"] if national_ranking else None,
            "selection":[{"event":s["id"], "home":s["home"]["name"], "away":s["away"]["name"],
                          "reason":s["reason"],"publish_at":s["publish_at"]} for s in chosen]}


def main():
    parser=argparse.ArgumentParser(description="Salt okunur maç seçimi denemesi")
    parser.add_argument("database",type=Path)
    parser.add_argument("day",type=date.fromisoformat)
    parser.add_argument("--coefficients", type=Path, help="O gün erişilebilir katsayı tablosunun HTML kopyası")
    parser.add_argument("--fifa-ranking", type=Path, help="O gün erişilebilir FIFA erkek sıralamasının HTML kopyası")
    args=parser.parse_args()
    dbpath=args.database.resolve(strict=True)
    if any(Path(str(dbpath)+x).exists() for x in ("-wal","-journal")):
        raise SystemExit("Kapalı ve tutarlı bir veritabanı kopyası kullan.")
    club_ranking = national_ranking = None
    if args.coefficients:
        club_ranking = matchday._parse_ranking(args.coefficients.read_text(encoding="utf-8-sig"), args.day)
    if args.fifa_ranking:
        national_ranking = fifa_rankings.parse(args.fifa_ranking.read_text(encoding="utf-8-sig"), args.day)
    with closing(sqlite3.connect(dbpath.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        print(json.dumps(replay(db,args.day,club_ranking,national_ranking),ensure_ascii=False))


if __name__=="__main__":
    main()
