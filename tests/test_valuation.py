import unittest
from datetime import datetime
from bid_filter.valuation import evaluate, money
from bid_filter.onbid import decode_response, normalize

NOW = datetime.fromisoformat("2026-12-19T12:00:00+09:00")
LOT = dict(lot_id="fixture:1", title="test", region="서울특별시", minimum_bid=100000,
           cost=20000, quantity=1, resale_factor="1", reviewed=True, resale_allowed=True,
           model="X1", starts_at="2026-12-18T12:00:00+09:00",
           ends_at="2026-12-20T12:00:00+09:00", source_url="https://example.com/auction")
COMPS = [dict(lot_id="fixture:1", model="X1", unit_price=p, kind="sold",
              reviewed=True, comparable=True, observed_on="2026-12-10",
              url=f"https://example.com/{i}") for i,p in enumerate([250000,300000,350000])]

class Tests(unittest.TestCase):
    def score(self, lot=LOT, comps=COMPS):
        return evaluate(lot, comps, now=NOW)

    def test_candidate(self):
        x=self.score()
        self.assertEqual((x["status"],x["conservative_value"],x["maximum_bid"]),("CANDIDATE",250000,167500))
        self.assertEqual(x["profit_at_minimum"],130000)

    def test_missing_bid(self):
        self.assertEqual(self.score(dict(LOT, minimum_bid="비공개"))["status"],"HOLD")

    def test_missing_cost(self):
        self.assertEqual(self.score(dict(LOT, cost=None))["status"],"HOLD")

    def test_expired(self):
        self.assertEqual(self.score(dict(LOT, ends_at="2026-12-19T12:00:00+09:00"))["status"],"HOLD")

    def test_expensive(self):
        self.assertEqual(self.score(dict(LOT, minimum_bid=180000))["status"],"REJECT")

    def test_duplicates(self):
        self.assertEqual(self.score(comps=[COMPS[0]]*3)["status"],"HOLD")

    def test_ai_unreviewed(self):
        self.assertEqual(self.score(comps=[dict(c,reviewed=False) for c in COMPS])["status"],"HOLD")

    def test_asking_discount(self):
        x=self.score(comps=[dict(c,kind="asking") for c in COMPS])
        self.assertEqual(x["conservative_value"],200000)

    def test_wrong_model(self):
        self.assertEqual(self.score(comps=[dict(c,model="X2") for c in COMPS])["status"],"HOLD")

    def test_old_evidence(self):
        self.assertEqual(self.score(comps=[dict(c,observed_on="2025-01-01") for c in COMPS])["status"],"HOLD")

    def test_total_budget(self):
        x=self.score(dict(LOT,cost=400000),[dict(c,unit_price=1000000) for c in COMPS])
        self.assertEqual(x["maximum_bid"],100000)

    def test_unreviewed_lot(self):
        self.assertEqual(self.score(dict(LOT,reviewed=False))["status"],"HOLD")

    def test_money(self):
        for raw in (None, "", "비공개", "NaN", -1, 1.2, True):
            self.assertIsNone(money(raw))
        self.assertEqual(money("100,000"),100000)

    def test_response(self):
        result=decode_response({"response":{"header":{"resultCode":"00"},
           "body":{"items":{"item":{"cltrMngNo":"a"}},"totalCount":"1"}}})
        self.assertEqual(result,([{"cltrMngNo":"a"}],1))

    def test_api_failure(self):
        with self.assertRaises(RuntimeError):
            decode_response({"response":{"header":{"resultCode":"22"}}})

    def test_normalize(self):
        self.assertFalse(normalize({"cltrMngNo":"x","pbctCdtnNo":"y"})["reviewed"])

if __name__ == "__main__":
    unittest.main()
