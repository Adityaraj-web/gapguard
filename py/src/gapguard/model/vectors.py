"""M4: py/params/band_params.json (fit + M3 decisions) and band_vectors.json (golden cases for F07 / F04).

Prices are AggregatorV3-style integers with 8 decimals. Floats are written with Python's shortest round-trip repr.
"""
from __future__ import annotations

import copy
import itertools
import json
from datetime import datetime, timezone

from gapguard.model import band as B
from gapguard.model.band import MODES

VERSION = "f03-1"
DEX_PAD = 0.005
MAX_SIGNAL_AGE_MIN = 90
PRICE_DECIMALS = 8
STAMPS = ("generated_at", "git_commit")

FORMULA = [
    "All arithmetic is IEEE-754 float64, evaluated left to right exactly as written; P and D are 8-decimal integers.",
    "sigma = params.sigma[ticker] if present else params.sigma.default",
    "kind/reason: checkpoint.use_signal == false -> fallback/use_signal_false; r == null -> fallback/no_signal;",
    "             signal_age_min == null or signal_age_min > max_signal_age_min -> fallback/stale; else signal/ok",
    "signal:   beta = checkpoint.beta (number, or beta[ticker] else beta_default); q = checkpoint[mode]; w = checkpoint.widen_w",
    "fallback: beta = 0.0, r = 0.0; q = fallback[mode]; w = checkpoint.widen_w if reason == use_signal_false else fallback.widen_w",
    "c = beta*r",
    "s_lo = sigma*q.q_lo ; s_lo = s_lo*w ; s_hi = sigma*q.q_hi ; s_hi = s_hi*w",
    "lo_ret = c + s_lo ; hi_ret = c + s_hi",
    "if hi_ret - lo_ret < min_width: h = min_width/2 ; lo_ret = c - h ; hi_ret = c + h ; min_width_clamped = true",
    "lo = floor(P*(1 + lo_ret)) ; hi = ceil(P*(1 + hi_ret))",
    "if D != null and D < lo: lo = floor(D*(1 - dex_pad)) ; dex = 'lo'",
    "elif D != null and D > hi: hi = ceil(D*(1 + dex_pad)) ; dex = 'hi'",
    "fallbackLo: x = sigma*fallback.stress.q_lo ; x = x*fallback.widen_w ; y = 1 + x ; fallbackLo = floor(P*y)",
]


def dumps(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, allow_nan=False) + "\n"


def stamped(body: dict, old: dict | None, now: str, commit: str) -> str:
    """Keep the old generated_at/git_commit when the content is unchanged (byte-identical reruns)."""
    if old and {k: v for k, v in old.items() if k not in STAMPS} == body:
        return dumps(old)
    return dumps({**body, "generated_at": now, "git_commit": commit})


def _q(lv: dict) -> dict:
    return {"q_lo": lv["q_lo"], "q_hi": lv["q_hi"]}


def build_params(fit: dict, dec: dict, manifest_sha: str) -> dict:
    cps = {}
    for k, f in fit["checkpoints"].items():
        d = dec["checkpoints"][k]
        cp = {"use_signal": d["use_signal"], "beta": f["beta"], "widen_w": d["widen_w"],
              "n_pairs": f["n_pairs"], "n_closures": f["n_closures"],
              "clamped": {m: f[m]["clamped"] for m in MODES}, **{m: _q(f[m]) for m in MODES}}
        if dec["rule4"]["per_ticker"]:
            raise NotImplementedError("rule 4 selected per-ticker β: fit.json must carry the per-ticker fit")   # not reached on this data
        cps[k] = cp
    fb = fit["fallback"]
    return {"version": VERSION, "data_manifest_sha256": manifest_sha, "checkpoints": cps, "sigma": fit["sigma"],
            "fallback": {"widen_w": dec["fallback"]["widen_w"], "n": fb["n"], "n_closures": fb["n_closures"],
                         "clamped": {m: fb[m]["clamped"] for m in MODES}, **{m: _q(fb[m]) for m in MODES}},
            "dex_pad": DEX_PAD, "min_width": dec["thresholds"]["min_width"], "max_signal_age_min": MAX_SIGNAL_AGE_MIN,
            "price_decimals": PRICE_DECIMALS}


def synthetic(params: dict) -> dict:
    """Shipped params with every checkpoint's signal on and a tiny-σ ticker, so the signal path and the min-width
    clamp are exercised whatever M3 decided (min-width cannot bind with the fitted σ)."""
    p = copy.deepcopy(params)
    for cp in p["checkpoints"].values():
        cp["use_signal"] = True
    spans = [(blk[m]["q_hi"] - blk[m]["q_lo"]) * blk["widen_w"] for blk in [*p["checkpoints"].values(), p["fallback"]] for m in MODES]
    p["sigma"]["TINY"] = float(f"{0.5 * p['min_width'] / max(spans):.3g}")      # every TINY band is clamped
    return p


def _case(params: dict, cid: str, which: str, **inp) -> dict:
    b = B.compute(params, **inp)
    exp = {k: getattr(b, k) for k in ("lo", "hi", "kind", "reason", "dex", "min_width_clamped", "lo_ret", "hi_ret", "fallbackLo")}
    return {"id": cid, "params": which, **inp, "expect": exp}


def build_cases(params: dict, syn: dict, inputs: dict) -> list[dict]:
    """inputs: {ticker: {"P": int, "r": {checkpoint: float}}} from the latest closure in the dataset."""
    tick = sorted(inputs)
    cases = []
    for i, (k, m, s, dx, mw) in enumerate(itertools.product(["freeze", "mid", "late", "resume"], list(MODES), ["signal", "fallback"],
                                                            ["no_dex", "dex_outside"], ["min_width_off", "min_width_on"])):
        t = tick[i % len(tick)]
        P = inputs[t]["P"]
        prm, which, tk = (params, "shipped", t) if mw == "min_width_off" else (syn, "synthetic", "TINY")
        r = inputs[t]["r"][k] if s == "signal" else None
        age = (5 + i % 60) if s == "signal" else None
        D = None
        if dx == "dex_outside":
            b0 = B.compute(prm, P=P, ticker=tk, checkpoint=k, mode=m, r=r, signal_age_min=age)
            D = b0.hi + P // 50 if i % 8 < 4 else b0.lo - P // 50
        c = _case(prm, "-".join((k, m, s, dx, mw)), which, P=P, ticker=tk, checkpoint=k, mode=m, r=r, signal_age_min=age, D=D)
        c["matrix"] = [k, m, s, dx, mw]
        cases.append(c)
    # signal path at ordinary σ (synthetic: use_signal on), D inside, staleness boundary, unknown ticker, extreme P
    t0 = tick[0]
    P0, r0 = inputs[t0]["P"], inputs[t0]["r"]
    for k in ("freeze", "mid", "late", "resume"):
        for m in MODES:
            cases.append(_case(syn, f"syn-signal-{k}-{m}", "synthetic", P=P0, ticker=t0, checkpoint=k, mode=m, r=r0[k], signal_age_min=30, D=None))
    b0 = B.compute(syn, P=P0, ticker=t0, checkpoint="resume", mode="normal", r=r0["resume"], signal_age_min=1)
    extras = [
        ("dex-inside", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="resume", mode="normal", r=r0["resume"], signal_age_min=1,
                                             D=(b0.lo + b0.hi) // 2)),
        ("dex-at-lo-edge", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="resume", mode="normal", r=r0["resume"], signal_age_min=1, D=b0.lo)),
        ("dex-below-1", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="resume", mode="normal", r=r0["resume"], signal_age_min=1, D=b0.lo - 1)),
        ("dex-above-1", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="resume", mode="normal", r=r0["resume"], signal_age_min=1, D=b0.hi + 1)),
        ("age-90-signal", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="late", mode="normal", r=r0["late"], signal_age_min=90, D=None)),
        ("age-91-stale", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="late", mode="normal", r=r0["late"], signal_age_min=91, D=None)),
        ("age-null-stale", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="late", mode="stress", r=r0["late"], signal_age_min=None, D=None)),
        ("unknown-ticker-default-sigma", params, "shipped", dict(P=P0, ticker="SPCX", checkpoint="freeze", mode="normal", r=0.01, signal_age_min=1, D=None)),
        ("unknown-ticker-signal", syn, "synthetic", dict(P=P0, ticker="SPCX", checkpoint="freeze", mode="stress", r=-0.01, signal_age_min=1, D=None)),
        ("p-one-unit", params, "shipped", dict(P=1, ticker=t0, checkpoint="resume", mode="normal", r=None, signal_age_min=None, D=None)),
        ("p-1e8", params, "shipped", dict(P=100_000_000, ticker=t0, checkpoint="resume", mode="stress", r=None, signal_age_min=None, D=None)),
        ("p-large", params, "shipped", dict(P=987_654_321_098, ticker=tick[-1], checkpoint="mid", mode="normal", r=0.02, signal_age_min=0, D=None)),
        ("r-zero-signal", syn, "synthetic", dict(P=P0, ticker=t0, checkpoint="mid", mode="normal", r=0.0, signal_age_min=0, D=None)),
    ]
    for cid, prm, which, inp in extras:
        cases.append(_case(prm, cid, which, **inp))
    return cases


def selection_cases(schedule: dict) -> list[dict]:
    from datetime import timedelta

    from spike.timeutil import parse_iso
    cl = schedule["closures"]
    pick = [cl[0]]
    pick += [next(c for c in cl if c["type"] == "MIDWEEK")]
    pick += [next(c for c in cl if c["closure_id"].startswith("2027-03-12"))]       # DST starts Sun 2027-03-14
    pick += [next(c for c in cl if c["type"] == "LONG")]
    z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for c in pick:
        cps = {k: parse_iso(v) for k, v in c["checkpoints"].items()}
        f, r = parse_iso(c["freeze_utc"]), parse_iso(c["resume_utc"])
        taus = {"before-freeze": f - timedelta(seconds=1), "at-freeze": f, "at-resume-ckpt": cps["resume"],
                "resume-ckpt+59s": cps["resume"] + timedelta(seconds=59), "at-oracle-resume": r}
        if "mid" in cps:
            taus["mid-1s"] = cps["mid"] - timedelta(seconds=1)
        else:
            taus["where-mid-would-be"] = f + (cps["late"] - f) / 2
        taus["at-late"] = cps["late"]
        for name, tau in taus.items():
            out.append({"id": f"{c['closure_id']}-{name}", "closure_id": c["closure_id"], "type": c["type"],
                        "checkpoints": c["checkpoints"], "dropped_checkpoints": c["dropped_checkpoints"],
                        "freeze_utc": c["freeze_utc"], "resume_utc": c["resume_utc"], "tau": z(tau),
                        "expect": B.select_checkpoint(cps, f, r, tau)})
    return out


def latest_inputs(ds) -> dict:
    """P (frozen oracle, 8 dec) and r_k for each ticker at the latest closure since launch."""
    o = ds.oracle_reopen
    last = o.closure_id.max()
    out = {}
    for row in o[o.closure_id == last].itertuples():
        s = ds.signals[(ds.signals.closure_id == last) & (ds.signals.ticker == row.ticker)]
        out[row.ticker] = {"P": int(round(row.pre_answer * 10 ** PRICE_DECIMALS)),
                           "r": {k: float(v) for k, v in zip(s.checkpoint, s.r_k)}, "closure_id": last}
    return out


def run() -> dict:
    """`gg model vectors`: band_params.json + band_vectors.json from results/f03/{fit,decisions}.json."""
    from spike.snapshot import git_commit

    from gapguard import paths
    from gapguard.model import dataset
    from gapguard.util import sha256_bytes, write_if_changed
    ds = dataset.load()
    fit = json.loads((paths.RESULTS / "fit.json").read_text())
    dec = json.loads((paths.RESULTS / "decisions.json").read_text())
    for name, d in (("fit.json", fit), ("decisions.json", dec)):
        if d["data_manifest_sha256"] != ds.manifest_sha256:
            raise RuntimeError(f"{name} was made from another dataset: run gg model fit / eval first")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    commit = git_commit()
    pp, vp = paths.PARAMS / "band_params.json", paths.PARAMS / "band_vectors.json"
    params = build_params(fit, dec, ds.manifest_sha256)
    ptxt = stamped(params, json.loads(pp.read_text()) if pp.exists() else None, now, commit)
    a = write_if_changed(pp, ptxt)
    params = json.loads(ptxt)
    syn = synthetic(params)
    inputs = latest_inputs(ds)
    sched = json.loads((paths.SCHEDULE / "closures_upcoming.json").read_text())
    body = {"version": VERSION, "params_sha256": sha256_bytes(ptxt.encode()), "data_manifest_sha256": ds.manifest_sha256,
            "formula": FORMULA, "price_decimals": PRICE_DECIMALS, "inputs_from_closure": next(iter(inputs.values()))["closure_id"],
            "synthetic_params": syn, "cases": build_cases(params, syn, inputs), "selection_cases": selection_cases(sched)}
    b = write_if_changed(vp, stamped(body, json.loads(vp.read_text()) if vp.exists() else None, now, commit))
    return {"params_changed": a, "vectors_changed": b, "cases": len(body["cases"]), "selection_cases": len(body["selection_cases"])}
