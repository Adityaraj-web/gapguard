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


def test_refresh_tail_overwrites_revised_recent_bar_and_logs():
    from datetime import date
    tail = _df([("2026-11-20", 1.0, 1.0), ("2026-12-04", 5.0, 6.0)])
    fetched = _df([("2026-11-20", 9.0, 9.0), ("2026-12-04", 5.0, 6.5), ("2026-12-07", 7.0, 8.0)])
    new, rev = prices.refresh_tail(tail, fetched, since=date(2026, 11, 30))
    assert new.loc["2026-12-04", "Close"] == 6.5 and new.loc["2026-12-07", "Close"] == 8.0
    assert new.loc["2026-11-20", "Close"] == 1.0                     # older than 7 days: kept as stored
    assert rev == [{"date": "2026-12-04", "field": "Close", "old": 6.0, "new": 6.5}]


def test_load_online_refetches_last_7_days_with_fake_fetcher(tmp_path, monkeypatch, capsys):
    from datetime import date
    from spike import config as sconfig
    from gapguard import paths
    sp = tmp_path / "spike"
    (sp / "prices").mkdir(parents=True)
    (tmp_path / "py" / "prices").mkdir(parents=True)
    monkeypatch.setattr(sconfig, "RAW", sp)
    monkeypatch.setattr(sconfig, "TICKERS", ["AAA"])
    monkeypatch.setattr(paths, "RAW", tmp_path / "py")
    (sp / "prices/yahoo_AAA.csv").write_text("Date,Open,Close\n2026-12-01,1,1\n2026-12-02,2,2\n")
    (tmp_path / "py/prices/yahoo_tail_AAA.csv").write_text("Date,Open,Close\n2026-12-03,3,3\n2026-12-04,4,4\n")
    calls = []

    def fake(t, start, end):
        calls.append((t, start, end))
        return _df([("2026-12-03", 3.0, 3.0), ("2026-12-04", 4.0, 4.25)])

    px, info = prices.load(fetch_before=date(2026, 12, 4), fetcher=fake)
    assert calls and px["AAA"].loc["2026-12-04", "Close"] == 4.25
    assert info["AAA"]["revisions"] == [{"date": "2026-12-04", "field": "Close", "old": 4.0, "new": 4.25}]
    assert "AAA 2026-12-04 Close 4.0 -> 4.25" in capsys.readouterr().out
    calls.clear()
    px, _ = prices.load(fetch_before=date(2026, 12, 4), offline=True, fetcher=fake)
    assert calls == [] and px["AAA"].loc["2026-12-04", "Close"] == 4.25
