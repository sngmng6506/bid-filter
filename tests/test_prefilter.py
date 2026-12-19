import unittest
from bid_filter.onbid import normalize
from bid_filter.prefilter import prefilter, summary
from test_onbid import ROW
from test_valuation import NOW

# Regression based on user-provided authenticated Onbid response:
# API returned a closed pump listing priced above the requested 500k limit.
OBSERVED_ROW = {
    "cltrMngNo": "2026-1200-068965", "pbctCdtnNo": 6317672,
    "onbidCltrNm": "양흡입벌류트펌프", "lctnSdnm": "경기도",
    "lctnSggnm": "의정부시", "orgNm": "의정부시",
    "totalamtUnpcDivCd": "0001", "lowstBidPrcIndctCont": "12800000",
    "cltrBidBgngDt": "202612091000", "cltrBidEndDt": "202612181600",
    "pbctStatCd": "0003", "batcBidYn": "N", "apslEvlAmt": 12800000,
}


class TestPrefilter(unittest.TestCase):
    def test_observed_response(self):
        row = normalize(OBSERVED_ROW, NOW)
        out = prefilter({"lots":[row],"truncated":True}, now=NOW, include_excluded=True)
        self.assertEqual(out["lots"], [])
        self.assertTrue(out["truncated"])
        self.assertEqual(out["prefilter"]["reason_counts"], {
            "not_in_progress":1, "outside_bid_period":1, "over_budget":1})
        self.assertEqual(out["excluded_lots"][0]["raw"],OBSERVED_ROW)

    def test_live_candidate(self):
        lot = normalize(ROW,NOW)
        out = prefilter({"lots":[lot]},now=NOW)
        self.assertEqual(out["prefilter"]["passed"],1)
        self.assertEqual(out["lots"][0]["minimum_bid"],100000)
        self.assertFalse(out["lots"][0]["reviewed"])

    def test_hidden_and_unit(self):
        a = normalize(dict(ROW,lowstBidPrcIndctCont="비공개"),NOW)
        b = normalize(dict(ROW,totalamtUnpcDivCd="0002"),NOW)
        out = prefilter({"lots":[a,b]},now=NOW)
        self.assertEqual(out["prefilter"]["excluded"],2)
        self.assertEqual(out["prefilter"]["reason_counts"]["unknown_minimum_bid"],2)

    def test_region_and_agency(self):
        lot = normalize(dict(ROW,orgNm="경찰청"),NOW)
        self.assertEqual(prefilter({"lots":[lot]},regions=["경기도"],now=NOW)["lots"],[])
        self.assertEqual(len(prefilter({"lots":[lot]},agency="경찰",now=NOW)["lots"]),1)

    def test_keyword(self):
        lot = normalize(ROW,NOW)
        self.assertEqual(prefilter({"lots":[lot]},keyword="nonexistent",now=NOW)["lots"],[])

    def test_summary(self):
        lot = normalize(ROW,NOW)
        out = summary(prefilter({"lots":[lot]},now=NOW))
        self.assertNotIn("raw",out["lots"][0])
        self.assertEqual(out["lots"][0]["lot_id"],"fixture:1")

if __name__ == "__main__":
    unittest.main()
