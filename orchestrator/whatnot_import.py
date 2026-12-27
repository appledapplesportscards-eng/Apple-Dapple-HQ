"""Local, no-network Whatnot US sports-card listing CSV exporter.

Verified 2026-12-27 UTC against official Help Center and the linked U.S. (non-Coins)
spreadsheet Template and Values tabs, including the spreadsheet data validation:
https://help.whatnot.com/hc/en-us/articles/7440530071821-Bulk-import-products-from-a-CSV-file
https://docs.google.com/spreadsheets/d/1UNxbyQoXjpjuqYcCE_Ie94OTCEB7lXR7Yz84aynILW4/edit
Produces a candidate inventory draft import CSV, not an upload or public listing.
"""
import csv
from decimal import Decimal
import hashlib
import io
from urllib.parse import urlsplit
from marketplace_drafts import rows, txt, sku, unique, money, dollar, quantity, boolean, serialize

HELP = "https://help.whatnot.com/hc/en-us/articles/7440530071821-Bulk-import-products-from-a-CSV-file"
TEMPLATE = "https://docs.google.com/spreadsheets/d/1UNxbyQoXjpjuqYcCE_Ie94OTCEB7lXR7Yz84aynILW4/edit"
HEADERS = (
    "Category", "Sub Category", "Title", "Description", "Quantity", "Type",
    "Price", "Shipping Profile", "Offerable", "Hazmat", "Condition",
    "Cost Per Item", "SKU", *[f"Image URL {n}" for n in range(1, 9)]
)
SUBCATEGORIES = tuple(f"{sport} Singles" for sport in (
    "AFL", "Baseball", "Basketball", "Football", "Hockey", "Rugby", "Soccer",
    "Tennis", "UFC", "Wrestling"))
CONDITIONS = ("Graded", "Raw - Near Mint or Better", "Raw - Excellent", "Raw - Very Good", "Raw - Poor")
US_SHIPPING = (
    "0-1 oz", "1-3 oz", "4-7 oz", "8-11 oz", "12-15 oz", "1 lb", "1-2 lbs",
    "2-3 lbs", "3-4 lbs", "4-6 lbs", "10-14 lbs", "Sports singles (3oz)"
)
LISTING_TYPES = ("Auction", "Buy it Now")

def choices():
    return {
        "subcategories": SUBCATEGORIES, "conditions": CONDITIONS, "shipping_profiles": US_SHIPPING,
        "types": LISTING_TYPES, "source": HELP, "template": TEMPLATE,
        "note": "US sports-card singles only; no mystery products, sealed, breaks or giveaways. Use explicit seller-confirmed condition and packed weight."
    }

def _image_urls(row):
    vals = row.get("images", [])
    if not isinstance(vals, list) or len(vals) > 8:
        raise ValueError("images: supply a list of at most eight original photo URLs")
    seen = set()
    out = []
    for val in vals:
        if not isinstance(val, str):
            raise ValueError("image URL: use plain HTTPS URLs, no local file paths")
        val = txt({"image":val}, "image", 1800)
        try:
            uri = urlsplit(val)
        except ValueError:
            raise ValueError("image URL: malformed HTTPS URL") from None
        if (uri.scheme != "https" or not uri.hostname or uri.username or uri.password or
            uri.query or uri.fragment or uri.hostname in ("localhost", "127.0.0.1", "::1") or
            any(c.isspace() for c in val)):
            raise ValueError("images: use public HTTPS photo URLs without credentials, tokens, local paths, or query strings")
        unique(val, seen, "image URL")
        out.append(val)
    return out

def prepare_whatnot_import(payload):
    if not isinstance(payload, dict):
        raise ValueError("Enter a JSON object")
    seen, output, warnings = set(), [], []
    for i, row in enumerate(rows(payload, "items", 250), 1):
        try:
            product_sku = sku(row)
            unique(product_sku, seen, "SKU")
            title = txt(row, "title", 200)
            description = txt(row, "description", 3000)
            subcategory = txt(row, "subcategory", 80)
            if subcategory not in SUBCATEGORIES:
                raise ValueError("subcategory: choose the exact approved sports-card Singles value")
            condition = txt(row, "condition", 80)
            if condition not in CONDITIONS:
                raise ValueError("condition: choose the actual approved condition, not an inferred grade")
            profile = txt(row, "shipping_profile", 80)
            if profile not in US_SHIPPING:
                raise ValueError("shipping_profile: choose the existing approved US profile from the verified template")
            typ = txt(row, "listing_type", 32)
            if typ not in LISTING_TYPES:
                raise ValueError("listing_type: choose Auction or Buy it Now")
            price = money(row, "price", minimum=Decimal("0.01"))
            count = quantity(row)
            if count < 1:
                raise ValueError("quantity must be positive")
            offerable = boolean(row, "offerable") if "offerable" in row else False
            if offerable and typ != "Buy it Now":
                raise ValueError("Offerable is only for Buy it Now listings")
            cost = money(row, "cost", required=False)
            urls = _image_urls(row)
            if not urls:
                warnings.append(f"{product_sku}: attach original card photos in Seller Hub before publishing")
            else:
                warnings.append(f"{product_sku}: confirm photo URL accessibility and exact card match; images were not uploaded or fetched")
            output.append({
                "Category": "Sports Cards", "Sub Category": subcategory,
                "Title": title, "Description": description, "Quantity": count, "Type": typ,
                "Price": dollar(price), "Shipping Profile": profile,
                "Offerable": "TRUE" if offerable else "FALSE", "Hazmat": "Not Hazmat",
                "Condition": condition, "Cost Per Item": dollar(cost) if cost is not None else "",
                "SKU": product_sku, **{f"Image URL {n}": urls[n-1] if n <= len(urls) else "" for n in range(1, 9)}
            })
        except ValueError as exc:
            raise ValueError(f"Whatnot item {i}: {exc}") from None
    contents = serialize(output, list(HEADERS))
    reader = csv.DictReader(io.StringIO(contents))
    exported = list(reader)
    if tuple(reader.fieldnames or ()) != HEADERS or len(exported) != len(output) or exported != [{k:str(v) for k,v in r.items()} for r in output]:
        raise RuntimeError("Export QA failed: header, row count or field round-trip")
    return {
        "kind": "whatnot-inventory-import",
        "status": "LOCAL CSV GENERATED — no import, listing, show edit, scheduling or publication performed.",
        "rows": len(output), "draft": output, "csv": contents,
        "filename": "apple-dapple-whatnot-inventory-draft.csv",
        "sha256": hashlib.sha256(contents.encode("utf-8")).hexdigest(),
        "qa": {"status": "PASS_LOCAL_VALIDATION", "checks": [
            "Exact official US Whatnot import headers",
            "Approved Sports Cards subcategory, condition, listing type and US weight profile",
            "Distinct SKU, positive quantity and price, valid Offerable; CSV field round-trip checked"
        ], "warnings": warnings, "scope": "Template structure only; verify current platform acceptance, actual packed weight and card condition before importing."},
        "source": HELP, "template": TEMPLATE,
        "next": "On Mac only: Whatnot Seller Hub > Inventory > Import from CSV > select the file and inspect drafts. Each import creates new drafts; do not import twice. Add images and approve exact cards, prices and quantity before publishing. Show scheduling is a separate manual operation."
    }
