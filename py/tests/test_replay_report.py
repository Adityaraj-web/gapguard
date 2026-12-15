"""F08 report on synthetic runs: REPORT.md, headline.json (run ids, commit), the label wherever the headline appears,
and the "not better" rule (plan §5)."""
from __future__ import annotations

import json
from dataclasses import replace

from gapguard.replay import inputs as IN
from gapguard.replay import report as RP
from gapguard.replay import run as RN
from gapguard.replay import synthetic as SY
from gapguard.replay.inputs import TICKERS
from test_replay_run import ctx as synth_ctx


def test_report_builds_and_cites_run_ids(tmp_path):
    c = "2026-12-11_2026-12-14"
    b = SY.book("rw", n=60, seed=4)
    rw = IN.RealWeekend(c, "rw", {t: int(b.prices[j] * 0.97) for j, t in enumerate(TICKERS)},
                        {t: b.prices[j] for j, t in enumerate(TICKERS)}, {t: None for t in TICKERS})
    cx = synth_ctx([rw])
    cfgs = [RN.PRIMARY, replace(RN.PRIMARY, name="usdc-1e8", usdc="1e8"),
            replace(RN.PRIMARY, name="order-random", order="random", seeds=(0, 1)), RN.grid()[-1]]
    RN.run(cfgs, cx, out=tmp_path)
    r = RP.build(out=tmp_path, commit="abc1234", ctx=cx)
    md = (tmp_path / "REPORT.md").read_text()
    h = json.loads((tmp_path / "headline.json").read_text())
    assert h["git_commit"] == "abc1234" and h["primary_run_id"] in md
    assert set(h["run_ids"]) == {"primary", "usdc-1e8", "order-random", "real-weekends"}
    assert r["headline"].startswith("Labelled historical replay:") and "This is a model: 48 of 51" in r["headline"]
    assert "per weekend (mean; min–max" in r["headline"] and "P5–P95" in r["headline"]
    assert set(h["K_capacity_removed_usd_per_weekend"]) == {"mean", "min", "max", "p5", "p95"}
    assert "Floor-blocked crosses" in md
    exec_summary = md.split("## Executive summary")[1].split("## Method")[0]
    assert len([x for x in exec_summary.strip().splitlines() if x.strip()]) <= 10
    assert "Labelled historical replay" in exec_summary
    for f in ("1_m3_per_closure.png", "2_stuck_vs_gap.png", "3_worst_closure.png", "4_m5_per_closure.png"):
        assert (tmp_path / "charts" / f).stat().st_size > 1000
    assert RP.build(out=tmp_path, commit="abc1234", ctx=cx)["changed"] == []      # deterministic


def test_not_better_rule():
    z = {"sum": 0.0}
    prim = {"sq": {"m2a_usd": {"sum": 5.0}, "m2b_usd": {"sum": 1.0}, "m3_usd": {"sum": 3.0}, "m4_usd": z},
            "gg": {"m2a_usd": {"sum": 1.0}, "m2b_usd": {"sum": 2.0}, "m3_usd": {"sum": 3.0}, "m4_usd": z},
            "m5": {"m5_usd": {"mean": 0.0}}}
    worse, equal = RP.not_better(prim)
    assert worse == ["M2b", "M5"] and equal == ["M3", "M4"]
    prim["floor_blocked"] = {"crosses": 3, "closures": 2, "gg_minus_sq": {"m2a_usd": 0.0, "m3_usd": 1500.0}}
    worse, _ = RP.not_better(prim)
    assert worse[-1] == "M3 in the 2 closures with floor-blocked crosses (+$1.5k)"


def test_money_format():
    assert RP.money(1_234_567) == "$1.23M" and RP.money(12_345) == "$12.3k" and RP.money(5) == "$5" and RP.money(-2e6) == "-$2.00M"
