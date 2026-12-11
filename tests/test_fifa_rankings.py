"""Verify official FIFA editions and reject incomplete or mixed ranking tables."""
from datetime import date
import json
from unittest import TestCase
from unittest.mock import patch

from engine import fifa_rankings as fifa


DAY=date(2026,12,11)
EDITION={"id":"FRS_Male_Football_20261118","date":"2026-11-25"}


def table():
    return {"Results":[{"Gender":1,"Rank":n,"IdCountry":"A"+chr(65+n)+"B",
                        "TeamName":[{"Locale":"en-GB","Description":f"Nation {n}"}],
                        "TotalPoints":2100-n} for n in range(1,21)]}


class FifaRankings(TestCase):
    def test_exact_complete_published_top_twenty(self):
        ranking=fifa.parse(json.dumps({"schedule":EDITION,"table":table()}),DAY)
        self.assertEqual(ranking["date"],"2026-11-25")
        self.assertEqual(ranking["ranks"]["nation 20"],20)
        self.assertEqual(ranking["ranks"]["AUB"],20)

    def test_rejects_invalid_edition_or_top_twenty(self):
        cases=[]
        for row in ({"Rank":2},{"Gender":2},{"IdCountry":"AAA!"},{"TotalPoints":0}):
            data=table()
            data["Results"][0].update(row)
            cases.append({"schedule":EDITION,"table":data})
        cases.append({"schedule":dict(EDITION,date="2026-12-13"),"table":table()})
        for payload in cases:
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    fifa.parse(json.dumps(payload),DAY)

    def test_fetch_uses_published_edition_for_fixture_day(self):
        listing={"props":{"pageProps":{"pageData":{"ranking":{"gender":1,"allAvailableDates":[
            dict(EDITION,date="2026-12-29",id="FRS_Male_Football_20261229"),EDITION,
            dict(EDITION,date="2026-10-07",id="FRS_Male_Football_20261007"),
        ]}}}}}
        html='<script id="__NEXT_DATA__" type="application/json">'+json.dumps(listing)+'</script>'
        with patch.object(fifa,"_read",side_effect=[html,json.dumps(table())]) as fetch:
            self.assertEqual(fifa.fetch(DAY)["date"],EDITION["date"])
        self.assertIn(EDITION["id"],fetch.call_args.args[0])
