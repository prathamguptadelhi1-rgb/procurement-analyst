"""Read numbers the way registers write them: Rs. 1,20,000.00, (500.00), 500.00-, 1.2E+07, 1.234,56, 500 Dr."""
import re

import pandas as pd

BLANK = {"", "-", "--", "nan", "none", "null", "n/a", "na", "nil", "#n/a"}
_PLAIN = re.compile(r"\d+(\.\d*)?(e[+-]?\d+)?|\.\d+(e[+-]?\d+)?", re.I)
_EURO = re.compile(r"-?\d{1,3}(\.\d{3})+,\d{1,2}-?|-?\d+,\d{1,2}-?")


def _one(s, euro, drcr):
    t = s.strip().lower().replace("\u00a0", " ").replace("\u2212", "-")
    if t in BLANK:
        return None
    t = re.sub(r"^(-?\(?)\s*(rs\.?|inr|₹)\s*", r"\1", t)
    t = re.sub(r"\s*(rs\.?|inr|₹|/-)$", "", t)
    sign = 1
    m = re.search(r"\s*(dr|cr)\.?$", t)
    if m:
        if not drcr:
            return float("nan")  # "Cr" alone could mean credit or crore, so don't guess
        sign, t = (-1 if m[1] == "cr" else 1), t[:m.start()]
    if t.startswith("(") and t.endswith(")"):
        sign, t = -sign, t[1:-1]
    if t.endswith("-"):
        sign, t = -sign, t[:-1]
    t = t.strip()
    if t.startswith(("-", "+")):
        sign, t = (-sign if t[0] == "-" else sign), t[1:]
    t = t.replace(" ", "").replace("'", "")
    t = t.replace(".", "").replace(",", ".") if euro else t.replace(",", "")
    return sign * float(t) if _PLAIN.fullmatch(t) else float("nan")


def to_number(col):
    """(numbers, how many cells held text that isn't a number, up to three examples of those)."""
    out = pd.to_numeric(col, errors="coerce").astype("float64")
    todo = col[out.isna() & col.notna()].astype(str)
    if todo.empty:
        return out, 0, []
    uniq = todo.unique()
    stripped = [u.strip() for u in uniq]
    euro = any(_EURO.fullmatch(u) for u in stripped) and not any(re.search(r",\d{3}($|\D)", u) for u in stripped)
    drcr = any(re.search(r"\bdr\.?$", u, re.I) for u in stripped)
    parsed = {u: _one(u, euro, drcr) for u in uniq}
    if euro:  # plain-looking cells such as 1.234 were read above with the wrong separator
        whole = col.map(lambda v: _one(v, True, drcr) if isinstance(v, str) else v)
        out = pd.to_numeric(whole, errors="coerce").astype("float64")
    else:
        out.loc[todo.index] = todo.map(parsed).astype("float64")
    bad = todo[[parsed[v] is not None and parsed[v] != parsed[v] for v in todo]]
    return out, len(bad), list(bad.unique()[:3])


def inr(x, digits=2):
    """₹ in crore or lakh, as Indian buyers read it."""
    if x != x:
        return "–"
    a, sign = abs(x), "-" if x < 0 else ""
    if a >= 1e7:
        return f"{sign}₹{a / 1e7:,.{digits}f} Cr"
    if a >= 1e5:
        return f"{sign}₹{a / 1e5:,.{digits}f} L"
    s = f"{a:.0f}"
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        s = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail
    return f"{sign}₹{s}"
