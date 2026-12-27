from pathlib import Path
import unittest,sys,csv,io
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"orchestrator"))
from whatnot_import import prepare_whatnot_import,HEADERS,choices

BASE={"sku":"QA-FB-001","title":"QA test fixture — not real card","description":"Synthetic draft, never import.",
      "subcategory":"Football Singles","condition":"Raw - Excellent","shipping_profile":"1-3 oz",
      "listing_type":"Auction","price":"5.00","quantity":1,"offerable":False,"cost":"0.10"}

class WhatnotImport(unittest.TestCase):
    def draft(self,**kw):return prepare_whatnot_import({"items":[dict(BASE,**kw)]})
    def test_header_and_rows(self):
        d=self.draft();r=csv.DictReader(io.StringIO(d["csv"]));rows=list(r)
        self.assertEqual(tuple(r.fieldnames),HEADERS)
        self.assertEqual(len(HEADERS),21)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["Category"],"Sports Cards")
        self.assertEqual(rows[0]["Price"],"5.00")
        self.assertEqual(rows[0]["Image URL 8"],"")
        self.assertIn("no import",d["status"])
        self.assertEqual(d["qa"]["status"],"PASS_LOCAL_VALIDATION")
        self.assertEqual(len(d["sha256"]),64)
    def test_approved_fields_only(self):
        for k,v in [("subcategory","NFL"),("condition","PSA 10"),("shipping_profile","3 oz"),("listing_type","Buy It Now"),("price",0),("quantity",0),("offerable",True),("title","=1+1")]:
            with self.subTest(k=k),self.assertRaises(ValueError):self.draft(**{k:v})
    def test_invalid_images(self):
        for val in ["http://example.com/card.png","file:///tmp/card.png","https://localhost/card.png","https://example.com/card.png?token=123","https://u:p@example.com/card.png"]:
            with self.subTest(v=val),self.assertRaises(ValueError):self.draft(images=[val])
    def test_buy_it_now(self):
        d=self.draft(listing_type="Buy it Now",offerable=True,images=["https://example.com/front.png","https://example.com/back.png"])
        r=d["draft"][0]
        self.assertEqual(r["Offerable"],"TRUE");self.assertEqual(r["Image URL 2"],"https://example.com/back.png")
    def test_duplicate_sku(self):
        with self.assertRaises(ValueError):prepare_whatnot_import({"items":[BASE,BASE]})
    def test_choice_scope(self):
        self.assertIn("Football Singles", choices()["subcategories"])
        self.assertNotIn("Football Mystery", choices()["subcategories"])

if __name__=="__main__":unittest.main()
