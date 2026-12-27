"""Match a register's own column names to the fields the analysis needs."""
import re

from .dates import to_date
from .numbers import to_number

# field: (label, exact names in order of preference, pattern for near matches, words that rule a column out, kind of content)
FIELDS = {
    "value": ("Value (INR)",
              ["value in inr", "taxable value", "value", "amount in lc", "amount in local currency", "assessable value", "basic value",
               "net value", "purchase value", "amount", "total value", "net amount", "amount in inr", "inr value", "invoice value",
               "total amount", "gross amount", "gross total", "spend"],
              r"\b(value|amount|spend|purchases?|gross|total)\b",
              r"gst|\btax\b|cess|discount|freight|usd|eur|foreign|\bfc\b|document currency|qty|quantity|rate|duty|tds|date|\bno\b|order",
              "number"),
    "qty": ("Quantity",
            ["quantity", "qty", "received qty", "qty received", "received quantity", "gr qty", "gr quantity", "invoice qty", "billed quantity",
             "invoiced quantity", "actual quantity", "qty in un of entry", "order quantity"],
            r"\b(qty|quantity|volume|weight)\b", r"value|price|rate|uom|pending|balance|open|reject|short", "number"),
    "price": ("Unit price (INR)",
              ["inr price", "jiig rate", "jisg rate", "rate", "price", "unit price", "unit cost", "net price", "basic rate", "unit rate",
               "rate inr", "price inr", "basic price"],
              r"\b(rate|price|unit cost)\b",
              r"gst|tax|exch|currency|conversion|discount|duty|usd|eur|foreign|\bfc\b|percent|price unit|unit of|value|amount", "number"),
    "vendor": ("Vendor",
               ["vendor name", "supplier name", "name of vendor", "name of supplier", "party name", "vendor", "supplier", "party",
                "creditor", "account name", "name 1", "vendor supplying plant", "particulars"],
               r"\b(vendor|supplier|party|creditor)\b",
               r"code|\bno\b|number|\bid\b|gst|\bpan\b|region|city|state|country|address|group|type|inv|date|ref|mail|phone|item|material",
               "text"),
    "item": ("Item code",
             ["material code", "item no", "item code", "material", "material no", "material number", "part no", "part number", "part code",
              "product code", "sku", "sku code", "article", "article no", "article code"],
             r"\b(material|item|part|product|sku|article)\b.*\b(code|no|number|id)\b",
             r"hsn|sac|group|desc|vendor|supplier|\bpo\b|order|line|serial|\bsl\b|doc|invoice|type", "any"),
    "desc": ("Item description",
             ["description", "material description", "material desc", "item description", "item desc", "item name", "product description",
              "product name", "short text", "description of goods", "name of item", "material text", "item", "particulars"],
             r"desc|short text|item name|goods", r"group|categor|\bgl\b|vendor|supplier|plant|tax|hsn|type|cent", "text"),
    "unit": ("Unit of measure",
             ["uom", "unit of measure", "base unit of measure", "order unit", "unit", "units", "bun", "oun", "unit of entry"],
             r"\buom\b|unit of", r"price|rate|cost|value", "text"),
    "category": ("Category",
                 ["material group desc", "material group description", "gl desc jiig", "category description", "category", "material group",
                  "item group", "stock group", "product group", "commodity", "item category", "sub category", "product category"],
                 r"categor|\bgroup\b|family|commodity", r"vendor|supplier|code|purch|account|tax|rm category|date", "text"),
    "date": ("Date",
             ["posting date", "document date", "invoice date", "bill date", "grn date", "gr date", "date", "voucher date", "purchase date",
              "entry date", "po date", "order date"],
             r"\bdate\b", r"due|deliver|valid|expir|require|pay", "date"),
    "doc": ("Invoice or document no.",
            ["invoice no", "invoice number", "bill no", "bill number", "supplier invoice no", "vendor invoice no", "supplier invoice number",
             "document no", "document number", "material document", "grn no", "grn number", "gr no", "voucher no", "voucher number"],
            r"\b(invoice|bill|document|grn|voucher)\b.*\b(no|number)\b", r"date|type|line|item|\bpo\b|purchas|year|amount|value|qty|ref", "any"),
    "country": ("Vendor country or state",
                ["country", "vendor country", "supplier country", "country of origin", "supplier region 1", "supplier region", "country key",
                 "origin", "vendor region", "region", "state", "vendor state", "supplier state", "place of supply", "location"],
                r"country|origin|region|\bstate\b", r"plant|ship to|code of|gst|date|status", "any"),
    "kind": ("Material type",
             ["rm category", "material type", "material group", "po type", "profit centre desc", "item type", "mtart"],
             r"\b(type|class|segment)\b", r"voucher|doc|movement|vendor|invoice|tax|gst|supply|transaction", "any"),
}
REQUIRED = ("value", "vendor")


def label(f):
    return FIELDS[f][0]


def norm(name):
    return " ".join(re.sub(r"[^a-z0-9%]+", " ", str(name).lower()).split())


EXACT = {f: {n: i for i, n in enumerate(spec[1])} for f, spec in FIELDS.items()}
NEAR = {f: re.compile(spec[2]) for f, spec in FIELDS.items()}
AVOID = {f: re.compile(spec[3]) for f, spec in FIELDS.items()}


def score(f, name):
    n = norm(name)
    if n in EXACT[f]:
        return 100 - EXACT[f][n]
    if NEAR[f].search(n) and not AVOID[f].search(n):
        return 40 - min(len(n), 39) / 10  # shorter names are usually the plainer match
    return 0


def header_score(names):
    """How much a row looks like the header of a purchase register: 2 for a name we know, 1 for a near match."""
    found = {}
    for n in names:
        for f in FIELDS:
            s = score(f, n)
            if s:
                found[f] = max(found.get(f, 0), 2 if s > 60 else 1)
    return sum(found.values())


def _fits(col, kind):
    vals = col.dropna().head(300)
    if vals.empty:
        return False
    if kind == "number":
        return to_number(vals)[0].notna().mean() >= 0.5
    if kind == "date":
        return to_date(vals)[0].notna().mean() >= 0.5
    if kind == "text":
        return vals.astype(str).str.contains(r"[A-Za-z]", regex=True).mean() >= 0.5
    return True


def match(df):
    """{field: column name} for the fields we could find. A column is used once, and its contents have to fit."""
    out, used = {}, set()
    for f, spec in FIELDS.items():
        best = None
        for c in df.columns:
            if c in used:
                continue
            s = score(f, c)
            n = norm(c)
            if s <= 60 and any(n in EXACT[o] for o in FIELDS if o not in (f, "kind")):
                continue  # it is plainly some other field
            if s > (best[0] if best else 0) and _fits(df[c], spec[4]):
                best = (s, c)
        if best:
            out[f] = best[1]
            used.add(best[1])
    return out
