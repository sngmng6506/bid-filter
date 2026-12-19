import unittest
from datetime import datetime
from bid_filter.onbid import Onbid, OnbidError, decode_response, normalize, snapshot
from bid_filter.valuation import evaluate
from test_valuation import LOT, COMPS, NOW

# Synthetic record using the externally documented 2026 field names.
ROW = {
    "cltrMngNo": "fixture", "pbctCdtnNo": 1, "onbidCltrNm": "Test equipment",
    "lctnSdnm": "서울특별시", "lowstBidPrcIndctCont": "100,000원",
    "totalamtUnpcDivCd": "0001", "cltrBidBgngDt": 202612181200,
    "cltrBidEndDt": "202612201200", "pbctStatCd": "0002", "batcBidYn": "N",
    "mdlNm": "X1", "qntyCont": "1대", "apslEvlAmt": "250,000",
}

class FakeOnbid(Onbid):
    def __init__(self, pages):
        super().__init__("dummy")
        self.pages = iter(pages)
    def request(self, path, **params):
        return next(self.pages)


class TestOnbid(unittest.TestCase):
    def test_normalized_documented_fields(self):
        lot = normalize(ROW, NOW)
        self.assertEqual(lot["lot_id"], "fixture:1")
        self.assertEqual(lot["minimum_bid"], 100000)
        self.assertEqual(lot["starts_at"], "2026-12-18T12:00:00+09:00")
        self.assertEqual(lot["ends_at"], "2026-12-20T12:00:00+09:00")
        self.assertEqual(lot["appraisal"], 250000)
        self.assertIsNone(lot["quantity"])
        self.assertFalse(lot["reviewed"])

    def test_hidden_price(self):
        self.assertIsNone(normalize(dict(ROW, lowstBidPrcIndctCont="비공개", lowstBidPrc=100000))["minimum_bid"])

    def test_unit_price(self):
        self.assertIsNone(normalize(dict(ROW, totalamtUnpcDivCd="0002"))["minimum_bid"])

    def test_unknown_price_basis(self):
        self.assertIsNone(normalize(dict(ROW, totalamtUnpcDivCd=None))["minimum_bid"])

    def test_malformed_price(self):
        self.assertIsNone(normalize(dict(ROW, lowstBidPrcIndctCont="100,00원"))["minimum_bid"])

    def test_approved_api_lot(self):
        lot = dict(normalize(ROW, NOW), reviewed=True, resale_allowed=True,
                   quantity=1, cost=20000, resale_factor="1")
        self.assertEqual(evaluate(lot, COMPS, now=NOW)["status"],"CANDIDATE")

    def test_held_api_lot(self):
        lot = dict(normalize(ROW, NOW), reviewed=True, resale_allowed=True,
                   quantity=1, cost=20000, resale_factor="1")
        for override, reason in [
            ({"bid_status_code":"0012"}, "api_status_not_open"),
            ({"price_basis":"unit"}, "not_confirmed_total_price"),
            ({"observed_at":"2026-12-17T12:00:00+09:00"}, "stale_or_unconfirmed_snapshot"),
            ({"batch_bid":True}, "batch_or_unknown_bid_requires_component_review"),
        ]:
            with self.subTest(reason=reason):
                result = evaluate(dict(lot, **override), COMPS, now=NOW)
                self.assertEqual(result["status"], "HOLD")
                self.assertIn(reason, result["reasons"])

    def test_complete_page(self):
        client = FakeOnbid([([ROW], 1)])
        result = client.list(pages=1)
        self.assertFalse(result["truncated"])

    def test_truncated_page(self):
        self.assertTrue(FakeOnbid([([ROW], 2)]).list(pages=1)["truncated"])

    def test_repeated_page(self):
        result = FakeOnbid([([ROW], 2), ([ROW], 2)]).list(pages=2)
        self.assertTrue(result["truncated"])
        self.assertIn("pagination_repeated_without_progress", result["warnings"])

    def test_inconsistent_empty_page(self):
        result = FakeOnbid([([], 2)]).list(pages=1)
        self.assertTrue(result["truncated"])

    def test_zero_results(self):
        self.assertFalse(FakeOnbid([([],0)]).list(pages=1)["truncated"])

    def test_snapshot_duplicate(self):
        region = {"items":[ROW], "truncated":False}
        result = snapshot([region,region],NOW)
        self.assertEqual(len(result["lots"]),1)
        self.assertTrue(result["truncated"])

    def test_malformed_api_response(self):
        for value in [[], {"response":None}, {"header":None}]:
            with self.subTest(value=value), self.assertRaises(OnbidError):
                decode_response(value)

    def test_error_redaction(self):
        with self.assertRaises(OnbidError) as ctx:
            decode_response({"header":{"resultCode":"https://secret/key"}})
        self.assertNotIn("secret", str(ctx.exception))

if __name__ == "__main__":
    unittest.main()
