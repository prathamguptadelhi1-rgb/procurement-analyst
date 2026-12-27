"""Cases built to fool the cleaning rules themselves."""
import pandas as pd
import pytest
from samples import COLS, lines, total, xlsx
from test_figures import run

from sourcing.clean import origins
from sourcing.columns import match
from sourcing.numbers import inr, to_number
from sourcing.read import UnreadableFile, read_file


def test_a_vendor_called_total_is_not_a_total_row():
    d = lines()
    d.loc[3, "Vendor Name"] = "Total Oil India Pvt Ltd"
    d.loc[4, "Description"] = "Total station survey kit"
    r, _, _ = run(xlsx({"Q1": d}), "x.xlsx")
    assert r.spend == pytest.approx(total(d)) and "Total Oil India Pvt Ltd" in set(r.vendors["vendor"])


def test_excel_subtotals_are_left_out():
    d = lines()
    rows = []
    for v, g in d.groupby("Vendor Name"):
        rows += [g, pd.DataFrame([[f"{v} Total"] + [None] * 6 + [total(g), None]], columns=COLS)]
    rows.append(pd.DataFrame([["Grand Total"] + [None] * 6 + [total(d), None]], columns=COLS))
    r, _, _ = run(xlsx({"Q1": pd.concat(rows)}), "x.xlsx")
    assert r.spend == pytest.approx(total(d)) and r.n_vendors == 4


def test_page_breaks_that_repeat_the_header():
    d = lines()
    txt = d.iloc[:20].to_csv(index=False) + d.iloc[20:].to_csv(index=False)
    r, rep, _ = run(txt.encode(), "x.csv")
    assert r.spend == pytest.approx(total(d)) and not any("couldn't be read" in n[0] for n in rep.notes)


def test_price_in_dollars_is_not_compared_as_rupees():
    d = lines()
    d["INR Price"] = d["INR Price"] / 85
    r, rep, _ = run(xlsx({"Q1": d}), "x.xlsx")
    assert r.ceiling == pytest.approx(0, abs=0.01) and any("value ÷ quantity" in n[2] for n in rep.notes)


def test_no_price_column():
    d = lines()
    d.loc[5, "Value IN INR"] *= 0.9  # one line bought 10% cheaper
    r, _, _ = run(xlsx({"Q1": d.drop(columns="INR Price")}), "x.xlsx")
    same = d[d["Material Code"] == d.loc[5, "Material Code"]]
    p = same["Value IN INR"] / same["Quantity"]
    assert r.ceiling == pytest.approx(((p - p.min()) * same["Quantity"]).sum())


def test_saving_by_hand():
    # 10 at ₹100, 10 at ₹110, 20 at ₹120. Best price 100: 10×10 + 20×20 = 500, and no order was smaller than the one at 100.
    d = lines(35)
    x = pd.DataFrame([["A", "Z", "Bearings", "Z", "NOS", q, p, q * p, "India"] for q, p in ((10, 100.), (10, 110.), (20, 120.))], columns=COLS)
    r, _, _ = run(xlsx({"Q1": pd.concat([d, x])}), "x.xlsx")
    assert r.ceiling == pytest.approx(500) and r.gap == pytest.approx(500)


def test_returns_lower_spend_but_not_savings():
    d = lines()
    x = pd.DataFrame([["A", "RM-100", "Polymers", "HDPE granules natural", "KG", -5, 50.0, -250.0, "India"]], columns=COLS)
    r, _, _ = run(xlsx({"Q1": pd.concat([d, x])}), "x.xlsx")
    assert r.spend == pytest.approx(total(d) - 250) and r.ceiling == pytest.approx(0, abs=0.01)


def test_tally_layout():
    d = pd.DataFrame({"Date": ["01-04-2025"] * 12, "Particulars": ["Asha Polymers", "Bharat Steel"] * 6, "Voucher No.": range(12),
                      "Description of Goods": ["HDPE granules"] * 12, "Quantity": [10.0] * 12, "Rate": [100.0] * 12, "Value": [1000.0] * 12,
                      "Gross Total": [1180.0] * 12, "IGST": [180.0] * 12})
    m = match(d)
    assert (m["vendor"], m["desc"], m["value"], m["price"]) == ("Particulars", "Description of Goods", "Value", "Rate")
    r, _, _ = run(xlsx({"Purchase Register": d}, startrow=3), "tally.xlsx")
    assert r.dated and r.spend == 12000 and r.unknown == 12000 and r.imports == 0


def test_codes_do_not_pass_for_names():
    d = pd.DataFrame({"Vendor Code": ["100", "200"] * 6, "Vendor": ["Asha", "Bharat"] * 6, "HSN Code": ["3901"] * 12, "GST Rate": [18] * 12,
                      "PO Line Item No": [10] * 12, "Material": ["M1", "M2"] * 6, "Material Group": ["Polymers"] * 12,
                      "Net Price": [10.0] * 12, "Order Quantity": [5] * 12, "Net Value": [50.0] * 12, "Tax Amount": [9.0] * 12})
    assert match(d) == {"vendor": "Vendor", "item": "Material", "category": "Material Group", "price": "Net Price", "qty": "Order Quantity",
                        "value": "Net Value"}


def test_sap_double_region_column():
    d = lines()
    d = d.drop(columns="Country")
    d["Supplier Region"] = "13"
    d["R2"] = ["Maharashtra", "China"] * 20
    d = d.rename(columns={"R2": "Supplier Region"})
    r, _, _ = run(d.to_csv(index=False).encode(), "x.csv")
    assert 0 < r.import_pct < 100


@pytest.mark.parametrize("vals,want", [
    (["IN", "CN", "TN"], ["Domestic", "Import", "Import"]),          # country codes: TN is Tunisia
    (["GJ", "MH", "TN"], ["Domestic"] * 3),                          # state codes: TN is Tamil Nadu
    (["DE", "NL", "GB"], ["Import"] * 3),                            # NL is the Netherlands beside Germany
    (["27", "24", "07"], ["Domestic"] * 3),                          # GST state numbers
    (["Pune, Maharashtra", "Shenzhen, China", "Indonesia"], ["Domestic", "Import", "Import"]),
    ([None, "Atlantis", "USA"], ["Unknown", "Unknown", "Import"]),
])
def test_origins(vals, want):
    assert origins(pd.Series(vals, dtype=object).where(lambda s: s.notna(), None))[0] == want


@pytest.mark.parametrize("text,want", [
    ("1,20,000.00", 120000), ("Rs. 1,200", 1200), ("₹ 5.50", 5.5), ("(500)", -500), ("500.00-", -500), ("-500", -500), ("1.5E+07", 1.5e7),
    ("1 200", 1200), ("INR 75/-", 75)])
def test_numbers(text, want):
    assert to_number(pd.Series([text], dtype=object))[0][0] == pytest.approx(want)


def test_number_columns_that_need_the_whole_column():
    assert list(to_number(pd.Series(["1.234,56", "1.234", "5,50"], dtype=object))[0]) == [1234.56, 1234, 5.5]
    assert list(to_number(pd.Series(["100 Dr", "40 Cr"], dtype=object))[0]) == [100, -40]
    out, bad, _ = to_number(pd.Series(["12.5 Cr", "abc", "-", None], dtype=object))
    assert out.isna().all() and bad == 2  # "Cr" alone may mean crore or credit


def test_rupee_words():
    assert [inr(v) for v in (1234567890, 250000, 98765, 999, -20000000)] == ["₹123.46 Cr", "₹2.50 L", "₹98,765", "₹999", "-₹2.00 Cr"]


def test_hidden_and_summary_sheets_are_off_but_offered():
    d = lines()
    s = d.copy()
    s["Quantity"] += 7
    _, _, found = run(xlsx({"Q1": d, "Capex": s}), "x.xlsx")
    assert [(f[0].name, f[2]) for f in found] == [("Q1", True), ("Capex", False)] and found[1][3]


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04 broken", b"\x00\x01\x02\x03" * 500])
def test_bad_files_explain_themselves(data):
    with pytest.raises(UnreadableFile) as e:
        read_file(data, "x.xlsx")
    assert len(str(e.value)) > 10


def test_text_file_with_no_table():
    assert all(s.df.empty for s in read_file(b"hello\nthere\n", "x.csv"))


def test_a_nameless_line_is_not_taken_for_a_total():
    d = lines()
    d.loc[1, ["Vendor Name", "Material Code", "Material Group Desc", "Description"]] = None
    d.loc[1, "Value IN INR"] = d.loc[0, "Value IN INR"]  # equals everything above it, but only one line is above
    r, _, _ = run(xlsx({"Q1": d}), "x.xlsx")
    assert r.spend == pytest.approx(total(d))


def test_a_priced_line_from_a_vendor_called_total():
    d = lines()
    d.loc[3, ["Vendor Name", "Material Code", "Material Group Desc", "Description"]] = ["Total Energies", None, None, None]
    r, _, _ = run(xlsx({"Q1": d}), "x.xlsx")
    assert r.spend == pytest.approx(total(d))


# ── judging a purchase only by what was already known ─────────────────────────
def bought(*rows):
    """Lines of one item among plain ones: (day, vendor, quantity, price)."""
    d = lines(35)
    d["Posting Date"] = "2025-04-01"
    x = pd.DataFrame([[v, "Z9", "Bearings", "Zed part", "NOS", q, p, q * p, "India", day] for day, v, q, p in rows], columns=[*COLS, "Posting Date"])
    return run(xlsx({"Register": pd.concat([d, x])}), "x.xlsx")[0]


@pytest.mark.parametrize("rows,gap", [
    ([("2025-04-10", "Asha", 10, 100.0), ("2025-05-10", "Asha", 10, 95.0)], 0),        # cheaper later: nobody could have known
    ([("2025-04-10", "Asha", 10, 95.0), ("2025-05-10", "Asha", 10, 100.0)], 50),       # cheaper before: that is a gap
    ([("2025-04-10", "Asha", 10, 95.0), ("2025-07-09", "Asha", 10, 100.0)], 50),       # 90 days before still counts, across a quarter's end
    ([("2025-04-10", "Asha", 10, 95.0), ("2025-07-10", "Asha", 10, 100.0)], 0),        # 91 days is too old
    ([("2025-04-10", "Asha", 10, 95.0), ("2025-04-10", "Bina", 10, 100.0)], 50),       # the same day: both prices were on offer
    ([("2025-04-10", "Asha", 20, 95.0), ("2025-05-10", "Asha", 10, 100.0)], 0),        # the cheaper order was bigger
])
def test_no_hindsight(rows, gap):
    assert bought(*rows).gap == pytest.approx(gap)


def test_a_line_without_a_date_is_not_judged():
    assert bought(("2025-04-10", "Asha", 10, 95.0), (None, "Asha", 10, 100.0)).gap == 0


# ── what happened after a conversation ────────────────────────────────────────
def test_follow_up_by_hand():
    from sourcing.analyse import follow_up, new_talk
    r = bought(("2025-04-10", "Asha", 10, 90.0), ("2025-05-01", "Bina", 10, 110.0), ("2025-06-01", "Bina", 30, 110.0),   # Bina is dearer
               ("2025-06-15", "Bina", 5, 110.0),                                                                          # the day we speak: still before
               ("2025-07-01", "Bina", 20, 104.5), ("2025-08-01", "Bina", 20, 99.0), ("2025-08-02", "Asha", 10, 88.2))
    f = follow_up(r.lines, "Bina", new_talk(r.lines, "Bina", "2025-06-15"))
    assert f["saved"] == pytest.approx(20 * 5.5 + 20 * 11) and f["change"] == pytest.approx(-7.5) and f["state"] == "down"
    assert f["others"] == pytest.approx(-2)
    assert follow_up(r.lines, "Bina", new_talk(r.lines, "Bina", "2025-09-01"))["state"] == "none"


def test_next_months_file_is_compared_with_the_old_prices():
    from sourcing.analyse import follow_up, new_talk
    from sourcing.screen import latest_talks
    old = bought(("2025-04-10", "Asha Pvt Ltd", 10, 90.0), ("2025-05-01", "Bina Pvt Ltd", 10, 110.0))
    talk = new_talk(old.lines, "Bina Pvt Ltd", "2025-06-01") | {"id": "a"}
    new = bought(("2025-07-01", "BINA PRIVATE LIMITED", 10, 99.0), ("2025-07-02", "Asha Private Limited", 5, 81.0))  # new purchases only, names spelled another way
    vendor, = latest_talks(new.lines, [talk])
    f = follow_up(new.lines, vendor, talk)
    assert vendor == "BINA PRIVATE LIMITED" and f["saved"] == pytest.approx(110) and f["change"] == pytest.approx(-10) and f["others"] == pytest.approx(-10)
    from sourcing.analyse import redate
    moved = redate(new.lines, vendor, talk, "2025-06-10")  # correcting the day from the new file, which can't see the old prices
    assert moved["on"] == "2025-06-10" and follow_up(new.lines, vendor, moved)["saved"] == pytest.approx(110)


def test_buying_from_a_dearer_vendor_is_not_a_price_rise():
    from sourcing.analyse import follow_up, new_talk
    # Asha always charges 75 and Osaka 120. Later we buy mostly from Osaka: the average jumps, but no price moved.
    r = bought(("2025-05-01", "Asha", 90, 75.0), ("2025-05-02", "Osaka", 10, 120.0), ("2025-05-03", "Kirana", 10, 90.0),
               ("2025-08-01", "Asha", 10, 75.0), ("2025-08-02", "Osaka", 90, 120.0), ("2025-08-03", "Kirana", 10, 85.0))
    zed = r.changes[r.changes["label"] == "Zed part"].iloc[0]
    assert zed["effect"] == pytest.approx(-50)  # only Kirana moved: 10 pieces, 5 rupees less
    assert follow_up(r.lines, "Kirana", new_talk(r.lines, "Kirana", "2025-06-01"))["others"] == pytest.approx(0)
