"""Synthetic QA only: never writes production sourcing database."""
import pathlib,tempfile,sys,datetime,sqlite3,copy
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"orchestrator"))
from card_sourcing import handle,db
from product_sourcing import calc
with tempfile.TemporaryDirectory() as tmp:
 p=pathlib.Path(tmp)/"test.sqlite3"
 def h(**payload):return handle(payload,p)
 # preserve legacy sports watch + observation by directly using existing schema before new extension
 with db(p) as c:
  c.execute("INSERT INTO watches VALUES (?,?,?,?,?,?,?,?,?)",("legacy","Legacy sports product","football","hobby box","TEST123","Retailer","https://example.com/product",None,"2026-01-01T00:00:00+00:00"))
  c.execute("INSERT INTO observations(watch_id,checked,stock,price_cents,currency,exact_match,evidence_type,restock) VALUES (?,?,?,?,?,?,?,?)",("legacy","2026-01-01T00:00:00+00:00","out_of_stock",1200,"USD",1,"owner_observed",0));c.commit()
 assert h(operation="view")["watches"][0]["id"]=="legacy"
 base=dict(operation="add",category="pokemon",product="Synthetic Example TCG",format="booster bundle",identifier="PKTEST123",merchant="Test A",source_url="https://example.com/tcg-a",set_name="Test Set",language="English",units="1",pack_count="6")
 a=h(**base)["id"]
 b=h(**dict(base,merchant="Test B",source_url="https://example.com/tcg-b"))["id"]
 c=h(**dict(base,merchant="Test C",source_url="https://example.com/tcg-c",pack_count="5"))["id"]
 def stock(wid,**kw):
  return h(operation="observe",id=wid,**dict({"stock":"in_stock","price":"20","shipping":"5","tax":"2","currency":"USD","exact_match":True},**kw))
 stock(a,stock="out_of_stock",price="")
 data=stock(a)
 assert next(w for w in data["watches"] if w["id"]==a)["restock_observed"]
 stock(b,price="21",shipping="0",tax="0")
 data=stock(c,price="8",shipping="0",tax="0")
 grp=[g for g in data["comparisons"] if a in g["lowest_ids"] or b in g["lowest_ids"]]
 assert len(grp)==1 and grp[0]["offers"]==2 and grp[0]["lowest_landed_cents"]==2100 and grp[0]["lowest_ids"]==[b]
 assert len([g for g in data["comparisons"] if c in g["lowest_ids"]])==1
 stock(a,shipping="",tax="0")
 assert not next(w for w in h(operation="view")["watches"] if w["id"]==a)["compare_eligible"]
 jordan=dict(operation="add",category="jordan",product="Synthetic Sneaker",format="sneaker pair",merchant="Test Sneaker",source_url="https://example.com/jordan",style_code="AA1234-001",colorway="Test Color",size_system="US Men's",size="10",condition="new with box",units="1")
 js=h(**jordan)["id"];jt=h(**dict(jordan,size="11"))["id"]
 stock(js,price="60",shipping="0",tax="0");stock(jt,price="15",shipping="0",tax="0")
 assert not any(g["offers"]>1 for g in h(operation="view")["comparisons"] if "Sneaker" in g["product"])
 date=datetime.date.today().isoformat()
 h(operation="sold_comp",id=js,exact_match=True,price_confirmed=True,sold_price="120",currency="USD",sold_date=date,comp_url="https://www.ebay.com/itm/123456789001",source_label="synthetic comp")
 end=(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(hours=2)).isoformat()
 market=dict(operation="market_observe",id=js,platform="ebay",listing_url="https://www.ebay.com/itm/123456789001",listing_type="auction",listing_status="active",exact_match=True,price="40",shipping="7",tax="3",currency="USD",ends_at=end)
 data=h(**market);best=data["ranked_resale"][0]
 assert best["gross_spread_cents"]==7000 and best["landed_cents"]==5000 and best["within_60_pct"]
 h(**dict(market,listing_status="ended"))
 assert not any(r["url"]==market["listing_url"] for r in h(operation="view")["ranked_resale"])
 fb=dict(operation="market_observe",id=js,platform="facebook",listing_url="https://www.facebook.com/marketplace/item/12345",listing_type="asking_price",listing_status="active",exact_match=True,price="45",shipping="0",tax="0",currency="USD",location="Test Area")
 assert h(**fb)["ranked_resale"][0]["landed_cents"]==4500
 failures=[
 dict(market,listing_url="https://www.ebay.com/sch/i.html"),
 dict(market,ends_at="2020-01-01T00:00:00+00:00"),
 dict(fb,location=""),
 dict(operation="sold_comp",id=js,exact_match=True,price_confirmed=False,sold_price="120",currency="USD",sold_date=date,comp_url="https://www.ebay.com/itm/123456789002",source_label="bad")]
 for bad in failures:
  try:h(**bad)
  except ValueError:pass
  else:raise AssertionError("Accepted invalid case")
 a=calc(dict(comp="100",budget="80",shipping="5",tax="3",target_pct="60",seller_fee_pct="10",seller_fixed_fee="1",outbound_shipping="4"))
 assert a["max_bid_cents"]==5200 and a["landed_at_cap_cents"]==6000 and a["estimated_profit_cents"]==2500
 a=calc(dict(comp="100",budget="50",shipping="5",tax_rate="10",target_pct="60"))
 assert a["max_bid_cents"]==4045 and a["landed_at_cap_cents"]<=5000
 assert h(operation="search",query="Jordan 14 IX0206-001 US 10",location="Lincoln")["ebay_url"].startswith("https://www.ebay.com/sch/i.html?")
 with sqlite3.connect(p) as c:
  assert c.execute("SELECT count(*) FROM observations WHERE watch_id='legacy'").fetchone()[0]==1
  assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
print("PASS: legacy history, exact Pokémon variant/pack count/landed prices, Jordan size, true restock, active→ended marketplace, manual FB, confirmed comp and rank, missing costs excluded, max bid flat/percent tax, search and 4 bad cases.")
