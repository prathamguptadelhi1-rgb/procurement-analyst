"""Open a purchase register of almost any kind and find its table.

Look at the file's real format instead of trusting its name,
find the header row instead of assuming it is the first, read each sheet once, and say so when something can't be read.
"""
import csv
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from io import BytesIO, StringIO

import pandas as pd
from python_calamine import CalamineWorkbook, SheetVisibleEnum

from .columns import header_score

HEADER_SCAN = 40  # how far down a sheet to look for the header row


class UnreadableFile(Exception):
    """The file could not be opened. The message is written for the person who uploaded it."""


@dataclass
class Sheet:
    name: str
    df: pd.DataFrame = field(default_factory=pd.DataFrame)
    hidden: bool = False


class _HtmlTables(HTMLParser):
    """SAP often saves a web page and calls it .xls."""

    def __init__(self):
        super().__init__()
        self.tables, self.row, self.cell, self.in_cell = [], None, [], False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.in_cell, self.cell = True, []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.in_cell:
            self.row.append(" ".join("".join(self.cell).split()))
            self.in_cell = False
        elif tag == "tr" and self.row is not None and self.tables:
            self.tables[-1].append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.in_cell:
            self.cell.append(data)


def _decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def _delimiter(text):
    """The separator that splits the first lines into the most columns, most consistently."""
    head = [ln for ln in text[:200_000].splitlines() if ln.strip()][:60]
    best, best_score = ",", 0
    for d in "\t;|,":
        widths = [len(r) for r in csv.reader(head, delimiter=d)]
        usual = max(set(widths), key=lambda w: (w > 1, widths.count(w))) if widths else 1
        score = (usual - 1) * widths.count(usual)
        if score > best_score:
            best, best_score = d, score
    return best


def _filled(row):
    return [v for v in row if v is not None and v != "" and v == v]


def _names(rows, width):
    """Column names from one or more header rows; repeats get .1, .2 as Excel readers do."""
    out, seen = [], {}
    for j in range(width):
        parts = [" ".join(str(r[j]).split()) for r in rows if j < len(r) and r[j] not in (None, "")]
        parts = [x for i, x in enumerate(parts) if i == 0 or x != parts[i - 1]]  # one cell merged over two header rows
        name = " ".join(parts)[:80] or f"Column {j + 1}"
        n = seen.get(name, 0)
        seen[name] = n + 1
        out.append(f"{name}.{n}" if n else name)
    return out


def find_header(rows):
    """(first header row, last header row). Prefers rows whose names we recognise, allowing a header split over two."""
    best, best_score = None, 0
    for i, row in enumerate(rows[:HEADER_SCAN]):
        if len(_filled(row)) < 2:
            continue
        for start in (i, i - 1):
            if start < 0 or (start < i and len(_filled(rows[start])) < 2):
                continue
            score = header_score(_names(rows[start:i + 1], len(row)))
            if score > best_score:
                best, best_score = (start, i), score
    if best:
        return best
    width = max((len(_filled(r)) for r in rows[:HEADER_SCAN]), default=0)
    for i, row in enumerate(rows[:HEADER_SCAN]):
        vals = _filled(row)
        if len(vals) >= max(2, width / 2) and sum(isinstance(v, str) and not v.isdigit() for v in vals) >= 0.6 * len(vals):
            return i, i
    return None


def _unmerge(rows, merged):
    """Excel keeps a merged cell's text only in its first cell. Repeat names down the rows they cover; return header rows filled across too.
    Numbers are never repeated: that would count one amount several times."""
    head = [list(r) for r in rows[:HEADER_SCAN]]
    for (r1, c1), (r2, c2) in merged:
        if r1 >= len(rows) or c1 >= len(rows[r1]) or not isinstance(rows[r1][c1], str) or not rows[r1][c1]:
            continue
        for r in range(r1, min(r2 + 1, len(rows))):
            rows[r][c1] = rows[r1][c1]
            if r < len(head):
                head[r][c1:c2 + 1] = [rows[r1][c1]] * len(head[r][c1:c2 + 1])
    return head


def _table(rows, merged=()):
    """Turn raw rows into a table under its header, without empty rows or columns."""
    head = _unmerge(rows, merged) if merged else rows
    found = find_header(head)
    if not found:
        return pd.DataFrame()
    start, end = found
    width = max(len(r) for r in rows[start:end + 1])
    body = [r[:width] + [None] * (width - len(r)) for r in rows[end + 1:]]
    df = pd.DataFrame(body, columns=_names(head[start:end + 1], width), dtype=object)
    df = df.where(df.ne(""), None)
    empty_unnamed = [c for c in df.columns if c.startswith("Column ") and df[c].isna().all()]
    return df.drop(columns=empty_unnamed).dropna(how="all").reset_index(drop=True)


def read_file(data: bytes, name: str) -> list[Sheet]:
    """Every sheet in the file, each read once."""
    if not data:
        raise UnreadableFile("This file is empty.")
    if data[:4] == b"\xd0\xcf\x11\xe0" or data[:2] == b"PK":
        try:
            wb = CalamineWorkbook.from_filelike(BytesIO(data))
        except Exception as e:
            if "password" in str(e).lower() or "encrypt" in str(e).lower() or b"E\0n\0c\0r\0y\0p\0t" in data[:200_000]:
                raise UnreadableFile("This workbook has a password. Remove it in Excel, save, and upload again.") from e
            raise UnreadableFile("This workbook is damaged or isn't a spreadsheet. Open it in Excel, save it as .xlsx, "
                                 "and upload that copy.") from e
        out = []
        for meta in wb.sheets_metadata:
            try:
                ws = wb.get_sheet_by_name(meta.name)
                rows, merged = ws.to_python(skip_empty_area=False), ws.merged_cell_ranges or ()
            except Exception:  # chart sheets have no cells
                rows, merged = [], ()
            out.append(Sheet(meta.name, _table(rows, merged), meta.visible != SheetVisibleEnum.Visible))
        return out
    text = _decode(data)
    if re.search(r"<(html|table|style|div|meta)\b", text[:4000], re.I):
        p = _HtmlTables()
        p.feed(text)
        return [Sheet(f"Table {i + 1}", _table(t)) for i, t in enumerate(p.tables) if t]
    if "\x00" in text[:4000]:
        raise UnreadableFile(f"{name} isn't a spreadsheet or a CSV file.")
    return [Sheet("CSV", _read_text(text))]


def _read_text(text):
    d = _delimiter(text)
    head = list(csv.reader(StringIO(text[:400_000]), delimiter=d))[:HEADER_SCAN]
    found = find_header(head)
    if not found:
        return pd.DataFrame()
    names = _names(head[found[0]:found[1] + 1], max(len(r) for r in head[found[0]:found[1] + 1]))
    df = pd.read_csv(StringIO(text), sep=d, header=None, names=range(max(len(names), max(len(r) for r in head))), dtype=str,
                     skiprows=_lines_before(text, d, found[1] + 1), on_bad_lines="warn", keep_default_na=False, na_values=[""],
                     skip_blank_lines=True)
    df = df.iloc[:, :len(names)]
    df.columns = names
    return df.astype(object).where(df.notna(), None).dropna(how="all").reset_index(drop=True)


def _lines_before(text, d, n_rows):
    """How many physical lines the first n_rows records take up (a quoted cell can hold a line break)."""
    r = csv.reader(StringIO(text), delimiter=d)
    for _ in range(n_rows):
        next(r)
    return r.line_num
