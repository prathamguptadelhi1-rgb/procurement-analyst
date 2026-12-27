"""Turn results into what the page draws. No arithmetic on money happens in the browser: it only shows what is prepared here."""
import hashlib

import pandas as pd

from . import findings
from .analyse import actions, follow_up, item_detail, period_names, vendor_detail
from .clean import NOT_GIVEN, name_id
from .numbers import inr

MOST_ROWS = 3000


def _v(x):
    """Plain values for JSON: no NaN, no numpy, dates as text."""
    if x is None or x is pd.NaT or x != x:
        return None
    if isinstance(x, pd.Timestamp):
        return x.strftime("%Y-%m-%d")
    return x.item() if hasattr(x, "item") else x


def plain(x):
    """The whole page in types a browser can take. One stray numpy value and the page silently doesn't draw."""
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, list | tuple | set):
        return [plain(v) for v in x]
    return _v(x)


def table(cols, frame, target=None, empty="Nothing to show."):
    """cols: [(column of the frame, heading, kind, help)]. target: (kind, column) opens that thing when a row is picked."""
    f = frame.head(MOST_ROWS)
    cols = [c for i, c in enumerate(cols) if i == 0 or not len(f) or f[c[0]].notna().any()]  # an empty column only takes up room
    return dict(cols=[dict(label=c[1], kind=c[2], help=c[3] if len(c) > 3 else "") for c in cols],
                rows=[[_v(x) for x in row] for row in zip(*(f[c[0]] for c in cols))] if len(f) else [],
                open=[[target[0], _v(x)] for x in f[target[1]]] if target else None, more=max(len(frame) - MOST_ROWS, 0), empty=empty)


def action_id(a):
    return hashlib.sha1(repr((a["kind"], a["target"])).encode()).hexdigest()[:12]


def latest_talks(prepared, talks):
    """{vendor as this register spells it: its conversations, newest first}"""
    here = {name_id(v): v for v in prepared["vendor"].unique()}
    out = {}
    for t in sorted(talks, key=lambda t: t["on"], reverse=True):
        if (v := here.get(name_id(t["vendor"]))) is not None:
            out.setdefault(v, []).append(t)
    return out


def work_list(prepared, r, talks, kept=True):
    """The first view: what to do next, then what happened with the vendors already spoken to."""
    ours = latest_talks(prepared, talks)
    jobs, spoken, results = [], [], []
    for a in actions(r):
        if a["kind"] == "price" and a["name"] in ours:
            continue
        do, why, what = findings.action(a, r)
        jobs.append(dict(id=action_id(a), do=do, why=why, worth=a["worth"], what=what, open=list(a["target"]), risk=a["kind"] == "single",
                         vendor=a["name"] if a["kind"] == "price" else None))
    present = set(r.vendors["vendor"])
    for v, ts in ours.items():
        if v not in present:
            continue
        f = follow_up(prepared, v, ts[0])
        line, others = findings.follow_up(f, pd.Timestamp(ts[0]["on"]))
        if f["state"] != "none":
            results.append(f)
        spoken.append(dict(id=ts[0]["id"], vendor=v, on=ts[0]["on"], line=line, others=others, state=f["state"], worth=None if f["state"] == "none" else abs(f["saved"]),
                           what="less than at the old price" if f["saved"] >= 0 else "more than at the old price", open=["vendor", v]))
    spoken.sort(key=lambda x: ({"up": 0, "same": 1, "down": 2, "none": 3}[x["state"]], -(x["worth"] or 0)))
    note = findings.follow_ups(results)
    missing = len({name_id(t["vendor"]) for t in talks}) - len(ours)
    small = []
    if missing:
        small.append(f"{findings.many(missing, 'vendor')} you've spoken to {'is' if missing == 1 else 'are'}n't in this register.")
    if spoken and not kept:
        small.append("This site doesn't keep notes between visits, so these last until you close the page.")
    return plain(dict(id="todo", name="To do", todo=jobs, spoken=spoken, note=note, small=" ".join(small)))


def spend_map(r, most=30, vendors=12):
    """Categories to scale, and inside each one its vendors to scale. Whatever is grouped stays split into Indian and foreign."""
    c = r.categories[r.categories["value"] > 0].reset_index(drop=True)
    big = c[(c["share"] >= 0.7) & (c.index < most)]
    big = c if len(c) - len(big) <= 1 else big
    shares = r.shares[(r.shares["value"] > 0) & r.shares["category"].isin(c["category"])]
    groups = dict(tuple(shares.groupby("category")))

    def rest(g, what):
        out = []
        for abroad, part in g.groupby("abroad"):
            n = part["vendor"].nunique()
            out.append(dict(name=f"{n} {what}", value=float(part["value"].sum()), abroad=bool(abroad), rest=True))
        return out

    out = []
    for x in big.itertuples():
        g = groups.get(x.category)
        if g is not None:
            top = [dict(name=v.vendor, value=float(v.value), abroad=bool(v.abroad)) for v in g.head(vendors).itertuples()]
            out.append(dict(name=x.category, value=float(x.value), vendors=top + rest(g.iloc[vendors:], "others")))
    small = c.drop(big.index)
    if len(small):
        out.append(dict(name=f"{len(small)} smaller", value=float(small["value"].sum()), rest=True, vendors=rest(shares[shares["category"].isin(small["category"])], "vendors")))
    return out


def workspace(prepared, r, every, rep, category, period, done, version):
    """Everything the main page shows. prepared: all judged lines. r: the chosen part. every: the same period without the category filter, for the map."""
    names = period_names(prepared)
    before, now = r.change_names
    cats = r.categories.merge(r.leads[["category", "vendor", "share"]].rename(columns={"vendor": "lead", "share": "lead_share"}), on="category", how="left")
    prices = r.items[r.items["gap"] > 0]
    ch = r.changes[r.changes["effect"].abs() > 0]
    dated = r.vendors["last"].notna().any()
    look = [n for n in rep.notes if n[3]]
    matched = [t for t in rep.totals if t[3]]
    trust = f"{findings.many(rep.tally['used'], 'line')} read"
    if rep.totals and len(matched) == len(rep.totals):
        trust += ", and they add up to the file's own total" if len(rep.totals) == 1 else f", and all {len(rep.totals)} sheets add up to their own totals"
    trust += "." + (f" {findings.many(len(look), 'thing needs', 'things need')} a look." if look else "")
    lead_in = {"categories": findings.categories(r), "vendors": findings.vendors(r), "prices": findings.prices(r), "changes": findings.changes(r),
               "imports": findings.imports(r), "types": findings.types(r)}
    V = ("vendor", "vendor")
    tabs = [
        dict(id="categories", name="Category Spend", say=lead_in["categories"], tables=[table([
            ("category", "Category", "text"), ("value", "Spend", "bar"), ("share", "Share", "pct"), ("vendors", "Vendors", "num"), ("lead", "Largest vendor", "text"),
            ("lead_share", "Its share", "pct", "Share of the category's spend held by its largest vendor"), ("import_pct", "Bought abroad", "pct"),
            ("gap", "Above own price", "money", "Paid above your own price for the same item")], cats, ("category", "category"))]
             if category is None else [table([
                 ("label", "Item", "text"), ("value", "Spend", "bar"), ("vendors", "Vendors", "num"), ("avg", "Average price", "price"), ("unit", "Unit", "text"),
                 ("gap", "Above own price", "money")], r.items.sort_values("value", ascending=False), ("item", "key"))]),
        dict(id="vendors", name="Vendor Analysis", say=lead_in["vendors"], tables=[table([
            ("vendor", "Vendor", "text"), ("value", "Spend", "bar"), ("running", "Running total", "pct", "Share of spend taken by this vendor and all those above it"),
            ("country", "Country", "text"), ("items", "Items", "num"), ("gap", "Above own price", "money", "Paid to this vendor above your own price for the same item"),
            ("elsewhere", "Cheaper elsewhere", "money", "The part of that where another vendor was the cheaper one")]
            + ([("last", "Last bought", "date")] if dated else []), r.vendors, V)]),
        dict(id="prices", name="Price Discovery", say=lead_in["prices"], tables=[
            table([("label", "Item", "text"), ("gap", "Above own price", "bar"), ("low", "Lowest", "price"), ("avg", "Average", "price"), ("high", "Highest", "price"),
                   ("vendors", "Vendors", "num"), ("worst_best_vendor", "Cheapest from", "text", "Who charged the lower price on the largest gap"),
                   ("value", "Spend", "money")], prices, ("item", "key"), "No item was bought above your own price.") | dict(title="Paid above your own price"),
            table([("label", "Item", "text"), ("effect", "Effect on the bill", "signed"), ("change", "Price change", "change"), ("before", before or "Before", "price"),
                   ("now", now or "Now", "price"), ("qty", "Quantity now", "num")], ch.reindex(ch["effect"].abs().sort_values(ascending=False).index), ("item", "key"),
                  "Price changes need the same item bought in two quarters.") | dict(title=f"Price changes since {before}" if before else "Price changes", say=lead_in["changes"])]),
        dict(id="imports", name="Domestic vs Import", say=lead_in["imports"], tables=[
            table([("country", "Country", "text"), ("value", "Spend", "bar"), ("share", "Share of all spend", "pct"), ("vendors", "Vendors", "num")], r.countries,
                  empty="Nothing was bought abroad.") | dict(title="Where imports come from"),
            table([("label", "Item", "text"), ("difference", "Cheaper in India by", "signed", "For the quantity imported. Minus means the import was cheaper"),
                   ("abroad", "Import price", "price"), ("domestic", "Indian price", "price"), ("qty", "Quantity imported", "num")], r.both_sources, ("item", "key"),
                  f"No imported item was also bought in India {findings.when(r)}.") | dict(title="Items bought both abroad and in India")]),
        dict(id="types", name="RM & BP Summary", say=lead_in["types"], tables=[
            table([("type", "Type", "text"), ("value", "Spend", "bar"), ("share", "Share", "pct"), ("vendors", "Vendors", "num"), ("gap", "Above own price", "money")], r.types)
            | dict(title="By material type"),
            table([("type", "Type", "text"), ("category", "Category", "text"), ("value", "Spend", "bar"), ("vendors", "Vendors", "num")], r.type_categories, ("category", "category"))
            | dict(title="Categories in each type")]),
        dict(id="checks", name="Data checks", say=_tally(rep), tables=[
            table([("what", "What we found", "wide"), ("n", "Lines", "num"), ("did", "What we did", "wide")],
                  pd.DataFrame([(("Needs a look: " if n[3] else "") + n[0], n[1], n[2]) for n in sorted(rep.notes, key=lambda n: not n[3])], columns=["what", "n", "did"]),
                  empty="Nothing unusual in this file.") | dict(title="Worth knowing"),
            table([("s", "Sheet", "text"), ("n", "Lines", "num"), ("u", "Status", "text"), ("w", "Why", "wide")],
                  pd.DataFrame([(s, n, "Used" if u else "Not used", w) for s, n, u, w in rep.sheets], columns=["s", "n", "u", "w"])) | dict(title="Sheets")]),
    ]
    find = [["vendor", v, x] for v, x in zip(every.vendors["vendor"], every.vendors["value"].tolist()) if v != NOT_GIVEN]
    find += [["category", c, x] for c, x in zip(every.categories["category"], every.categories["value"].tolist())]
    top = every.items.sort_values("value", ascending=False).head(MOST_ROWS)
    find += [["item", n, x, k, c] for n, x, k, c in zip(top["label"], top["value"].tolist(), top["key"], top["item"].map(_v))]
    return plain(dict(version=version, headline=findings.headline(r) if category is None else f"{inr(r.spend, 1)} spent on {category}", sub=_sub(r, category), trust=trust, map=spend_map(every),
                category=category, period=period, periods=[[k, v] for k, v in names.items()],
                trend=[[a, float(b), c] for a, b, c in r.trend.itertuples(index=False)], tabs=tabs, find=find, done=sorted(done)))


def _sub(r, category):
    parts = []
    if category is not None:
        parts.append(findings.many(r.n_vendors, "vendor"))
    if r.imports > 0:
        parts.append(f"{r.import_pct:.0f}% bought abroad")
    if r.gap > 0:
        parts.append(f"{inr(r.gap, 1)} paid above your own price")
    return ", ".join(parts)


def _tally(rep):
    t = rep.tally
    out = [f"{t['read']:,} lines in the chosen sheets: {t['used']:,} used" + (f", {t['totals']:,} total rows left out" if t["totals"] else "")
           + (f", {t['no value']:,} without a value left out" if t["no value"] else "") + "."]
    for name, own, ours, same in rep.totals:
        if not same:
            out.append(f"{name} says its total is {inr(own)}. Its lines add up to {inr(ours)}.")
    if rep.totals and all(x[3] for x in rep.totals):
        out.append("Our sum matches the total written in the file, for every sheet that has one.")
    return out


def item_page(prepared, r, key):
    d, ok, v = item_detail(prepared, key)
    if d.empty:
        return None
    first = d.iloc[0]
    row = r.items[r.items["key"] == key]
    worst = ok[ok["gap"] > 0].sort_values("gap", ascending=False).head(1)
    say = []
    for w in worst.itertuples():
        who = w.best_vendor if w.best_vendor != w.vendor else "The same vendor"
        say.append(f"The costliest gap: {w.vendor} was paid {findings.price(w.price)}" + (
            f" on {findings.date(w.date)}. {who} had charged {findings.price(w.best)} on {findings.date(w.best_date)}, for an order no bigger." if r.dated else
            f". {findings.when(r).capitalize()}, {who[0].lower() + who[1:] if who == 'The same vendor' else who} charged {findings.price(w.best)} on an order no bigger."))
    if len(ok) > 1500:
        ok = ok.sort_values("qty").tail(1500).sort_values("date")
    dated = ok["date"].notna().any()
    spots = [[_v(x.date) if dated else i, float(x.price), float(x.qty), x.vendor, x.origin == "Import", x.gap > 0] for i, x in enumerate(ok.itertuples())]
    facts = [("Spend", inr(d["value"].sum())), ("Average price", findings.price(ok["cost"].sum() / ok["qty"].sum()) if len(ok) else "–"),
             ("Lowest", findings.price(ok["price"].min()) if len(ok) else "–"), ("Above own price", inr(d["gap"].sum()))]
    where = [str(row["category"].iloc[0]) if len(row) else str(first["category"])]
    if isinstance(first["item"], str) and first["item"] != first["label"]:
        where.append(f"code {first['item']}")
    if isinstance(first["unit"], str):
        where.append(f"priced per {first['unit']}")
    return plain(dict(kind="item", title=str(first["label"]), sub=", ".join(where), facts=facts, say=say, spots=spots, dated=dated, tables=[
        table([("vendor", "Vendor", "text"), ("avg", "Average", "price"), ("low", "Lowest", "price"), ("last", "Latest", "price"), ("cost", "Spend", "money"),
               ("gap", "Above own price", "money")], v, ("vendor", "vendor")) | dict(title="Who charges what")]))


def vendor_page(prepared, r, vendor, talks=()):
    d, t = vendor_detail(prepared, vendor)
    if d.empty:
        return None
    last = d["date"].max()
    facts = [("Spend", inr(d["value"].sum())), ("Share of all spend", f"{d['value'].sum() / prepared['value'].sum() * 100:.1f}%"), ("Above own price", inr(d["gap"].sum())),
             ("Last bought", last.strftime("%d %b %Y") if last is not pd.NaT else "–")]
    ask = t[t["gap"] > 0].sort_values("gap", ascending=False)
    if len(ask):
        gap, other = d["gap"].sum(), d["elsewhere"].sum()
        why = ("Another vendor was cheaper for all of it." if other > 0.995 * gap else "None of it was cheaper elsewhere: this vendor itself had charged less."
               if other < 0.005 * gap else f"For {inr(other)} of it, another vendor was cheaper.")
        say = [f"Paid {inr(gap)} above your own price across {findings.many(len(ask), 'item')}. {why}"]
    else:
        say = ["Nothing bought here was cheaper on a comparable order."]
    up = t[(t["moved"] >= 2)]
    if len(up):
        say.append(f"Prices rose on {findings.many(len(up), 'item')} since the first purchase, most on {up.sort_values('moved').iloc[-1]['label']} ({up['moved'].max():.0f}%).")
    brief = [f"{vendor}", f"Spend {facts[0][1]}, {facts[1][1]} of all purchases. {say[0]}", ""]
    for x in ask.head(8).itertuples():
        brief.append(f"- {x.label}: we pay {findings.price(x.avg)} on average" + (f", {x.other_vendor} averages {findings.price(x.other)}" if x.other == x.other and x.other < x.avg else "")
                     + (f", price moved {x.moved:+.0f}%" if x.moved == x.moved else "") + f". Gap {inr(x.gap)}.")
    ts = latest_talks(prepared, talks).get(vendor, [])
    since = None
    if ts:
        f = follow_up(prepared, vendor, ts[0])
        line, others = findings.follow_up(f, pd.Timestamp(ts[0]["on"]))
        rows = f["items"][f["items"]["saved"].notna()].sort_values("saved", ascending=False)
        older = [findings.date(pd.Timestamp(t["on"])) for t in ts[1:]]
        since = dict(title=f"Since you spoke on {findings.date(pd.Timestamp(ts[0]['on']))}", say=[x for x in (line, others) if x]
                     + ([f"You also spoke on {findings.listed(older)}."] if older else []),
                     table=table([("label", "Item", "text"), ("before", "Old price", "price", "Average of the 90 days before you spoke, or the last price before that"),
                                  ("after", "Since", "price"), ("change", "Change", "change"), ("others", "Others", "change", "What other vendors' prices for this item did over the same time"),
                                  ("saved", "Paid less by", "money")], rows, ("item", "key")) if len(rows) else None)
    where = d["country"].mode().iloc[0]
    return plain(dict(kind="vendor", title=vendor, sub=", ".join([str(where)] * (where != NOT_GIVEN) + [findings.listed(d.groupby("category")["value"].sum().sort_values(ascending=False).index)]),
                facts=facts, say=say, brief="\n".join(brief), vendor=vendor, since=since, tables=[
        table([("label", "Item", "text"), ("avg", "You pay", "price"), ("other", "Others", "price", "Lowest average price from another vendor, over the whole file"),
               ("other_vendor", "Who", "text"), ("gap", "Above own", "money", "Paid above your own price for the same item"), ("moved", "Moved", "change", "Price in the first quarter bought against the latest"),
               ("value", "Spend", "money")], t, ("item", "key"))
        | dict(title="What you buy from them")]))
