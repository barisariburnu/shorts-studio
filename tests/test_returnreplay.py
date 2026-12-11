"""Check the monthly data rules without fetching or sending any live data."""
from datetime import date
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from engine import returnreplay as rr


class ReturnReplayTest(TestCase):
    day = date(2026, 12, 11)

    def test_ecb_cross_rate_not_reversed(self):
        payload = BytesIO()
        with ZipFile(payload, 'w') as zipper:
            zipper.writestr("eurofxref-hist.csv",
                            "Date, USD, GBP, JPY, \n2026-11-30, 1.2, 0.8, 150, \n"
                            "2026-12-01, 1.5, 0.9, 160, \n")
        rows = rr._ecb(payload.getvalue(), self.day)
        d = date(2026, 11, 30)
        self.assertAlmostEqual(rows['GBP'][d], 1.5)
        self.assertAlmostEqual(rows['JPY'][d], .008)
        self.assertEqual(rows['EUR'], {d: 1.2})

    def test_reference_month_and_region(self):
        def observation(period, value):
            return {"year": "2026", "period": period, "value": value}

        series = [
            {"seriesID": "APU0000708111", "data": [observation("M11", "3.75"),
             observation("M12", "50"), observation("M13", "100"), observation("M10", "-")]},
            {"seriesID": "APU0100708111", "data": [observation("M11", "12")]},
            {"seriesID": "APU0000717311", "data": [observation("M11", "8.15")]},
        ]
        raw = json.dumps({"status": "REQUEST_SUCCEEDED", "Results": [{"series": series}]}).encode()
        with patch.object(rr, "_read", return_value=raw) as read:
            data = rr._dataset.__wrapped__("bls", self.day)
        endpoint, = read.call_args.args
        self.assertEqual(endpoint, "https://api.bls.gov/publicAPI/v1/timeseries/data/")
        payload = read.call_args.kwargs["payload"]
        self.assertIn("APU0000708111", payload["seriesid"])
        self.assertLessEqual(len(payload["seriesid"]), 25)
        self.assertEqual(payload["endyear"], "2026")
        self.assertLess(int(payload["endyear"]) - int(payload["startyear"]), 10)
        self.assertEqual(data["EGGS"], {date(2026, 11, 1): 3.75})
        self.assertEqual(data["COFFEE"], {date(2026, 11, 1): 8.15})

    def test_bls_failure_without_http_error_is_rejected(self):
        raw = b'{"status":"REQUEST_NOT_PROCESSED","Results":{}}'
        with self.assertRaises(ValueError):
            rr._bls(raw, self.day)

    def test_selection_rebase_and_history(self):
        x, y = {}, {}
        for i in range(48):
            d = date(2023 + i // 12, i % 12 + 1, 1)
            x[d], y[d] = 10 + i, 50
        del x[date(2025, 10, 1)]
        fixture = {"EGGS": x, "COFFEE": y}
        with patch.object(rr, "_dataset", side_effect=lambda p, d: fixture if p == "bls" else {}):
            item, = rr.select(self.day, set())
            self.assertEqual(item["id"], "COFFEE-EGGS")
            self.assertEqual(rr.select(self.day, {"COFFEE-EGGS"}), [])
            self.assertEqual(rr.select(self.day, {"EGGS-COFFEE"}), [])
            story = rr._story(item, fixture)
            self.assertEqual(story["rows"][0][-2:], [100, 100])
            self.assertEqual(story["rows"][-1][-2:], [560, 100])
            self.assertIn("460.0 pp", story["outcome"])
            self.assertIn("Missing shared months omitted: 1", story["description"])
            self.assertEqual(len(story["links"]), 2)
            self.assertEqual(rr.select(date(2027, 5, 1), set()), [])

    def test_match_last_shared_day(self):
        d = date(2026, 11, 27)
        x = {date(2023 + i // 12, i % 12 + 1, 24): 10 for i in range(47)}
        y = x.copy()
        x[d] = y[d] = 11
        x[date(2026, 11, 30)] = 20
        self.assertEqual(rr._common(x, y, self.day, "ecb")[-1], d)

    def test_source_failure_is_visible(self):
        with patch.object(rr, "_dataset", side_effect=TimeoutError()):
            with self.assertRaises(RuntimeError):
                rr.select(self.day, set())


    def test_spot_interval_and_missing_month(self):
        import json
        from datetime import datetime, timezone
        starts = [int(datetime(2023 + i // 12, i % 12 + 1, 1, tzinfo=timezone.utc).timestamp())*1000
                  for i in range(49)]
        rows = [[a, 0, 0, 0, str(100 + i), '3.0', b - 1]
                for i, (a, b) in enumerate(zip(starts, starts[1:]))]
        prices = rr._spot(json.dumps(rows).encode(), self.day)
        self.assertEqual(max(prices), date(2026, 11, 30))
        self.assertIn(date(2024, 2, 29), prices)
        self.assertEqual(len(prices), 47)
        del prices[date(2024, 2, 29)]
        self.assertFalse(rr._common(prices, prices, self.day, "binance"))
        rows[0][6] -= 1
        with self.assertRaises(ValueError):
            rr._spot(json.dumps(rows).encode(), self.day)

    def test_spot_used_pairs_and_units(self):
        from calendar import monthrange
        dates = [date(y, m, monthrange(y, m)[1]) for y in range(2023, 2027)
                 for m in range(1, 13) if (y, m) < (2026, 12)]
        data = {key: {d: i + 1 + n for i, d in enumerate(dates)}
                for n, key in enumerate(["BTC", "ETH", "SOL"])}
        with patch.object(rr, "_dataset", return_value=data), patch.object(rr.core, "read", return_value=["binance"]):
            choice, = rr.select(self.day, {"BTC-ETH", "ETH-SOL"})
            self.assertEqual(choice["id"], "BTC-SOL")
            story = rr._story(choice, data)
            self.assertIn("Bitcoin vs Solana", story["title"])
            self.assertIn("USDT", story["title"])
            self.assertTrue(all("interval=1M" in link for link in story["links"]))
            self.assertEqual(story["rows"][0][4:], [100, 100])
            self.assertEqual(story["rows"][-1][0], "2026-11-30")
