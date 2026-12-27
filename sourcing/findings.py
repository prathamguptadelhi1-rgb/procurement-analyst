"""What the figures say, in sentences. The site and the slides use the same ones, and each comes from the register itself."""
from .analyse import LOOK_BACK, ODD_PRICE, pct
from .clean import NOT_GIVEN
from .numbers import inr


def listed(names, n=3):
    names = [str(x) for x in names]
    extra = len(names) - n
    if extra > 0:
        return ", ".join(names[:n]) + f" and {extra} more"
    return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else "".join(names)


def many(n, one, more=None):
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def price(x):
    return f"₹{x:,.2f}" if x < 1000 else inr(x)


def date(d):
    return f"{d.day} {d.strftime('%b %Y')}"


def when(r):
    """How prices were kept comparable, in words that fit this register."""
    return f"in the {LOOK_BACK} days before" if r.dated else "in the same sheet" if (r.lines["period"] >= 0).any() else "in this file"


def headline(r):
    return f"{inr(r.spend, 1)} spent with {many(r.n_vendors, 'vendor')}"


def categories(r):
    c = r.categories
    top = c.head(3)
    out = [f"{listed(top['category'])} {'is' if len(top) == 1 else 'are'} {top['share'].sum():.0f}% of spend."]
    k = r.categories_to(80)
    if len(c) >= 4 and k < len(c) and r.spend > 0:
        out.append(f"{k} of {len(c)} categories take 80% of it.")
    return out


def vendors(r):
    out = []
    v = r.vendors[r.vendors["vendor"] != NOT_GIVEN]
    n = int((v["running"] < 80).sum()) + 1
    if len(v) > 5 and n < len(v):
        out.append(f"{many(n, 'vendor takes', 'vendors take')} 80% of spend. The other {len(v) - n:,} share the rest.")
    one = r.leads[r.leads["vendors"] == 1]
    if len(one):
        out.append(f"{many(len(one), 'category buys', 'categories buy')} from a single vendor, worth {inr(one['category_value'].sum())}: "
                   f"{listed(one['category'])}.")
    high = r.leads[(r.leads["vendors"] > 1) & (r.leads["share"] > 70)]
    if len(high):
        out.append(f"In {many(len(high), 'more category', 'more categories')} one vendor holds over 70%: {listed(high['category'])}.")
    if not len(one) and not len(high):
        out.append("No category depends on one vendor for more than 70% of its spend.")
    return out


def prices(r):
    if not r.lines["ok"].any():
        return ["Prices can't be compared. This needs an item code or description, and quantities."]
    if r.gap <= 0:
        out = [f"No order cost more than you had already paid for the same item {when(r)}, on an order no bigger." if r.dated else
               f"No order cost more than another for the same item {when(r)}, on an order no bigger."]
    else:
        out = [f"{inr(r.gap)} was paid above your own price: "
               + ("you had already paid less for the same item" if r.dated else "the same item cost less") + f" {when(r)}, on an order no bigger."]
        if r.elsewhere > 0:
            rest = r.gap - r.elsewhere
            out.append(f"For {inr(r.elsewhere)} of that, another vendor was cheaper."
                       + (f" For {inr(rest)}, it was the same vendor charging different prices." if rest > 0.005 * r.gap else ""))
    if r.ceiling > r.gap:
        out.append(f"Matching the lowest price ever paid on every order would save {inr(r.ceiling)}. That ignores order size and market prices, so treat it as out of reach.")
    if not r.dated:
        out.append("The file has no dates, so a cheaper order may have come later, and a fall in market prices can look like a gap.")
    if r.odd_lines:
        out.append(f"{many(r.odd_lines, 'line')} priced over {ODD_PRICE} times above or below the item's usual price "
                   f"{'is' if r.odd_lines == 1 else 'are'} left out as likely typing errors.")
    return out


def changes(r):
    before, now = r.change_names
    c = r.changes
    if not before:
        return ["Price changes need purchases in at least two quarters."]
    if c.empty:
        return [f"No item was bought from the same vendor in both {before} and {now}."]
    up, down = c[c["effect"] > 0], c[c["effect"] < 0]
    return [f"Since {before}, {many(len(up), 'item')} got dearer, adding {inr(up['effect'].sum())} to {now}'s bill. "
            f"{many(len(down), 'item')} got cheaper, taking off {inr(-down['effect'].sum())}. Each vendor is compared with its own earlier price."]


def imports(r):
    out = []
    if r.imports > 0:
        top = r.countries.iloc[0]
        out.append(f"{inr(r.imports)} was bought abroad, {r.import_pct:.0f}% of spend. "
                   f"{top['country']} is the largest source, at {top['share']:.0f}% of all spend.")
        b = r.both_sources
        cheaper = b[b["difference"] > 0]
        if len(cheaper):
            out.append(f"{many(len(b), 'imported item was', 'imported items were')} also bought in India {when(r)}. Indian vendors were cheaper on "
                       f"{len(cheaper)}, by {inr(cheaper['difference'].sum())} for the quantity imported.")
        elif len(b):
            out.append(f"{many(len(b), 'imported item was', 'imported items were')} also bought in India {when(r)}. The Indian price wasn't lower on any of them.")
        else:
            out.append(f"No imported item was also bought in India {when(r)}, so this register can't show what buying in India would save.")
    elif r.unknown < r.spend:
        out.append("No purchases from abroad in this register.")
    if r.unknown > 0:
        out.append(f"{inr(r.unknown)} ({pct(r.unknown, r.spend):.0f}% of spend) has no country we can read. It isn't counted as imports.")
    return out


def types(r):
    t = r.types.set_index("type")
    out = []
    for k, words in (("RM", "Raw material"), ("BP", "Bought-out parts"), ("Packaging", "Packaging")):
        if k in t.index and t.at[k, "value"] > 0:
            out.append(f"{words}: {inr(t.at[k, 'value'])}, {t.at[k, 'share']:.0f}% of spend, from {many(int(t.at[k, 'vendors']), 'vendor')}.")
    if "Others" in t.index and t.at["Others", "share"] >= 1:
        out.append(f"{t.at['Others', 'share']:.0f}% of spend couldn't be sorted by type from its category or description.")
    return out


def action(a, r):
    """(what to do, why, what the amount is) for one entry of the work list."""
    k = a["kind"]
    if k == "price":
        n, other = len(a["items"]), a["other"] != a["name"]
        cheaper = a["elsewhere"] > a["worth"] / 2
        do = (f"Ask {a['name']} to match {a['other']} on {a['item']}" if n == 1 and other else f"Ask {a['name']} why its price for {a['item']} varies" if n == 1
              else f"Ask {a['name']} for a better price on {n} items" if cheaper else f"Ask {a['name']} why its prices vary on {n} items")
        paid = f"Largest gap: paid {price(a['paid'])}{'' if n == 1 else ' for ' + a['item']}"
        why = (f"{paid}. {a['other'] if other else 'It'} had charged {price(a['best'])} on {date(a['day'])}, for an order no bigger." if r.dated else
               f"{paid} when {a['other'] if other else 'it also'} charged {price(a['best'])} {when(r)}, on an order no bigger.")
        return do, why, "paid above your own price"
    if k == "rise":
        return (f"Question the price rise on {a['name']}", f"Up {a['change']:.0f}% since {r.change_names[0]}, from {price(a['before'])} to {price(a['now'])}.",
                f"added in {r.change_names[1]}")
    if k == "local":
        return (f"Compare Indian vendors for {a['name']}", f"Imports averaged {price(a['paid'])}. Indian vendors averaged {price(a['best'])} {when(r)}.", "cheaper in India")
    if k == "double":
        return (f"Check {many(a['n'], 'line')} from {a['name']} for double payment",
                f"Same invoice number, item, quantity and value as another line: {listed(a['docs'])}.", "may be paid twice")
    return f"Find a second vendor for {a['name']}", f"All of it comes from {a['vendor']}.", "rests on one vendor"


def moved(x):
    return "didn't move" if abs(x) < 1 else f"{'rose' if x > 0 else 'fell'} {abs(x):.0f}%"


def follow_up(f, on):
    """What happened after a conversation: (the result, what other vendors did meanwhile). It never claims the call was the cause."""
    if f["state"] == "none":
        ends = f["ends"]
        if ends != ends:
            return "This file has no dates, so we can't tell what was bought after that.", ""
        return (f"Nothing to compare yet. This register ends on {date(ends)}, so add a newer one to see what happened." if ends <= on
                else "You haven't bought these items from them since."), ""
    n = int(f["items"]["saved"].notna().sum())
    out = {"down": f"Prices fell {abs(f['change']):.0f}% on {many(n, 'item')} bought since.", "same": f"Prices haven't moved on {many(n, 'item')} bought since.",
           "up": f"Prices rose {abs(f['change']):.0f}% on {many(n, 'item')} bought since."}[f["state"]]
    if f["still"] >= 1000:
        out += f" You still paid {inr(f['still'])} above your own price."
    if f["others"] is None:
        return out, "No other vendor sold these items both before and after, so we can't say whether the market moved."
    return out, f"Other vendors' prices for the same items {moved(f['others'])}."


def follow_ups(done):
    """One line on every conversation with purchases since. done: the results that have some."""
    if not done:
        return ""
    saved = sum(f["saved"] for f in done)
    return (f"Since you spoke to {many(len(done), 'vendor')}, you've paid {inr(abs(saved))} {'less' if saved >= 0 else 'more'} than at their old prices. "
            "That doesn't prove the calls did it, so each one shows what other vendors' prices did.")
