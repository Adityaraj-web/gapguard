"""Step execution for the F09 runner: forge scripts, CRE runs and report delivery, plain transactions, time.

mode "dry":     Anvil fork of 46630 at 127.0.0.1 (cre/scripts/local-fixture.sh start). Senders are impersonated
                (anvil_autoImpersonateAccount), forge runs with --unlocked, time moves with evm_setNextBlockTimestamp,
                CRE runs `run.sh local at <t>` (no --broadcast) and each logged report is delivered through the
                forked MockKeystoneForwarder.report() from the CRE wallet. No key exists in this mode.
mode "testnet": the owner's run (D-019: Claude Code never runs it). forge uses the encrypted keystores
                (--account gapguard-<role>, --password-file from $ETH_PASSWORD); CRE runs `run.sh demo now --broadcast`;
                time is waited for. The RPC URL comes from the environment and is never printed.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time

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
               password_env: str = "ETH_PASSWORD", tip: int | None = None) -> list[str]:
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
    out = ["--broadcast", "--slow", "--non-interactive", "--sender", senders[0]]
    pw = f"${password_env}"
    for s in dict.fromkeys(senders):
        out += ["--account", accounts[s], "--password-file", pw]
    return out


class Exec:
    def __init__(self, mode: str, rpc: CH.Rpc, rpc_url: str, network: str, wallets: dict[str, str],
                 accounts: dict[str, str] | None = None, log=print, tip: int | None = None):
        self.mode, self.rpc, self._url, self.network = mode, rpc, rpc_url, network
        if mode == "dry":
            _check_tip(tip)
        elif tip is not None:
            raise ValueError("testnet: fees come from the RPC; a tip is never passed")
        self.tip = tip
        self.wallets = {r: a.lower() for r, a in wallets.items()}
        self.accounts = {a.lower(): n for a, n in (accounts or {}).items()}
        self.log = log
        self.ours = set(self.wallets.values())
        self.records: list[dict] = []

    # ------------------------------------------------------------ bookkeeping
    def step(self, name: str, fn, *a, expect_revert: bool = False, **kw):
        b0 = self.rpc.block_number()
        res = fn(*a, **kw)
        b1 = self.rpc.block_number()
        txs = [t for t in self.rpc.txs_in(b0, b1) if t["from"] in self.ours]
        bad = [t for t in txs if t["status"] != 1 and not expect_revert]
        self.records.append({"step": name, "txs": [{k: t[k] for k in ("hash", "from", "to", "created", "gasUsed", "status", "block")}
                                                   for t in txs], "logs": [lg for t in txs for lg in t["logs"]]})
        self.log(f"  {name}: {len(txs)} tx, gas {sum(t['gasUsed'] for t in txs):,}")
        if bad:
            raise RuntimeError(f"step {name}: {len(bad)} transaction(s) reverted")
        return res

    def role(self, r: str) -> str:
        return self.wallets[r]

    # ------------------------------------------------------------ forge
    def forge(self, script: str, sig: str, args: list[str], senders: list[str]) -> str:
        env = dict(os.environ)
        if self.mode == "testnet":
            env["ETH_RPC_URL"] = env.get("RH_TESTNET_RPC_URL", "")
            if not env["ETH_RPC_URL"] or not env.get("ETH_PASSWORD"):
                raise RuntimeError("testnet: RH_TESTNET_RPC_URL and ETH_PASSWORD must be set")
        wargs = forge_args(self.mode, self._url, senders, self.accounts, tip=self.tip)
        if self.mode == "testnet":
            wargs = [x if x != "$ETH_PASSWORD" else env["ETH_PASSWORD"] for x in wargs]
        cmd = ["forge", "script", script, "--sig", sig, *args, *wargs]
        r = subprocess.run(cmd, cwd=CONTRACTS, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            tail = "\n".join((r.stdout + r.stderr).splitlines()[-25:])
            raise RuntimeError(f"forge script {script} {sig} failed:\n{tail}")
        return r.stdout

    # ------------------------------------------------------------ CRE
    def cre(self, at: int) -> list[tuple[int, str, str]]:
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
        return parse_cre_reports(text)

    def deliver(self, receiver: str, report_hex: str, at: int) -> dict:
        """Dry run only: MockKeystoneForwarder.report(receiver, rawReport, "", []) from the CRE wallet (D2)."""
        assert self.mode == "dry"
        raw = CH.raw_report(bytes.fromhex(report_hex[2:]), owner=self.role("cre"), name=b"gapguard\x00\x00",
                            execution_id=at.to_bytes(32, "big"), timestamp=at)
        from eth_abi import encode
        from eth_utils import keccak
        data = keccak(text="report(address,bytes,bytes,bytes[])")[:4] + encode(
            ["address", "bytes", "bytes", "bytes[]"], [receiver, raw, b"", []])
        return self.send(self.role("cre"), CH.FORWARDER, "0x" + data.hex(), gas=12_000_000)

    # ------------------------------------------------------------ plain transactions
    def send(self, frm: str, to: str, data: str, gas: int | None = None, *, allow_revert: bool = False,
             poll: float = 0.1, timeout: float = 30.0) -> dict:
        """Dry run only. Anvil returns the hash before the auto-mined block is indexed, so the receipt is polled
        until it exists. A status-0 receipt raises (with the hash) unless allow_revert (the over-borrow evidence)."""
        if self.mode != "dry":
            raise RuntimeError("raw sends are dry-run only; the testnet path uses forge script or cast")
        tx = {"from": frm, "to": to, "data": data,
              **dry_fee_fields(int(self.rpc.block("latest")["baseFeePerGas"], 16), self.tip)}
        if gas:
            tx["gas"] = hex(gas)
        h = self.rpc.call("eth_sendTransaction", [tx])
        rec = wait_receipt(self.rpc, h, poll=poll, timeout=timeout)
        if int(rec["status"], 16) != 1 and not allow_revert:
            raise Reverted(f"transaction {h} reverted (status {rec['status']})")
        return rec

    def send_expect_revert(self, role: str, to: str, data: str, gas: int) -> dict:
        if self.mode == "dry":
            return self.send(self.role(role), to, data, gas=gas, allow_revert=True)
        env = dict(os.environ, ETH_RPC_URL=os.environ.get("RH_TESTNET_RPC_URL", ""))
        cmd = ["cast", "send", "--account", self.accounts[self.role(role)], "--password-file", env["ETH_PASSWORD"],
               "--gas-limit", str(gas), to, data]
        subprocess.run(cmd, env=env, capture_output=True, text=True)
        return {}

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
