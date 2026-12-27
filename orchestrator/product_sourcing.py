"""Additive local product sourcing evidence. No marketplace/retailer scraper or orders."""
from datetime import datetime,date,timezone,timedelta
from decimal import Decimal,InvalidOperation,ROUND_DOWN,ROUND_HALF_UP
from urllib.parse import urlsplit,urlencode
from zoneinfo import ZoneInfo
import json,re,sqlite3,uuid,unicodedata
from card_sourcing import now,db,val,valid_url,cents,ident,capture,view,refresh,STOCK,SPORTS,FORMATS
CATEGORIES={"sports","pokemon","jordan"}
POKEMON_FORMATS={"elite trainer box","pokemon center elite trainer box","booster box","booster bundle","collection box","premium collection box","ultra premium collection","blister","checklane blister","booster pack","sleeved booster pack","build & battle box","build & battle stadium","trainer toolkit","deck","mini tin","tin","sealed case","other exact sealed format"}
SIZES={"US Men's","US Women's","US Big Kids","US Little Kids","US Toddler","UK","EU","CM"}
CONDITIONS={"new with box","new without box","used","other"}
RELEASES=[
 {"category":"pokemon","product":"Pokémon TCG: Mega Evolution—Flowing Fists","release_date":"2027-02-06","source_url":"https://press.pokemon.com/en/products/Pokemon-TCG-Mega-EvolutionFlowing-Fists","checked_date":"2026-12-26","confidence":"Official North America press schedule; expansion launch, not guaranteed availability or specific box contents."},
 {"category":"pokemon","product":"Pokémon TCG: Valentine’s Box","release_date":"2027-01-15","source_url":"https://www.pokemon.com/us/pokemon-tcg/product-gallery/valentines-box","checked_date":"2026-12-26","confidence":"Official product information describes twenty 3-card Collect & Share booster packs. Exact language/SKU/store availability still needs verification."},
 {"category":"jordan","product":"Air Jordan 14 Chartreuse — Men's","release_date":"2027-01-09","source_url":"https://www.nike.com/launch/t/air-jordan-14-chartreuse","checked_date":"2026-12-26","confidence":"Official SNKRS US upcoming date, SKU IX0206-001, MSRP $215. Source time shown without timezone; no timed countdown. Each US size must be checked independently."},
 {"category":"pokemon","product":"Pokémon TCG: 30th Celebration Tin","release_date":"2026-12-04","source_url":"https://www.pokemon.com/us/pokemon-tcg/product-gallery/30th-celebration-tin","checked_date":"2026-12-26","confidence":"Official source describes retailer-dependent four- or five-pack tins; never compare those as identical. Release date is not restock confirmation."}
]
SOURCES=[
 ("Pokémon TCG official release schedule","https://press.pokemon.com/en/Items/Schedule?period=All&types=3","Official expansion dates; verify specific retail format separately"),
 ("Pokémon official product gallery","https://www.pokemon.com/us/pokemon-tcg/product-gallery","Official product contents and release dates"),
 ("Pokémon Center","https://www.pokemoncenter.com/category/trading-card-game","Check exact SKU, language, contents and stock manually"),
 ("Nike SNKRS US upcoming","https://www.nike.com/launch/upcoming","Official upcoming Jordan release schedule; confirm size, style and timezone manually"),
 ("Nike SNKRS in-stock","https://www.nike.com/launch?s=available","Check actual size availability manually"),
 ("eBay active auctions","https://www.ebay.com/sch/i.html?LH_Auction=1","Public browser search; active bids are not sold comps"),
 ("Facebook Marketplace","https://www.facebook.com/marketplace/","Use your own location and search manually; no automated extraction")
]
def schema(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS product_identity(watch_id TEXT PRIMARY KEY REFERENCES watches(id),category TEXT NOT NULL,details TEXT NOT NULL,defined_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS market_observations(id INTEGER PRIMARY KEY AUTOINCREMENT,watch_id TEXT NOT NULL REFERENCES watches(id),platform TEXT NOT NULL,listing_url TEXT NOT NULL,listing_type TEXT NOT NULL,status TEXT NOT NULL,checked TEXT NOT NULL,price_cents INTEGER NOT NULL,shipping_cents INTEGER,tax_cents INTEGER,currency TEXT NOT NULL,exact_match INTEGER NOT NULL,ends_at TEXT,location TEXT,notes TEXT);
    CREATE INDEX IF NOT EXISTS market_recent ON market_observations(watch_id,platform,listing_url,id);
    CREATE TABLE IF NOT EXISTS sold_evidence(id INTEGER PRIMARY KEY AUTOINCREMENT,watch_id TEXT NOT NULL REFERENCES watches(id),source_url TEXT NOT NULL,sold_date TEXT NOT NULL,price_cents INTEGER NOT NULL,currency TEXT NOT NULL,checked TEXT NOT NULL,source_label TEXT NOT NULL,notes TEXT,UNIQUE(watch_id,source_url));
    """)
def whole(p,k,lo=0,hi=10000,default=None):
    raw=p.get(k,default)
    if raw in (None,"") or isinstance(raw,bool):raise ValueError("Enter "+k)
    try:n=Decimal(str(raw))
    except InvalidOperation:raise ValueError("Invalid "+k) from None
    if not n.is_finite() or n!=int(n) or not lo<=n<=hi:raise ValueError(f"{k}: choose a whole number from {lo} to {hi}")
    return int(n)
def numeric(p,k,default=None,lo=0,hi=100):
    raw=p.get(k,default)
    if raw is None or raw=="" or isinstance(raw,bool):raise ValueError("Enter "+k)
    try:n=Decimal(str(raw))
    except InvalidOperation:raise ValueError("Invalid "+k) from None
    if not n.is_finite() or not Decimal(lo)<=n<=Decimal(hi) or n.quantize(Decimal(".01"))!=n:raise ValueError("Invalid "+k)
    return n
def positive_money(p,k):
    n=cents(p.get(k))
    if n is None or n<=0:raise ValueError("Enter a positive "+k)
    return n
def canonical(s):return re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",s).casefold())
def required_exact(v,label):
    if canonical(v) in ("","unknown","notsure","unsure","tbd","other","na"):raise ValueError("Confirm exact "+label)
    return v
def facts(p,category):
    if category=="sports":
        return {"units":whole(p,"units",1,1000,1)}
    if category=="pokemon":
        return {"set_name":required_exact(val(p,"set_name",180,True),"Pokémon expansion/set"),
                "language":required_exact(val(p,"language",40,True),"printed language"),
                "units":whole(p,"units",1,1000,1),"pack_count":whole(p,"pack_count",0,1000)}
    if category=="jordan":
        style=val(p,"style_code",30,True).upper()
        if not re.fullmatch(r"[A-Z0-9]{5,10}-[0-9]{3}",style):raise ValueError("Enter the exact Nike style code, e.g. IX0206-001.")
        color=required_exact(val(p,"colorway",120,True),"colorway")
        system=val(p,"size_system",30,True)
        if system not in SIZES:raise ValueError("Choose the size system printed on the box.")
        size=val(p,"size",12,True).upper()
        if not re.fullmatch(r"\d{1,2}(?:\.\d{1,2})?[CY]?",size):raise ValueError("Enter exact size, e.g. 10.5 or 6Y.")
        condition=val(p,"condition",30,True)
        if condition not in CONDITIONS:raise ValueError("Choose verified condition.")
        return {"style_code":style,"colorway":color,"size_system":system,"size":size,"condition":condition,
                "units":whole(p,"units",1,1000,1)}
    raise ValueError("Choose Sports Cards, Pokémon or Jordan.")
def category_of(w):
    return "pokemon" if w["sport"]=="pokemon" else "jordan" if w["format"]=="sneaker pair" else "sports"
def watch_item(c,wid):
    w=c.execute("SELECT * FROM watches WHERE id=?",(wid,)).fetchone()
    if not w:raise ValueError("Watch not found.")
    w=dict(w); m=c.execute("SELECT * FROM product_identity WHERE watch_id=?",(wid,)).fetchone()
    if m:w.update(category=m["category"],details=json.loads(m["details"]),identity_defined=m["defined_at"])
    else:w.update(category=category_of(w),details={"units":1} if category_of(w)=="sports" else {},identity_defined=None)
    return w
def complete(w):
    if not w["identifier"]:return False
    cat=w["category"];d=w["details"]
    if cat=="sports":return bool(d.get("units"))
    if cat=="pokemon":return all(k in d for k in ("set_name","language","units","pack_count"))
    return all(k in d for k in ("style_code","colorway","size_system","size","condition","units"))
def add(p,c):
    category=val(p,"category",20) or ("pokemon" if p.get("sport")=="pokemon" else "sports")
    if category not in CATEGORIES:raise ValueError("Choose product category.")
    product=val(p,"product",180,True);fmt=val(p,"format",40,True)
    d=facts(p,category)
    if category=="sports":
        sport=val(p,"sport",30,True)
        if sport not in SPORTS-{"pokemon"} or fmt not in FORMATS:raise ValueError("Choose sport and exact sports format.")
        identifier=ident(val(p,"identifier",60))
    elif category=="pokemon":
        sport="pokemon"
        if fmt not in POKEMON_FORMATS:raise ValueError("Choose exact Pokémon format.")
        identifier=ident(val(p,"identifier",60))
    else:
        sport="other";fmt="sneaker pair";identifier=ident(d["style_code"])
    merchant=val(p,"merchant",80,True);url=valid_url(val(p,"source_url",1500,True));limit=cents(p.get("limit"))
    wid=uuid.uuid4().hex
    # Preserve old table structure, but allow same style/URL to watch different sizes:
    # legacy uniqueness lacks size, so make product identity explicit in stored product label.
    if category=="jordan":
        product=f'{product} | {d["size_system"]} {d["size"]} | {d["condition"]}'
    elif category=="pokemon":
        product=f'{product} | {d["language"]} | {d["units"]} unit(s), {d["pack_count"]} pack(s) each'
    if len(product)>290:raise ValueError("Product label too long.")
    try:
        c.execute("INSERT INTO watches VALUES (?,?,?,?,?,?,?,?,?)",(wid,product,sport,fmt,identifier,merchant,url,limit,now()))
        c.execute("INSERT INTO product_identity VALUES (?,?,?,?)",(wid,category,json.dumps(d),now()))
    except sqlite3.IntegrityError:raise ValueError("That exact product/source is already watched.") from None
    return wid
def define(p,c):
    wid=val(p,"id",32,True);w=watch_item(c,wid)
    if w["identity_defined"]:raise ValueError("Identity is already fixed. Add a separate watch for another product or variant.")
    category=w["category"]
    if category=="sports":d=facts(p,category)
    elif category=="pokemon":d=facts(p,category)
    else:raise ValueError("Create a new correctly identified Jordan watch.")
    c.execute("INSERT INTO product_identity VALUES (?,?,?,?)",(wid,category,json.dumps(d),now()))
    # History preserved; require new stock observation after the identity is fixed.
    if category=="pokemon":newident=ident(val(p,"identifier",60));c.execute("UPDATE watches SET identifier=? WHERE id=?",(newident or w["identifier"],wid))
def ensure_checked(w,p):
    if not complete(w):raise ValueError("Confirm exact manufacturer identity and product details before ranking. Add UPC/SKU if missing.")
    if p.get("exact_match") is not True:raise ValueError("Confirm the exact product, size, condition/pack count and seller.")
def timestamp(s):
    try:t=datetime.fromisoformat(s.replace("Z","+00:00"))
    except (ValueError,AttributeError):raise ValueError("Use an ISO date/time with explicit timezone offset.") from None
    if t.utcoffset() is None:raise ValueError("Auction end requires the source timezone offset.")
    return t.astimezone(timezone.utc).isoformat()
def marketplace_url(platform,s):
    u=urlsplit(valid_url(s));host=u.hostname
    if platform=="ebay":
        if host not in ("ebay.com","www.ebay.com") or not re.fullmatch(r"/itm/(?:[^/]+/)?\d{9,15}/?",u.path):raise ValueError("Use direct eBay US item URL, not a search/results page.")
        item=u.path.strip("/").split("/")[-1];return "https://www.ebay.com/itm/"+item
    if platform=="facebook":
        if host not in ("facebook.com","www.facebook.com","m.facebook.com") or not re.fullmatch(r"/marketplace/item/\d+/?",u.path):raise ValueError("Use direct Facebook Marketplace item URL.")
        return "https://www.facebook.com"+u.path.rstrip("/")+"/"
    raise ValueError("Choose eBay or Facebook Marketplace.")
def observe_market(p,c):
    wid=val(p,"id",32,True);w=watch_item(c,wid);ensure_checked(w,p)
    platform=val(p,"platform",20,True);url=marketplace_url(platform,val(p,"listing_url",1500,True))
    existing=c.execute("SELECT watch_id FROM market_observations WHERE listing_url=? AND watch_id!=? LIMIT 1",(url,wid)).fetchone()
    if existing:raise ValueError("This listing already belongs to another watch. Update its original watch to avoid duplicate opportunities.")
    typ=val(p,"listing_type",20,True)
    if (platform=="ebay" and typ not in ("auction","fixed_price")) or (platform=="facebook" and typ!="asking_price"):raise ValueError("Choose exact listing type.")
    status=val(p,"listing_status",15,True)
    if status not in ("active","ended","unavailable"):raise ValueError("Choose listing status.")
    price=positive_money(p,"price")
    ship=cents(p.get("shipping"));tax=cents(p.get("tax"))
    currency=val(p,"currency",3).upper() or "USD"
    if currency not in {"USD","CAD","GBP","EUR"}:raise ValueError("Choose currency.")
    ends=val(p,"ends_at",40)
    if typ=="auction":
        ends=timestamp(ends)
        if status=="active" and ends<=now():raise ValueError("Auction end is past; record ended instead.")
    elif ends:raise ValueError("Only timed auctions have confirmed end times.")
    location=val(p,"location",100)
    if platform=="facebook" and not location:raise ValueError("Enter your checked pickup/delivery region.")
    c.execute("INSERT INTO market_observations(watch_id,platform,listing_url,listing_type,status,checked,price_cents,shipping_cents,tax_cents,currency,exact_match,ends_at,location,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(wid,platform,url,typ,status,now(),price,ship,tax,currency,1,ends or None,location,val(p,"notes",300)))
    return {"status":"Exact listing observation recorded locally; no bid or purchase placed."}
def add_comp(p,c):
    wid=val(p,"id",32,True);w=watch_item(c,wid);ensure_checked(w,p)
    if p.get("price_confirmed") is not True:raise ValueError("Only confirmed buyer-paid sold prices, not asking or hidden offer prices.")
    d=date.fromisoformat(val(p,"sold_date",10,True))
    if d>date.today() or d<date.today()-timedelta(days=90):raise ValueError("Choose confirmed sale date within last 90 days.")
    price=positive_money(p,"sold_price")
    currency=val(p,"currency",3).upper() or "USD"
    if currency not in {"USD","CAD","GBP","EUR"}:raise ValueError("Choose currency.")
    url=valid_url(val(p,"comp_url",1500,True))
    u=urlsplit(url)
    # Only direct transaction/item link or user-provided evidence reference; not generic searches.
    if (u.hostname.endswith("ebay.com") and "/itm/" not in u.path) or "marketplace/search" in u.path or u.path in ("","/"):
        raise ValueError("Use direct confirmed sale evidence URL, not a generic search.")
    if u.hostname in ("ebay.com","www.ebay.com"):url=marketplace_url("ebay",url)
    source=val(p,"source_label",90,True)
    try:c.execute("INSERT INTO sold_evidence(watch_id,source_url,sold_date,price_cents,currency,checked,source_label,notes) VALUES (?,?,?,?,?,?,?,?)",(wid,url,d.isoformat(),price,currency,now(),source,val(p,"notes",300)))
    except sqlite3.IntegrityError:raise ValueError("That sale evidence URL is already recorded for this watch.") from None
def calc(p):
    comp=positive_money(p,"comp");target=numeric(p,"target_pct",60,0,100);budget=positive_money(p,"budget")
    shipping=cents(p.get("shipping"));tax=cents(p.get("tax"))
    tax_rate_raw=p.get("tax_rate")
    rate=numeric(p,"tax_rate") if tax_rate_raw not in (None,"") else None
    if shipping is None or (tax is None and rate is None):raise ValueError("Enter shipping and either flat tax or tax rate; enter explicit 0 if none.")
    if tax is not None and rate is not None:raise ValueError("Choose flat tax OR percentage, not both.")
    cap=min(Decimal(comp)*target/100,Decimal(budget))
    cap_int=int(cap.to_integral_value(rounding=ROUND_DOWN))
    if rate is None:
        bid=int(max(0,cap_int-shipping-tax))
        landed=bid+shipping+tax
    else:
        bid=int(max(Decimal(0),Decimal(cap_int)/(1+rate/100)-shipping).to_integral_value(rounding=ROUND_DOWN))
        # Tax charged on bid + inbound shipping, rounded to nearest cent conservatively.
        tax=int((Decimal(bid+shipping)*rate/100).quantize(Decimal(1),rounding=ROUND_HALF_UP))
        while bid>0 and bid+shipping+tax>cap_int:
            bid-=1;tax=int((Decimal(bid+shipping)*rate/100).quantize(Decimal(1),rounding=ROUND_HALF_UP))
        landed=bid+shipping+tax
    if landed>cap_int or bid<=0:bid=0
    result={"max_bid_cents":bid,"landed_cap_cents":cap_int,"landed_at_cap_cents":landed if bid else None,
            "budget_cents":budget,"comp_cents":comp,"target_pct":str(target),"tax_at_bid_cents":tax if bid else None,
            "estimated_profit_cents":None,"estimated_resale_net_cents":None,
            "note":"Planning only: item bid ceiling from min(target % of sold comp, remaining budget), after inbound shipping and tax. Percentage tax assumes bid plus shipping. Never a submitted bid."}
    fee_raw=p.get("seller_fee_pct");out=cents(p.get("outbound_shipping"));fixed=cents(p.get("seller_fixed_fee"))
    if any(x not in (None,"") for x in (fee_raw,p.get("outbound_shipping"),p.get("seller_fixed_fee"))):
        if fee_raw in (None,"") or out is None or fixed is None:raise ValueError("To estimate profit, enter seller fee %, fixed fee and outbound shipping together (zero if none).")
        fee=numeric(p,"seller_fee_pct")
        net=int((Decimal(comp)*(1-fee/100)-fixed-out).quantize(Decimal(1),rounding=ROUND_HALF_UP))
        result.update(estimated_resale_net_cents=net,estimated_profit_cents=(net-landed if bid else None))
    return result
def search(p):
    query=val(p,"query",220,True)
    location=val(p,"location",100)
    fb=val(p,"fb_search_url",1500)
    if fb:
        u=urlsplit(valid_url(fb))
        if u.hostname not in ("facebook.com","www.facebook.com","m.facebook.com") or not re.fullmatch(r"/marketplace/(?:[^/]+/)?search/?",u.path):raise ValueError("Use a public Facebook Marketplace search URL.")
    else:fb="https://www.facebook.com/marketplace/search/?"+urlencode({"query":query})
    return {"ebay_url":"https://www.ebay.com/sch/i.html?"+urlencode({"_nkw":query,"LH_Auction":"1"}),"facebook_url":fb,
            "location":location,"notes":"Open links manually, select your actual location/size/condition, then log exact listings. No page fetched."}
def product_key(w):
    # Match category, SKU, exact name/format, and every category-specific field.
    return (w["category"],w["identifier"],w["format"],canonical(w["product"]),
            tuple(sorted((k,canonical(v) if isinstance(v,str) else v) for k,v in w["details"].items())))
def landed(r):
    if r["price_cents"] is None or r["shipping_cents"] is None or r["tax_cents"] is None:return None
    return r["price_cents"]+r["shipping_cents"]+r["tax_cents"]
def release_timestamp(o):
    if not o or not o.get("release_date") or not o.get("release_time") or not o.get("release_timezone"):return None
    try:
        wall=datetime.fromisoformat(o["release_date"]+"T"+o["release_time"])
        z=ZoneInfo(o["release_timezone"])
        a=wall.replace(tzinfo=z,fold=0);b=wall.replace(tzinfo=z,fold=1)
        if a.utcoffset()!=b.utcoffset():return None  # ambiguous/nonexistent DST wall time
        return a.astimezone(timezone.utc).isoformat()
    except (ValueError,KeyError):return None
def enriched(c):
    data=view(c);watches=data["watches"];groups={};rank=[]
    cutoff=(datetime.now(timezone.utc)-timedelta(hours=24)).isoformat()
    sold_cutoff=(date.today()-timedelta(days=90)).isoformat()
    for w in watches:
        x=watch_item(c,w["id"]);w.update({k:x[k] for k in ("category","details","identity_defined")})
        w["identity_complete"]=complete(w);o=w["latest"]
        w["release_at"]=release_timestamp(o)
        latest_ok=bool(o and (not w["identity_defined"] or o["checked"]>=w["identity_defined"]))
        # No historical observation inherits a newly defined identity.
        if w["identity_defined"]:
            old=w["history"]
            for h in old:
                if h["checked"]<w["identity_defined"]:h["restock"]=0;h["legacy_identity_unconfirmed"]=True
        w["compare_eligible"]=bool(w["identity_complete"] and latest_ok and o["stock"]=="in_stock" and o["exact_match"] and o["evidence_type"]=="owner_observed" and o["checked"]>=cutoff and landed(o) is not None)
        w["landed_cents"]=landed(o) if o else None
        # Price threshold is a *landed* USD target. No restock if identity/history invalid.
        w["restock_observed"]=bool(w["identity_complete"] and latest_ok and o["stock"]=="in_stock" and o["exact_match"] and o["checked"]>=cutoff and o["restock"])
        w["alert"]=bool(w["restock_observed"] or (w["compare_eligible"] and w["limit_cents"] is not None and o["currency"]=="USD" and w["landed_cents"]<=w["limit_cents"]))
        if w["compare_eligible"]:groups.setdefault((product_key(w),o["currency"]),[]).append((w["landed_cents"],w))
        comps=[dict(r) for r in c.execute("SELECT * FROM sold_evidence WHERE watch_id=? AND sold_date>=? ORDER BY sold_date DESC,id DESC",(w["id"],sold_cutoff))]
        w["sold_evidence"]=comps
        prices=sorted(r["price_cents"] for r in comps if r["currency"]=="USD")
        middle=len(prices)//2
        median=(prices[middle] if len(prices)%2 else (prices[middle-1]+prices[middle])//2) if prices else None
        w["sold_comp_cents"]=median;w["sold_comp_count"]=len(prices)
        offers=[dict(r) for r in c.execute("SELECT m.* FROM market_observations m JOIN (SELECT max(id) AS last_id FROM market_observations WHERE watch_id=? GROUP BY platform,listing_url) latest ON m.id=latest.last_id ORDER BY m.id DESC LIMIT 100",(w["id"],))]
        for r in offers:
            r["landed_cents"]=landed(r)
            r["active_snapshot"]=bool(r["status"]=="active" and (r["ends_at"] is None or r["ends_at"]>now()) and r["checked"]>=cutoff)
            r["eligible"]=bool(r["active_snapshot"] and w["identity_complete"] and r["exact_match"] and r["landed_cents"] is not None)
        w["market_offers"]=offers
        candidates=[]
        if w["compare_eligible"] and o["currency"]=="USD":
            candidates.append({"source":w["merchant"],"url":w["source_url"],"landed_cents":w["landed_cents"],"kind":"retailer observed in stock","checked":o["checked"],"ends_at":None})
        for r in offers:
            if r["eligible"] and r["currency"]=="USD":
                candidates.append({"source":r["platform"],"url":r["listing_url"],"landed_cents":r["landed_cents"],"kind":r["listing_type"],"checked":r["checked"],"ends_at":r["ends_at"]})
        if median is not None and w["identity_complete"]:
            for r in candidates:
                spread=median-r["landed_cents"]
                rank.append(dict(r,watch_id=w["id"],product=w["product"],sold_comp_cents=median,sold_comp_count=len(prices),gross_spread_cents=spread,
                                 cost_as_pct=(round(r["landed_cents"]*100/median,2) if median else None),within_60_pct=(r["landed_cents"]*100<=median*60)))
    comparisons=[]
    for (_,cur),items in groups.items():
        items.sort(key=lambda row:row[0]);lowest=items[0][0];w=items[0][1]
        comparisons.append({"identifier":w["identifier"],"format":w["format"],"currency":cur,"product":w["product"],"lowest_landed_cents":lowest,"lowest_ids":[v["id"] for p,v in items if p==lowest],"offers":len(items),"qa":"Same exact SKU, category, format, variant identity, currency, completed landed cost and recent checked stock. Not independently verified."})
    rank.sort(key=lambda r:(-r["gross_spread_cents"],r["landed_cents"]))
    data.update(comparisons=comparisons,ranked_resale=rank[:100],official_releases=RELEASES, sources=data["sources"]+SOURCES,
                qa="All stock/listing prices are dated owner observations unless expressly labeled published release/news. Only exact recent matches with shipping AND tax known enter landed rankings. Sold evidence is owner-confirmed and separate from active listings; not guaranteed. No automatic stock polling, purchase, bid, or messaging.",
                scheduler="Sports release feeds only: click Refresh. Pokémon/Nike official links and dates are manual/source-reviewed snapshots; check stock and sizes yourself.")
    return data
def handle_product(payload,path):
    with db(path) as c:
        schema(c);op=payload.get("operation","view")
        if op=="view":return enriched(c)
        if op=="refresh":refresh(c);return enriched(c)
        if op=="calculate":return calc(payload)
        if op=="search":return search(payload)
        if op=="add":
            wid=add(payload,c);c.commit()
            return {"id":wid,**enriched(c)}
        if op=="define_identity":define(payload,c);c.commit();return enriched(c)
        if op=="observe":
            wid=val(payload,"id",32,True);w=watch_item(c,wid)
            if payload.get("stock")=="in_stock" and payload.get("exact_match") is True and w["category"]!="sports":ensure_checked(w,payload)
            # Reuse legacy stock history. Suppress old restock transition across identity amendment.
            prev=c.execute("SELECT checked,stock FROM observations WHERE watch_id=? AND exact_match=1 AND stock!='unknown' ORDER BY id DESC LIMIT 1",(wid,)).fetchone()
            result=capture(payload,c)
            if result["restock"] and (not prev or (w["identity_defined"] and prev["checked"]<w["identity_defined"])):
                c.execute("UPDATE observations SET restock=0 WHERE id=(SELECT max(id) FROM observations WHERE watch_id=?)",(wid,));c.commit();result["restock"]=False
            return {**result,**enriched(c)}
        if op=="market_observe":r=observe_market(payload,c);c.commit();return {**r,**enriched(c)}
        if op=="sold_comp":add_comp(payload,c);c.commit();return enriched(c)
        raise ValueError("Unknown sourcing operation.")
