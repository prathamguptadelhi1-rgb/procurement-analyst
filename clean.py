"""Turn matched sheets into one clean list of purchase lines, and keep a note of everything left out or unsure."""
import re
from dataclasses import dataclass, field

import pandas as pd

from . import places
from .columns import FIELDS, REQUIRED, label, match, norm
from .dates import PERIOD_SHEET, to_date
from .numbers import inr, to_number

NOT_GIVEN = "Not given"
TEXT = ["vendor", "item", "desc", "category", "country", "unit", "kind", "doc"]
CURRENCY = {"currency", "crcy", "curr", "document currency", "currency key", "waers", "doc currency"}
BLANKS = {"", "nan", "none", "null", "n/a", "na", "unspecified", "unknown", "not specified", "#n/a", "-", "not assigned"}

# Sheet names that usually hold summaries or purchases outside the register. Off by default; the user can tick them.
SIDE_SHEET = re.compile(r"summary|capital|capex|master|index|cover|pivot|chart|instruction|template|readme|lookup|config|cogs|"
                        r"reco|png|direct\s*book|revised", re.I)
TOTAL_WORD = re.compile(r"\btotals?\b", re.I)
TOTAL_ONLY = re.compile(r"\W*(grand|sub|net|overall|page|report|overall result|result)?[\s-]*(totals?|result)\W*", re.I)

# Material type: first by the register's own code, then by words in the category, then by words in the description.
TYPE_CODES = {"RM": "RM", "BP": "BP", "BOP": "BP", "PM": "Packaging", "JW": "Jobwork", "SFG": "BP", "SEMI": "BP", "ROH": "RM",
              "HALB": "BP", "VERP": "Packaging", "HIBE": "Consumables", "ERSA": "Consumables", "DIEN": "Services"}
TYPE_WORDS = [(t, re.compile(r"\b(" + w + ")", re.I)) for t, w in [
    ("RM", r"raw mat|roh\b|hdpe|ldpe|lldpe|pp\b|abs\b|pet\b|tpe\b|resin|polym|granu|elastomer|derlin|delrin|melamine|steel|alumin|"
           r"nylon|polycarbonate|acrylic|foam|rubber|fibre|fiber|copper|brass|zinc"),
    ("BP", r"bought|bop\b|purch\w* part|component|bearing|fastener|gasket|seals?\b|filter|pump|motor|gear|spring|wheel|castor|"
           r"machined|wood|board"),
    ("Packaging", r"pack|carton|box(es)?\b|pouch|label|films?\b|bags?\b|foil|corrugat|tape|strap|wrap|liner|pallet|drum|cans?\b|"
                  r"bottle|sticker|documenta"),
    ("Consumables", r"chem|solvent|lubric|oils?\b|grease|paint|coat|clean|deterg|spare|maint|tools?\b|consum|o-?ring|belt|hose|"
                    r"cable|wire|electrode"),
    ("Services", r"service|labour|transpor|freight|logistic|utilit|electricity|electric\b|water|gas(es)?\b|rent(al)?s?\b|repair"),
    ("Capital", r"capital|mould|machine|equip|instrum|jigs?\b|fixture|cpt\b|plant"),
]]


@dataclass
class Report:
    sheets: list = field(default_factory=list)   # (sheet, lines, used?, why)
    notes: list = field(default_factory=list)    # (what was found, lines affected, what was done, does it need a look?)
    tally: dict = field(default_factory=dict)    # every line read is either used or left out for a stated reason
    totals: list = field(default_factory=list)   # (sheet, the file's own total, our sum of its lines, do they agree?)

    def note(self, what, n, did, look=False):
        if n:
            self.notes.append((what, int(n), did, look))


def text(col):
    """Clean text; codes that Excel stored as numbers lose their .0"""
    uniq = pd.unique(col)
    fixed = {}
    for v in uniq:
        if v is None or v != v:
            continue
        s = str(int(v)) if isinstance(v, float) and v.is_integer() else " ".join(str(v).split())
        if s.lower() not in BLANKS:
            fixed[v] = s
    return col.map(fixed).astype(object).where(lambda s: s.notna(), None)


def usable(m):
    return all(f in m for f in REQUIRED) and any(f in m for f in ("item", "desc", "category"))


def survey(sheets):
    """Match columns sheet by sheet and suggest which sheets to use: [(sheet, columns matched, use it?, why)]."""
    rows, tables = [], {}
    for s in sheets:
        if s.df.empty:
            rows.append([s, {}, False, "Empty, or no table found"])
            continue
        m = match(s.df)
        if not usable(m):
            missing = [label(f) for f in REQUIRED if f not in m] or ["an item, description or category"]
            why, use = "No column found for " + " or ".join(missing), False
        elif s.hidden:
            why, use = "Hidden in Excel", False
        elif len(sheets) > 1 and SIDE_SHEET.search(s.name):
            why, use = "The name suggests a summary or a side list", False
        else:
            why, use = "", True
            tables[s.name] = _signature(s.df, m)
        rows.append([s, m, use, why])
    # a full-year sheet next to its quarters would count every purchase twice
    for s, m, use, _ in sorted(rows, key=lambda r: -len(r[0].df)):
        if not use or len(tables) < 2:
            continue
        rest = pd.concat([t for n, t in tables.items() if n != s.name]).value_counts()
        mine = tables[s.name].value_counts()
        share = pd.concat([mine, rest.reindex(mine.index, fill_value=0)], axis=1).min(axis=1).sum() / max(len(tables[s.name]), 1)
        if share >= 0.9:
            row = next(r for r in rows if r[0] is s)
            row[2], row[3] = False, f"{share:.0%} of its lines are already in the other sheets"
            del tables[s.name]
    return rows


def _signature(df, m):
    """One number per line, to spot the same purchase in two sheets."""
    parts = pd.DataFrame({f: (to_number(df[m[f]])[0].round(2) if FIELDS[f][4] == "number" else to_date(df[m[f]])[0] if f == "date"
                              else text(df[m[f]]).astype(str).str.lower())
                          for f in ("vendor", "item", "desc", "qty", "value", "date", "doc") if f in m})
    parts = parts[parts["value"].notna()]
    return pd.util.hash_pandas_object(parts, index=False)


def name_id(name, company=True):
    """The same text for every spelling of a name."""
    k = re.sub(r"[^\w]+", " ", name.casefold().replace("&", " and ")).strip() or name
    if company:
        k = re.sub(r"^m s ", "", k)
        k = re.sub(r"\bprivate\b", "pvt", re.sub(r"\blimited\b", "ltd", k))
        k = re.sub(r"\bpvt ltd\b", "pvtltd", k)
    return k


def _join_spellings(col, companies=False):
    """Map different spellings of one name to the commonest: 'ASHA POLYMERS PVT. LTD.' and 'Asha Polymers Private Limited'."""
    counts = col.dropna().value_counts()
    keys = {}
    for name in counts.index:
        keys.setdefault(name_id(name, companies), []).append(name)
    swap = {n: names[0] for names in keys.values() for n in names[1:]}
    return (col.map(lambda v: swap.get(v, v)) if swap else col), swap


def origins(col):
    """(origin, country name) for each line. Blank or unrecognised places stay 'Unknown' instead of counting as imports."""
    uniq = [u for u in pd.unique(col) if u is not None and u == u]
    codes = {u.upper() for u in uniq if len(u) == 2 and u.isalpha()}
    by_country = {v.lower(): k for k, v in places.COUNTRIES.items()} | places.ALIASES
    only_state, only_country = codes - set(places.COUNTRIES), codes - places.STATE_CODES
    # MH, TN, CH and others are both Indian states and countries: let the rest of the column decide which it holds
    codes_are_countries = "IN" in codes or bool(only_country and not only_state)
    numeric = [u for u in uniq if u.isdigit()]
    gst_codes = bool(numeric) and len(numeric) >= 0.8 * len(uniq) and all(int(u) <= 38 or int(u) == 97 for u in numeric)
    out = {}
    for u in uniq:
        n = norm(u)
        if len(u) == 2 and u.isalpha():
            c = u.upper()
            if codes_are_countries:
                code = c if c in places.COUNTRIES else None
            else:
                code = "IN" if c in places.STATE_CODES or c == "IN" else (c if c in places.COUNTRIES else None)
        elif n in ("india", "ind", "bharat", "domestic", "local", "indigenous") or n in places.STATES or n in places.CITIES:
            code = "IN"
        elif gst_codes and u.isdigit():
            code = "IN"
        elif n in ("import", "imported", "foreign", "overseas"):
            code = "??"
        else:
            code = by_country.get(u.strip().lower()) or by_country.get(n)
            if code is None:  # "Pune, Maharashtra" or "Shenzhen, China"
                parts = [norm(p) for p in re.split(r"[,/()\-]", u)]
                if any(p in places.STATES or p in places.CITIES or p == "india" for p in parts):
                    code = "IN"
                else:
                    code = next((by_country[p] for p in parts if p in by_country), None)
        out[u] = (("Domestic", "India") if code == "IN" else ("Import", "Country not named") if code == "??"
                  else ("Import", places.COUNTRIES[code]) if code else ("Unknown", u))
    blank = ("Unknown", NOT_GIVEN)
    pairs = [out.get(v, blank) if v is not None else blank for v in col]
    return [p[0] for p in pairs], [p[1] for p in pairs], [u for u in uniq if out[u][0] == "Unknown"]


def material_type(kind, category, desc):
    """RM, BP, Packaging and so on. The register's own code wins, then the category's words, then the description's."""
    code = str(kind or "").strip().upper()
    if code in TYPE_CODES:
        return TYPE_CODES[code]
    for words in (kind, category, desc):
        if words:
            for t, rx in TYPE_WORDS:
                if rx.search(words):
                    return t
    return "Others"


def _other_currency(raw, m):
    """Lines in another currency, when the value column doesn't say it is in rupees."""
    col = next((c for c in raw.columns if norm(c) in CURRENCY), None)
    if col is None or re.search(r"\b(inr|lc|local|rs|rupees?)\b", norm(m["value"])):
        return 0, []
    cur = text(raw[col])
    odd = cur.notna() & ~cur.astype(str).str.upper().isin(["INR", "RS", "RS.", "₹", "RUPEES"])
    return int(odd.sum()), list(pd.unique(cur[odd]))[:3]


def combine(chosen, fill_down=False):
    """Purchase lines from [(sheet, columns matched)], plus a report of what was left out and what is unsure.
    fill_down: vendor and category are written only on the first line of each group, so repeat them down the blanks."""
    rep, frames = Report(), []
    n_read = n_total = 0
    for s, m in chosen:
        raw = s.df
        n_read += len(raw)
        d = pd.DataFrame(index=raw.index)
        for f in FIELDS:
            if f not in m or m[f] not in raw.columns:
                d[f] = None if f in TEXT else pd.Series(pd.NaT, raw.index, "datetime64[ns]") if f == "date" else float("nan")
            elif f in TEXT:
                d[f] = text(raw[m[f]])
            elif f == "date":
                d[f], n_bad = to_date(raw[m[f]])
                n_bad -= int((raw[m[f]].astype(str).map(norm) == norm(m[f])).sum())
                rep.note(f"Dates that couldn't be read in {s.name}", n_bad, "Counted in spend, but not compared on price")
            else:
                nums, n_bad, eg = to_number(raw[m[f]])
                d[f] = nums
                # a page break in SAP output repeats the header; that isn't a bad number
                repeats = int((raw[m[f]].astype(str).map(norm) == norm(m[f])).sum())
                rep.note(f"{label(f)} couldn't be read as a number in {s.name} (for example {', '.join(map(repr, eg))})", n_bad - repeats,
                         "Left out" if f == "value" else "Treated as blank")
        ids = d[[f for f in ("vendor", "item", "desc", "category") if f in m]].notna().sum(axis=1)
        total_words = pd.Series(False, index=raw.index)
        few = raw.index[ids <= 1]  # only a line that names almost nothing can be a total
        for c in raw.columns:
            t = raw.loc[few, c]
            t = t[t.map(lambda v: isinstance(v, str))]
            # "Grand Total" is a total row. "Asha Polymers Total" is too, unless the line has a price, as a real purchase would.
            hit = t[t.str.fullmatch(TOTAL_ONLY) | (t.str.contains(TOTAL_WORD, regex=True) & d.loc[t.index, "price"].isna())]
            total_words.loc[hit.index] = True
        nameless = d.index[ids.eq(0) & d["value"].notna() & ~total_words]
        for i in nameless if len(nameless) <= 200 else nameless[-5:]:  # a total with no label: equal to everything above it
            lines = d.loc[:i, "value"].iloc[:-1][~total_words.loc[:i].iloc[:-1]].dropna()
            above = lines.sum()
            if len(lines) >= 3 and above and abs(d.at[i, "value"] - above) <= 0.005 * abs(above):
                total_words[i] = True
        rep.note(f"Total rows in {s.name}", (total_words & d["value"].notna()).sum(), "Left out, so nothing is counted twice")
        _check_total(rep, s.name, d, total_words)
        n_total += int(total_words.sum())
        n, eg = _other_currency(raw[~total_words], m)
        rep.note(f"Lines in {s.name} marked {', '.join(eg)}, while “{m['value']}” doesn't say it is in rupees", n,
                 "Added as if they were rupees. Pick a rupee column, or spend will be wrong", True)
        if re.search(r"\b(gross|invoice|total)\b", norm(m["value"])) and any(re.search(r"gst|\btax", norm(c)) for c in raw.columns):
            rep.note(f"“{m['value']}” in {s.name} may include GST", len(raw), "Used as it is. Pick the taxable value if there is one", True)
        d = d[~total_words].copy()
        if fill_down:
            d[["vendor", "category"]] = d[["vendor", "category"]].ffill()
        d["sheet"] = s.name
        frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    empty = df["value"].isna() | df["value"].eq(0)
    rep.note("Lines with no value or a value of zero", empty.sum(), "Left out")
    df = df[~empty].reset_index(drop=True)
    rep.tally = {"read": n_read, "totals": n_total, "no value": int(empty.sum()), "used": len(df)}
    if df.empty:
        return df, rep
    credits = df["value"] < 0
    rep.note(f"Credit notes and returns worth {inr(-df.loc[credits, 'value'].sum())}", credits.sum(), "Taken off spend")
    rep.note("Lines where quantity and value have opposite signs", ((df["qty"] * df["value"]) < 0).sum(), "Kept at the value given")
    df["vendor"], swaps = _join_spellings(df["vendor"], companies=True)
    if swaps:
        eg = next(iter(swaps.items()))
        rep.note(f"Vendor names spelled more than one way (for example {eg[0]!r} and {eg[1]!r})", len(swaps), "Joined under the commonest spelling")
    df["category"], _ = _join_spellings(df["category"])
    # the same item, quantity and value twice under one invoice number. Without invoice numbers a repeat order looks the same, so don't accuse it
    df["again"] = df["doc"].notna() & df.duplicated(["vendor", "doc", "item", "desc", "qty", "value", "date"])
    rep.note(f"Lines entered twice under one invoice number, worth {inr(df.loc[df['again'], 'value'].sum())}", df["again"].sum(),
             "Kept in spend. Check for double payment", True)
    for f, what in (("vendor", "Lines with no vendor"), ("category", "Lines with no category")):
        n = df[f].isna().sum()
        rep.note(what, n, f"Shown as “{NOT_GIVEN}”" + (". If names are only on the first line of each group, turn on “Fill names down”"
                                                        if n > 0.2 * len(df) else ""), n > 0.2 * len(df))
    known = df[df["country"].notna() & df["vendor"].notna()].groupby("vendor")["country"].agg(["nunique", "first"])
    only = known.loc[known["nunique"] == 1, "first"]
    gap = df["country"].isna() & df["vendor"].isin(only.index)
    df.loc[gap, "country"] = df.loc[gap, "vendor"].map(only)
    rep.note("Lines with a blank country", gap.sum(), "Filled from the same vendor's other lines")

    df["origin"], df["country"], odd = origins(df["country"])
    unknown = df["origin"].eq("Unknown")
    rep.note("Lines with no country, or one we don't recognise" + (f" (for example {', '.join(map(repr, odd[:3]))})" if odd else ""),
             unknown.sum(), "Shown as unknown, not counted as imports", unknown.mean() > 0.2)
    both = df[df["origin"] != "Unknown"].groupby("vendor")["origin"].nunique()
    rep.note(f"Vendors shown both in India and abroad ({', '.join(map(str, both[both > 1].index[:2]))})", (both > 1).sum(), "Each line keeps its own country")

    _prices(df, rep)
    combos = df[["kind", "category", "desc"]].drop_duplicates()
    combos["type"] = [material_type(*r) for r in combos.itertuples(index=False)]
    df = df.merge(combos, on=["kind", "category", "desc"], how="left")
    rep.note("Lines whose material type couldn't be told from their words", df["type"].eq("Others").sum(), "Shown as “Others”")
    for f in ("vendor", "category"):
        df[f] = df[f].fillna(NOT_GIVEN)
    _periods(df, rep)
    return df, rep


def _check_total(rep, name, d, is_total):
    """Compare our sum with the file's own total row. When they agree, every line of the sheet has been read right."""
    theirs = d.loc[is_total, "value"].dropna()
    if theirs.empty:
        return
    ours = float(d.loc[~is_total, "value"].sum())
    near = theirs[(theirs - ours).abs() <= max(1.0, 1e-6 * abs(ours))]
    own = float(near.iloc[0] if len(near) else theirs.loc[theirs.abs().idxmax()])
    rep.totals.append((name, own, ours, bool(len(near))))
    rep.note(f"{name}'s own total is {inr(own)}, but its lines add up to {inr(ours)}", 0 if len(near) else 1, "We use the lines. Check for missing rows", True)


def _periods(df, rep):
    """The quarter each line belongs to: from its date, or else from sheet names such as Q1 or April."""
    df["quarter"] = df["date"].dt.to_period("Q")
    df["period"] = df["quarter"].map(lambda p: p.ordinal if p is not pd.NaT else None).astype("float64")
    if df["date"].isna().all():
        sheets = list(dict.fromkeys(df["sheet"]))
        if len(sheets) > 1 and all(PERIOD_SHEET.search(x) for x in sheets):
            df["period"] = df["sheet"].map({x: float(i) for i, x in enumerate(sheets)})
            rep.note("No dates found", len(df), "Prices are compared within each sheet, since the sheets look like periods")
        else:
            rep.note("No dates found", len(df), "Prices are compared across the whole file, so market price changes can look like gaps", True)
    df["period"] = df["period"].fillna(-1.0)


def _prices(df, rep):
    """Unit price in rupees for each line. Value ÷ quantity always is one; the price column may be in dollars, or before tax.
    So the price column is used only where it agrees with value ÷ quantity, and then because it isn't rounded."""
    implied = (df["value"] / df["qty"]).where(df["qty"].ne(0))
    given = df["price"].where(df["price"] > 0)
    agrees = ((given * df["qty"] - df["value"]).abs() <= (0.01 * df["value"].abs()).clip(lower=1.0)) & implied.gt(0)
    differs = given.notna() & implied.gt(0) & ~agrees
    rep.note("Lines where price × quantity isn't the value", differs.sum(), "Unit price taken as value ÷ quantity, so it is always in rupees")
    rep.note("Lines with no unit price", (given.isna() & implied.gt(0)).sum(), "Worked out as value ÷ quantity")
    rep.note("Lines with no usable quantity", (~implied.gt(0) & df["value"].gt(0)).sum(), "Counted in spend, but not in price comparisons")
    df["price"] = given.where(agrees, implied.where(implied > 0))
