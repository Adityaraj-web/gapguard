"""S8: position snapshots for the F08 replay. Idempotent; archive eth_call only; never writes addresses."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import os
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from spike import config, timeutil

UTC = timezone.utc
KINDS = ("freeze", "pre_resume", "post_resume", "post_open")


@dataclass(frozen=True)
class Point:
    kind: str
    t: datetime
    closure_id: str | None = None

    @property
    def stem(self) -> str:
        return f"{self.t.astimezone(UTC).date().isoformat()}_{self.kind}"


def points(closures, launch: date, now: datetime) -> list[Point]:
    out = []
    for c in closures:
        if c.d_prev < launch:
            continue
        for k, t in timeutil.boundaries(c).items():
            if t <= now:
                out.append(Point(k, t, c.id))
    out += [Point("daily", t) for t in timeutil.daily_points(launch, now)]
    return sorted(out, key=lambda p: (p.t, p.kind))


# Closure source (D-024): the committed py calendar, not the Yahoo price cache. closures.csv holds history (from the
# price calendar, checked against holidays.json by `gg data check`); the schedule holds closures from 2026-12-01 on
# (from holidays.json), so it knows the current closure before its d_next has traded.
CLOSURES_CSV = config.REPO / "py" / "data" / "closures.csv"
SCHEDULE_JSON = config.REPO / "py" / "schedule" / "closures_upcoming.json"
_TIME_FIELDS = ("type", "freeze_utc", "resume_utc", "open_utc")


def load_closures(closures_csv: Path = CLOSURES_CSV, schedule_json: Path = SCHEDULE_JSON) -> list:
    """Union of py/data/closures.csv and py/schedule/closures_upcoming.json, by closure id, sorted by d_prev.
    Raises if a file is missing, if both files carry different times/type for one id, or if a file's type differs
    from timeutil.closure_type."""
    for p in (closures_csv, schedule_json):
        if not Path(p).exists():
            raise FileNotFoundError(f"S8 closure source {p} is missing: run `uv run gg data build` in py/")
    rows: dict[str, dict] = {}
    with open(closures_csv, newline="") as f:
        csv_rows = list(csv.DictReader(f))
    sched_rows = json.loads(Path(schedule_json).read_text())["closures"]
    for src, rs in (("closures.csv", csv_rows), ("schedule", sched_rows)):
        for r in rs:
            cid = r["closure_id"]
            if cid in rows:
                diff = [k for k in _TIME_FIELDS if rows[cid][k] != r[k]]
                if diff:
                    raise RuntimeError(f"S8: closures.csv and schedule disagree on {cid}: {diff}")
            rows[cid] = r
    out = []
    for cid, r in rows.items():
        c = timeutil.Closure.from_id(cid)
        if c.type != r["type"]:
            raise RuntimeError(f"S8: closure {cid} type {r['type']} != computed type {c.type}")
        out.append(c)
    return sorted(out, key=lambda c: c.d_prev)


def check_coverage(closures, launch: date, now: datetime) -> None:
    """From `launch` to `now`, every Saturday lies strictly inside a closure, and `now` is not past the last known
    closure's freeze (else the schedule has run out)."""
    if not closures or now > timeutil.boundaries(closures[-1])["freeze"]:
        raise RuntimeError(f"S8: no known closure after {now.isoformat()}: the schedule has run out; "
                           "extend schedule_end in py/config/params.json and rerun `uv run gg data build`")
    today = timeutil.to_et(now).date()
    d = launch + timedelta(days=(5 - launch.weekday()) % 7)
    while d <= today:
        if not any(c.d_prev < d < c.d_next for c in closures):
            raise RuntimeError(f"S8: no closure covers Saturday {d.isoformat()}: py/data/closures.csv and the schedule "
                               "leave a gap; run `uv run gg data build` in py/")
        d += timedelta(days=7)


def _atomic_write(path: Path, text: str):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def git_commit() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


class Writer:
    def __init__(self, out: Path, commit: str | None = None):
        self.out = Path(out)
        self.pos = self.out / "positions"
        self.pos.mkdir(parents=True, exist_ok=True)
        self.commit = commit or git_commit()

    def done(self, p: Point) -> bool:
        csvs = list(self.pos.glob(f"{p.stem}_*.csv"))
        return any(c.with_suffix(".json").exists() for c in csvs)

    def pending(self, pts: list[Point]) -> list[Point]:
        return [p for p in pts if not self.done(p)]

    def write_point(self, p: Point, block: int, rows: list[dict], meta: dict) -> int:
        base = self.pos / f"{p.stem}_{block}"
        cols = list(rows[0].keys()) if rows else ["position_key"]
        import io
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None else v) for k, v in r.items()})
        _atomic_write(base.with_suffix(".csv"), buf.getvalue())
        side = dict(kind=p.kind, closure_id=p.closure_id, target_time=p.t.isoformat(), block=block,
                    source="archive-eth_call", git_commit=self.commit, n_rows=len(rows), **meta)
        _atomic_write(base.with_suffix(".json"), json.dumps(side, indent=1, default=str))
        return 2

    def write_all(self, pts: list[Point], block_at, reader) -> int:
        n = 0
        for p in self.pending(pts):
            b = block_at(p.t)
            if b is None:
                continue
            rows, meta = reader(b)
            n += self.write_point(p, b, rows, meta)
        return n


def merge_candle_file(path: Path, new: list[dict]) -> bool:
    """Merge candles into a gzipped CSV (dedupe by open time). Returns True if the file changed."""
    from spike.hl import merge_candles
    old = []
    if path.exists():
        with gzip.open(path, "rt") as f:
            old = [{**r, "t": int(r["t"]), "T": int(r["T"]), "n": int(r["n"])} for r in csv.DictReader(f)]
    merged = merge_candles(old, new)
    cols = ["t", "T", "s", "i", "o", "c", "h", "l", "v", "n"]
    import io
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in merged:
        w.writerow(r)
    txt = buf.getvalue()
    if path.exists():
        with gzip.open(path, "rt") as f:
            if hashlib.sha256(f.read().encode()).digest() == hashlib.sha256(txt.encode()).digest():
                return False
    tmp = path.with_name(path.name + ".tmp")
    with gzip.GzipFile(tmp, "wb", mtime=0) as f:
        f.write(txt.encode())
    os.replace(tmp, path)
    return True


# ======================= orchestration (I/O) =======================
def run(out: Path | None = None, backfill_only: bool = False, collect_only: bool = False, dry_run: bool = False) -> dict:
    import pandas as pd

    from spike import aave_api, aave_chain, census, results
    from spike.chain import blocks
    from spike.chain import rpc as R

    out = Path(out or config.SNAPSHOTS)
    rpc = R.base()
    s3 = results.load("s3") or {}
    s7 = results.load("s7") or {}
    raw_users = json.loads((config.RAW / "aave" / "census_users.json").read_text())
    spoke, spoke_id, oracle = raw_users["spoke"], raw_users["spoke_id"], raw_users["oracle"]
    now = datetime.now(UTC)
    report = {"run_at": now.isoformat(), "points_written": 0, "files_written": 0}

    # refresh U (incremental activities, holders re-pulled) unless dry-run
    U = raw_users["U"]
    if not dry_run and not collect_only:
        acts = aave_api.activities(spoke)
        res_api = aave_api.reserves(spoke)
        H = []
        for r in res_api:
            s = r["asset"]["underlying"]["info"]["symbol"]
            if s in {f"{t}c" for t in config.TICKERS}:
                H += [x["address"] for x in aave_api.holders(r["id"], "SUPPLIED")]
            if s == "USDC":
                H += [x["address"] for x in aave_api.holders(r["id"], "BORROWED")]
        U = sorted(census.user_sets([a["user"] for a in acts if a.get("user")], H)["U"])
        raw_users["U"] = U
        (config.RAW / "aave" / "census_users.json").write_text(json.dumps(raw_users))
    earliest = (s3.get("activities_earliest") or "2026-09-25")[:10]
    launch = min(date(2026, 9, 25), date.fromisoformat(earliest))
    # closures from the committed py calendar (D-024), not the Yahoo cache: includes the current closure, whose
    # boundaries are offered once they have passed (points() keeps t <= head time)
    closures = load_closures()
    head = rpc.block_number()
    head_t = datetime.fromtimestamp(rpc.block_ts(head), UTC)
    check_coverage(closures, launch, head_t)
    print(f"  S8: closures: {len(closures)} from closures.csv ∪ schedule (last {closures[-1].id}), head {head} {head_t.isoformat()}")
    deploy = (s7.get("logs") or {}).get("deploy_block")
    pts = points(closures, launch, head_t)
    w = Writer(out)
    pend = w.pending(pts)
    reserves = pd.read_csv(config.DATA / "aave_reserves.csv")
    rids = reserves.reserve_id.astype(int).tolist()
    per_point = 20 * config.CU["eth_getBlockByNumber"] + math.ceil(len(U) * (1 + 2 * len(rids)) / 400) * config.CU["eth_call"] + 2 * config.CU["eth_call"]
    est = per_point * len(pend)
    report.update(n_points_total=len(pts), n_points_pending=len(pend), n_U=len(U), cu_estimate=est, launch=launch.isoformat())
    print(f"  S8: {len(pts)} points, {len(pend)} pending, |U|={len(U)}, est. {est:,} CU")
    if dry_run:
        for p in pts:
            print(f"    {'exists' if w.done(p) else 'NEW   '} {p.stem} {p.t.isoformat()} {p.closure_id or ''}")
        report["dry_run"] = True
        return report
    if est > config.CU_STOP:
        raise RuntimeError(f"S8 would use ~{est:,} CU > {config.CU_STOP:,}: stop and report")

    files = 0
    if not collect_only and pend:
        f = blocks.finder_for(rpc)
        tok_rows = reserves.set_index("reserve_id")

        def block_at(t):
            b = f.block_at(int(t.timestamp()))
            if deploy and b < deploy:
                return None
            return b

        def reader(b):
            chain = aave_chain.read_users(rpc, spoke, U, rids, b)
            from spike.chain.multicall import Call, Multicall
            pr = Multicall(rpc).call([Call(oracle, "getReservePrice(uint256)", ["uint256"], [r], ["uint256"]) for r in rids], b)
            px = {r: (v[0] / 1e8 if v else None) for r, v in zip(rids, pr)}
            rows = []
            for u in U:
                c = chain[u]
                if not c["ok"]:
                    continue
                if not ((c["coll_usd"] or 0) > 0 or (c["debt_usd"] or 0) > 0):
                    continue
                row = {"position_key": census.position_key(spoke, u)}
                other = 0.0
                for r in rids:
                    sym = tok_rows.loc[r, "symbol"]
                    dec = int(tok_rows.loc[r, "decimals"])
                    raw_amt = c["supplied"][r] or 0
                    if sym == "USDC":
                        continue
                    usd = raw_amt / 10**dec * (px[r] or 0)
                    if sym.removesuffix("c") in config.TICKERS:
                        row[f"coll_{sym.removesuffix('c')}_raw"] = raw_amt
                        row[f"coll_{sym.removesuffix('c')}_usd"] = round(usd, 6)
                    else:
                        other += usd
                row["coll_other_usd"] = round(other, 6)
                usdc_r = int(reserves[reserves.symbol == "USDC"].reserve_id.iloc[0])
                row["debt_usdc"] = (c["debt"][usdc_r] or 0) / 10 ** int(tok_rows.loc[usdc_r, "decimals"])
                row["debt_usd"] = round(c["debt_usd"], 6)
                row["hf"] = None if c["hf"] is None else round(c["hf"], 8)
                row["avg_cf"] = c["avg_cf"]
                rows.append(row)
            meta = dict(block_ts=datetime.fromtimestamp(rpc.block_ts(b), UTC).isoformat(),
                        oracle_prices={tok_rows.loc[r, "symbol"]: px[r] for r in rids}, n_U=len(U))
            return rows, meta
        files += w.write_all(pend, block_at, reader)
        f.save()
        report["points_written"] = files // 2
    if not backfill_only:
        files += collect_offchain(out, closures, now, spoke, spoke_id, U)
    report["files_written"] = files
    report["cu_used"] = rpc.cu
    rpc.save_headers()
    print(f"  S8: {files} files written")
    return report


def collect_offchain(out: Path, closures, now: datetime, spoke: str, spoke_id: str, U: list[str]) -> int:
    from spike import aave_api, census, config, hl
    n = 0
    coins = hl.discover_coins()["chosen"]
    hip = out / "hip3"
    hip.mkdir(parents=True, exist_ok=True)
    # windows still inside the 5000-candle horizon of each resolution
    for iv in ("1m", "5m"):
        horizon = now.timestamp() - 5000 * hl.INTERVAL_MS[iv] / 1000
        wins = [(c, *timeutil.capture_window(c)) for c in closures if timeutil.capture_window(c)[1].timestamp() > horizon]
        if not wins:
            continue
        per_closure: dict[str, list] = {c.id: [] for c, _, _ in wins}
        for tk in config.TICKERS:
            cs = hl.info({"type": "candleSnapshot", "req": {"coin": coins[tk], "interval": iv,
                          "startTime": int(horizon * 1000), "endTime": int(now.timestamp() * 1000)}}) or []
            for c, a, b in wins:
                per_closure[c.id] += [x for x in cs if a.timestamp() * 1000 <= x["t"] < b.timestamp() * 1000]
        for cid, sel in per_closure.items():
            if sel and merge_candle_file(hip / f"{cid}_{iv}.csv.gz", sel):
                n += 1
    # order book if now is inside a capture window (closures include the one in progress, D-024)
    in_win = any(a <= now < b for c in closures for a, b in [timeutil.capture_window(c)])
    et_now = timeutil.to_et(now)
    weekend_now = (et_now.weekday() == 4 and et_now.hour >= 16) or et_now.weekday() in (5, 6) or (et_now.weekday() == 0 and et_now.hour * 60 + et_now.minute < 630)
    if in_win or weekend_now:
        book = {tk: hl.l2book(coins[tk]) for tk in config.TICKERS}
        bd = out / "hip3_book"
        bd.mkdir(parents=True, exist_ok=True)
        p = bd / f"{now.strftime('%Y%m%dT%H%M%SZ')}.json.gz"
        with gzip.GzipFile(p, "wb", mtime=0) as f:
            f.write(json.dumps(book).encode())
        n += 1
    # the Aave API's own view, per position_key (reuses S3's per-user cache from the same UTC date)
    api_dir = out / "api"
    api_dir.mkdir(parents=True, exist_ok=True)
    p = api_dir / f"{now.date().isoformat()}.csv"
    if not p.exists():
        ucache = config.RAW / "aave" / "users" / now.date().isoformat()
        rows = []
        for u in U:
            v = aave_api.user_view(u, spoke_id, spoke, ucache)
            for pos in v["positions"]:
                d = float(pos["totalDebt"]["current"]["value"])
                cl = float(pos["totalCollateral"]["current"]["value"])
                if d > 0 or cl > 0:
                    hf = pos["healthFactor"]["current"]
                    rows.append(f"{census.position_key(spoke, u)},{'' if hf is None else hf},{d},{cl}")
        _atomic_write(p, "position_key,hf,debt_usd,collateral_usd\n" + "\n".join(sorted(rows)) + "\n")
        n += 1
    return n
