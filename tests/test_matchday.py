"""Offline fixture and renderer regression checks for Matchday Arcade."""
from contextlib import closing
import datetime as dt
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from engine import matchday as m
from tools.replay_matchday import replay


DAY = dt.date(2026, 12, 11)


def event():
    return {"id": "900000099", "date": "2026-12-11T17:00Z",
            "status": {"type": {"name": "STATUS_SCHEDULED"}},
            "competitions": [{"competitors": [
                {"homeAway": "home", "team": {"id": 359, "displayName": "Arsenal", "abbreviation": "ARS"}},
                {"homeAway": "away", "team": {"id": 364, "displayName": "Liverpool", "abbreviation": "LIV"}},
            ]}]}


def sample():
    """Return a synthetic fixture for local tests only."""
    return m._event(event(), 'eng.1', DAY)


def fixture(key, time, home=("901", "First"), away=("902", "Second"), league="uefa.europa"):
    """Make a scheduled Istanbul fixture without fetching any live provider data."""
    raw = event()
    raw.update(id=str(key), date=f"{DAY}T{time}:00+03:00")
    for entry, (ident, name) in zip(raw["competitions"][0]["competitors"], (home, away)):
        entry["team"] = {"id": ident, "displayName": name}
    return m._event(raw, league, DAY)


class MatchTests(unittest.TestCase):
    def test_selection(self):
        def feed(url):
            return json.dumps({"events": [event()] if "eng.1/" in url else []})

        rankings = {"date": DAY.isoformat(), "ranks": {"liverpool": 50}}
        with patch.object(m, "_fetch", side_effect=feed), patch.object(m, "_ranking", return_value=rankings):
            selected, = m.select(DAY, set())
            self.assertEqual((selected["id"], selected["publish_at"]), ("900000099", "11:00"))
            self.assertEqual(m.select(DAY, {sample()["id"]}), [])

    def test_day_boundary_and_invalid_games(self):
        raw = event()
        raw["date"] = "2026-12-10T21:00Z"
        self.assertIsNotNone(m._event(raw, "eng.1", DAY))
        raw["date"] = "2026-12-11T21:00Z"
        self.assertIsNone(m._event(raw, "eng.1", DAY))
        raw = event()
        raw["status"]["type"]["name"] = "STATUS_POSTPONED"
        self.assertIsNone(m._event(raw, "eng.1", DAY))
        raw["status"]["type"]["name"] = "STATUS_FINAL"
        self.assertIsNotNone(m._event(raw, "eng.1", DAY))
        raw = event()
        for team_name in ("Liverpool U-21", "Liverpool Sub-20", "Liverpool II", "Liverpool Academy"):
            with self.subTest(team_name=team_name):
                raw["competitions"][0]["competitors"][1]["team"]["displayName"] = team_name
                self.assertIsNone(m._event(raw, "eng.1", DAY))

    def test_club_competitions_require_one_ranked_team_on_either_side(self):
        ranked = ("4160", "FC Midtjylland")
        unranked = ("359", "Arsenal")
        outside = ("901", "Club Outside")
        batch = []
        for index, league in enumerate(("uefa.champions", "uefa.europa", "uefa.europa.conf",
                                        "eng.1", "esp.1", "ger.1", "ita.1", "fra.1"), 1):
            batch.extend((fixture(index * 10, "21:00", ranked, unranked, league),
                          fixture(index * 10 + 1, "21:00", unranked, ranked, league),
                          fixture(index * 10 + 2, "21:00", outside, unranked, league)))
        ranking = {"date": DAY.isoformat(), "ranks": {"midtjylland": 50, "club outside": 51}}
        chosen = m._pick(batch, ranking, None, DAY)
        self.assertEqual([item["id"] for item in chosen], [
            "10", "11", "20", "21", "30", "31", "40", "41", "50", "51", "60", "61", "70", "71", "80", "81",
        ])
        self.assertEqual(chosen[1]["reason"]["teams"], [{"team": "FC Midtjylland", "rank": 50}])
        self.assertEqual(m._pick(batch, None, None, DAY), [])

    def test_national_fixtures_require_a_ranked_country(self):
        matches = [fixture(1, "21:00", ("100", "Norway"), ("101", "Switzerland"), "uefa.euro"),
                   fixture(2, "22:00", ("102", "Mexico"), ("103", "Canada"), "fifa.world"),
                   fixture(3, "22:00", ("104", "Morocco"), ("105", "Tunisia"), "fifa.world"),
                   fixture(4, "22:00", ("106", "Turkey"), ("107", "Czechia"), "uefa.euro")]
        matches[1]["home"]["abbr"] = "MEX"
        matches[3]["home"]["abbr"] = "TRK"
        self.assertEqual(m._pick(matches, None, None, DAY), [])
        ranking = {"date": DAY.isoformat(), "ranks": {"MEX": 20, "switzerland": 19, "morocco": 21, "turkiye": 18}}
        selected = m._pick(matches, None, ranking, DAY)
        self.assertEqual([item["id"] for item in selected], ["1", "2", "4"])
        self.assertEqual(selected[1]["reason"]["teams"], [{"team": "Mexico", "rank": 20}])
        self.assertEqual(selected[1]["reason"]["type"], "fifa_top_20")

    def test_unavailable_rankings_hold_only_the_affected_competitions(self):
        leagues = {
            "uefa.europa": [fixture(1, "18:00", ("359", "Arsenal"))],
            "fifa.world": [fixture(2, "14:00", league="fifa.world")],
            "uefa.euro": [fixture(3, "15:00", league="uefa.euro")],
            "eng.1": [sample()],
        }
        club_rank = {"date": DAY.isoformat(), "ranks": {"arsenal": 50}}
        nation_rank = {"date": DAY.isoformat(), "ranks": {"first": 20}}
        with patch.object(m, "_league", side_effect=lambda code, day: leagues.get(code, [])):
            with patch.object(m, "_ranking", side_effect=OSError("unavailable")), \
                 patch.object(m.fifa_rankings, "fetch", return_value=nation_rank), self.assertLogs(m.LOG, "WARNING"):
                self.assertEqual([item["id"] for item in m.select(DAY, set())], ["2", "3"])
            with patch.object(m, "_ranking", return_value=club_rank), \
                 patch.object(m.fifa_rankings, "fetch", side_effect=ValueError("incomplete")), self.assertLogs(m.LOG, "WARNING"):
                self.assertEqual([item["id"] for item in m.select(DAY, set())], ["1", "900000099"])

    def test_no_fixed_daily_cap_with_slots_in_kickoff_order(self):
        batch = [fixture(i, "21:00" if i < 6 else "20:00", league="fifa.world")
                 for i in (2, 6, 1, 10, 4, 5, 3, 1)]
        chosen = m._pick(batch, None, {"date": DAY.isoformat(), "ranks": {"first": 20}}, DAY)
        self.assertEqual([(item["id"], item["publish_at"]) for item in chosen],
                         [("6", "11:00"), ("10", "11:15"), ("1", "11:30"), ("2", "11:45"),
                          ("3", "12:00"), ("4", "12:15"), ("5", "12:30")])

    def test_publish_slots_stay_inside_the_fixture_day(self):
        batch = [fixture(i, "21:00", league="fifa.world") for i in range(55)]
        chosen = m._pick(batch, None, {"date": DAY.isoformat(), "ranks": {"first": 20}}, DAY)
        self.assertEqual(len(chosen), 52)
        self.assertEqual(chosen[-1]["publish_at"], "23:45")

    def test_knockout_stage_must_be_explicit(self):
        raw = event()
        for label, stage in [("World Cup Finals", None), ("Final", "final"), ("Group stage", None),
                             ("UEFA Champions League - Semi-finals", "semifinal")]:
            raw["competitions"][0]["notes"] = [{"headline": label}]
            self.assertEqual(m._event(raw, "uefa.champions", DAY)["stage"], stage)
        raw["season"] = {"slug": "qualifying"}
        self.assertIsNone(m._event(raw, "uefa.champions", DAY))
        raw["season"] = {"slug": "world-cup"}
        raw["competitions"][0]["notes"] = [{"headline": "World Cup Qualifying - Playoff"}]
        self.assertIsNone(m._event(raw, "fifa.world", DAY))

    def test_rank_table_requires_a_recent_unique_top_fifty(self):
        rows = "".join(f'<tr><td class="ranking-table__pos">{i}</td>'
                       f'<th class="ranking-table__team">Team {i}</th></tr>' for i in range(1, 51))
        for days in [-1, 61, 0]:
            stamp = DAY - dt.timedelta(days=days)
            with patch.object(m, "_fetch", return_value=f'<time datetime="{stamp}"></time>' + rows):
                if days:
                    with self.assertRaises(ValueError):
                        m._ranking(DAY)
                else:
                    self.assertEqual(m._ranking(DAY)["ranks"]["team 50"], 50)
        with patch.object(m, "_fetch", return_value=f'<time datetime="{DAY}"></time>' + rows + rows):
            with self.assertRaises(ValueError):
                m._ranking(DAY)

    def test_replay_uses_only_the_provided_rankings(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE match(key TEXT, day TEXT, kickoff TEXT, payload TEXT);
                CREATE TABLE daily_selection(day TEXT, fixture TEXT, reason TEXT);
            """)
            for item in (fixture(1, "15:00", league="uefa.euro"),
                         fixture(2, "20:00", ("4160", "FC Midtjylland"))):
                db.execute("INSERT INTO match VALUES(?,?,?,?)",
                           (item["id"], item["date"], item["kickoff"], json.dumps(item)))
                db.execute("INSERT INTO daily_selection VALUES(?,?,?)",
                           (item["date"], item["id"], '{"type":"competition"}'))
            no_table = replay(db, DAY)
            club_ranking = {"date": DAY.isoformat(), "ranks": {"midtjylland": 50}}
            national_ranking = {"date": DAY.isoformat(), "ranks": {"first": 20}}
            with_club_table = replay(db, DAY, club_ranking)
            with_both_tables = replay(db, DAY, club_ranking, national_ranking)
        self.assertEqual(no_table["selection"], [])
        self.assertEqual([(x["event"], x["publish_at"]) for x in with_club_table["selection"]], [("2", "11:00")])
        self.assertEqual([(x["event"], x["publish_at"]) for x in with_both_tables["selection"]],
                         [("1", "11:00"), ("2", "11:15")])

    def test_original_renderer_identity_and_asset_paths(self):
        item=sample()
        with tempfile.TemporaryDirectory() as folder:
            work=Path(folder)
            for side in ("home","away"):
                (work/(side+"-crest.png")).touch()
            seed=m._render_input(item,work)
            root=ElementTree.parse(work/"match.xml").getroot()
            self.assertEqual(m._render_input(item,work),seed)
            self.assertTrue(1<=seed<=2_147_483_647)
            self.assertEqual(root.findtext("HomeName"),"ARSENAL")
            self.assertEqual(root.findtext("Opening/string"),"Who wins this matchup?")
            self.assertEqual(Path(root.findtext("Watermark")).relative_to(m.core.ROOT).as_posix(),
                             "brand-assets/matchday-arcade/watermark.png")
            self.assertEqual(Path(root.findtext("StadiumPhoto")).relative_to(m.core.ROOT).as_posix(),
                             "assets/matchday-arcade/stadium-wide.jpg")

