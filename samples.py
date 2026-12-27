"""Made-up purchase registers with known right answers. No real company data.

Each case returns (file name, file bytes, truth). `truth` holds only the figures that case is meant to test.
"""
from io import BytesIO

import numpy as np
import pandas as pd

COLS = ["Vendor Name", "Material Code", "Material Group Desc", "Description", "UOM",
        "Quantity", "INR Price", "Value IN INR", "Country"]

ITEMS = [  # code, category, description, unit, price
    ("RM-100", "Polymers", "HDPE granules natural", "KG", 100.0),
    ("RM-200", "Steel", "Steel sheet 2mm CRCA", "KG", 80.0),
    ("BP-300", "Bearings", "Ball bearing 6204", "NOS", 150.0),
    ("PK-400", "Packing Material", "Corrugated board box 5 ply", "NOS", 20.0),
    ("CS-500", "Lubricants", "Hydraulic oil VG46", "LTR", 180.0),
]
VENDORS = ["Asha Polymers", "Bharat Steel", "Chen Trading", "Delta Packaging"]


def lines(n=40, country="India"):
    """n plain lines. Price never varies, so the true saving is zero unless a case adds one."""
    out = []
    for i in range(n):
        code, cat, desc, unit, price = ITEMS[i % len(ITEMS)]
        qty = 10 + i
        out.append([VENDORS[i % 4], code, cat, desc, unit, qty, price, qty * price, country])
    return pd.DataFrame(out, columns=COLS)


def xlsx(sheets, header=True, startrow=0):
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name, index=False, header=header, startrow=startrow)
    return buf.getvalue()


def total(df):
    return float(df["Value IN INR"].sum())


def case_plain():
    d = lines()
    return "plain.xlsx", xlsx({"Q1": d}), dict(spend=total(d), import_pct=0.0, savings=0.0)


def case_grand_total():
    d = lines()
    t = pd.DataFrame([["Grand Total", None, None, None, None, d["Quantity"].sum(), None, total(d), None]], columns=COLS)
    return "grand_total.xlsx", xlsx({"Q1": pd.concat([d, t])}), dict(spend=total(d))


def case_blank_label_total():
    d = lines()
    t = pd.DataFrame([[None, None, None, None, None, d["Quantity"].sum(), None, total(d), None]], columns=COLS)
    return "blank_total.xlsx", xlsx({"Q1": pd.concat([d, t])}), dict(spend=total(d))


def _csv_text(d, col, fn):
    d = d.astype(object).copy()
    d[col] = [fn(v) for v in d[col]]
    return d


def case_sap_trailing_minus():
    d = lines()
    d.loc[39, ["Quantity", "Value IN INR"]] = [-10, -5000.0]
    t = _csv_text(d, "Value IN INR", lambda v: f"{abs(v):,.2f}-" if v < 0 else f"{v:,.2f}")
    return "trailing_minus.csv", t.to_csv(index=False).encode(), dict(spend=total(d))


def case_brackets():
    d = lines()
    d.loc[39, ["Quantity", "Value IN INR"]] = [-10, -5000.0]
    t = _csv_text(d, "Value IN INR", lambda v: f"({abs(v):,.2f})" if v < 0 else f"{v:,.2f}")
    return "brackets.csv", t.to_csv(index=False).encode(), dict(spend=total(d))


def case_rs_prefix():
    d = lines()
    t = _csv_text(d, "Value IN INR", lambda v: f"Rs. {v:,.2f}")
    return "rs_prefix.csv", t.to_csv(index=False).encode(), dict(spend=total(d))


def case_scientific():
    d = lines()
    d["Quantity"] = 100000
    d["Value IN INR"] = d["Quantity"] * d["INR Price"]
    t = _csv_text(d, "Value IN INR", lambda v: f"{v:.2E}")
    return "scientific.csv", t.to_csv(index=False).encode(), dict(spend=total(d))


def case_iso_codes():
    d = lines()
    d["Country"] = [["IN", "IN", "CH", "TR", "CN"][i % 5] for i in range(40)]
    imp = d.loc[d["Country"] != "IN", "Value IN INR"].sum() / total(d) * 100
    return "iso_codes.xlsx", xlsx({"Q1": d}), dict(import_pct=float(imp))


def case_state_codes():
    d = lines()
    d["Country"] = [["MH", "GJ", "TN", "HR", "CH"][i % 5] for i in range(40)]
    return "state_codes.xlsx", xlsx({"Q1": d}), dict(import_pct=0.0)


def case_blank_country():
    d = lines()
    d.loc[d.index % 2 == 0, "Country"] = None
    return "blank_country.xlsx", xlsx({"Q1": d}), dict(import_pct=0.0)


def case_no_item_code():
    d = lines().drop(columns=["Material Code"])
    return "no_item_code.xlsx", xlsx({"Q1": d}), dict(savings=0.0)


def case_weighted_saving():
    d = lines(38)
    x = pd.DataFrame([["Asha Polymers", "BP-900", "Bearings", "Taper bearing", "NOS", 1, 200.0, 200.0, "India"],
                      ["Bharat Steel", "BP-900", "Bearings", "Taper bearing", "NOS", 999, 100.0, 99900.0, "India"]], columns=COLS)
    return "weighted.xlsx", xlsx({"Q1": pd.concat([d, x])}), dict(savings=100.0)


def case_typo_price():
    d = lines(35)
    rows = [["Asha Polymers", "BP-900", "Bearings", "Taper bearing", "NOS", 100, 100.0, 10000.0, "India"]] * 9
    rows += [["Asha Polymers", "BP-900", "Bearings", "Taper bearing", "NOS", 1, 1.0, 1.0, "India"]]
    return "typo_price.xlsx", xlsx({"Q1": pd.concat([d, pd.DataFrame(rows, columns=COLS)])}), dict(savings=0.0)


def case_mixed_units():
    d = lines(38)
    x = pd.DataFrame([["Asha Polymers", "RM-900", "Polymers", "PP copolymer", "KG", 1000, 100.0, 100000.0, "India"],
                      ["Bharat Steel", "RM-900", "Polymers", "PP copolymer", "MT", 1, 100000.0, 100000.0, "India"]], columns=COLS)
    return "mixed_units.xlsx", xlsx({"Q1": pd.concat([d, x])}), dict(savings=0.0)


def case_csv_title_rows():
    d = lines()
    txt = "ACME Industries Ltd\nPurchase Register FY 2025-26\n\n" + d.to_csv(index=False)
    return "title_rows.csv", txt.encode(), dict(spend=total(d))


def case_xlsx_title_rows():
    d = lines()
    raw = pd.DataFrame([["ACME Industries Ltd"] + [None] * 8, ["Purchase Register"] + [None] * 8, [None] * 9, COLS]
                       + d.values.tolist())
    return "title_rows.xlsx", xlsx({"Q1": raw}, header=False), dict(spend=total(d))


def case_two_row_header():
    d = lines()
    top = ["Vendor", "Material", "Material Group", "Description", None, "Quantity", "INR", "Value", "Country"]
    bot = ["Name", "Code", "Desc", None, "UOM", None, "Price", "IN INR", None]
    return "two_row_header.xlsx", xlsx({"Q1": pd.DataFrame([top, bot] + d.values.tolist())}, header=False), dict(spend=total(d))


def case_utf8_bom():
    d = lines()
    return "utf8_bom.csv", d.to_csv(index=False).encode("utf-8-sig"), dict(spend=total(d), vendors=4)


def case_semicolon():
    d = lines()
    return "semicolon.csv", d.to_csv(index=False, sep=";").encode(), dict(spend=total(d))


def case_utf16_tab():
    d = lines()
    return "sap_unicode.csv", d.to_csv(index=False, sep="\t").encode("utf-16"), dict(spend=total(d))


def case_layouts_differ():
    a, b = lines(), lines()
    b["Quantity"] += 100  # a different quarter, not a copy of the first
    b["Value IN INR"] = b["Quantity"] * b["INR Price"]
    truth = total(a) + total(b)
    b = b.rename(columns={"Vendor Name": "Supplier Name", "Value IN INR": "Taxable Value", "Quantity": "Qty Received"})
    return "layouts_differ.xlsx", xlsx({"Q1": a, "Q2": b}), dict(spend=truth, vendors=4)


def case_repeated_year_sheet():
    a, b = lines(), lines()
    b["Quantity"] += 100
    b["Value IN INR"] = b["Quantity"] * b["INR Price"]
    return "repeated.xlsx", xlsx({"Q1": a, "Q2": b, "Full year data": pd.concat([a, b])}), dict(spend=total(a) + total(b))


def case_html_xls():
    d = lines()
    return "sap_export.xls", ("<html><body>" + d.to_html(index=False) + "</body></html>").encode(), dict(spend=total(d))


def case_real_xls():
    import xlwt
    d = lines()
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Q1")
    for r, row in enumerate([COLS] + d.values.tolist()):
        for c, v in enumerate(row):
            ws.write(r, c, v)
    buf = BytesIO()
    wb.save(buf)
    return "old_excel.xls", buf.getvalue(), dict(spend=total(d))


def case_vendor_spelling():
    d = lines()
    d["Vendor Name"] = [["Asha Polymers Pvt Ltd", "ASHA POLYMERS PVT. LTD.", "Asha  Polymers Private Limited", "Bharat Steel"][i % 4]
                        for i in range(40)]
    return "vendor_spelling.xlsx", xlsx({"Q1": d}), dict(vendors=2)


def case_material_types():
    pairs = [("Packing Material", "Steel strapping 16mm", "Packaging"), ("Packing Material", "Corrugated board box", "Packaging"),
             ("Coils", "Ignition coil", "Others"), ("Instruments", "Barcode scanner", "Capital"),
             ("Vehicle parts", "Shock absorber", "Others"), ("Polymers", "HDPE granules", "RM"),
             ("Bearings", "Ball bearing 6204", "BP"), ("Lubricants", "Hydraulic oil", "Consumables")]
    rows = []
    for i in range(40):
        c, m, _ = pairs[i % 8]
        rows.append([VENDORS[i % 4], f"X{i % 8}", c, m, "NOS", 10, 10.0, 100.0, "India"])
    return "material_types.xlsx", xlsx({"Q1": pd.DataFrame(rows, columns=COLS)}), dict(types={m: t for _, m, t in pairs})


CASES = {k[5:]: v for k, v in list(globals().items()) if k.startswith("case_")}


def big(n=20000, sheets=4, seed=7):
    """A larger register for timing: n lines over `sheets` quarters, 1,500 items, 220 vendors, 30 categories."""
    r = np.random.default_rng(seed)
    cats = [f"{a} {b}" for a in ["Polymer", "Steel", "Bearing", "Carton", "Oil", "Motor"] for b in ["A", "B", "C", "D", "E"]]
    item = r.integers(0, 1500, n)
    base = r.uniform(5, 900, 1500)
    qty = r.integers(1, 5000, n)
    price = np.round(base[item] * r.uniform(1.0, 1.25, n), 2)
    d = pd.DataFrame({
        "Vendor Name": [f"Vendor {v:03d} Pvt Ltd" for v in r.integers(0, 220, n)],
        "Material Code": [f"M{i:05d}" for i in item], "Material Group Desc": [cats[i % 30] for i in item],
        "Description": [f"{cats[i % 30]} part {i}" for i in item], "UOM": "NOS", "Quantity": qty, "INR Price": price,
        "Value IN INR": np.round(qty * price, 2),
        "Country": r.choice(["India", "China", "Germany", "Japan"], n, p=[.7, .15, .1, .05])})
    for k in range(20):
        d[f"SAP field {k}"] = r.integers(0, 99999, n)  # real exports carry many columns nobody uses
    step = n // sheets
    return "big.xlsx", xlsx({f"Q{i + 1}": d.iloc[i * step:(i + 1) * step] for i in range(sheets)}), dict(spend=total(d))
