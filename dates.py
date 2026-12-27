"""Read dates the way registers write them, and name the quarters they fall in."""
import datetime as dt
import re

import pandas as pd

MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
QUARTERS = {1: "Jan–Mar", 2: "Apr–Jun", 3: "Jul–Sep", 4: "Oct–Dec"}
_NUM = re.compile(r"(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})(\D.*)?$")
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(\D.*)?$")
_FLAT = re.compile(r"(\d{4})(\d{2})(\d{2})$")
_WORD = re.compile(r"(\d{1,2})[-/. ]*([a-z]{3})[a-z]*[-/., ]*(\d{4}|\d{2})(\D.*)?$")
_WORD_FIRST = re.compile(r"([a-z]{3})[a-z]*[-/. ]*(\d{1,2})[, ]+(\d{4})(\D.*)?$")
PERIOD_SHEET = re.compile(r"\b(q[1-4]|quarter\s*[1-4]|jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", re.I)


def _make(y, m, d):
    y = int(y) + 2000 if int(y) < 100 else int(y)
    try:
        return pd.Timestamp(y, int(m), int(d)) if 1990 <= y <= 2100 else None
    except ValueError:
        return None


def _one(v, month_first):
    if isinstance(v, dt.datetime | dt.date):
        return _make(v.year, v.month, v.day)
    if isinstance(v, int | float) and not isinstance(v, bool):
        if 32874 <= v <= 73050:  # an Excel day number between 1990 and 2100
            return pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(v))
        m = _FLAT.match(str(int(v))) if v == v else None
        return _make(*m.groups()) if m else None
    s = str(v).strip().lower()
    if m := _ISO.match(s):
        return _make(m[1], m[2], m[3])
    if m := _FLAT.match(s):
        return _make(m[1], m[2], m[3])
    if m := _NUM.match(s):
        a, b = (m[2], m[1]) if month_first else (m[1], m[2])
        return _make(m[3], b, a)
    if m := _WORD.match(s):
        return _make(m[3], MONTHS[m[2]], m[1]) if m[2] in MONTHS else None
    if m := _WORD_FIRST.match(s):
        return _make(m[3], MONTHS[m[1]], m[2]) if m[1] in MONTHS else None
    if s.replace(".", "", 1).isdigit():
        return _one(float(s), month_first)
    return None


def to_date(col):
    """(dates, how many cells held something that isn't a date). 03/04/2025 is 3 April unless the column shows months come first."""
    uniq = pd.unique(col.dropna())
    pairs = [m for m in (_NUM.match(str(u).strip()) for u in uniq if isinstance(u, str)) if m]
    month_first = any(int(m[2]) > 12 for m in pairs) and not any(int(m[1]) > 12 for m in pairs)
    known = {u: _one(u, month_first) for u in uniq}
    out = pd.to_datetime(col.map(lambda v: known.get(v) if v is not None and v == v else None), errors="coerce").astype("datetime64[ns]")
    return out, sum(1 for v in col if v is not None and v == v and str(v).strip() and known.get(v) is None)


def quarter_name(p):
    """A pandas quarter as an Indian buyer would say it."""
    return f"{QUARTERS[p.quarter]} {p.year}"
