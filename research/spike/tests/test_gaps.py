from pathlib import Path

import pandas as pd
import pytest

from spike import gaps

FX = Path(__file__).parent / "fixtures"


def load(name):
    return pd.read_csv(FX / name, parse_dates=["Date"], index_col="Date")


def test_split_sanity_passes_adjusted():
    g = gaps.compute_gaps({"NVDA": load("prices_nvda_split_ok.csv")})
    assert len(g) == 1
    row = g.iloc[0]
    assert row.d_prev.isoformat() == "2024-06-07" and row.type == "WEEKEND"
    assert row.g == pytest.approx(120.37 / 120.888 - 1)
    gaps.split_sanity(g)


def test_split_sanity_catches_unadjusted():
    g = gaps.compute_gaps({"NVDA": load("prices_nvda_split_raw.csv")})
    with pytest.raises(gaps.SplitSanityError):
        gaps.split_sanity(g)


def test_calendar_union_and_missing_dates():
    a = load("prices_nvda_split_ok.csv")
    b = a.drop(pd.Timestamp("2024-06-07"))   # ticker missing a day -> no fake Thu->Mon closure for it
    g = gaps.compute_gaps({"A": a, "B": b})
    assert set(g.ticker) == {"A"}
    assert gaps.calendar_mismatches({"A": a, "B": b}) == {"B": ["2024-06-07"]}


def test_summary_and_joint():
    rows = []
    for i, cid in enumerate(["2024-01-05_2024-01-08", "2024-01-12_2024-01-16"]):
        for j, t in enumerate(["A", "B", "C", "D", "E"]):
            dp, dn = cid.split("_")
            rows.append(dict(ticker=t, d_prev=pd.Timestamp(dp).date(), d_next=pd.Timestamp(dn).date(), type="WEEKEND",
                             close_prev=100, open_next=100, g=-0.06 if (i == 0 and j < 4) else 0.01))
    df = pd.DataFrame(rows)
    assert gaps.joint_drops(df, k=4, thr=-0.05) == ["2024-01-05_2024-01-08"]
    s = gaps.summary(df)
    assert set(s.columns) >= {"ticker", "n", "sigma", "p1", "p5", "p95", "p99", "min", "max", "worst5"}
    assert s.set_index("ticker").loc["A", "n"] == 2
