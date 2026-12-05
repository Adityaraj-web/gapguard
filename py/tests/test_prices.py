import pandas as pd

from gapguard.data import prices


def _df(rows):
    return pd.DataFrame(rows, columns=["Date", "Open", "Close"]).assign(Date=lambda d: pd.to_datetime(d.Date)).set_index("Date")


def test_merge_tail_keeps_base_on_overlap():
    base = _df([("2026-12-02", 1.0, 2.0), ("2026-12-03", 3.0, 4.0)])
    tail = _df([("2026-12-03", 30.0, 40.0), ("2026-12-04", 5.0, 6.0)])
    m, diffs = prices.merge_tail(base, tail)
    assert list(m.index.strftime("%Y-%m-%d")) == ["2026-12-02", "2026-12-03", "2026-12-04"]
    assert m.loc["2026-12-03", "Open"] == 3.0
    assert diffs == ["2026-12-03"]
