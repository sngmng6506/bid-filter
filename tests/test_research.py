import unittest
from types import SimpleNamespace as NS
from bid_filter.research import research

class TestResearch(unittest.TestCase):
    def test_never_approves(self):
        result = NS(output_text="candidate", output=[
            NS(type="web_search_call"),
            NS(type="message",content=[NS(type="output_text",annotations=[
                NS(type="url_citation",url="https://example.com/item",title="fixture")])])])
        client=NS(responses=NS(create=lambda **kwargs:result))
        row=research({"lot_id":"one"},"fixture",client)
        self.assertFalse(row["reviewed"])
        self.assertTrue(row["searched"])
        self.assertEqual(row["citations"][0]["url"],"https://example.com/item")

    def test_requires_model(self):
        with self.assertRaises(ValueError):
            research({},None)

if __name__ == "__main__":
    unittest.main()
