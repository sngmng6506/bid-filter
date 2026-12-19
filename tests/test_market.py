import json
import unittest
from types import SimpleNamespace as NS
from decimal import Decimal
from bid_filter.market import provisional, research_market, research_batch
from bid_filter.onbid import normalize
from test_onbid import ROW
from test_valuation import NOW

LOT = normalize(dict(ROW, mdlNm="TEST-X1", qntyCont="1대"), NOW)
URLS = [f"https://example.com/listing/{i}" for i in range(3)]
PROPOSAL = {
    "model": "TEST-X1", "quantity":1, "configuration":"same configuration",
    "resale_risk":"clear", "notes":[],
    "comparables":[{"model":"TEST-X1","configuration_match":True,"unit_price":300000,
                    "kind":"sold","listed_on":"2026-12-10","url":url,
                    "price_evidence":"fixture disclosed price"} for url in URLS],
}
RESEARCH = {"lot_id":LOT["lot_id"],"searched":True,"source_urls":URLS,"proposal":PROPOSAL}

class TestMarket(unittest.TestCase):
    def score(self, lot=LOT, research=RESEARCH):
        return provisional(lot,research,cost=20000,factor=Decimal("1"),now=NOW)

    def test_provisional_never_candidate(self):
        result = self.score()
        self.assertEqual(result["status"],"PROVISIONAL")
        self.assertEqual(result["maximum_bid"],205000)
        self.assertFalse(result["reviewed"])
        self.assertTrue(all(not c["reviewed"] for c in result["research_evidence"]))

    def test_uncited_price(self):
        self.assertEqual(self.score(research=dict(RESEARCH,source_urls=URLS[:2]))["status"],"HOLD")

    def test_quantity_mismatch(self):
        self.assertEqual(self.score(lot=dict(LOT,quantity_description="2대"))["status"],"HOLD")

    def test_model_mismatch(self):
        self.assertEqual(self.score(lot=dict(LOT,model="TEST-X2"))["status"],"HOLD")

    def test_model_from_title(self):
        self.assertEqual(self.score(lot=dict(LOT,model=None,title="Apple TEST-X1"))["status"],"PROVISIONAL")
        self.assertEqual(self.score(lot=dict(LOT,model=None,title="TEST-X10"))["status"],"HOLD")

    def test_uncertain_risk(self):
        self.assertEqual(self.score(research=dict(RESEARCH,proposal=dict(PROPOSAL,resale_risk="uncertain")))["status"],"HOLD")

    def test_no_search(self):
        self.assertEqual(self.score(research=dict(RESEARCH,searched=False))["status"],"HOLD")

    def test_mixed_batch(self):
        self.assertEqual(self.score(lot=dict(LOT,batch_bid=True))["status"],"HOLD")

    def test_exact_source_match(self):
        client=NS(responses=NS(create=lambda **kw:NS(status="completed",output_text=json.dumps(PROPOSAL),output=[
            NS(type="web_search_call",status="completed",action=NS(sources=[NS(url=u) for u in URLS]))])))
        r=research_market(LOT,"fixture",client)
        self.assertTrue(r["searched"])
        self.assertEqual(r["source_urls"],URLS)
        self.assertFalse(r["reviewed"])

    def test_batch_limit_and_error(self):
        client=NS(responses=NS(create=lambda **kw:(_ for _ in ()).throw(RuntimeError("secret"))))
        r=research_batch({"lots":[LOT]},"fixture",client=client,now=NOW)
        self.assertEqual(r["attempted"],1)
        self.assertEqual(r["errors"],[{"lot_id":LOT["lot_id"],"error_type":"RuntimeError"}])

    def test_batch_no_expired(self):
        r=research_batch({"lots":[dict(LOT,ends_at="2026-12-18T12:00:00+09:00")]},"fixture",now=NOW)
        self.assertEqual(r["attempted"],0)

if __name__ == "__main__":
    unittest.main()
