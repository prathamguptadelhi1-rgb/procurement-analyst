"""The workbook: the work list, seven analysis sheets, then a sheet saying what was read and what was left out."""
from io import BytesIO

import pandas as pd
import xlsxwriter

from . import findings
from .analyse import actions, follow_up, skus
from .screen import action_id, latest_talks

INK, RED, GREY = "#2B3138", "#B4232A", "#8A939C"
RUPEE, NUM, PCT = "₹#,##0.00", "#,##0.00", "0.0%"


def _tables(r, done, talks):
    c, v, l, t, s = r.categories, r.vendors, r.leads, r.type_categories, skus(r.lines)
    g, ch = r.items[r.items["ceiling"] > 0], r.changes
    before, now = r.change_names
    per_vendor = t["value"] / t["vendors"].where(t["vendors"] > 0)
    ours = latest_talks(r.lines, talks)

    def status(a):
        if a["kind"] == "price" and a["name"] in ours:
            return f"Spoken to on {findings.date(pd.Timestamp(ours[a['name']][0]['on']))}"
        return "Done" if action_id(a) in done else ""

    jobs = pd.DataFrame([(*findings.action(a, r), a["worth"], status(a)) for a in actions(r, 200)], columns=["do", "why", "what", "worth", "done"])
    since = [follow_up(r.lines, v, ts[0])["items"].assign(vendor=v, on=findings.date(pd.Timestamp(ts[0]["on"]))) for v, ts in ours.items()]
    since = pd.concat(since, ignore_index=True) if since else None
    after = [("Follow-up", [("Vendor", since["vendor"], None), ("Spoke On", since["on"], None), ("Item", since["label"], None), ("Old Price (INR)", since["before"], RUPEE),
                            ("Price Since (INR)", since["after"], RUPEE), ("Change %", since["change"] / 100, PCT), ("Other Vendors' Change %", since["others"] / 100, PCT),
                            ("Quantity Since", since["qty"], NUM), ("Paid Less By (INR)", since["saved"], RUPEE)], None)] if since is not None else []
    # (sheet, [(column name, values, format)], chart: (kind, title, label column, [(value column, colour)]))
    return [
        ("To do", [("What to do", jobs["do"], None), ("Why", jobs["why"], None), ("Amount (INR)", jobs["worth"], RUPEE), ("What the amount is", jobs["what"], None),
                   ("Status", jobs["done"], None)], None),
        *after,
        ("1. Category Spend", [("Category Description", c["category"], None), ("Total Value (INR)", c["value"], RUPEE),
                               ("% of Total Spend", c["share"] / 100, PCT), ("Running %", c["running"] / 100, PCT), ("Vendors", c["vendors"], "0"),
                               ("Above Own Price (INR)", c["gap"], RUPEE)], ("bar", "Spend by category", 0, [(1, INK)])),
        ("2. Domestic vs Import", [("Category Description", c["category"], None), ("Domestic Value (INR)", c["Domestic"], RUPEE),
                                   ("Import Value (INR)", c["Import"], RUPEE), ("Country Unknown (INR)", c["Unknown"], RUPEE),
                                   ("Total Value (INR)", c["value"], RUPEE), ("Import %", c["import_pct"] / 100, PCT)],
         ("stacked", "Bought in India and abroad", 0, [(1, INK), (2, RED), (3, GREY)])),
        ("3. Price Discovery", [("Item", g["label"], None), ("Item No.", g["item"], None), ("Unit", g["unit"], None), ("Lowest Price (INR)", g["low"], RUPEE),
                                ("Average Price (INR)", g["avg"], RUPEE), ("Highest Price (INR)", g["high"], RUPEE), ("Total Qty", g["qty"], NUM),
                                ("Total Value (INR)", g["value"], RUPEE), ("Vendors", g["vendors"], "0"), ("Above Own Price (INR)", g["gap"], RUPEE),
                                ("Of That, Cheaper Elsewhere (INR)", g["elsewhere"], RUPEE), ("Largest Gap: Vendor", g["worst_vendor"], None),
                                ("Paid (INR)", g["worst_price"], RUPEE), ("Cheaper Vendor", g["worst_best_vendor"], None), ("Its Price (INR)", g["worst_best"], RUPEE),
                                ("Above Lowest Price Ever (INR)", g["ceiling"], RUPEE)], ("bar", "Paid above your own price", 0, [(9, INK)])),
        ("4. Vendor Concentration", [("Category Description", l["category"], None), ("Largest Vendor", l["vendor"], None),
                                     ("Vendor Spend (INR)", l["value"], RUPEE), ("Category Total (INR)", l["category_value"], RUPEE),
                                     ("Share of Business %", l["share"] / 100, PCT), ("Vendors in Category", l["vendors"], "0")],
         ("bar", "Largest vendor's share of each category", 0, [(4, INK)])),
        ("5. RM & BP Summary", [("Type / Classification", t["type"], None), ("Category Description", t["category"], None),
                                ("Vendor Count", t["vendors"], "0"), ("Total Value (INR)", t["value"], RUPEE),
                                ("Avg Purchase per Vendor (INR)", per_vendor, RUPEE)], None),
        ("6. SKU Composition Detail", [("Category Description", s["category"], None), ("Item No.", s["item"], None),
                                       ("Material Description", s["desc"], None), ("Total Value (INR)", s["value"], RUPEE), ("Total Qty", s["qty"], NUM),
                                       ("Avg Price (INR)", s["avg"], RUPEE), ("Vendor Count", s["vendors"], "0"), ("% of Category", s["share"] / 100, PCT)], None),
        ("7. Vendors", [("Vendor", v["vendor"], None), ("Country", v["country"], None), ("Total Value (INR)", v["value"], RUPEE), ("% of Total Spend", v["share"] / 100, PCT),
                        ("Items", v["items"], "0"), ("Above Own Price (INR)", v["gap"], RUPEE), ("Of That, Cheaper Elsewhere (INR)", v["elsewhere"], RUPEE)], None),
        ("8. Price Changes", [("Item", ch["label"], None), ("Category", ch["category"], None), (f"Price {before} (INR)" if before else "Price Before (INR)", ch["before"], RUPEE),
                              (f"Price {now} (INR)" if now else "Price Now (INR)", ch["now"], RUPEE), ("Change %", ch["change"] / 100, PCT), ("Quantity Now", ch["qty"], NUM),
                              ("Effect on Bill (INR)", ch["effect"], RUPEE)], None),
    ]


def build_excel(r, rep, title, done=frozenset(), talks=()):
    buf = BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False, "nan_inf_to_errors": False})
    wb.set_properties({"title": title})
    base = {"font_name": "Calibri", "font_size": 11}
    head = wb.add_format(base | {"bold": True, "font_color": "white", "bg_color": INK, "text_wrap": True, "valign": "vcenter"})
    big = wb.add_format(base | {"bold": True, "font_size": 14})
    fmts = {f: wb.add_format(base | ({"num_format": f} if f else {})) for f in (None, RUPEE, NUM, PCT, "0")}

    def sheet(name, cols):
        ws = wb.add_worksheet(name)
        ws.write_string(0, 0, f"{name.split('. ', 1)[-1]}: {title}", big)
        ws.set_row(1, 32)
        n = len(cols[0][1])
        for j, (label, vals, f) in enumerate(cols):
            ws.write_string(1, j, label, head)
            vals = pd.Series(vals).reset_index(drop=True).astype(object)
            vals = vals.where(vals.notna(), None).tolist()
            for k, v in enumerate(vals, 2):
                if v is None:
                    continue
                if isinstance(v, str):
                    ws.write_string(k, j, v, fmts[f])
                else:
                    ws.write_number(k, j, v, fmts[f])
            longest = max((len(str(v)) for v in vals[:400] if isinstance(v, str)), default=0)
            ws.set_column(j, j, min(max(longest + 2, 12 if f in ("0", PCT) else 18), 46))
        ws.freeze_panes(2, 1)
        if name == "To do":
            ws.set_column(0, 1, 78)
        if n:
            ws.autofilter(1, 0, n + 1, len(cols) - 1)
        return ws, n

    for name, cols, chart in _tables(r, done, talks):
        ws, n = sheet(name, cols)
        if chart and n:
            kind, ctitle, label, series = chart
            top = min(n, 15)
            ch = wb.add_chart({"type": "bar", "subtype": "stacked"} if kind == "stacked" else {"type": "bar"})
            for col, colour in series:
                ch.add_series({"name": [name, 1, col], "categories": [name, 2, label, top + 1, label], "values": [name, 2, col, top + 1, col],
                               "fill": {"color": colour}, "gap": 40})
            ch.set_title({"name": ctitle, "name_font": {"size": 12}, "overlay": False})
            ch.set_y_axis({"reverse": True, "num_font": {"size": 9}})
            ch.set_x_axis({"num_font": {"size": 9}, "major_gridlines": {"visible": True, "line": {"color": "#D9DDE1"}},
                           "num_format": "0%" if cols[series[0][0]][2] == PCT else "#,##0"})
            ch.set_legend({"position": "bottom"} if len(series) > 1 else {"none": True})
            ch.set_size({"width": 640, "height": 110 + 26 * top})
            ws.insert_chart(1, len(cols) + 1, ch)

    used = pd.DataFrame(rep.sheets, columns=["s", "n", "u", "w"])
    notes = pd.DataFrame(rep.notes, columns=["what", "n", "did", "look"])
    ws, n = sheet("9. Data Checks", [("Checked", pd.concat([used["s"].map("Sheet: {}".format), notes["what"]]), None),
                                     ("Lines", pd.concat([used["n"], notes["n"]]), "0"),
                                     ("What was done", pd.concat([used["u"].map({True: "Used", False: "Not used"}) + used["w"].map(lambda w: f". {w}" if w else ""),
                                                                  notes["did"]]), None)])
    ws.set_column(0, 0, 80)
    ws.set_column(2, 2, 70)
    wb.close()
    return buf.getvalue()
