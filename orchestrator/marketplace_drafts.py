"""Local-only marketplace preparation, deterministic QA and CSV serialization.

No accounts, network calls, shop changes or submissions. eBay/Whatnot exports
are review sheets, not official seller-import templates. Shopify uses the
official product CSV header vocabulary and forces draft + unpublished.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import csv
import io
import re
import urllib.parse

SHOPIFY_DOC = "https://help.shopify.com/en/manual/products/import-export/using-csv"
EBAY_DOC = "https://developer.ebay.com/api-docs/sell/static/inventory/publishing-offers.html"
WHATNOT_DOC = "https://help.whatnot.com/hc/en-us/articles/9778927885581-Schedule-edit-and-start-a-show"


def txt(d, name, maxlen=400, required=True):
    x = d.get(name, "")
    if x is None:
        x = ""
    if not isinstance(x, (str, int)) or isinstance(x, bool):
        raise ValueError(f"{name}: use plain text")
    x = str(x).strip()
    if (required and not x) or len(x) > maxlen:
        raise ValueError(f"{name}: enter {'1' if required else '0'}–{maxlen} characters")
    if x.startswith(("=", "+", "-", "@")) or "\x00" in x:
        raise ValueError(f"{name}: unsafe CSV spreadsheet expression")
    return x


def number(d, name, minimum=0, maximum=1000000, required=True):
    v = d.get(name)
    if v is None or v == "":
        if not required:
            return None
        raise ValueError(f"{name}: required")
    try:
        n = Decimal(str(v))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{name}: use a number") from None
    if not n.is_finite() or not Decimal(minimum) <= n <= Decimal(maximum):
        raise ValueError(f"{name}: must be between {minimum} and {maximum}")
    return n


def money(d, name, minimum=0, required=True):
    n = number(d, name, minimum=minimum, required=required)
    if n is not None and n != n.quantize(Decimal(".01")):
        raise ValueError(f"{name}: use no more than two decimal places")
    return n


def dollar(n):
    return str(n.quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def quantity(d, name="quantity", default=None):
    if name not in d and default is not None:
        return default
    n = number(d, name, maximum=100000)
    if n != n.to_integral_value():
        raise ValueError(f"{name}: use a whole number")
    return int(n)


def boolean(d, name):
    if type(d.get(name)) is not bool:
        raise ValueError(f"{name}: enter true or false")
    return d[name]


def sku(d):
    s = txt(d, "sku", 64)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", s):
        raise ValueError("sku: use letters, numbers, hyphens, dots, underscores")
    return s


def unique(s, seen, label):
    key = s.casefold()
    if key in seen:
        raise ValueError(f"Duplicate {label}: {s}")
    seen.add(key)


def rows(data, field, count=250):
    r = data.get(field)
    if not isinstance(r, list) or not 1 <= len(r) <= count or not all(isinstance(i, dict) for i in r):
        raise ValueError(f"{field}: enter 1–{count} objects")
    return r


def serialize(items, headers=None):
    out = io.StringIO(newline="")
    headers = headers or list(items[0])
    w = csv.DictWriter(out, fieldnames=headers, lineterminator="\n")
    w.writeheader()
    w.writerows(items)
    return out.getvalue()


def result(kind, draft, csv_rows, checks, warnings, source, next_text):
    csv_content = serialize(csv_rows)
    # independent round-trip verification of actual bytes intended for export
    read = list(csv.DictReader(io.StringIO(csv_content)))
    if len(read) != len(csv_rows) or any(dict(p) != {k: str(v) for k, v in q.items()} for p, q in zip(read, csv_rows)):
        raise RuntimeError("CSV round-trip validation failed")
    return {"kind": kind, "draft": draft, "csv": csv_content,
            "filename": f"apple-dapple-{kind}-draft.csv",
            "qa": {"status": "PASS_LOCAL_VALIDATION",
                   "checks": checks + ["CSV header, row count and field round-trip verified"],
                   "warnings": warnings,
                   "scope": "Structural checks only; product identity, photos, rights, inventory and platform acceptance still require owner review."},
            "source": source, "next": next_text,
            "status": "Local draft only. Nothing was posted, imported, scheduled, changed or sent."}


def ebay(data):
    seen, photos, drafts, exports, warnings = set(), set(), [], [], []
    for i, row in enumerate(rows(data, "items"), 1):
        try:
            s = sku(row); unique(s, seen, "SKU")
            year = txt(row, "year", 9)
            if not re.fullmatch(r"(?:18|19|20)\d{2}(?:-\d{2}(?:\d{2})?)?", year):
                raise ValueError("year: expected release year, e.g. 2024 or 2024-25")
            setname, player = txt(row, "set", 80), txt(row, "player", 80)
            number_printed = txt(row, "card_number", 24).lstrip("#")
            if not number_printed:
                raise ValueError("card_number: enter printed number")
            parallel = txt(row, "parallel", 70)
            for name, value in (("set", setname), ("player", player), ("card_number", number_printed), ("parallel", parallel)):
                if value.casefold() in ("unknown", "unsure", "tbd", "?"):
                    raise ValueError(f"{name}: exact identification required")
            grade = txt(row, "grade", 24)
            grader = txt(row, "grader", 24, required=False)
            if grade.casefold() == "raw":
                if grader:
                    raise ValueError("raw cards cannot have a grader")
                gradetitle = "Raw"
            else:
                if not grader or grader.casefold() in ("unknown", "unsure", "tbd", "raw"):
                    raise ValueError("graded card: confirm grading company")
                if not re.fullmatch(r"(?:[1-9](?:\.\d)?|10(?:\.0)?)(?:\s+[A-Za-z]{1,16})?", grade):
                    raise ValueError("grade: enter printed numeric grade (e.g. 9.5 or 10)")
                gradetitle = f"{grader.upper()} {grade}"
            serial = txt(row, "serial", 16, required=False)
            if serial:
                match = re.fullmatch(r"(\d+)?/(\d+)", serial)
                if not match or not int(match[2]) or (match[1] is not None and not 1 <= int(match[1]) <= int(match[2])):
                    raise ValueError("serial: expected /99 or 12/99")
            autograph = boolean(row, "autograph")
            price = money(row, "price", minimum=Decimal(".01"))
            qty = quantity(row, default=1)
            if not qty:
                raise ValueError("quantity must be at least one for a listing draft")
            if serial and qty != 1:
                raise ValueError("numbered cards require individual SKU/photo pair and quantity 1")
            front, back = txt(row, "front_photo", 1200), txt(row, "back_photo", 1200)
            unique(front, photos, "photo reference")
            unique(back, photos, "photo reference")
            title = " ".join(x for x in [year, setname, player, "#" + number_printed, parallel, serial, "Auto" if autograph else "", gradetitle] if x)
            if len(title) > 80:
                raise ValueError(f"Generated title is {len(title)} characters (>80); supply shorter accurate set/player/parallel labels")
            desc = txt(row, "description", 4000, required=False) or f"{title}. Refer to the original front and back photos for the card and condition."
            earnings = {}
            costs = [money(row, k, required=False) for k in ("cost", "fixed_fee", "shipping")]
            fee = number(row, "fee_pct", maximum=100, required=False)
            if any(x is not None for x in [*costs, fee]):
                if any(x is None for x in [*costs, fee]):
                    raise ValueError("For estimated margin, provide cost, fee_pct, fixed_fee, and shipping together")
                cost, fixed, shipping = costs
                net = price * (1 - fee / 100) - fixed - shipping
                earnings = {"estimated_unit_net": dollar(net), "estimated_unit_profit": dollar(net - cost)}
                if net < cost:
                    warnings.append(f"{s} has a negative estimated unit profit")
            else:
                warnings.append(f"{s}: margin not calculated; enter explicit cost and fee inputs to estimate")
            specific = {"year": year, "set": setname, "player": player, "card_number": number_printed,
                        "parallel": parallel, "serial": serial, "grade": grade,
                        "grader": grader, "autograph": autograph}
            drafts.append({"sku": s, "title": title, "price": dollar(price), "quantity": qty,
                           "description": desc, "front_photo": front, "back_photo": back,
                           "item_specifics": specific, **earnings})
            exports.append({"sku": s, "title": title, "description": desc, **specific,
                            "price": dollar(price), "quantity": qty, "front_photo": front, "back_photo": back,
                            "estimated_unit_net": earnings.get("estimated_unit_net", ""),
                            "estimated_unit_profit": earnings.get("estimated_unit_profit", "")})
        except ValueError as exc:
            raise ValueError(f"eBay item {i}: {exc}") from None
    warnings.append("Photo references are distinct but photo files, visual identity, actual fees and availability are not independently verified.")
    return result("ebay", drafts, exports, ["Unique SKUs and distinct original-photo references", "Exact required identification fields; raw vs graded separated",
                   "Titles <= 80 characters; positive prices and available quantity", "Decimal margin math if full cost inputs provided"], warnings, EBAY_DOC,
                   "Review in Cardloader/eBay Seller Hub. This CSV is a local review sheet, NOT an official eBay upload template. Publishing needs seller authorization, location, category, photo hosting and policies.")


def shopify(data):
    seen, handles, exports, drafts, warnings = set(), set(), [], [], []
    for i, row in enumerate(rows(data, "items"), 1):
        try:
            s = sku(row); unique(s, seen, "SKU")
            title = txt(row, "title", 255)
            # new-product-only handles: don't accidentally overwrite existing products
            handle = txt(row, "handle", 255, required=False) or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", handle):
                raise ValueError("handle: enter lowercase letters, numbers, hyphens")
            unique(handle, handles, "URL handle")
            description = txt(row, "description", 8000)
            price = money(row, "price", minimum=Decimal(".01"))
            digital = boolean(row, "digital")
            q = 0 if digital else quantity(row)
            amount = money(row, "cost", required=False)
            vendor = txt(row, "vendor", 255, required=False)
            ptype = txt(row, "type", 255, required=False)
            tags = txt(row, "tags", 2000, required=False)
            if len([t for t in tags.split(",") if t.strip()]) > 250:
                raise ValueError("tags: use at most 250 tags")
            seot = txt(row, "seo_title", 70, required=False)
            seod = txt(row, "seo_description", 320, required=False)
            img = txt(row, "image_url", 1800, required=False)
            if img:
                u = urllib.parse.urlsplit(img)
                if u.scheme != "https" or not u.netloc or u.username or u.password:
                    raise ValueError("image_url: use a public HTTPS product image URL without credentials")
                warnings.append(f"{s}: linked image URL not fetched; confirm the hosting and rights before importing")
            else:
                warnings.append(f"{s}: no product image supplied")
            if digital:
                warnings.append(f"{s}: digital file delivery not configured by CSV; attach approved file using Shopify digital delivery tools before publishing")
            output = {"Title": title, "URL handle": handle, "Description": description, "Vendor": vendor,
                      "Type": ptype, "Tags": tags, "Published on online store": "false", "Status": "draft",
                      "SKU": s, "Option1 name": "Title", "Option1 value": "Default Title",
                      "Price": dollar(price), "Cost per item": dollar(amount) if amount is not None else "",
                      "Inventory tracker": "" if digital else "shopify", "Inventory quantity": "" if digital else q,
                      "Continue selling when out of stock": "deny", "Requires shipping": "false" if digital else "true",
                      "Fulfillment service": "manual", "Product image URL": img, "SEO title": seot, "SEO description": seod}
            exports.append(output)
            drafts.append({"sku": s, "title": title, "handle": handle, "description": description,
                           "price": dollar(price), "quantity": None if digital else q, "digital": digital,
                           "status": "draft", "published": False, "seo_title": seot, "seo_description": seod})
        except ValueError as exc:
            raise ValueError(f"Shopify item {i}: {exc}") from None
    warnings.append("Do not select overwrite matching handles. Confirm inventory quantities/location and taxes inside Shopify. Single-variant new products only.")
    return result("shopify", drafts, exports, ["Official Shopify product CSV headers", "Unique SKUs and URL handles", "Positive prices and explicit physical/digital shipping",
                                             "All products draft and unpublished; out-of-stock selling denied"], warnings, SHOPIFY_DOC,
                  "For new products only, Shopify Admin > Products > Import > add CSV > preview. Keep overwrite matching handles unchecked; review before manually importing. No live publishing connected.")


def whatnot(data):
    mode = txt(data, "mode", 12)
    if mode not in ("schedule", "edit"):
        raise ValueError("mode: schedule or edit")
    title = txt(data, "title", 200)
    show_id = txt(data, "show_id", 150, required=mode == "edit")
    start = txt(data, "start", 50)
    try:
        dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if dt.utcoffset() is None or dt <= datetime.now(timezone.utc):
            raise ValueError()
    except ValueError:
        raise ValueError("start: choose a future ISO date/time with explicit timezone offset, e.g. 2026-12-28T19:00:00-05:00") from None
    dur = number(data, "duration_minutes", minimum=1, maximum=1440)
    if dur != dur.to_integral_value():
        raise ValueError("duration_minutes: use a whole number")
    notes = txt(data, "notes", 3000)
    thumbnail = txt(data, "thumbnail", 1200, required=False)
    seen, auctions, gross_floor = set(), [], Decimal(0)
    for i, row in enumerate(rows(data, "auctions", 500), 1):
        s = sku(row); unique(s, seen, "SKU")
        p = money(row, "start_price", minimum=Decimal(".01"))
        q = quantity(row, default=1)
        if q < 1:
            raise ValueError("auction quantity must be at least one")
        gross_floor += p*q
        auctions.append({"auction_order": i, "sku": s, "title": txt(row, "title", 200), "start_price": dollar(p), "quantity": q})
    draft = {"mode": mode, "show_id": show_id, "title": title, "start": dt.isoformat(),
             "planned_end": (dt + timedelta(minutes=int(dur))).isoformat(),
             "duration_minutes": int(dur), "notes": notes, "thumbnail": thumbnail,
             "auction_count": sum(a["quantity"] for a in auctions), "auction_sku_count": len(auctions),
             "gross_if_all_sell_at_start": dollar(gross_floor),
             "auctions": auctions}
    warnings = ["Gross at starting bids assumes every lot sells; not expected revenue. Fees, shipping, policies, and actual inventory not verified.",
                "Confirm date/time and existing show identity in Seller Hub. Edits may notify followers."]
    if not thumbnail:
        warnings.append("No thumbnail reference supplied")
    return result("whatnot", draft, auctions, ["Future schedule with explicit timezone", "Edit requires exact existing show reference",
                                              "Unique auction SKUs and positive start prices", "Decimal total calculated from starting bids × quantity"],
                  warnings, WHATNOT_DOC, "Seller Hub > Shows > Schedule a Show (or select existing show > Edit Show). Review all fields and manually approve/save. CSV is a local auction queue, not an official Whatnot upload template.")


def prepare(payload):
    if not isinstance(payload, dict):
        raise ValueError("Enter a JSON object")
    kind = payload.get("kind")
    if kind not in ("ebay", "shopify", "whatnot"):
        raise ValueError("kind: ebay, shopify or whatnot")
    return {"ebay": ebay, "shopify": shopify, "whatnot": whatnot}[kind](payload)


if __name__ == "__main__":
    import json
    import sys
    try:
        print(json.dumps(prepare(json.load(sys.stdin)), ensure_ascii=False, indent=2))
    except (ValueError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        sys.exit(2)
