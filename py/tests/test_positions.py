import json

import pandas as pd

from gapguard.data import positions as P

COLS = "position_key,coll_AAPL_raw,coll_AAPL_usd,coll_other_usd,debt_usdc,debt_usd,hf,avg_cf"


def _snap(d, name, kind, cid, block, target, rows, sidecar=True):
    (d / f"{name}.csv").write_text(COLS + "\n" + "\n".join(rows) + "\n")
    if sidecar:
        (d / f"{name}.json").write_text(json.dumps(dict(kind=kind, closure_id=cid, target_time=target, block=block,
                                                        block_ts=target, oracle_prices={"AAPLc": 300.0, "SPCXc": None})))


def _fixture(tmp_path):
    _snap(tmp_path, "2026-11-21_freeze_100", "freeze", "2026-11-20_2026-11-23", 100, "2026-11-21T01:00:00+00:00",
          ["a,10,3000.0,0.0,1000000,1.0,2.4,0.73", "b,0,0.0,50.0,0,0.0,,0.73"])
    _snap(tmp_path, "2026-11-28_freeze_200", "freeze", "2026-11-27_2026-11-30", 200, "2026-11-28T01:00:00+00:00",
          ["a,10,3100.0,0.0,1000000,1.0,2.5,0.73"])
    _snap(tmp_path, "2026-11-29_daily_300", "daily", "", 300, "2026-11-29T21:00:00+00:00",
          ["a,10,3200.0,0.0,1000000,1.0,2.6,0.73"])
    _snap(tmp_path, "2026-11-30_daily_400", "daily", "", 400, "2026-11-30T21:00:00+00:00", ["a,1,1,0,0,0,,0"], sidecar=False)


def test_load_frame(tmp_path):
    _fixture(tmp_path)
    df = P.load(tmp_path)
    assert len(df) == 4                                   # the CSV without a sidecar is ignored
    assert set(df.kind) == {"freeze", "daily"}
    assert df.block.dtype.kind == "i" and df.debt_usdc.dtype.kind == "i"
    assert df.px_AAPLc.eq(300.0).all() and df.px_SPCXc.isna().all()
    assert df.hf.isna().sum() == 1
    assert pd.api.types.is_datetime64_any_dtype(df.block_ts)


def test_latest(tmp_path):
    _fixture(tmp_path)
    df = P.latest("freeze", tmp_path)
    assert set(df.block) == {200} and df.closure_id.iloc[0] == "2026-11-27_2026-11-30"
    assert set(P.latest("daily", tmp_path).block) == {300}
