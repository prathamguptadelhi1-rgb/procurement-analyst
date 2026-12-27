"""The app against a second calculator, on random messy registers."""
import datetime as dt
import random

import pandas as pd
import pytest
import second_opinion
from test_figures import run

from sourcing.analyse import follow_up, new_talk


@pytest.mark.parametrize("seed", range(80))
def test_both_calculators_agree(seed):
    name, data, want = second_opinion.case(seed)
    r, rep, _ = run(data, name)

    def close(a, b):  # a rounded value or a price read back from one can move a line by half a paisa a unit
        return a == pytest.approx(b, rel=2e-3, abs=2.0)

    d = r.lines
    assert rep.tally["read"] == rep.tally["used"] + rep.tally["totals"] + rep.tally["no value"]
    assert all(t[3] for t in rep.totals)
    assert r.spend == pytest.approx(want["spend"], abs=0.01)
    assert dict(zip(r.categories["category"], r.categories["value"])) == pytest.approx(want["by_category"], abs=0.01)
    assert dict(zip(r.vendors["vendor"], r.vendors["value"])) == pytest.approx(want["by_vendor"], abs=0.01)
    assert (r.imports, r.unknown) == pytest.approx((want["imports"], want["unknown"]), abs=0.01)
    assert int(d["odd"].sum()) == want["odd"]
    assert close(r.gap, want["gap"]) and close(r.ceiling, want["ceiling"]) and close(r.elsewhere, want["elsewhere"])
    got = d.groupby("vendor")["gap"].sum().to_dict()
    assert all(close(got[v], g) for v, g in want["gap_by_vendor"].items())
    assert close(r.both_sources["difference"].sum(), want["local"])
    got = {k.split("\x1f")[0]: e for k, e in zip(r.changes["key"], r.changes["effect"])}
    assert set(got) == set(want["changes"]) and all(close(got[k], e) for k, e in want["changes"].items())
    assert d.loc[d["again"], "value"].sum() == pytest.approx(want["twice"], abs=0.01)

    if not want["dated"]:
        return
    rng = random.Random(seed)  # three conversations with random vendors on random days
    for vendor in rng.sample(sorted({x["vendor"] for x in want["ok"]}), 3):
        days = [x["date"] for x in want["ok"] if x["vendor"] == vendor]  # often a day we also bought something: that purchase is still "before"
        on = rng.choice(days) if rng.random() < .6 else dt.date(2025, 4, 1) + dt.timedelta(days=rng.randrange(20, 330))
        theirs = second_opinion.after_talking(want["ok"], vendor, on)
        talk = new_talk(d, vendor, on)
        got = follow_up(d, vendor, talk)
        assert {x["key"].split("\x1f")[0] for x in talk["items"]} == theirs["items"]
        assert close(got["saved"], theirs["saved"]) and close(got["bought"], theirs["bought"])
        assert (got["others"] is None) == (theirs["others"] is None)
        assert got["others"] is None or got["others"] == pytest.approx(theirs["others"], abs=0.1)
        # next month's file holds only what was bought since. The note has kept the old prices, so the result must be the same
        later = follow_up(d[d["date"] > pd.Timestamp(on)], vendor, talk)
        assert (later["saved"], later["others"]) == pytest.approx((got["saved"], got["others"]))
