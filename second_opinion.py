"""A second calculator, written apart from the app and sharing none of its code. No pandas: plain loops that follow the
definitions in the README word for word, comparing each line with every other line. Slow, but hard to get wrong.

It is given the clean truth. The app is given a messy file made from the same truth. The two must agree."""
import datetime as dt
import random
from collections import defaultdict
from io import BytesIO, StringIO
from statistics import median

import xlsxwriter

ITEMS = [("P1", "HDPE granules", "KG", "Polymers", 100), ("P2", "PP copolymer", "KG", "Polymers", 90), ("S1", "CRCA sheet", "KG", "Steel", 75),
         ("S2", "HR coil", "KG", "Steel", 60), ("B1", "Ball bearing 6204", "NOS", "Bearings", 95), ("B2", "Taper bearing", "NOS", "Bearings", 260),
         ("M1", "Motor 1 HP", "NOS", "Motors", 4100), ("C1", "Carton 5 ply", "NOS", "Packing", 45), ("O1", "Hydraulic oil", "LTR", "Oils", 180)]
VENDORS = {"Asha Polymers Pvt Ltd": "India", "Bharat Steel Ltd": "India", "Kirana Bearings": "India", "Wuxi Haoda": "China", "Osaka Seiko": "Japan",
           "Total Energies India": "India", "M K Traders": None}
SPELL = {"Asha Polymers Pvt Ltd": ["ASHA POLYMERS PVT. LTD.", "Asha  Polymers Private Limited", "M/s Asha Polymers Pvt Ltd"], "Bharat Steel Ltd": ["BHARAT STEEL LIMITED"]}
HEADERS = {"vendor": ["Vendor Name", "Supplier Name", "Party Name"], "item": ["Material Code", "Item Code", "Part No"], "desc": ["Description", "Material Description"],
           "unit": ["UOM", "Unit"], "category": ["Material Group Desc", "Category"], "qty": ["Quantity", "Qty", "Received Qty"], "price": ["INR Price", "Rate", "Unit Price"],
           "value": ["Value IN INR", "Taxable Value"], "country": ["Country", "Vendor Country"], "date": ["Posting Date", "Invoice Date", "Date"], "doc": ["Invoice No", "Bill No"]}


def truth(rng, n):
    """Clean purchase lines, with real price differences, market drift, returns, typing errors and double entries."""
    out, days = [], (dt.date(2025, 4, 1), rng.choice([80, 200, 360]))
    for i in range(n):
        code, desc, unit, cat, base = rng.choice(ITEMS)
        v = rng.choice(list(VENDORS))
        day = days[0] + dt.timedelta(days=rng.randrange(days[1]))
        price = round(base * (1 + 0.0006 * (day - days[0]).days) * rng.uniform(.9, 1.15), 2)
        qty = rng.choice([1, 5, 10, 25, 100, 100, 500, 1200])
        if rng.random() < .02:
            price = round(price * rng.choice([.01, 12]), 2)
        if rng.random() < .04:
            qty = -qty
        out.append(dict(vendor=v, item=code, desc=desc, unit=unit, category=cat, qty=qty, price=price, value=round(qty * price, 2), country=VENDORS[v], date=day,
                        doc=f"INV{i:04d}"))
    for _ in range(rng.randrange(0, 4)):
        out.append(dict(rng.choice(out)))
    return out


def messy_file(rng, lines):
    """The same purchases the way an ERP export might show them. Returns (file name, bytes, the group each line can be compared in).
    Groups matter only without dates: then lines are compared inside one quarter's sheet, or across the whole file."""
    dated = rng.random() > .2
    cols = ["date"] * dated + [ "doc", "vendor", "item", "desc", "category", "unit", "qty", "price", "value", "country"]
    rng.shuffle(cols)
    heads = {c: rng.choice(HEADERS[c]) for c in cols}
    as_csv = rng.random() < .4
    no_price, dollars, tonnes = rng.random() < .15, rng.random() < .2, rng.random() < .3
    style = rng.choice(["plain", "indian", "rs", "minus", "brackets"]) if as_csv else "number"
    dstyle = rng.choice(["%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%b-%y", "%d/%m/%y", "%Y%m%d"]) if as_csv or rng.random() < .3 else "real"

    def num(x):
        if style == "number":
            return x
        a = f"{abs(x):.2f}"
        if style != "plain":
            whole, dec = a.split(".")
            if len(whole) > 3:
                head, tail = whole[:-3], whole[-3:]
                parts = []
                while head:
                    parts.insert(0, head[-2:])
                    head = head[:-2]
                whole = ",".join(parts) + "," + tail
            a = whole + "." + dec
        a = "Rs. " + a if style == "rs" else a
        return a if x >= 0 else f"({a})" if style == "brackets" else a + "-" if style == "minus" else "-" + a

    def row(x):
        r = dict(x)
        if rng.random() < .15 and x["vendor"] in SPELL:
            r["vendor"] = rng.choice(SPELL[x["vendor"]])
        if x["country"] and rng.random() < .1:
            r["country"] = None
        if no_price:
            r["price"] = None
        elif dollars and x["country"] in ("China", "Japan"):
            r["price"] = round(x["price"] / 85, 2)
        if tonnes and x["unit"] == "KG" and x["qty"] >= 500:
            r["unit"], r["qty"], r["price"] = "MT", x["qty"] / 1000, r["price"] and r["price"] * 1000
        r["date"] = x["date"] if dstyle == "real" else x["date"].strftime(dstyle)
        for c in ("qty", "price", "value"):
            r[c] = None if r[c] is None else num(r[c]) if c != "qty" else r[c]
        return [r[c] for c in cols]

    k = 1 if as_csv else rng.choice([1, 1, 3])
    parts = [lines[i::k] for i in range(k)]
    names = [f"Q{i + 1}" if not dated and rng.random() < .7 else f"Part {i + 1}" for i in range(k)]
    groups = None if dated else [i % k if k > 1 and all(n[0] == "Q" for n in names) else 0 for i in range(len(lines))]
    sheets = []
    for p in parts:
        body = [[heads[c] for c in cols]] + [row(x) for x in p]
        if as_csv and rng.random() < .3:
            body.insert(len(body) // 2, body[0])  # a page break that repeats the header
        if rng.random() < .6:
            t = [None] * len(cols)
            t[cols.index(rng.choice(["vendor", "item", "desc"]))] = rng.choice(["Grand Total", "Total", "TOTAL:"])
            t[cols.index("value")] = num(round(sum(x["value"] for x in p), 2))
            body.append(t)
        if rng.random() < .4:
            body = [["ACME Industries"] + [None] * (len(cols) - 1), ["Purchase register 2025-26"] + [None] * (len(cols) - 1)] + body
        sheets.append(body)
    if as_csv:
        import csv
        f = StringIO()
        csv.writer(f, delimiter=rng.choice([",", ";", "\t"])).writerows([["" if v is None else v for v in r] for r in sheets[0]])
        return "r.csv", f.getvalue().encode(rng.choice(["utf-8", "utf-8-sig", "utf-16"])), groups
    buf = BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    day = wb.add_format({"num_format": "dd-mm-yyyy"})
    for i, body in enumerate(sheets):
        ws = wb.add_worksheet(names[i])
        for a, r in enumerate(body):
            for b, v in enumerate(r):
                if isinstance(v, dt.date):
                    ws.write_datetime(a, b, dt.datetime(v.year, v.month, v.day), day)
                elif v is not None:
                    ws.write(a, b, v)
    wb.close()
    return "r.xlsx", buf.getvalue(), groups


def quarter(d):
    return d.year * 4 + (d.month - 1) // 3


def answer(lines, groups=None):
    """Every figure, from the definitions."""

    def known(j, y, i, x, days=90):
        """Had y already been bought when x was? Without dates: are they in the same group?"""
        return groups[j] == groups[i] if groups else 0 <= (x["date"] - y["date"]).days <= days

    out = dict(spend=sum(x["value"] for x in lines))
    for name, f in (("by_category", "category"), ("by_vendor", "vendor")):
        t = defaultdict(float)
        for x in lines:
            t[x[f]] += x["value"]
        out[name] = dict(t)
    out["imports"] = sum(x["value"] for x in lines if x["country"] in ("China", "Japan"))
    out["unknown"] = sum(x["value"] for x in lines if x["country"] is None)
    ok = []
    for i, x in enumerate(lines):
        if x["qty"] > 0 and x["value"] > 0:
            usual = median(y["price"] for y in lines if y["item"] == x["item"] and y["qty"] > 0 and y["value"] > 0)
            if usual / 3 <= x["price"] <= usual * 3:
                ok.append((i, x))
    out["odd"] = sum(1 for x in lines if x["qty"] > 0) - len(ok)
    gap, ceiling, elsewhere, by_vendor = 0.0, 0.0, 0.0, defaultdict(float)
    for i, x in ok:
        rivals = [(j, y) for j, y in ok if y["item"] == x["item"] and known(j, y, i, x) and y["qty"] <= x["qty"]]
        best = min(y["price"] for _, y in rivals)
        g = (x["price"] - best) * x["qty"]
        gap += g
        x["over"] = g > 0.005
        by_vendor[x["vendor"]] += g
        if groups:  # the smallest order at that price, then the first
            named = min((y["qty"], j, y["vendor"]) for j, y in rivals if y["price"] == best)[2]
        else:       # the latest purchase at that price
            named = max((y["date"], j, y["vendor"]) for j, y in rivals if y["price"] == best)[2]
        if named != x["vendor"]:
            elsewhere += g
        ceiling += (x["price"] - min(y["price"] for _, y in ok if y["item"] == x["item"])) * x["qty"]
    out.update(gap=gap, ceiling=ceiling, elsewhere=elsewhere, gap_by_vendor=dict(by_vendor))
    local = 0.0
    for i, x in ok:
        if x["country"] in ("China", "Japan"):
            home = [y for j, y in ok if y["item"] == x["item"] and y["country"] == "India" and known(j, y, i, x)]
            if home:
                local += (x["price"] - sum(y["price"] * y["qty"] for y in home) / sum(y["qty"] for y in home)) * x["qty"]
    out["local"] = local
    when = [groups[i] if groups else quarter(x["date"]) for i, x in enumerate(lines)]
    qs = sorted(set(when))
    ups = {}
    if qs:
        before = [q for q in sorted({when[i] for i, _ in ok}) if q < qs[-1]]
        if before:
            for code in {x["item"] for _, x in ok}:
                a = [x for i, x in ok if x["item"] == code and when[i] == before[-1]]
                b = [x for i, x in ok if x["item"] == code and when[i] == qs[-1]]
                for v in {x["vendor"] for x in a} & {x["vendor"] for x in b}:  # each vendor against itself
                    mine = [x for x in b if x["vendor"] == v]
                    ups[code] = ups.get(code, 0) + (mean(mine) - mean([x for x in a if x["vendor"] == v])) * sum(x["qty"] for x in mine)
    out["changes"] = ups
    seen, twice = set(), 0.0
    for x in lines:
        k = tuple(x[c] for c in ("vendor", "doc", "item", "desc", "qty", "value", "date"))
        if k in seen:
            twice += x["value"]
        seen.add(k)
    out["twice"] = twice
    out["ok"] = [x for _, x in ok]
    return out


def mean(lines):
    return sum(x["price"] * x["qty"] for x in lines) / sum(x["qty"] for x in lines) if lines else None


def after_talking(ok, vendor, on):
    """What a vendor's prices did after a conversation. ok: the comparable lines, each marked `over` if it cost more than our own price."""
    mine = [x for x in ok if x["vendor"] == vendor]
    items = ({x["item"] for x in mine if x["over"] and x["date"] <= on} or {x["item"] for x in mine if x["over"]} or {x["item"] for x in mine})
    saved, bought, theirs, weight = 0.0, 0.0, 0.0, 0.0
    for code in items:
        past = [x for x in mine if x["item"] == code and x["date"] <= on]
        old = mean([x for x in past if (on - x["date"]).days <= 90])
        if old is None and past:
            last = max(x["date"] for x in past)
            old = mean([x for x in past if x["date"] == last])
        new = [x for x in mine if x["item"] == code and x["date"] > on]
        if old is None or not new:
            continue
        saved += sum((old - x["price"]) * x["qty"] for x in new)
        size = old * sum(x["qty"] for x in new)
        bought += size
        was = now = 0.0
        for v in {x["vendor"] for x in ok} - {vendor}:
            them = [x for x in ok if x["item"] == code and x["vendor"] == v]
            a, b = mean([x for x in them if 0 <= (on - x["date"]).days <= 90]), [x for x in them if x["date"] > on]
            if a and b:
                was += a * sum(x["qty"] for x in b)
                now += sum(x["price"] * x["qty"] for x in b)
        if was:
            theirs += size * (now / was - 1) * 100
            weight += size
    return dict(items=items, saved=saved, bought=bought, others=theirs / weight if weight else None)


def case(seed, n=140):
    rng = random.Random(seed)
    t = truth(rng, n)
    name, data, groups = messy_file(rng, t)
    return name, data, answer(t, groups) | {"dated": groups is None}
