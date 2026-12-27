"""Every figure the site, the workbook and the slides show. Worked out once, so the three always agree.

prepare() judges each purchase line on its own. analyse() only adds lines up, so a figure for one category or one quarter
is always part of the figure for everything.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .clean import NOT_GIVEN, name_id
from .dates import quarter_name

ODD_PRICE = 3        # a price this many times above or below the item's usual one is probably a typo or another unit
LOOK_BACK = 90       # days. An older price than this says little about what the item costs now
LOOSE_CODE = 3       # a code used for more descriptions than this isn't one item
UNITS = {u: k for k, us in {"KG": "KG KGS KGM KILO KILOS KILOGRAM KILOGRAMS", "MT": "MT TO TON TONS TONNE TONNES MTS",
                            "NOS": "NOS NO NO. PCS PC PCE EA EACH PIECE PIECES NUMBER NUMBERS UNIT UNITS", "LTR": "LTR L LT LTRS LITRE LITRES LITER",
                            "MTR": "MTR M MTRS METER METERS METRE METRES"}.items() for u in us.split()}


def pct(a, b):
    return float(a) / float(b) * 100 if b and b > 0 else 0.0


def _shares(s, total):
    return s / total * 100 if total > 0 else s * 0.0


def _commonest(df, by, col):
    """The value of `col` seen most often for each `by`."""
    n = df[df[col].notna()].groupby([by, col], observed=True).size().reset_index(name="n").sort_values(["n", col], ascending=[True, False])
    return n.drop_duplicates(by, keep="last").set_index(by)[col]


def prepare(lines):
    """Judge every line. Adds:
    key     which lines are the same item in the same unit
    best    the lowest price already paid for it, the same day or up to 90 days before, on an order no bigger; best_row is that purchase
    gap     (price - best) x quantity
    ceiling (price - lowest price ever paid) x quantity: the most any negotiation could have found
    local   for imports, (price - average Indian price for the item over the same days) x quantity"""
    df = lines.reset_index(drop=True).copy()
    plain = df["desc"].astype(str).str.casefold().str.replace(r"[^\w]+", " ", regex=True).str.strip()
    loose = plain[df["desc"].notna()].groupby(df["item"]).nunique()
    loose = set(loose[loose > LOOSE_CODE].index)
    name = df["item"].where(df["item"].notna(), df["desc"])
    df["loose"] = df["item"].isin(loose)
    name = name.where(~df["loose"], df["item"].astype(str) + " " + plain)

    unit = df["unit"].map(lambda u: UNITS.get(str(u).upper().strip(), str(u).upper().strip()) if u is not None and u == u else None)
    per = pd.DataFrame({"n": name, "u": unit}).dropna().groupby("n")["u"].agg(["nunique", "first"])
    unit = unit.where(unit.notna(), name.map(per.loc[per["nunique"] == 1, "first"]))
    tonnes = unit.eq("MT") & name.isin(set(name[unit.eq("KG")].dropna()))  # bought both by the tonne and by the kilo
    df.loc[tonnes, "qty"] *= 1000
    df.loc[tonnes, "price"] /= 1000
    df["unit"] = unit.where(~tonnes, "KG").where(unit.notna(), None)
    df["key"] = (name.astype(str) + "\x1f" + df["unit"].fillna("").astype(str)).where(name.notna(), None)

    fair = df["key"].notna() & (df["qty"] > 0) & (df["price"] > 0) & (df["value"] > 0)
    usual = df["price"].where(fair).groupby(df["key"]).transform("median")
    df["odd"] = fair & ((df["price"] > usual * ODD_PRICE) | (df["price"] < usual / ODD_PRICE))
    df["ok"] = fair & ~df["odd"]

    best, row, home = _already_known(df)
    df["best"], df["best_row"] = best, row
    df["gap"] = _money((df["price"] - df["best"]) * df["qty"])
    df["low"] = df["price"].where(df["ok"]).groupby(df["key"]).transform("min").where(df["ok"])
    df["ceiling"] = _money((df["price"] - df["low"]) * df["qty"])
    df["best_vendor"] = df["vendor"].reindex(df["best_row"].to_numpy()).to_numpy()
    df["best_date"] = df["date"].reindex(df["best_row"].to_numpy()).to_numpy()
    df["elsewhere"] = df["gap"].where(df["best_vendor"] != df["vendor"], 0.0)  # the part where another vendor was cheaper
    df["home"] = home.where(df["ok"] & df["origin"].eq("Import"))
    df["local"] = (df["price"] - df["home"]) * df["qty"]
    df["label"] = df["key"].map(_commonest(df, "key", "desc") if df["desc"].notna().any() else {})
    df["label"] = df["label"].where(df["label"].notna(), df["item"])
    return df


def _already_known(df):
    """For each comparable line: the lowest price already paid, which purchase that was, and the average Indian price.

    Already paid means the same day or the LOOK_BACK days before, never later: a buyer can't know tomorrow's price. A file without
    dates has no before and after, so there the lines of one sheet (or of the whole file) are compared with each other.
    Between equal prices the latest purchase is the one named."""
    o = df[df["ok"]]
    best, row = o["price"].copy(), pd.Series(o.index, index=o.index, dtype="float64")
    home = pd.Series(float("nan"), index=o.index)
    if o.empty:
        return best.reindex(df.index), row.reindex(df.index), home.reindex(df.index)
    if df["date"].isna().all():
        t = o.sort_values(["key", "period", "qty", "price"], kind="stable")
        by = [t["key"], t["period"]]
        low = t.groupby(by, sort=False)["price"].cummin()
        fresh = low.ne(low.groupby(by, sort=False).shift())
        best = low
        row = pd.Series(t.index, index=t.index, dtype="float64").where(fresh).groupby(by, sort=False).ffill()
        india = t[t["origin"] == "Domestic"].assign(cost=lambda x: x["price"] * x["qty"]).groupby(["key", "period"])[["cost", "qty"]].sum()
        home = t[["key", "period"]].join((india["cost"] / india["qty"]).rename("home"), on=["key", "period"])["home"]
        return best.reindex(df.index), row.reindex(df.index), home.reindex(df.index)

    o = o[o["date"].notna()]  # a line without a date can't be placed before or after anything
    india = o["origin"].eq("Domestic")
    lines = pd.DataFrame({"item": pd.factorize(o["key"])[0].astype("int64"), "day": (o["date"] - pd.Timestamp("1970-01-01")).dt.days.to_numpy("int64"),
                          "qty": o["qty"].to_numpy("float64"), "price": o["price"].to_numpy("float64"), "pos": np.arange(len(o))})
    lines["india_qty"] = lines["qty"].where(india.to_numpy(), 0.0)
    lines["india_cost"] = lines["india_qty"] * lines["price"]
    # the same item, day and quantity always has the same answer, so each such order is worked out once
    same = ["item", "day", "qty"]
    lines["order"] = lines.groupby(same, sort=False).ngroup()
    u = lines.sort_values(["price", "pos"], ascending=[True, False], kind="stable").drop_duplicates("order").set_index("order")[[*same, "price", "pos"]]
    u = u.join(lines.groupby("order")[["india_qty", "india_cost"]].sum()).sort_values(["item", "day", "pos"])
    at, qty, price = (u["item"] * 1_000_000 + u["day"]).to_numpy(), u["qty"].to_numpy(), u["price"].to_numpy()
    india_qty, india_cost = u["india_qty"].to_numpy(), u["india_cost"].to_numpy()
    start, stop = np.searchsorted(at, at - LOOK_BACK, "left"), np.searchsorted(at, at, "right")
    low, who, avg = price.copy(), np.arange(len(u)), np.full(len(u), np.nan)
    pairs = np.cumsum(stop - start)
    a = 0
    while a < len(u):  # every order against every order before it, a few million pairs at a time
        b = max(a + 1, int(np.searchsorted(pairs, (pairs[a - 1] if a else 0) + 4_000_000, "right")))
        n = (stop - start)[a:b]
        head = np.concatenate([[0], np.cumsum(n)[:-1]])
        me = np.repeat(np.arange(a, b), n)
        other = np.arange(n.sum()) - np.repeat(head, n) + np.repeat(start[a:b], n)
        p = np.where(qty[other] <= qty[me] * (1 + 1e-9), price[other], np.inf)  # 1.1 tonnes and 1,100 kg are the same size
        low[a:b] = np.minimum.reduceat(p, head)
        who[a:b] = np.maximum.reduceat(np.where(p == np.repeat(low[a:b], n), other, -1), head)
        q, cost = np.add.reduceat(india_qty[other], head), np.add.reduceat(india_cost[other], head)
        avg[a:b] = np.divide(cost, q, out=np.full(b - a, np.nan), where=q > 0)
        a = b
    found = pd.DataFrame({"low": low, "row": o.index.to_numpy()[u["pos"].to_numpy()[who]].astype("float64"), "avg": avg}, index=u.index).loc[lines["order"]]
    best.loc[o.index], row.loc[o.index], home.loc[o.index] = found["low"].to_numpy(), found["row"].to_numpy(), found["avg"].to_numpy()
    return best.reindex(df.index), row.reindex(df.index), home.reindex(df.index)


def _money(s):
    return s.where(s.abs() >= 0.005, 0.0).fillna(0.0)


@dataclass
class Results:
    lines: pd.DataFrame
    spend: float
    domestic: float
    imports: float
    unknown: float
    gap: float             # paid above our own price: same item, already bought for less in the 90 days before, on an order no bigger
    elsewhere: float       # the part of that gap where another vendor was the cheaper one
    ceiling: float         # if every line had matched the lowest price ever paid for the item
    odd_lines: int
    dated: bool
    categories: pd.DataFrame
    countries: pd.DataFrame
    items: pd.DataFrame
    vendors: pd.DataFrame
    shares: pd.DataFrame
    leads: pd.DataFrame
    types: pd.DataFrame
    type_categories: pd.DataFrame
    both_sources: pd.DataFrame
    changes: pd.DataFrame
    change_names: tuple
    trend: pd.DataFrame

    @property
    def import_pct(self):
        return pct(self.imports, self.spend)

    @property
    def n_vendors(self):
        return int((self.vendors["vendor"] != NOT_GIVEN).sum())

    def categories_to(self, share=80):
        """How many categories it takes to reach this share of spend."""
        return int((self.categories["running"] < share).sum()) + 1


def period_names(df):
    """{period number: name}, oldest first. Undated lines (-1) have no name."""
    d = df[df["period"] >= 0]
    if d.empty:
        return {}
    if d["quarter"].notna().any():
        return {float(q.ordinal): quarter_name(q) for q in sorted(d["quarter"].dropna().unique())}
    return {float(p): s for p, s in sorted(d.drop_duplicates("period")[["period", "sheet"]].itertuples(index=False))}


def _known_vendors(df, by):
    return df[df["vendor"] != NOT_GIVEN].groupby(by)["vendor"].nunique()


def _items(df):
    """One row per item: what was bought, at what prices, and what was paid above our own price."""
    d = df[df["key"].notna()]
    t = d.groupby("key").agg(item=("item", "first"), label=("label", "first"), unit=("unit", "first"), value=("value", "sum"), lines=("value", "size"),
                             vendors=("vendor", "nunique"), gap=("gap", "sum"), elsewhere=("elsewhere", "sum"), ceiling=("ceiling", "sum"))
    ok = d[d["ok"]].assign(cost=lambda x: x["price"] * x["qty"])
    g = ok.groupby("key")
    t["qty"], t["low"], t["high"] = g["qty"].sum(), g["price"].min(), g["price"].max()
    t["avg"] = g["cost"].sum() / t["qty"]
    t["category"] = _commonest(d, "key", "category")
    worst = ok[ok["gap"] > 0].sort_values("gap", ascending=False).drop_duplicates("key").set_index("key")
    for c in ("vendor", "price", "best", "best_vendor"):
        t["worst_" + c] = worst[c]
    return t.reset_index().sort_values(["gap", "value"], ascending=False, ignore_index=True)


def _changes(df, now):
    """Price now against the period before. Each vendor is compared only with itself: buying more from a dear vendor raises the average
    price, but nobody put a price up. Effect is the change times the quantity bought now."""
    empty = pd.DataFrame(columns=["key", "label", "category", "before", "now", "change", "qty", "effect"])
    earlier = sorted(p for p in df.loc[df["ok"] & (df["period"] >= 0), "period"].unique() if now is not None and p < now)
    if not earlier:
        return empty, ("", "")
    names = period_names(df)
    pair = (names.get(earlier[-1], ""), names.get(now, ""))
    d = df[df["ok"] & df["period"].isin([earlier[-1], now])].assign(cost=lambda x: x["price"] * x["qty"])
    g = d.groupby(["key", "vendor", "period"])[["cost", "qty"]].sum().unstack()
    if ("cost", now) not in g or ("cost", earlier[-1]) not in g:
        return empty, pair
    g = g.dropna()
    t = pd.DataFrame({"now": g["cost"][now], "qty": g["qty"][now], "before": g["cost"][earlier[-1]] / g["qty"][earlier[-1]] * g["qty"][now]})
    t = t.groupby("key").sum()  # what this quarter's purchases cost, and what they would have cost at each vendor's old price
    t["effect"] = t["now"] - t["before"]
    t["change"] = (t["now"] / t["before"] - 1) * 100
    t["now"], t["before"] = t["now"] / t["qty"], t["before"] / t["qty"]
    first = d.drop_duplicates("key").set_index("key")
    t["label"], t["category"] = first["label"], first["category"]
    return t.reset_index().sort_values("effect", ascending=False, ignore_index=True)[empty.columns.tolist()], pair


def analyse(prepared, category=None, period=None):
    """Add up the lines, for everything or for one category or one period."""
    every = prepared if category is None else prepared[prepared["category"] == category]
    df = every if period is None else every[every["period"] == period]
    spend = float(df["value"].sum())
    by_origin = df.groupby("origin")["value"].sum()

    cat = df.pivot_table(index="category", columns="origin", values="value", aggfunc="sum", fill_value=0.0)
    for c in ("Domestic", "Import", "Unknown"):
        if c not in cat:
            cat[c] = 0.0
    cat["value"] = cat[["Domestic", "Import", "Unknown"]].sum(axis=1)
    cat["import_pct"] = (cat["Import"] / cat["value"].where(cat["value"] > 0) * 100).fillna(0).clip(0, 100)
    cat["vendors"] = _known_vendors(df, "category")
    cat["vendors"] = cat["vendors"].fillna(0).astype(int)
    cat["items"] = df.groupby("category")["key"].nunique()
    cat["gap"] = df.groupby("category")["gap"].sum()
    cat = cat.sort_values("value", ascending=False).reset_index()
    cat.columns.name = None
    cat["share"] = _shares(cat["value"], spend)
    cat["running"] = cat["share"].cumsum()

    abroad = df[df["origin"] == "Import"].groupby("country").agg(value=("value", "sum"), vendors=("vendor", "nunique")).reset_index()
    abroad = abroad.sort_values("value", ascending=False, ignore_index=True)
    abroad["share"] = _shares(abroad["value"], spend)

    vc = df.assign(foreign=df["origin"].eq("Import")).groupby(["category", "vendor"]).agg(value=("value", "sum"), abroad=("foreign", "mean")).reset_index()
    vc["abroad"] = vc["abroad"] > 0.5
    vc["category_value"] = vc["category"].map(vc[vc["value"] > 0].groupby("category")["value"].sum())  # net credits can't hold a share
    vc["share"] = (vc["value"].clip(lower=0) / vc["category_value"] * 100).fillna(0)
    vc = vc.sort_values("value", ascending=False, ignore_index=True)
    leads = vc[(vc["vendor"] != NOT_GIVEN) & (vc["value"] > 0)].sort_values(["share", "value"], ascending=False).drop_duplicates("category")
    leads = leads.merge(cat[["category", "vendors"]], on="category").sort_values("category_value", ascending=False, ignore_index=True)

    ven = df.groupby("vendor").agg(value=("value", "sum"), categories=("category", "nunique"), items=("key", "nunique"), lines=("value", "size"),
                                   gap=("gap", "sum"), elsewhere=("elsewhere", "sum"), last=("date", "max")).reset_index()
    known = df[df["origin"] != "Unknown"]
    ven["country"] = ven["vendor"].map(_commonest(known, "vendor", "country") if len(known) else {}).astype(object).fillna(NOT_GIVEN)
    ven = ven.sort_values("value", ascending=False, ignore_index=True)
    ven["share"] = _shares(ven["value"], spend)
    ven["running"] = ven["share"].cumsum()

    types = df.groupby("type").agg(value=("value", "sum"), gap=("gap", "sum"))
    types["vendors"] = _known_vendors(df, "type")
    types["vendors"] = types["vendors"].fillna(0).astype(int)
    types = types.sort_values("value", ascending=False).reset_index()
    types["share"] = _shares(types["value"], spend)
    tc = df.groupby(["type", "category"]).agg(value=("value", "sum")).reset_index()
    tc["vendors"] = [int(v) for v in _known_vendors(df, ["type", "category"]).reindex(pd.MultiIndex.from_frame(tc[["type", "category"]]), fill_value=0)]
    tc = tc.sort_values("value", ascending=False, ignore_index=True)

    imp = df[df["home"].notna()].assign(cost=lambda x: x["price"] * x["qty"], home_cost=lambda x: x["home"] * x["qty"])
    both = imp.groupby("key").agg(label=("label", "first"), category=("category", "first"), qty=("qty", "sum"), cost=("cost", "sum"),
                                  home_cost=("home_cost", "sum"), difference=("local", "sum")).reset_index()
    both["abroad"], both["domestic"] = both["cost"] / both["qty"], both["home_cost"] / both["qty"]
    both = both.drop(columns=["cost", "home_cost"]).sort_values("difference", ascending=False, ignore_index=True)

    in_order = [p for p in sorted(df["period"].unique()) if p >= 0]
    changes, pair = _changes(every, period if period is not None else (in_order[-1] if in_order else None))
    if every["date"].notna().any():
        m = every[every["date"].notna()]
        trend = m.groupby(m["date"].dt.to_period("M")).agg(value=("value", "sum"))
        trend = trend.reindex(pd.period_range(trend.index.min(), trend.index.max(), freq="M"), fill_value=0.0) if len(trend) else trend
        trend = pd.DataFrame({"name": [p.strftime("%b %Y") for p in trend.index], "value": trend["value"].to_numpy(),
                              "period": [float(p.asfreq("Q").ordinal) for p in trend.index]})
    else:
        names = period_names(every)
        s = every.groupby("period")["value"].sum()
        trend = pd.DataFrame([(names[p], float(s[p]), p) for p in names], columns=["name", "value", "period"])
    return Results(df, spend, float(by_origin.get("Domestic", 0)), float(by_origin.get("Import", 0)), float(by_origin.get("Unknown", 0)),
                   float(df["gap"].sum()), float(df["elsewhere"].sum()), float(df["ceiling"].sum()), int(df["odd"].sum()), bool(prepared["date"].notna().any()),
                   cat, abroad, _items(df), ven, vc, leads, types, tc, both, changes, pair, trend)


def skus(df):
    """Every item in every category, for the workbook."""
    s = df.assign(item=df["item"].fillna(NOT_GIVEN), desc=df["desc"].fillna(NOT_GIVEN), cost=(df["price"] * df["qty"]).where(df["qty"] > 0),
                  bought=df["qty"].where((df["qty"] > 0) & (df["price"] > 0)))
    s = s.groupby(["category", "item", "desc"]).agg(value=("value", "sum"), qty=("qty", "sum"), cost=("cost", "sum"), bought=("bought", "sum"),
                                                    vendors=("vendor", "nunique"), gap=("gap", "sum")).reset_index()
    s["avg"] = s["cost"] / s["bought"].where(s["bought"] > 0)
    total = df.groupby("category")["value"].sum()
    s["share"] = (s["value"] / s["category"].map(total.where(total > 0)) * 100).fillna(0)
    return s.drop(columns=["cost", "bought"]).sort_values(["category", "value"], ascending=[True, False], ignore_index=True)


def item_detail(df, key):
    """One item: every comparable purchase, and how its vendors compare."""
    d = df[df["key"] == key]
    ok = d[d["ok"]].assign(cost=lambda x: x["price"] * x["qty"]).sort_values(["date", "period"], kind="stable")
    v = ok.groupby("vendor").agg(cost=("cost", "sum"), qty=("qty", "sum"), low=("price", "min"), last=("price", "last"), when=("date", "last"),
                                 gap=("gap", "sum"), lines=("price", "size")).reset_index()
    v["avg"] = v["cost"] / v["qty"]
    return d, ok, v.sort_values("avg", ignore_index=True)


def vendor_detail(df, vendor):
    """One vendor: what we buy from it, what we paid above our own price, and how its prices moved."""
    d = df[df["vendor"] == vendor]
    ok = d[d["ok"]].assign(cost=lambda x: x["price"] * x["qty"])
    t = d[d["key"].notna()].groupby("key").agg(label=("label", "first"), value=("value", "sum"), gap=("gap", "sum"), elsewhere=("elsewhere", "sum")).reset_index()
    g = ok.groupby("key")
    t["avg"] = t["key"].map(g["cost"].sum() / g["qty"].sum())
    others = df[df["ok"] & (df["vendor"] != vendor) & df["key"].isin(t["key"])].assign(cost=lambda x: x["price"] * x["qty"]).groupby(["key", "vendor"])[["cost", "qty"]].sum()
    others = (others["cost"] / others["qty"]).rename("price").reset_index().sort_values("price").drop_duplicates("key").set_index("key")
    t["other"], t["other_vendor"] = t["key"].map(others["price"]), t["key"].map(others["vendor"])
    ends = ok.groupby(["key", "period"])[["cost", "qty"]].sum()
    ends = (ends["cost"] / ends["qty"]).rename("p").reset_index().sort_values("period")
    ends = ends[ends["period"] >= 0].groupby("key")["p"].agg(["first", "last", "size"])
    t["moved"] = t["key"].map(((ends["last"] / ends["first"] - 1) * 100).where(ends["size"] > 1))
    return d, t.sort_values("value", ascending=False, ignore_index=True)


def actions(r, most=60):
    """What to do next, largest first. Prices are one job for each vendor, because that is who a buyer talks to.
    An item can also appear under a price rise or an Indian alternative, so the amounts don't add up to one saving."""
    floor = 1000.0  # rupees: below this it isn't worth a phone call
    out = []

    def add(kind, target, name, worth, **facts):
        out.append(dict(kind=kind, target=target, name=name, worth=float(worth), **facts))

    over = r.lines[r.lines["gap"] > 0].sort_values("gap", ascending=False)
    worst = over.drop_duplicates("vendor").set_index("vendor")
    by_item = over.groupby(["vendor", "key"]).agg(gap=("gap", "sum"), label=("label", "first")).reset_index().sort_values("gap", ascending=False)
    by_item = by_item.groupby("vendor")["label"].agg(list)
    for vendor, x in over.groupby("vendor").agg(gap=("gap", "sum"), elsewhere=("elsewhere", "sum")).iterrows():
        if x["gap"] >= floor and vendor != NOT_GIVEN:
            w = worst.loc[vendor]
            add("price", ("vendor", vendor), vendor, x["gap"], elsewhere=x["elsewhere"], items=by_item[vendor],
                item=w["label"], paid=w["price"], best=w["best"], other=w["best_vendor"], day=w["best_date"])
    for x in r.changes[(r.changes["effect"] >= floor) & (r.changes["change"] >= 2)].itertuples():
        add("rise", ("item", x.key), x.label, x.effect, before=x.before, now=x.now, change=x.change)
    for x in r.both_sources[r.both_sources["difference"] >= floor].itertuples():
        add("local", ("item", x.key), x.label, x.difference, paid=x.abroad, best=x.domestic)
    again = r.lines[r.lines["again"] & (r.lines["value"] > 0)]
    for v, g in again.groupby("vendor"):
        add("double", ("vendor", v), v, g["value"].sum(), n=len(g), docs=list(g["doc"].unique()[:3]))
    out.sort(key=lambda a: -a["worth"])
    out = out[:most]
    risky = r.leads[(r.leads["vendors"] == 1) & (r.leads["category_value"] >= 0.01 * max(r.spend, 0))]
    for x in risky.head(8).itertuples():
        add("single", ("category", x.category), x.category, x.category_value, vendor=x.vendor)
    return out


# ── after a conversation ──────────────────────────────────────────────────────
def _average(d, by=("key",)):
    by = [d[c] for c in by]
    return (d["price"] * d["qty"]).groupby(by).sum() / d["qty"].groupby(by).sum()


def _old_prices(mine, on):
    """What a vendor charged for each item up to the day we spoke: the average of the last LOOK_BACK days, or else its latest price."""
    past = mine[mine["date"] <= on]
    recent = _average(past[past["date"] >= on - pd.Timedelta(days=LOOK_BACK)])
    last = _average(past[past["date"] == past.groupby("key")["date"].transform("max")])
    return recent.combine_first(last)


def _sellers_before(d, on):
    """Each vendor's own average price for each item over the LOOK_BACK days up to the day we spoke."""
    return _average(d[(d["date"] <= on) & (d["date"] >= on - pd.Timedelta(days=LOOK_BACK))], ("key", "vendor"))


def new_talk(prepared, vendor, on):
    """A record of having spoken to a vendor. The items are those bought from it above our own price. Their old prices are kept, its own
    and other vendors', so a later file that only holds new purchases can still be compared."""
    on = pd.Timestamp(on)
    d = prepared[prepared["vendor"] == vendor]
    dated = prepared["date"].notna().any()
    mine = d[d["ok"] & (d["date"].notna() if dated else True)]
    past = d[~(d["date"] > on)]
    keys = next((k for k in (past.loc[past["gap"] > 0, "key"], d.loc[d["gap"] > 0, "key"], d["key"].dropna()) if len(k)), d["key"])
    old = _old_prices(mine, on) if dated else _average(mine)  # a file without dates was exported before we spoke, so all of it is before
    items = d[d["key"].isin(set(keys))].drop_duplicates("key")
    rest = prepared[prepared["ok"] & (prepared["vendor"] != vendor) & prepared["key"].isin(set(keys))]
    others = {}
    for (k, v), x in (_sellers_before(rest, on) if dated else _average(rest, ("key", "vendor"))).items():
        others.setdefault(k, {})[name_id(v)] = float(x)
    return dict(vendor=vendor, on=on.strftime("%Y-%m-%d"),
                items=[dict(key=k, label=str(n), before=float(old[k]) if k in old.index else None, others=others.get(k, {})) for k, n in zip(items["key"], items["label"])])


def redate(prepared, vendor, talk, on):
    """The same conversation on another day. Prices are looked up again where this file goes back far enough, and kept where it doesn't."""
    new, kept = new_talk(prepared, vendor, on), {x["key"]: x for x in talk["items"]}
    if not any(x["before"] for x in new["items"]):
        return new | {"items": talk["items"]}
    for x in new["items"]:
        if was := kept.get(x["key"]):
            x["before"] = x["before"] or was["before"]
            x["others"] = was.get("others", {}) | x["others"]
    return new


def follow_up(prepared, vendor, talk):
    """What the vendor's prices did after we spoke, for the items we spoke about, and what other vendors' prices did meanwhile.

    Purchases on the day itself count as before. saved is (old price - price paid) x quantity over every purchase since."""
    on = pd.Timestamp(talk["on"])
    d = prepared[prepared["ok"] & prepared["date"].notna() & prepared["key"].isin([x["key"] for x in talk["items"]])]
    mine, rest = d[d["vendor"] == vendor], d[d["vendor"] != vendor]
    new = mine[mine["date"] > on]
    t = pd.DataFrame([(x["key"], x["label"], x["before"]) for x in talk["items"]], columns=["key", "label", "before"]).set_index("key")
    t["before"] = _old_prices(mine, on).reindex(t.index).combine_first(t["before"].astype("float64"))
    t["after"], t["qty"] = _average(new), new.groupby("key")["qty"].sum()
    t["lines"] = new.groupby("key").size()
    # each other vendor against its own old price, so that buying more from a dear one doesn't look like a price rise
    later, seller = rest[rest["date"] > on], ("key", "vendor")
    noted = {(x["key"], v): was for x in talk["items"] for v, was in x.get("others", {}).items()}
    m = pd.DataFrame({"new": _average(later, seller), "qty": later.groupby(list(seller))["qty"].sum()})
    m["old"] = _sellers_before(rest, on).reindex(m.index)
    m["old"] = m["old"].fillna(pd.Series([noted.get((k, name_id(v))) for k, v in m.index], index=m.index, dtype="float64"))
    m = m.dropna()
    m = pd.DataFrame({"old": m["old"] * m["qty"], "new": m["new"] * m["qty"]}).groupby(level=0).sum()
    t["others"] = (m["new"] / m["old"] - 1) * 100
    known = t["before"].notna() & t["after"].notna()
    t["change"] = (t["after"] / t["before"] - 1) * 100
    t["saved"] = ((t["before"] - t["after"]) * t["qty"]).where(known)
    base = (t["before"] * t["qty"]).where(known)
    both = base.where(t["others"].notna())
    change = -pct(t["saved"].sum(), base.sum())
    return dict(items=t.reset_index(), saved=float(t["saved"].sum()), bought=float(base.sum()), change=change,
                state="none" if not known.any() else "down" if change <= -1 else "up" if change >= 1 else "same",
                others=float((both * t["others"]).sum() / both.sum()) if both.sum() > 0 else None,
                still=float(new["gap"].sum()), ends=prepared["date"].max())
