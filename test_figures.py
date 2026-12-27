"""Each messy register must give the known right answer."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import samples  # noqa: E402

from sourcing.analyse import analyse, prepare  # noqa: E402
from sourcing.clean import combine, survey  # noqa: E402
from sourcing.read import read_file  # noqa: E402


def run(data, name):
    found = survey(read_file(data, name))
    df, rep = combine([(s, m) for s, m, use, _ in found if use])
    return analyse(prepare(df)), rep, found


def figures(r):
    return dict(spend=r.spend, import_pct=r.import_pct, savings=r.ceiling, vendors=r.n_vendors,
                types=dict(zip(r.lines["desc"], r.lines["type"])))


@pytest.mark.parametrize("case", samples.CASES)
def test_known_answer(case):
    name, data, truth = samples.CASES[case]()
    got = figures(run(data, name)[0])
    for k, v in truth.items():
        assert got[k] == (v if k == "types" else pytest.approx(v, rel=1e-6, abs=0.01)), k
