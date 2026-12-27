"""A made-up purchase register for trying the site. The companies, items and prices are invented."""
from io import BytesIO

import numpy as np
import pandas as pd

# category, type, [(item, unit, usual price ₹, usual order size)], [(vendor, country, price level)]
CATALOGUE = [
    ("Polymers", "RM", [("HDPE granules, blow grade", "KG", 104, 9000), ("PP copolymer granules", "KG", 98, 12000), ("ABS natural", "KG", 168, 2500),
                        ("LDPE film grade", "KG", 112, 5000)],
     [("Narmada Polychem Pvt Ltd", "India", 1.0), ("Sagar Petro Resins Ltd", "India", 1.04), ("Hanlim Chemical Co", "South Korea", 0.95)]),
    ("Steel", "RM", [("CRCA sheet 1.2 mm", "KG", 74, 15000), ("HR coil 3 mm", "KG", 61, 18000), ("Stainless 304 strip", "KG", 212, 1800)],
     [("Dakshin Steel Traders", "India", 1.0), ("Kaveri Metals Pvt Ltd", "India", 1.03), ("Vindhya Ispat Ltd", "India", 0.97)]),
    ("Motors", "BP", [("Motor 0.5 HP single phase", "NOS", 2350, 420), ("Motor 1 HP three phase", "NOS", 4100, 260), ("BLDC motor 60 W", "NOS", 890, 900)],
     [("Ningbo Tianhe Motor Co", "China", 0.86), ("Aravalli Electric Works", "India", 1.0)]),
    ("Bearings", "BP", [("Ball bearing 6204", "NOS", 92, 6000), ("Ball bearing 6206", "NOS", 148, 3500), ("Taper bearing 30205", "NOS", 265, 1200)],
     [("Kirana Bearings Ltd", "India", 1.0), ("Osaka Seiko KK", "Japan", 1.32), ("Wuxi Haoda Bearing", "China", 0.81)]),
    ("Control boards", "BP", [("Control PCB rev C", "NOS", 640, 1500), ("Display module 2.4 in", "NOS", 310, 1500)], [("Shenzhen Luma Electronics", "China", 1.0)]),
    ("Packing material", "PM", [("Corrugated box 5 ply", "NOS", 46, 22000), ("Printed carton small", "NOS", 14, 40000), ("Stretch wrap roll", "NOS", 385, 700),
                                ("Bubble pouch", "NOS", 6, 50000)],
     [("Shree Balaji Cartons", "India", 1.0), ("Om Packaging Industries", "India", 1.08), ("Konkan Print Pack", "India", 0.96)]),
    ("Fasteners", "BP", [("Hex bolt M8 x 25", "NOS", 3.4, 60000), ("Self tapping screw 4 mm", "NOS", 0.9, 150000), ("Lock nut M8", "NOS", 1.6, 60000)],
     [("Ludhiana Fasteners Co", "India", 1.0), ("Precision Bolt House", "India", 1.12)]),
    ("Oils and chemicals", "", [("Hydraulic oil VG46", "LTR", 176, 900), ("Mould release spray", "NOS", 240, 350), ("Cleaning solvent", "LTR", 88, 1100)],
     [("Garuda Lubricants", "India", 1.0), ("Techno Chem Agencies", "India", 1.1)]),
    ("Rubber parts", "BP", [("Door gasket 1.2 m", "NOS", 58, 7000), ("Vibration mount", "NOS", 34, 9000)], [("Malabar Rubber Products", "India", 1.0)]),
    ("Freight inward", "", [("Road freight, full truck", "TRIP", 38500, 14), ("Sea freight, 20 ft", "TRIP", 142000, 3)],
     [("Sahyadri Roadlines", "India", 1.0), ("Bluewake Shipping", "Singapore", 1.0)]),
    ("Maintenance spares", "", [("V belt B52", "NOS", 310, 90), ("Pneumatic hose 8 mm", "MTR", 42, 800), ("Limit switch", "NOS", 520, 70)],
     [("Unity Mill Stores", "India", 1.0), ("Patel Tools Centre", "India", 1.06)]),
    ("Glass panels", "BP", [("Toughened glass 4 mm", "NOS", 415, 1600)], [("Deccan Safety Glass", "India", 1.0), ("Foshan Clearview Glass", "China", 0.9)]),
]


TALKS = [("Kirana Bearings Ltd", "2025-11-10"), ("Om Packaging Industries", "2025-12-15")]  # made-up conversations, to show what follows one


def sample_register():
    """(file name, workbook bytes): four quarterly sheets with the usual mess, including total rows and a full-year copy."""
    r, rows = np.random.default_rng(11), []
    for c, (cat, kind, items, vendors) in enumerate(CATALOGUE):
        for i, (name, unit, price, size) in enumerate(items):
            for _ in range(int(r.integers(45, 90))):
                v, country, level = vendors[int(r.choice(len(vendors), p=np.array([5, 3, 2][:len(vendors)]) / sum([5, 3, 2][:len(vendors)])))]
                qty = max(1, int(size * r.lognormal(0, .45)))
                day = pd.Timestamp("2025-04-01") + pd.Timedelta(days=int(r.integers(0, 365)))
                drift = {"Steel": -.16, "Polymers": .09, "Motors": .05, "Packing material": .04}.get(cat, .01) * ((day - pd.Timestamp("2025-04-01")).days / 365)
                p = round(price * level * (1 + drift) * r.normal(1, .02), 2)
                if v.startswith("Kirana") and day > pd.Timestamp("2025-11-10"):
                    p = round(p * .94, 2)
                if r.random() < .06 and v.endswith(("Pvt Ltd", "Ltd")):
                    v = v.upper().replace("PVT LTD", "PVT. LTD.")
                back = r.random() < .012
                rows.append([(day.month - 4) % 12 // 3 + 1, day, f"INV-{r.integers(10000, 99999)}", v, f"{c + 1:02d}{i + 1:03d}", cat, name, unit, -qty if back else qty, p,
                             round(p * qty * (-1 if back else 1), 2), None if r.random() < .015 else country, kind or None])
    d = pd.DataFrame(rows, columns=["q", "Posting Date", "Invoice No", "Vendor Name", "Material Code", "Material Group Desc", "Description", "UOM", "Quantity", "INR Price",
                                    "Value IN INR", "Country", "RM Category"])
    d = pd.concat([d, d[d["Quantity"] > 0].sample(4, random_state=3)]).sort_values("Posting Date")  # four lines entered twice
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter", datetime_format="dd-mm-yyyy") as w:
        for q in range(1, 5):
            t = d[d["q"] == q].drop(columns="q")
            t = pd.concat([t, pd.DataFrame([{"Vendor Name": "Grand Total", "Value IN INR": t["Value IN INR"].sum()}])])
            t.to_excel(w, sheet_name=f"Q{q}", index=False, startrow=3)
            w.sheets[f"Q{q}"].write(0, 0, "Sample Appliances Ltd (made up)")
            w.sheets[f"Q{q}"].write(1, 0, f"Purchase register, quarter {q}")
        d.drop(columns="q").to_excel(w, sheet_name="Full year data", index=False)
    return "Sample register.xlsx", buf.getvalue()
