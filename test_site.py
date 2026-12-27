"""The page, the panel, the reports and the memory, driven the way a visitor would."""
import json
from io import BytesIO
from pathlib import Path

import openpyxl
import pytest
import samples
import second_opinion
from pptx import Presentation
from streamlit.testing.v1 import AppTest
from test_figures import run

from sourcing import findings, screen, store
from sourcing.analyse import actions, analyse, new_talk, period_names
from sourcing.export_excel import build_excel
from sourcing.export_ppt import build_presentation
from sourcing.sample import TALKS, sample_register

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def loaded(name, data):
    r, rep, found = run(data, name)
    rep.sheets = [(s.name, len(s.df), use, why) for s, _, use, why in found]
    return r, rep


def every_page(r, rep):
    """Every state the page can be in: each category, each quarter, each vendor and a spread of items."""
    p = r.lines
    talks = [new_talk(p, v, on) | {"id": v} for v in r.vendors["vendor"][:5] for on in ("2025-08-01", "2025-11-01", "2030-01-01")]
    yield screen.work_list(p, r, [])
    yield screen.work_list(p, r, talks, kept=False)
    for per in [None, *period_names(p)]:
        every = analyse(p, None, per)
        for cat in [None, *r.categories["category"][:4]]:
            part = every if cat is None else analyse(p, cat, per)
            if len(part.lines):
                yield screen.workspace(p, part, every, rep, cat, per, {"x"}, "v")
                yield screen.work_list(p, part, talks)
    for v in r.vendors["vendor"][:12]:
        yield screen.vendor_page(p, r, v, talks)
    for k in r.items["key"][::max(1, len(r.items) // 12)]:
        yield screen.item_page(p, r, k)


@pytest.mark.parametrize("source", ["sample", "plain", "blank_country", "no_item_code", "typo_price", "random 3", "random 7", "random 11"])
def test_every_page_can_be_drawn(source):
    r, rep = loaded(*(sample_register() if source == "sample" else second_opinion.case(int(source.split()[1]))[:2] if " " in source else samples.CASES[source]()[:2]))
    pages = list(every_page(r, rep))
    assert len(pages) > 5 and all(pages)
    json.dumps(pages, allow_nan=False)  # fails on anything a browser can't take


def test_parts_add_up_to_the_whole():
    r, _ = loaded(*sample_register())
    for pieces in ([analyse(r.lines, c) for c in r.categories["category"]], [analyse(r.lines, None, p) for p in period_names(r.lines)]):
        for f in ("spend", "gap", "elsewhere", "ceiling", "imports"):
            assert sum(getattr(x, f) for x in pieces) == pytest.approx(getattr(r, f))
    for t in (r.categories, r.vendors, r.items, r.types):
        assert t["gap"].sum() == pytest.approx(r.gap)


def test_the_map_is_to_scale():
    r, _ = loaded(*sample_register())
    m = screen.spend_map(r)
    assert sum(c["value"] for c in m) == pytest.approx(r.spend)
    assert sum(v["value"] for c in m for v in c["vendors"] if v["abroad"]) == pytest.approx(r.imports, rel=0.02)  # the red area is the import share
    assert all(sum(v["value"] for v in c["vendors"]) == pytest.approx(c["value"], rel=0.02) for c in m)


def test_the_work_list_covers_the_gap():
    for name, data, _ in (sample_register() + (0,), samples.big(6000)):  # one small register, one where every gap is a tiny share of spend
        r, _ = loaded(name, data)
        jobs = [a for a in actions(r, 10_000) if a["kind"] == "price"]
        assert r.gap > 0 and sum(a["worth"] for a in jobs) == pytest.approx(r.gap, rel=0.01) and len(actions(r)) >= 20


def open_page(name=None, data=None):
    at = AppTest.from_file(APP, default_timeout=40).run()
    if data is None:
        next(b for b in at.button if "made-up" in b.label).click().run()
    else:
        at.file_uploader[0].upload(name, data, "application/octet-stream").run()
    assert not at.exception, at.exception
    return at


def test_sample_opens():
    at = open_page()
    assert at.session_state.lines is not None and len(at.session_state.done) == 0
    todo = at.session_state.cache["todo"]
    assert {x["vendor"]: x["state"] for x in todo["spoken"]} == {"Kirana Bearings Ltd": "down", "Om Packaging Industries": "same"}
    assert not {x["vendor"] for x in todo["spoken"]} & {x["vendor"] for x in todo["todo"]}  # spoken to, so no longer on the list


def test_conversations_outlive_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCING_SAVE", str(tmp_path))
    store.put_talks(lambda ts: [*ts, {"id": "a", "vendor": "ASHA POLYMERS", "on": "2025-05-01", "items": []}])
    store.put_talks(lambda ts: [*ts, {"id": "b", "vendor": "Nobody Ltd", "on": "2025-05-01", "items": []}])
    at = open_page("may.xlsx", samples.xlsx({"Q1": samples.lines()}))
    todo = at.session_state.cache["todo"]
    assert [x["vendor"] for x in todo["spoken"]] == ["Asha Polymers"] and "1 vendor" in todo["small"]
    (tmp_path / "talks.json").write_text("{broken", encoding="utf-8")
    assert store.talks() == [] and len(list(tmp_path.glob("talks damaged*.json"))) == 1  # a damaged list is set aside, never overwritten


def test_unknown_columns_ask_for_help_then_are_remembered(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCING_SAVE", str(tmp_path / "saved"))
    d = samples.lines().rename(columns={"Vendor Name": "Firm", "Value IN INR": "Rupees"})
    at = open_page("odd.xlsx", samples.xlsx({"Q1": d}))
    assert at.session_state.lines is None and at.warning
    at.multiselect[0].set_value(["Q1"])
    boxes = {b.label: b for b in at.selectbox}
    boxes["Value (INR) (needed)"].set_value("Rupees")
    boxes["Vendor (needed)"].set_value("Firm")
    next(b for b in at.button if b.label == "Update the figures").click().run()
    assert not at.exception and at.session_state.lines["value"].sum() == pytest.approx(d["Rupees"].sum())
    d["Rupees"] *= 2  # next month's file, same headings: no questions this time
    at = open_page("odd2.xlsx", samples.xlsx({"Q1": d}))
    assert at.session_state.lines["value"].sum() == pytest.approx(d["Rupees"].sum())
    assert len(store.recent()) == 2


def test_monthly_files_are_read_as_one_register():
    a, b = samples.lines(), samples.lines()
    b["Quantity"] += 100
    b["Value IN INR"] = b["Quantity"] * b["INR Price"]
    at = AppTest.from_file(APP, default_timeout=40).run()
    at.file_uploader[0].upload("April.xlsx", samples.xlsx({"Sheet1": a}), "x").upload("May.csv", b.to_csv(index=False).encode(), "x").run()
    assert not at.exception and at.session_state.lines["value"].sum() == pytest.approx(samples.total(a) + samples.total(b))


def test_broken_file_shows_a_message():
    at = open_page("x.xlsx", b"PK\x03\x04 broken")
    assert at.error and "Excel" in at.error[0].value


def test_nothing_is_kept_unless_switched_on(tmp_path, monkeypatch):
    monkeypatch.delenv("SOURCING_SAVE", raising=False)
    store.save("abc", [("a.csv", b"x")], {})
    assert store.folder() is None and store.recent() == [] and store.files("abc") is None
    monkeypatch.setenv("SOURCING_SAVE", str(tmp_path))
    store.save("abc", [("../../evil.csv", b"x")], {"done": ["j"]})
    assert store.files("abc") == [("../../evil.csv", b"x")] and store.about("abc")["done"] == ["j"]
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["0", "about.json"]  # the file's own name is never used as a path
    assert store.files("../abc") is None
    store.forget("abc")
    assert store.recent() == []


def test_reports_agree_with_the_site():
    r, rep = loaded(*sample_register())
    jobs = actions(r)
    done = frozenset([screen.action_id(jobs[0])])
    wb = openpyxl.load_workbook(BytesIO(build_excel(r, rep, "Test", done)), data_only=True)
    column = lambda s, j: [row[j] or 0 for row in wb[s].iter_rows(min_row=3, values_only=True)]  # noqa: E731
    assert len(wb.sheetnames) == 10
    assert sum(column("1. Category Spend", 1)) == pytest.approx(r.spend) and sum(column("6. SKU Composition Detail", 3)) == pytest.approx(r.spend)
    assert sum(column("3. Price Discovery", 9)) == pytest.approx(r.gap) and sum(column("7. Vendors", 5)) == pytest.approx(r.gap)
    assert sum(column("8. Price Changes", 6)) == pytest.approx(r.changes["effect"].sum())
    assert column("To do", 4).count("Done") == 1
    p = Presentation(BytesIO(build_presentation(r, "Test", done)))
    words = " ".join(s.text_frame.text for sl in p.slides for s in sl.shapes if s.has_text_frame)
    talks = [new_talk(r.lines, v, on) | {"id": v} for v, on in TALKS]
    wb = openpyxl.load_workbook(BytesIO(build_excel(r, rep, "Test", done, talks)), data_only=True)
    f = [screen.follow_up(r.lines, v, t) for (v, _), t in zip(TALKS, talks)]
    assert sum(column("Follow-up", 8)) == pytest.approx(sum(x["saved"] for x in f)) and sum(str(x).startswith("Spoken to on") for x in column("To do", 4)) == 2
    assert len(p.slides) == 7 and findings.action(jobs[1], r)[0] in words and findings.action(jobs[0], r)[0] not in words


def test_text_from_the_file_cannot_become_code():
    d = samples.lines()
    d["Vendor Name"] = "=HYPERLINK(\"http://x\")"
    r, rep = loaded("x.csv", d.to_csv(index=False).encode())
    wb = openpyxl.load_workbook(BytesIO(build_excel(r, rep, "T")))
    assert wb["4. Vendor Concentration"]["B3"].data_type == "s"
    web = Path(APP).parent / "web"
    assert not any(w in f.read_text(encoding="utf-8") for f in web.glob("*.js") for w in ("innerHTML", "insertAdjacentHTML", "outerHTML", "eval("))
