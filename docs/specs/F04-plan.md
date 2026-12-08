# F04 plan: band registry, session-aware oracle and replay feed

Branch `f04-band-registry`. Spec `docs/specs/F04.md`. Written 2026-12-07 (plan mode).
Approved 2026-12-07 with owner amendments A1–A4 (listed at the end and folded into the text).

## Context
F03 shipped the band params (`py/params/band_params.json`, f03-1, manifest `dae3353b…`) and 85 conformance vectors. F04 adds the on-chain side:
- a registry, set from the committed closure schedule, that stores the latest band per asset and closure, delivered as a CRE report;
- an oracle that tells F05 the phase and gives three prices: market, borrow and liquidation;
- an owner-driven AggregatorV3 mock (`ReplayFeed`) for the testnet, which has no Coinbase source.

Before any contract work, one docs commit settles O-11 as D-020, records the closure 2026-12-04_07 reopen in CONTEXT, completes the F03 REPORT note, and amends the spec's `fallbackLo` invariant (owner decision, 2026-12-07; see §6).

---

## 0. Docs-only commit (before any `contracts/` file)
Commit `docs: D-020 (O-11), 23/5 reopen, F04 fallbackLo amendment`. Text edits only, with no regenerated params, vectors or charts.

**`docs/DECISIONS.md`**
- Add **D-020 · 2026-12-08 · Band target stays g (was O-11).**
  - The shipped band stays calibrated on g. D-011 is unchanged (the DEX price only widens the band).
  - Evidence (`py/results/f03/REPORT.md`, "Input to O-11", manifest `dae3353b…`): at `freeze`, the g band covers 98.8% of j with a mean borrow haircut of 3.32% (P95 5.32%). The j-calibrated LOCO band covers 91.7%, below the 93% bar, at a 1.79% haircut. Its stress level is not estimable (min training n 77 < 199).
  - Pre-registered switch rule: when j has ≥ 40 closures, rerun F03. Switch the normal level to j (and/or DEX centring at freeze) only if that band reaches ≥ 93% LOCO coverage and is ≥ 10% narrower than the g band on the same pairs. The 99% level stays on g until j has ≥ 200 closures.
- Roadmap table:
  - F02 → merged (PR #2); F03 → merged (PR #3); add a row or note for `fix-pending-closure` → merged (PR #4); F04 → in build.
  - F01 is already "merged (PR #1)".
  - "Open" stays "None". O-11 was only ever named in F03-plan/REPORT, so D-020 says "was O-11" and cites them.

**`docs/specs/F04.md`** (owner decision 2026-12-07)
- §3 BandUpdate invariants: `0 < fallbackLo ≤ lo < hi` → `closureId` is a scheduled window, `0 < fallbackLo`, `0 < lo < hi`, `anchor > 0`.
- C3 `borrowPrice` stale branch: `min(price, fallbackLo)` → `min(price, lo, fallbackLo)`.
- Each amended line gets "(amended 2026-12-07, see F04-plan Deviations 1)".

**F03 run history (A3): not a hand edit of `py/results/f03/REPORT.md`, and not part of this docs commit.** Two separate commits follow the docs commit:
- `fix(f03): persist run history in REPORT` (tests first):
  - new `py/results/f03/runs.jsonl`, append-only. Each line is `{manifest_sha256, git_commit, use_signal: {checkpoint: bool}, widen_w: {checkpoint: float}, fallback_w}` with sorted keys.
  - `gg model eval` appends a line only when that content (ignoring nothing but key order) differs from the last line.
  - `gg model report` renders an "Earlier runs" table from it (every line, newest last, the current run marked).
  - The generator text for the j-calibrated band takes its closure count from `analysis.json` (`A2.j_calibrated.n_closures`, = 12), which fixes "84 pairs over 11 closures".
  - Seeded with the two known runs: `b8a3c188df766de777f42c4fe691d5b08cf8c5bc273e30880d0fc92ad64bd8b1` (commit `0873f30`; w 1.0518 freeze/late/resume, 1.0220 mid; use_signal false everywhere; fallback w 1.0) and `dae3353b72f4a51e05d61569aceff012beb5ed86cbe40e054c048ff2fcfdb562` (commit `502c6bf` data; w 1.0813 / 1.0519; same flags).
  - Tests: append only on change (same content twice → one line; a changed w → two lines); the table renders both runs; byte determinism (report twice → identical bytes).
- `chore(f03): regenerate REPORT with run history`: run `gg model report` once and commit REPORT.md. Params, vectors, metrics and charts must not change; if any byte outside REPORT.md (and runs.jsonl) changes, stop and report.

**`docs/CONTEXT.md`**
- Add under Weekend signals: *Verified 2026-12-08 (F02 P4, `py/data/oracle_reopen.csv`, closure 2026-12-04_07, the first Nasdaq 23/5 weekend):*
  - The oracle still froze Fri 20:00 → Sun 20:00 ET, with no update inside the freeze.
  - First update after resume: 0.40–1.57 min (median 0.65). Min NVDAc, block 67,074,243. Max AAPLc, block 67,074,592 at 2026-12-07T01:01:34Z.
  - Round delta +1 and block ts = `updatedAt` for all 7 tokens. |j| 0.22–2.18%.
  - Panel now 12 closures / 84 token-closures: min 0.30, median 0.55, **max 1.57 min**.
- Mark the "Closure 2026-12-04_12-07 … pending" sentence superseded.

---

## 1. Diagnostics D1–D3 (run before C1; output to `py/data/raw/diag/*.txt` via `py/scripts/_diag.py` `Tee`)
All three are read-only. They reuse `spike.chain.rpc.RPC` with `RH_TESTNET_RPC_URL` from the repo-root `.env`, and never print the URL.

**D1: forwarder, hard gate.** `cd py && uv run python scripts/diag_cre_forwarder.py`
- Inputs:
  - `research/spike/data/cre_supported_chains.json`, written by `cre workflow supported-chains --output json`, CLI v1.42.0, 2026-12-04 (`research/spike/src/spike/infra.py:74`). For `robinhood-testnet` it lists selector `2032988798112970440`, KeystoneForwarder `0x8E6E6A1f2B2D4dF503bfd67951CF28F27BF3AF19` and MockForwarder `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885`.
  - the CRE "Forwarder Directory" page, read at build time with the web-fetch agent. Its values and the URL and date go into `contracts/script/diag/ForwarderDirectory.md`, and the script parses that file.
- Prints:
  - per source: the JSON vs docs addresses and whether they match;
  - `eth_chainId` (expect 46630), the head block number and its timestamp;
  - for each forwarder: `eth_getCode` length in bytes, the keccak of the code, and a best-effort `typeAndVersion()` string;
  - a final `GATE: PASS|FAIL`.
- Exits 1 if the MockForwarder code is empty, or if the chain id is not 46630.
- **On FAIL: stop and report to the owner (it reopens D-010). No contract work.**

**D2: evm_version.** `cd py && uv run python scripts/diag_rh_evm.py`
- Candidates: cancun, prague and osaka, if the pinned solc supports it. The spec names cancun and prague; osaka is added because "newest accepted" is the goal.
- The script writes one tiny contract per candidate into a temp Foundry root under `py/data/raw/diag/rh_evm/`. Each constructor exercises its fork:
  - cancun: `tstore`/`tload` + `mcopy`;
  - prague: a staticcall to the BLS12-381 G1ADD precompile `0x0b` with a valid input, requiring success;
  - osaka: the `clz` opcode.
- It compiles with `forge build --use 0.8.39 --evm-version <v>`, then runs `eth_call {from: zero, data: creationCode}` (no `to`, no transaction) on 46630 at `latest`.
- Prints: `version | compiled | eth_call ok/revert (reason) | returned runtime bytes | block#/ts`, then `CHOSEN evm_version = <newest ok>`.

**D3: chain selector.** Printed by D1 from the same JSON, cross-checked against the docs directory. It asserts the selector is below 2^64, since the envelope uses `uint64`.

**Recording**
- `contracts/README.md` gets a "Diagnostics" table: forwarders, selector, evm_version, with block, timestamp and source.
- `docs/CONTEXT.md` gets a dated line under CRE / Robinhood testnet, committed separately from the docs commit in §0, after D1–D3 run.

---

## 2. Foundry project setup
- `cd contracts` (new folder), then `forge init --empty --no-git .`. Use `--empty` if 1.8.7 accepts it; otherwise init and delete `Counter*` and `script/Counter.s.sol` in the same commit.
- Pinned dependencies, installed as git submodules of the root repo under `contracts/lib/`:
  - `forge install foundry-rs/forge-std@<latest v1.x tag>`;
  - `forge install OpenZeppelin/openzeppelin-contracts@v5.7.0`, the latest 5.x tag on 2026-12-07 per `git ls-remote`.
  - If `forge install` refuses from a sub-folder of the repo, add the submodules with `git submodule add` at the same tags. The method used is recorded in the README.
- `remappings.txt`: `forge-std/=lib/forge-std/src/` and `@openzeppelin/contracts/=lib/openzeppelin-contracts/contracts/`.
- `foundry.toml`:
  ```toml
  [profile.default]
  src = "src"; test = "test"; out = "out"; libs = ["lib"]
  solc_version = "0.8.39"         # latestRelease, binaries.soliditylang.org, 2026-12-07
  evm_version = "<D2 result>"
  optimizer = true; optimizer_runs = 200
  no_match_path = "test/fork/**"  # plain `forge test` never forks
  fuzz = { runs = 1024 }
  fs_permissions = [{ access = "read", path = "../py/schedule" }, { access = "read", path = "./test/fixtures" }]  # A1
  [profile.fork]
  match_path = "test/fork/**"
  no_match_path = ""
  fs_permissions = [{ access = "read", path = "../py/config" }, { access = "read", path = "../research/spike/config" }, { access = "read", path = "../py/schedule" }, { access = "read", path = "./test/fixtures" }]
  ```
  The spec's `--match-path test/fork/*` would be cancelled by the default `no_match_path`, so the fork test runs under the `fork` profile (recorded as Deviation 4).
- **Env var:** `BASE_RPC_URL`, already in `.env.example`. Foundry does not read the repo-root `.env`, so the command is:
  `cd contracts && set -a && . ../.env && set +a && FOUNDRY_PROFILE=fork forge test -vv`
  The test reads `vm.envString("BASE_RPC_URL")` and passes it to `vm.createSelectFork` with the block number from the test. The URL is never logged.
- Add `contracts/out/`, `contracts/cache/` and `contracts/broadcast/` to `.gitignore`.

---

## 3. Contracts, in build order, tests first
Each step: write the failing test file → commit `test(f04): …` → implement → green → commit `feat(f04): …`.

Shared files, written with C1:
- `src/lib/Types.sol`: `Window`, `BandUpdate`, `Band`, `Phase {OPEN, FROZEN, RESUMING}`, `RiskLevel`, `Quote`.
- `src/interfaces/AggregatorV3Interface.sol`, `IBandRegistry.sol`, `IGapguardOracle.sol`.
- `src/cre/IReceiver.sol`, from the CRE docs (`onReport(bytes metadata, bytes report)`, extends IERC165).

Owner logic uses OZ `Ownable` throughout.

### C4: `ReplayFeed` (first: it has no dependencies, and C3 tests use it)
- Behaviour:
  - `decimals() = 8`; `description()` is something like "Gapguard ReplayFeed (TEST FEED, owner-set) <label>"; `version() = 1`.
  - `push(int256)` is onlyOwner. It sets roundId += 1 (starting at 1), `startedAt = updatedAt = block.timestamp` and `answeredInRound = roundId`.
  - `pushAt(answer, updatedAt)` is onlyOwner and reverts `FutureUpdatedAt` if `updatedAt > block.timestamp`.
  - `latestRoundData` reverts `NoData` before the first push; `getRoundData(unknown)` reverts `UnknownRound`.
- Tests (`test/ReplayFeed.t.sol`), §7.1 last bullet:
  - round ids strictly increase across pushes;
  - `updatedAt` equals `block.timestamp` after a `vm.warp`;
  - `pushAt` boundary (= now ok, now + 1 reverts);
  - `getRoundData` returns past rounds unchanged;
  - non-owner reverts;
  - the description contains "TEST";
  - fuzz: n pushes give `latestRound == n`.

### C1: `ReportReceiver` (abstract)
- State, all owner-set:
  - `forwarder`;
  - `expectedChainSelector`;
  - `maxFutureSkew = 300`, `maxReportDelay = 1800`;
  - `expectedWorkflowOwner` (address) and `expectedWorkflowName` (bytes10), both 0 = off;
  - `lastScheduledAt[uint8 kind]`.
- `onReport(metadata, report)`:
  1. sender check (`InvalidSender`);
  2. metadata checks, only if enabled. Layout per CRE `ReceiverTemplate._decodeMetadata` (docs.chain.link/cre/guides/workflow/using-evm-client/onchain-write/building-consumer-contracts): workflowId at +0 (32 bytes), name at +32 (bytes10), owner at +42 (20 bytes). The KeystoneForwarder passes 64 bytes and the logical length is 62, so the check is `length ≥ 62` (`MetadataTooShort`). As in the template, a name check requires an owner check (`NameRequiresOwner`);
  3. `report.length < 128` → `MalformedReport`, then `abi.decode(report,(uint8,uint64,uint64,bytes))`;
  4. `kind == 0` → `UnknownKind`;
  5. selector check (`WrongChainSelector`);
  6. `scheduledAt > now + maxFutureSkew` → `ReportFromFuture`, and `scheduledAt + maxReportDelay < now` → `ReportTooOld`;
  7. (A2) `scheduledAt < lastScheduledAt[kind]` → `StaleReport`; `seenReport[keccak256(report)]` → `ReplayedReport`. Equal `scheduledAt` is allowed, because F07's keeper sends one report per asset in one run with the same `scheduledAt`;
  8. effects: set `lastScheduledAt[kind] = scheduledAt` and `seenReport[hash] = true`, then `_handle(kind, payload)` (virtual), then `emit ReportAccepted(kind, scheduledAt, hash)`.
- No external calls, so CEI holds trivially.
- `supportsInterface`: IReceiver and IERC165.
- Tests (`test/ReportReceiver.t.sol`, against a minimal `MockReceiver` that records `_handle`), §7.1 bullet 1:
  - wrong sender;
  - wrong selector;
  - future: boundary +300 ok, +301 reverts;
  - too old: boundary −1800 ok, −1801 reverts;
  - (A2) the same bytes twice → `ReplayedReport`; a different report with an equal `scheduledAt` → accepted; an older `scheduledAt` after a newer one → `StaleReport`;
  - `scheduledAt` is tracked per kind, so kind 2 is independent of kind 1;
  - kind 0;
  - short report;
  - metadata: off by default (empty metadata accepted); owner mismatch; name without owner; a 64-byte metadata accepted;
  - only the owner can change settings;
  - ERC165 ids;
  - event emitted.

### C2: `BandRegistry is ReportReceiver`
- Storage:
  - `Window[] windows`, plus `closureIndex[closureId] → i + 1`;
  - `mapping(asset ⇒ bool) isAsset`;
  - `mapping(asset ⇒ mapping(closureId ⇒ Band)) bands`, where `Band = {anchor, lo, hi, fallbackLo, updatedAt (uint64), mode, checkpoint, signalUsed}`;
  - `maxBandAge = 7200`.
- `addAsset(asset)` (`ZeroAddress`, `AssetExists`).
- `addWindows(Window[] ws)`:
  - `ws.length ≤ 16` (`TooManyWindows`);
  - each window must satisfy `freezeStart < resumeAt < crossEndsAt` (`BadWindow`);
  - each must follow the last stored window with `freezeStart ≥ prev.crossEndsAt` (crossEndsAt is exclusive, so adjacent windows are allowed) and `closureId > prev.closureId` (`WindowOrder`);
  - appending a past window is allowed (initial load from `closures_upcoming.json`).
- `replaceWindow(i, w)`: needs `windows[i].freezeStart > now` and `w.freezeStart > now` (`WindowLocked`), plus ordering against its neighbours. `truncateWindows(fromIndex)`: every removed window must have `freezeStart > now` (`WindowLocked`). Together these give the spec's "a future window can be replaced or removed".
- `_handle(1, payload)`:
  - decode `BandUpdate[]`; `length` must be 1–16 (`BadBatchSize`);
  - per update:
    - `isAsset` (`UnknownAsset`);
    - `closureIndex` exists (`UnscheduledWindow`);
    - the window is current (contains now) or the next one (first with `freezeStart > now`), else `PastWindow` / `NotCurrentOrNext`;
    - `anchor > 0`, `fallbackLo > 0`, `0 < lo < hi` (`BadBand`); `mode ≤ 1`; `checkpoint ∈ {0,1,2,3,255}`;
    - store the band exactly as reported, with `updatedAt = now`, and emit `BandUpdated(asset, closureId, anchor, lo, hi, fallbackLo, mode, checkpoint, signalUsed)`.
  - Kinds 2 and 3 revert `UnsupportedKind` (reserved for F06).
- Views:
  - `windowAt(t)` returns `(found, index)`. It binary-searches for the last window with `freezeStart ≤ t` (at most ⌈log2 n⌉+1 iterations), and `found` is `t < crossEndsAt`;
  - `nextWindowAfter(t)`; `currentWindow()`;
  - `phaseAt(t)` (pure over storage, used by the fuzz test) and `phase()`;
  - `bandOf(asset)` returns the current-window band, empty if none;
  - `isStale(asset)` is true in FROZEN/RESUMING when a band exists and `now − updatedAt > maxBandAge`.
- Tests (`test/BandRegistry.t.sol`), §7.1 bullets 1–3 + fuzz:
  - unknown asset;
  - broken window invariants (each of the three inequalities; overlap; non-increasing closureId; 17 windows);
  - broken band invariants: lo = hi, lo = 0, fallbackLo = 0, anchor = 0, bad mode/checkpoint, 0 or 17 updates;
  - **boundary seconds**: 3 windows (one pair adjacent). At `freezeStart−1` OPEN, `freezeStart` FROZEN, `resumeAt−1` FROZEN, `resumeAt` RESUMING, `crossEndsAt−1` RESUMING, `crossEndsAt` OPEN (or FROZEN when the next window is adjacent). Also before the first window, after the last, and with an empty schedule;
  - window immutability after `freezeStart`: replace/truncate at `freezeStart−1` ok and at `freezeStart` reverts;
  - bands: for a past window revert; for an unscheduled closureId revert; for the window after next revert; for the next window ok (before the freeze);
  - the band is stored byte-exact; `updatedAt` is set;
  - staleness at 7200 vs 7201 s;
  - the §4 example report (below) decodes and stores exactly;
  - **fuzz**:
    - (a) phases partition time: for a random valid schedule (n ≤ 8) and any `t`, `phaseAt(t)` equals a linear-scan reference, and exactly one phase holds;
    - (b) `windowAt` agrees with the linear scan;
    - (c) random valid BandUpdates round-trip unchanged.

### C3: `GapguardOracle`
- Setup: constructor takes `IBandRegistry` (immutable). `setFeed(asset, feed)` is onlyOwner; it needs `registry.isAsset` and `feed.decimals() == 8`, else `FeedDecimals`. Both the spec and F03 fix 8 decimals, so a mismatched feed is a setup error. This check is an addition to the spec.
- `price(asset)`: `latestRoundData().answer`; `≤ 0` → `BadAnswer`; no feed → `NoFeed`.
- `borrowPrice`:
  - OPEN → `price`;
  - FROZEN/RESUMING with no band for the current window → `0`;
  - stale → `min(price, lo, fallbackLo)`;
  - otherwise `min(price, lo)`.
- `liquidationPrice` = `price`, always.
- `riskLevel`:
  - PAUSED if FROZEN/RESUMING and the band is missing or stale;
  - else STRESS if a current band exists and (`mode == 1` or `(hi − lo)·10000 > maxWidthBps·anchor`). maxWidthBps defaults to 2000 and is owner-set; strict `>`;
  - else NORMAL. In OPEN there is no current band, so the level is NORMAL.
- `quote(asset)` → `Quote{phase, price, borrowPrice, liquidationPrice, riskLevel, closureId, bandUpdatedAt, stale}`.
- Tests (`test/GapguardOracle.t.sol`, using `ReplayFeed` and a real `BandRegistry` driven through `onReport` from a test forwarder), §7.1 bullets 4–7:
  - FROZEN with no band → `borrowPrice 0` and PAUSED;
  - `min(price, lo)` in FROZEN and in RESUMING, with price above and below lo; `price` in OPEN even when an old band exists;
  - stale with `fallbackLo > lo` → uses `lo`; stale with `fallbackLo < lo` → uses `fallbackLo`; both PAUSED;
  - `riskLevel`: mode STRESS; width at exactly 2000 bps → NORMAL and 2001 → STRESS; an owner change of maxWidthBps;
  - `answer ≤ 0` reverts; decimals mismatch reverts; `liquidationPrice == price` in all three phases; `quote` matches the individual views;
  - **fuzz**: for any valid band (`0 < lo < hi`, any `fallbackLo > 0`) and any price > 0, in every phase:
    - (a) `borrowPrice ≤ price`;
    - (b) for the same stored band, stale `borrowPrice ≤` fresh `borrowPrice` (warp past `maxBandAge`).

---

## 4. Encoding (F07 must match byte for byte)
- `Window(uint64 closureId, uint64 freezeStart, uint64 resumeAt, uint64 crossEndsAt)`, from `closures_upcoming.json`:
  - `closureId` = int(`d_prev` without dashes);
  - `freezeStart`, `resumeAt`, `crossEndsAt` = `freeze_utc`, `resume_utc`, `cross_ends_utc` as unix seconds.
  - Example (A1): 2026-12-11_14 → `(20261211, 1797037200, 1797210000, 1797213600)` (freeze 2026-12-12T01:00Z, resume 2026-12-14T01:00Z, cross end 02:00Z). The 58 windows go in 4 calls of ≤ 16, which is F09's job.
  - Tests build windows from `py/schedule/closures_upcoming.json` with `vm.readFile` + `vm.parseJson` (a small `test/utils/Schedule.sol` helper parses ISO-8601 UTC to unix seconds), not hand-typed timestamps. A test asserts the 2026-12-11_14 window decodes to exactly the four numbers above. Synthetic schedules stay only in the fuzz tests.
- `BandUpdate(address asset, uint64 closureId, uint256 anchor, uint256 lo, uint256 hi, uint256 fallbackLo, uint8 mode, uint8 checkpoint, bool signalUsed)`. Every field is static, so one element is 9 words.
- Payload = `abi.encode(BandUpdate[])`. Envelope = `abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload)`.
- **Example BAND report**, from vector `freeze-normal-fallback-dex_outside-min_width_off` (TSLA, shipped params; P = 405.884, the real TSLAc frozen price of closure 2026-12-04_07):
  - asset = RH testnet TSLA `0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E` (CONTEXT, F01 S7);
  - closureId `20261204`; anchor `40588400000`; lo `37448630613`; hi `42446902477`; fallbackLo `34928941043`;
  - mode 0, checkpoint 0 (freeze), signalUsed false (kind = fallback);
  - kind 1; chainSelector `2032988798112970440` (D3); scheduledAt `1796432400` (2026-12-05T01:00:00Z, the freeze checkpoint).
  - Bytes (512 bytes; computed with `cast abi-encode` on 2026-12-07, and the test asserts equality with `abi.encode` in Solidity):
    ```
    0x0000000000000000000000000000000000000000000000000000000000000001
      0000000000000000000000000000000000000000000000001c36a08a67df36c8
      000000000000000000000000000000000000000000000000000000006b136210
      0000000000000000000000000000000000000000000000000000000000000080
      0000000000000000000000000000000000000000000000000000000000000160
      0000000000000000000000000000000000000000000000000000000000000020
      0000000000000000000000000000000000000000000000000000000000000001
      000000000000000000000000c9f9c86933092bbbfff3ccb4b105a4a94bf3bd4e
      0000000000000000000000000000000000000000000000000000000001352954
      000000000000000000000000000000000000000000000000000000097341d580
      00000000000000000000000000000000000000000000000000000008b81cc155
      00000000000000000000000000000000000000000000000000000009e20854cd
      0000000000000000000000000000000000000000000000000000000821ed57f3
      0000000000000000000000000000000000000000000000000000000000000000
      0000000000000000000000000000000000000000000000000000000000000000
      0000000000000000000000000000000000000000000000000000000000000000
    ```
    keccak256 = `0x42d84d47708755b92eaddd6c9e68227f285b139ffbd84f9c063606e7eae46dc5`.
  - Stored as `contracts/test/fixtures/band_report_example.hex`, with the same line in `contracts/README.md`.
  - Two test uses:
    - `test_exampleReportBytes` builds it in Solidity and asserts equality with the fixture;
    - `test_exampleReportStores` warps to 2026-12-05T01:00:00Z with that window scheduled, delivers it, and checks the stored band.

---

## 5. Fork test (`test/fork/CoinbaseFeed.fork.t.sol`)
- Block **65,944,386**, Base, the F01 verification block (CONTEXT "Verified 2026-12-04 (F01, Base block 65,944,386)"). It is a Friday morning UTC, so the feed is live.
- The test reads addresses from config with `vm.readFile` + `vm.parseJson`, never from literals:
  - `price_source_TSLAc` (`0xfaf86918…dcb4`) from `py/config/addresses.json`;
  - `aave_oracle` (`0xabaf048f…2a47`) and `TSLAc` (`0xb2000000…30cD0`) from `research/spike/config/addresses.json`;
  - TSLAc reserve id `6` (CONTEXT, F01).
- Steps:
  1. assert `AaveOracle.getReserveSource(6) == price_source_TSLAc`, which binds reserve 6 to that source on-chain;
  2. deploy a registry, register the TSLAc asset and `setFeed(TSLAc, source)` on the fork;
  3. compare three values, which must be equal:
     - `GapguardOracle.price(TSLAc)`;
     - `AggregatorV3(source).latestRoundData().answer`;
     - `AaveOracle.getReservePrice(6)`;
  4. also log the block timestamp and `decimals() == 8`.
- Run (owner or me):
  `cd contracts && set -a && . ../.env && set +a && FOUNDRY_PROFILE=fork forge test -vv`

---

## 6. Where the spec, CONTEXT and the F03 params disagree (→ "Deviations" in `contracts/README.md` and the PR)
1. **`fallbackLo ≤ lo` invariant** (owner decision 2026-12-07).
   - 44 of the 85 vectors have `fallbackLo > lo`: 16 shipped-param stress cases (stress q_lo × checkpoint w > 1, or DEX-lo widening) and 28 synthetic TINY cases.
   - The spec assumed `fallbackLo` was always the most pessimistic bound. That fails when widen_w > 1 or when DEX widening lowers lo.
   - Fix: the check becomes `0 < fallbackLo`, `0 < lo < hi`; stale → `min(price, lo, fallbackLo)`; `fallbackLo` is stored and emitted as reported.
2. **fallbackLo formula.**
   - Spec: `anchor·(1 + σ·q_lo)`. Vectors: also × `fallback.widen_w`, with `floor` in 8-decimal integers.
   - Currently w = 1.0, so the values are identical. F07 must follow the vectors' formula.
3. **Closure counts.**
   - D-012 and CONTEXT say "651 closures"; params now have 652 after `502c6bf`. CONTEXT's F03 bullet cites manifest `b8a3c188…`, but the live params use `dae3353b…`.
   - Updated in the §0 CONTEXT edit.
4. **Fork command.** The spec's `--match-path test/fork/*` conflicts with the default-profile exclusion, so the fork test uses the `fork` profile instead.
5. **Staleness vs checkpoints and manual runs (A4).**
   - With `maxBandAge = 2 h`, the band goes stale between F03 checkpoints (24 h, 16 h and 8 h apart) unless it is re-posted; D-015's hourly cron re-posts it.
   - On the testnet there is no DON: bands are posted only when the owner runs `cre workflow simulate --broadcast`. A live weekend without manual runs goes stale and borrowing becomes PAUSED. That is intended fail-closed behaviour.
   - Note for F07 (shadow and demo runbooks) and F09. No contract change; `maxBandAge` stays owner-set.
6. **Reopen delay.** CONTEXT says max 0.92 min (11 closures). 2026-12-04_07 raised it to 1.57 min (AAPLc). This doesn't affect the contracts, since the phase comes from the schedule at 20:00 ET, but it is recorded (§0).
7. **"Chainlink 24/5" label.** The sources call themselves "Coinbase <TICKER>" (already in CONTEXT). The fork test asserts `description()` contains "Coinbase TSLA".
8. **Feed decimals check in `setFeed`.** This is an addition, not in the spec.
9. **Malformed reports.** A malformed `bytes` payload past the length check reverts in `abi.decode` without a custom error (a Solidity limit). This is noted against the spec's "custom error for every revert".
10. **Replay protection (A2).** The spec asks for per-kind strictly increasing `scheduledAt`. F07's keeper sends several reports with the same `scheduledAt` in one run, one per asset, so the rule is non-decreasing `scheduledAt` plus a per-report hash set.

## Files
- New: `contracts/**` (spec §6 layout, plus `test/fixtures/`, `test/mocks/MockReceiver.sol`, `script/diag/ForwarderDirectory.md`), `py/scripts/diag_cre_forwarder.py`, `py/scripts/diag_rh_evm.py`.
- Edited: `docs/DECISIONS.md`, `docs/CONTEXT.md`, `docs/specs/F04.md`, `py/src/gapguard/model/{evaluate,report}.py` + tests + `py/results/f03/runs.jsonl` and regenerated `REPORT.md` (A3), `.gitignore`, `CLAUDE.md` (repo map with `contracts/`; commands `forge build`, `forge test`, the fork command and `BASE_RPC_URL`, the two diags; a Status line).
- Reused: `spike.chain.rpc.RPC` / `checksum`, `py/scripts/_diag.py` `Tee`, `py/config/addresses.json`, `research/spike/config/addresses.json`.

## Verification
- Run D1–D3 and paste their output into README and CONTEXT. D1 must print `GATE: PASS` before C1.
- `cd contracts && forge build && forge test` passes offline, without a fork.
- Run the fork command above once; all three values must be equal.
- `forge coverage --no-match-path "test/fork/**"`, with `forge test --gas-report` as a fallback; the summary goes into `/tmp/pr-f04.md` after the owner confirms.
- `cd py && uv run pytest` stays green, since the new diags are scripts and not imported.
- No broadcasts and no keys: the diags use `eth_call`/`eth_getCode` only.

## Commit sequence
1. `docs(f04): plan`
2. `docs: D-020 …` (§0)
2a. `fix(f03): persist run history in REPORT` (A3), then 2b. `chore(f03): regenerate REPORT with run history`
3. `chore(f04): diagnostics D1–D3` + CONTEXT/README records
4. `chore(f04): foundry project`
5. C4, C1, C2, C3, each as a test commit then a feat commit
6. fork test
7. README/CLAUDE.md

## Owner amendments (2026-12-07)
- **A1.** Window example corrected; tests build windows from `closures_upcoming.json`, plus an exact-decode test for 2026-12-11_14; `fs_permissions` read on `../py/schedule` in both profiles.
- **A2.** Replay protection: `StaleReport` for older `scheduledAt`, `ReplayedReport` for a seen hash; equal `scheduledAt` allowed. Deviation 10.
- **A3.** F03 run history goes in `runs.jsonl`, rendered by the generator; no hand edit of REPORT; no README note.
- **A4.** Deviation 5 reworded: testnet bands only via manual `simulate --broadcast`; stale → PAUSED is intended fail-closed; note for F07 and F09.
- D1 runs first and its output goes to the owner before C4; stop on `GATE: FAIL`.
