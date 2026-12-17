"""Step execution for the F09 runner: forge scripts, CRE runs and report delivery, plain transactions, time.

mode "dry":     Anvil fork of 46630 at 127.0.0.1 (cre/scripts/local-fixture.sh start). Senders are impersonated
                (anvil_autoImpersonateAccount), forge runs with --unlocked, time moves with evm_setNextBlockTimestamp,
                CRE runs `run.sh local at <t>` (no --broadcast) and each logged report is delivered through the
                forked MockKeystoneForwarder.report() from the CRE wallet. No key exists in this mode.
mode "testnet": the owner's run (D-019: Claude Code never runs it). forge uses the encrypted keystores
                (--account gapguard-<role>, --password-file from $ETH_PASSWORD); CRE runs `run.sh demo now --broadcast`;
                time is waited for. The RPC URL comes from the environment and is never printed.

Accounting (both modes): every transaction is tracked by hash (forge's broadcast/<file>/<chain>/<fn>-latest.json,
our sends, the CRE forwarder tx) and its receipt is polled until it exists; status must be 1 except the over-borrow
evidence tx, which must be 0. No block-range scanning.
"""
from __future__ import annotations

import json
from pathlib import Path
import os
import re
import subprocess
import tempfile
import time

from eth_utils import keccak

from gapguard import paths
from gapguard.demo import chain as CH

CONTRACTS = paths.REPO / "contracts"
RUN_SH = paths.REPO / "cre" / "scripts" / "run.sh"
_KIND = re.compile(r"report kind (\d+): (.*)$")
_HEX = re.compile(r"report hex \[(\d+)/(\d+)\] (\S+)")


def parse_cre_reports(text: str) -> list[tuple[int, str, str]]:
    """(kind, hex, summary) for every report the workflow planned, from its log (dispatch.execute)."""
    out, cur, parts, n = [], None, [], 0
    for line in text.splitlines():
        m = _KIND.search(line)
        if m:
            if cur is not None:
                raise ValueError("report hex incomplete")
            cur, parts = (int(m.group(1)), m.group(2).strip()), []
            continue
        m = _HEX.search(line)
        if m and cur is not None:
            i, n = int(m.group(1)), int(m.group(2))
            if i != len(parts) + 1:
                raise ValueError("report hex chunks out of order")
            parts.append(m.group(3))
            if i == n:
                h = "".join(parts)
                out.append((cur[0], h if h.startswith("0x") else "0x" + h, cur[1]))
                cur = None
    if cur is not None:
        raise ValueError("report hex incomplete")
    return out


class ReceiptTimeout(RuntimeError):
    pass


class Reverted(RuntimeError):
    pass


def wait_receipt(rpc, h: str, poll: float = 0.1, timeout: float = 30.0) -> dict:
    """Poll eth_getTransactionReceipt until it is non-null; on timeout raise with the hash and the last response."""
    deadline = time.monotonic() + timeout
    while True:
        rec = rpc.call("eth_getTransactionReceipt", [h])
        if rec:
            return rec
        if time.monotonic() >= deadline:
            raise ReceiptTimeout(f"no receipt for {h} after {timeout:g} s; last response: {rec!r}")
        time.sleep(poll)


_WRITE = re.compile(r"kind (\d+) → (0x[0-9a-fA-F]{40}) gasLimit \d+: (\w+) txStatus (\d+) receiverStatus \S+ tx (\S+)")
_TXHASH = re.compile(r"0x[0-9a-fA-F]{64}")
ACCEPTED_T0 = "0x" + keccak(text="ReportAccepted(uint8,uint64,bytes32)").hex()
LOG_WINDOW = 10            # eth_getLogs block range of the free RPC tier on 46630
MAX_LOG_SPAN = 20_000      # blocks searched for one report before giving up


def parse_cre_writes(text: str) -> list[dict]:
    """One entry per writeReport the workflow logged (main.ts evmWriter): kind, receiver, ok, txStatus, tx (None for
    "none", which is what a simulation without --broadcast prints)."""
    out = []
    for line in text.splitlines():
        m = _WRITE.search(line)
        if m:
            tx = m.group(5)
            out.append({"kind": int(m.group(1)), "receiver": m.group(2).lower(), "ok": m.group(3) == "ok",
                        "txStatus": int(m.group(4)), "tx": tx if _TXHASH.fullmatch(tx) else None})
    return out


def accepted_in(rec: dict, receiver: str, kind: int, report_hex: str) -> bool:
    """ReportAccepted(kind, scheduledAt, keccak(report)) from `receiver` for exactly this report, in this receipt."""
    want = keccak(bytes.fromhex(report_hex[2:])).hex()
    for lg in rec.get("logs") or []:
        t = lg.get("topics") or []
        if (lg["address"].lower() == receiver.lower() and len(t) == 2 and t[0].lower() == ACCEPTED_T0
                and int(t[1], 16) == kind and lg["data"][2:].lower()[64:128] == want):
            return True
    return False


class MissingAccount(RuntimeError):
    pass


def akey(a: str) -> str:
    """The one form of every address-keyed lookup in the demo (accounts, senders, roles, balances): lowercase."""
    return a.lower()


def forge_dirs(mode: str) -> dict[str, str]:
    """Dry runs fork 46630 and keep chain id 46630, so forge would write their broadcast and cache files where the
    testnet's go (broadcast/<script>/46630, cache/<script>/46630). Dry runs use their own roots (gitignored)."""
    return {"FOUNDRY_BROADCAST": "broadcast-dry", "FOUNDRY_CACHE_PATH": "cache-dry"} if mode == "dry" else {}


def forge_broadcast_file(script: str, sig: str, chain_id: int, mode: str = "testnet"):
    root = forge_dirs(mode).get("FOUNDRY_BROADCAST", "broadcast")
    return CONTRACTS / root / script.split(":")[0].split("/")[-1] / str(chain_id) / f"{sig.split('(')[0]}-latest.json"


def _is_local_rpc(u: str) -> bool:
    return any(h in (u or "") for h in ("127.0.0.1", "localhost", "0.0.0.0"))


def foreign_forge_dirs(wallets, root: Path = CONTRACTS, chain_id: int = CH.TESTNET) -> list[Path]:
    """<root>/broadcast/*/<chain>/ and <root>/cache/*/<chain>/ folders holding a run that is not a testnet run of these
    wallets: a broadcast transaction from any other address, or a cache entry whose RPC is local (127.0.0.1). Read
    only; the RPC value is never printed."""
    ours = {akey(a) for a in wallets}
    bad = []
    for kind in ("broadcast", "cache"):
        for d in sorted((root / kind).glob(f"*/{chain_id}")):
            for f in sorted(d.rglob("*.json")):
                try:
                    txs = json.loads(f.read_text()).get("transactions") or []
                except (ValueError, OSError):
                    bad.append(d)
                    break
                if kind == "broadcast":
                    hit = any(akey((t.get("transaction") or {}).get("from") or "") not in ours for t in txs)
                else:
                    hit = any(isinstance(t, dict) and _is_local_rpc(t.get("rpc", "")) for t in txs)
                if hit:
                    bad.append(d)
                    break
    return bad


def forge_hashes(path, before_mtime_ns: int | None, output: str) -> list[str]:
    """Hashes of this forge run, in broadcast order. The file must be newer than before the run, so a stale file
    from an earlier run is never counted. "No transactions to broadcast." means none."""
    if "No transactions to broadcast" in output:
        return []
    if not path.exists():
        raise RuntimeError(f"forge broadcast file missing: {path.name}")
    if before_mtime_ns is not None and os.stat(path).st_mtime_ns <= before_mtime_ns:
        raise RuntimeError(f"forge broadcast file {path.name} was not rewritten by this run")
    hs = [t.get("hash") for t in json.loads(path.read_text())["transactions"]]
    if not all(isinstance(h, str) and _TXHASH.fullmatch(h) for h in hs):
        raise RuntimeError(f"forge broadcast file {path.name} has a transaction without a hash")
    return hs


def _testnet_url(rpc_url: str | None) -> str:
    """forge script and cast send (Foundry 1.8.7) take the RPC only from --rpc-url, not from ETH_RPC_URL: without it
    forge simulates on its in-memory chain 31337. The real URL is required (never a placeholder)."""
    if not rpc_url or rpc_url.startswith("$"):
        raise CH.GuardError("testnet: the RPC URL (RH_TESTNET_RPC_URL) is empty or a placeholder")
    if CH._is_local(rpc_url):
        raise CH.GuardError("testnet: the RPC URL points at a local node")
    return rpc_url


def cast_send_args(account: str, password_file: str, gas: int, to: str, data: str, rpc_url: str) -> list[str]:
    """Testnet only. --async prints the hash and returns; the receipt is polled by us. --gas-limit skips estimation
    (which would fail on a revert). --rpc-url and --chain 46630 always explicit."""
    return ["cast", "send", "--async", "--rpc-url", _testnet_url(rpc_url), "--chain", str(CH.TESTNET),
            "--account", account, "--password-file", password_file, "--gas-limit", str(gas), to, data]


def parse_cast_hash(returncode: int, out: str) -> str:
    if returncode != 0:
        raise RuntimeError(f"cast send failed (exit {returncode}): {out.strip()[-300:]}")
    m = _TXHASH.search(out)
    if not m:
        raise RuntimeError(f"cast send printed no transaction hash: {out.strip()[-300:]}")
    return m.group(0)


def _check_tip(tip) -> int:
    if not isinstance(tip, int) or isinstance(tip, bool) or tip <= 0:
        raise ValueError("dry run needs a positive tip: the live 46630 eth_gasPrice")
    return tip


def dry_fee_fields(base_fee: int, tip) -> dict[str, str]:
    """Dry run only: tip = the live 46630 eth_gasPrice (read once per command), so the fork charges about the
    testnet price, not Anvil's default 1 gwei tip and not its (falling) base fee alone. maxFee = base + tip."""
    tip = _check_tip(tip)
    return {"maxPriorityFeePerGas": hex(tip), "maxFeePerGas": hex(base_fee + tip)}


def forge_args(mode: str, rpc_url: str, senders: list[str], accounts: dict[str, str],
               password_env: str = "ETH_PASSWORD", tip: int | None = None,
               roles: dict[str, str] | None = None) -> list[str]:
    """Wallet and RPC arguments for `forge script`. senders[0] is msg.sender. No secret is ever an argument:
    the password file path is read from the environment by the caller. Dry run: --priority-gas-price = the live
    46630 gas price. Testnet: no fee argument at all; forge takes fees from the RPC."""
    if mode == "dry":
        if not CH._is_local(rpc_url):
            raise CH.GuardError("dry run: forge may only broadcast to http://127.0.0.1 (Q11)")
        return ["--rpc-url", rpc_url, "--broadcast", "--unlocked", "--sender", senders[0], "--slow", "--non-interactive",
                "--priority-gas-price", str(_check_tip(tip))]
    if mode != "testnet":
        raise ValueError(mode)
    if tip is not None:
        raise ValueError("testnet: fees come from the RPC; a tip is never passed")
    out = ["--rpc-url", _testnet_url(rpc_url), "--chain", str(CH.TESTNET),
           "--broadcast", "--slow", "--non-interactive", "--sender", senders[0]]
    pw = f"${password_env}"
    for a in dict.fromkeys(akey(s) for s in senders):
        out += ["--account", account_of(a, accounts, roles), "--password-file", pw]
    return out


def account_of(addr: str, accounts: dict[str, str], roles: dict[str, str] | None = None) -> str:
    """The keystore account of a sender, any address case; a clear error naming the role if it has none."""
    acc = {akey(a): n for a, n in accounts.items()}
    rl = {akey(a): r for a, r in (roles or {}).items()}
    k = akey(addr)
    if k in acc:
        return acc[k]
    if k in rl:
        raise MissingAccount(f"testnet: sender {addr} (role {rl[k]}) has no keystore account in "
                             "deployments/wallets.robinhood-testnet.json")
    raise MissingAccount(f"testnet: sender {addr} is not a wallet in deployments/wallets.robinhood-testnet.json")


class Exec:
    def __init__(self, mode: str, rpc: CH.Rpc, rpc_url: str, network: str, wallets: dict[str, str],
                 accounts: dict[str, str] | None = None, log=print, tip: int | None = None):
        self.mode, self.rpc, self._url, self.network = mode, rpc, rpc_url, network
        if mode == "testnet":
            _testnet_url(rpc_url)
        if mode == "dry":
            _check_tip(tip)
        elif tip is not None:
            raise ValueError("testnet: fees come from the RPC; a tip is never passed")
        self.tip = tip
        self.wallets = {r: akey(a) for r, a in wallets.items()}
        self.roles = {a: r for r, a in self.wallets.items()}
        self.accounts = {akey(a): n for a, n in (accounts or {}).items()}
        self.log = log
        self.ours = set(self.wallets.values())
        self.records: list[dict] = []
        self._tracked: list[tuple[str, bool]] = []
        self._receipts: dict[str, dict] = {}
        self.poll = 0.1
        self.preflight = None          # testnet: the E6 preflight (runner.testnet_preflight): (step, senders)
        self._step = ""
        self.receipt_timeout = 30.0 if mode == "dry" else 300.0

    # ------------------------------------------------------------ bookkeeping
    def track(self, h: str, allow_revert: bool = False, receipt: dict | None = None) -> None:
        """Every transaction of a step is accounted by its hash (forge broadcast file, our sends, the CRE)."""
        self._tracked.append((h, allow_revert))
        if receipt:
            self._receipts[h] = receipt

    def receipt(self, h: str) -> dict:
        if h not in self._receipts:
            self._receipts[h] = wait_receipt(self.rpc, h, poll=self.poll, timeout=self.receipt_timeout)
        return self._receipts[h]

    def step(self, name: str, fn, *a, expect_revert: bool = False, **kw):
        """Run fn, then poll the receipt of every tracked hash; status must be 1 unless that tx (or the step) allows
        a revert. Gas and logs come from those receipts. No block-range scanning."""
        self._step = name
        self._tracked = []
        try:
            res = fn(*a, **kw)
        finally:
            tracked, self._tracked = self._tracked, []
        txs, logs = [], []
        for h, allow in tracked:
            r = self.receipt(h)
            st = int(r["status"], 16)
            if st != 1 and not (allow or expect_revert):
                raise Reverted(f"step {name}: transaction {h} reverted (status {r['status']})")
            txs.append({"hash": h, "from": (r.get("from") or "").lower(), "to": (r.get("to") or "").lower(),
                        "created": (r.get("contractAddress") or "").lower(), "gasUsed": int(r["gasUsed"], 16),
                        "status": st, "block": int(r["blockNumber"], 16)})
            logs += r.get("logs") or []
        self.records.append({"step": name, "txs": txs, "logs": logs})
        self.log(f"  {name}: {len(txs)} tx, gas {sum(t['gasUsed'] for t in txs):,}")
        return res

    def role(self, r: str) -> str:
        return self.wallets[r]

    def account_for(self, addr: str) -> str:
        return account_of(addr, self.accounts, self.roles)

    # ------------------------------------------------------------ forge
    def _pre(self, senders: list[str], gas_limit: int | None = None) -> None:
        """Raises gas.Short before anything is sent if a sender of this send holds too little (testnet). gas_limit:
        the limit we pass ourselves (cast send), checked as gas_limit × maxFee."""
        if self.preflight:
            if gas_limit is None:
                self.preflight(self._step, [akey(a) for a in senders])
            else:
                self.preflight(self._step, [akey(a) for a in senders], gas_limit=gas_limit)

    def redact(self, text: str) -> str:
        """The RPC URL may carry a key: never shown in an error or log."""
        return text.replace(self._url, "<RH_TESTNET_RPC_URL>") if self.mode == "testnet" and self._url else text

    def _password_file(self) -> str:
        pw = os.environ.get("ETH_PASSWORD") or ""
        if not pw:
            raise RuntimeError("testnet: ETH_PASSWORD (the keystore password file's path) must be set")
        return pw

    def forge_cmd(self, script: str, sig: str, args: list[str], senders: list[str]) -> tuple[list[str], dict]:
        """The exact argv and env of one forge script call (built, never logged: it holds the RPC URL)."""
        env = dict(os.environ, **forge_dirs(self.mode))
        wargs = forge_args(self.mode, self._url, senders, self.accounts, tip=self.tip, roles=self.roles)
        if self.mode == "testnet":
            pw = self._password_file()
            wargs = [x if x != "$ETH_PASSWORD" else pw for x in wargs]
        return ["forge", "script", script, "--sig", sig, *args, *wargs], env

    def cast_cmd(self, role: str, gas: int, to: str, data: str) -> list[str]:
        assert self.mode == "testnet"
        return cast_send_args(self.account_for(self.role(role)), self._password_file(), gas, to, data, self._url)

    def forge(self, script: str, sig: str, args: list[str], senders: list[str]) -> str:
        self._pre(senders)
        cmd, env = self.forge_cmd(script, sig, args, senders)
        bf = forge_broadcast_file(script, sig, CH.TESTNET, mode=self.mode)
        before = os.stat(bf).st_mtime_ns if bf.exists() else None
        r = subprocess.run(cmd, cwd=CONTRACTS, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            tail = "\n".join(self.redact(r.stdout + r.stderr).splitlines()[-25:])
            raise RuntimeError(f"forge script {script} {sig} failed:\n{tail}")
        for h in forge_hashes(bf, before, r.stdout + r.stderr):
            self.track(h)
        return r.stdout

    # ------------------------------------------------------------ CRE
    def cre(self, at: int) -> tuple[list[tuple[int, str, str]], list[dict]]:
        if self.mode == "testnet":
            self._pre([self.role("cre")])
        env = dict(os.environ, PATH=f"{os.path.expanduser('~/.bun/bin')}:{os.path.expanduser('~/.cre/bin')}:{os.environ['PATH']}")
        if self.mode == "dry":
            with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as f:
                f.write("# key-less env for local simulate (F09 dry run)\n")
            env["GG_ENV_FILE"] = f.name
            cmd = [str(RUN_SH), "local", "at", str(at)]
        else:
            cmd = [str(RUN_SH), "demo", "now", "--broadcast"]
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
        text = r.stdout + r.stderr
        if r.returncode != 0:
            raise RuntimeError("cre simulate failed:\n" + "\n".join(text.splitlines()[-20:]))
        for line in text.splitlines():
            if "[USER LOG]" in line and "report hex" not in line:
                self.log("    cre: " + line.split("[USER LOG]", 1)[1].strip())
        reports, writes = parse_cre_reports(text), parse_cre_writes(text)
        if len(writes) != len(reports) or any(w["kind"] != k for w, (k, _, _) in zip(writes, reports)):
            raise RuntimeError(f"cre: {len(reports)} report(s) but {len(writes)} write line(s) in the log")
        return reports, writes

    def cre_receipt(self, receiver: str, kind: int, report_hex: str, write: dict, from_block: int) -> dict:
        """Testnet: the forwarder tx of one CRE report. Hash from the CLI log, else from the receiver's ReportAccepted
        log for this exact report (keccak of its bytes) in 10-block eth_getLogs windows from from_block. Then status
        1 and ReportAccepted in that receipt are required (the MockForwarder swallows receiver reverts)."""
        if not write["ok"]:
            raise RuntimeError(f"cre: kind {kind} write failed: txStatus {write['txStatus']}")
        h = write["tx"] or self.find_accepted(receiver, kind, report_hex, from_block)
        rec = self.receipt(h)
        if int(rec["status"], 16) != 1:
            raise Reverted(f"cre: forwarder transaction {h} reverted (status {rec['status']})")
        if not accepted_in(rec, receiver, kind, report_hex):
            raise RuntimeError(f"cre: transaction {h} has no ReportAccepted for this kind {kind} report")
        self.track(h, receipt=rec)
        return rec

    def find_accepted(self, receiver: str, kind: int, report_hex: str, from_block: int) -> str:
        want = keccak(bytes.fromhex(report_hex[2:])).hex()
        deadline, cur = time.monotonic() + self.receipt_timeout, from_block
        topics = [ACCEPTED_T0, "0x" + kind.to_bytes(32, "big").hex()]
        while True:
            head = self.rpc.block_number()
            while cur <= head:
                if cur - from_block > MAX_LOG_SPAN:
                    raise ReceiptTimeout(f"cre: no ReportAccepted for kind {kind} within {MAX_LOG_SPAN} blocks")
                hi = min(cur + LOG_WINDOW - 1, head)
                for lg in self.rpc.call("eth_getLogs", [{"address": receiver, "fromBlock": hex(cur), "toBlock": hex(hi),
                                                          "topics": topics}]):
                    if lg["data"][2:].lower()[64:128] == want:
                        return lg["transactionHash"]
                cur = hi + 1
            if time.monotonic() >= deadline:
                raise ReceiptTimeout(f"cre: no ReportAccepted for kind {kind} report up to block {head} "
                                     f"after {self.receipt_timeout:g} s")
            time.sleep(self.poll)

    def deliver(self, receiver: str, report_hex: str, at: int) -> dict:
        """Dry run only: MockKeystoneForwarder.report(receiver, rawReport, "", []) from the CRE wallet (D2)."""
        assert self.mode == "dry"
        raw = CH.raw_report(bytes.fromhex(report_hex[2:]), owner=self.role("cre"), name=b"gapguard\x00\x00",
                            execution_id=at.to_bytes(32, "big"), timestamp=at)
        from eth_abi import encode
        from eth_utils import keccak
        data = keccak(text="report(address,bytes,bytes,bytes[])")[:4] + encode(
            ["address", "bytes", "bytes", "bytes[]"], [receiver, raw, b"", []])
        return self.send(self.role("cre"), CH.FORWARDER, "0x" + data.hex(), gas=12_000_000)   # dry only (Anvil)

    # ------------------------------------------------------------ plain transactions
    def send(self, frm: str, to: str, data: str, gas: int | None = None, *, allow_revert: bool = False,
             poll: float = 0.1, timeout: float = 30.0) -> dict:
        """Dry run only. Anvil returns the hash before the auto-mined block is indexed, so the receipt is polled
        until it exists. A status-0 receipt raises (with the hash) unless allow_revert (the over-borrow evidence)."""
        if self.mode != "dry":
            raise RuntimeError("raw sends are dry-run only; the testnet path uses forge script or cast")
        self._pre([frm])
        tx = {"from": frm, "to": to, "data": data,
              **dry_fee_fields(int(self.rpc.block("latest")["baseFeePerGas"], 16), self.tip)}
        if gas:
            tx["gas"] = hex(gas)
        h = self.rpc.call("eth_sendTransaction", [tx])
        rec = wait_receipt(self.rpc, h, poll=poll, timeout=timeout)
        if int(rec["status"], 16) != 1 and not allow_revert:
            raise Reverted(f"transaction {h} reverted (status {rec['status']})")
        self.track(h, allow_revert=allow_revert, receipt=rec)
        return rec

    def send_expect_revert(self, role: str, to: str, data: str, gas: int) -> dict:
        """The over-borrow evidence tx (Q10), dry and testnet: sent with an explicit gas limit (runner.overborrow_gas);
        its receipt must be status 0."""
        self._pre([self.role(role)], gas_limit=gas)
        if self.mode == "dry":
            tx = {"from": self.role(role), "to": to, "data": data, "gas": hex(gas),
                  **dry_fee_fields(int(self.rpc.block("latest")["baseFeePerGas"], 16), self.tip)}
            h = self.rpc.call("eth_sendTransaction", [tx])
        else:
            r = subprocess.run(self.cast_cmd(role, gas, to, data), capture_output=True, text=True)
            h = parse_cast_hash(r.returncode, self.redact(r.stdout + r.stderr))
        return self.check_reverted(h)

    def check_reverted(self, h: str) -> dict:
        rec = self.receipt(h)
        if int(rec["status"], 16) != 0:
            raise RuntimeError(f"expected revert: transaction {h} did not revert (status {rec['status']})")
        self.track(h, allow_revert=True, receipt=rec)
        return rec

    # ------------------------------------------------------------ time
    def until(self, t: int) -> None:
        if self.mode == "dry":
            now = self.rpc.now()
            if now < t:
                self.rpc.call("evm_setNextBlockTimestamp", [hex(t)])
                self.rpc.call("evm_mine")
            return
        while self.rpc.now() < t:
            time.sleep(min(15, max(1, t - self.rpc.now())))
