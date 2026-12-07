# Gapguard contracts (F04)

Foundry project for the band registry, the session-aware oracle, the replay feed and the CRE report receiver.
Spec `docs/specs/F04.md`, plan `docs/specs/F04-plan.md`.

## Diagnostics (F04 §5)
| Item | Value | Evidence |
|---|---|---|
| MockKeystoneForwarder, robinhood-testnet | `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885` | CLI JSON = docs directory; 4,579 bytes code, "MockKeystoneForwarder 1.0.0", block 162,335,205 (2026-12-07T23:30:53Z) |
| KeystoneForwarder, robinhood-testnet | `0x8E6E6A1f2B2D4dF503bfd67951CF28F27BF3AF19` | CLI JSON = docs directory; 8,591 bytes code, "KeystoneForwarder 1.0.0", same block |
| Chain selector, robinhood-testnet | `2032988798112970440` | `research/spike/data/cre_supported_chains.json` (`cre workflow supported-chains --output json`, CLI v1.42.0, 2026-12-04); not on the docs page |
| evm_version | `prague` | `py/scripts/diag_rh_evm.py`, block 162,335,394: cancun, prague **and osaka** all deploy on 46630 (0xfe control reverts). Prague chosen (owner, 2026-12-07): no contract needs osaka opcodes and prague is the more portable target (F11). |
| solc | `0.8.39` | `latestRelease` of binaries.soliditylang.org, 2026-12-07 |

Sources: `contracts/script/diag/ForwarderDirectory.md`; diag output in `py/data/raw/diag/{cre_forwarder,rh_evm}.txt` (gitignored).
Run: `cd py && uv run python scripts/diag_cre_forwarder.py` (D1 gate + D3) and `uv run python scripts/diag_rh_evm.py` (D2).

## Setup
- Created with `forge init --empty --no-git --force` (Foundry 1.8.7). Dependencies are git submodules of the root repo,
  pinned by tag: `lib/forge-std` v1.17.0 and `lib/openzeppelin-contracts` v5.7.0 (latest 5.x on 2026-12-07, `git ls-remote`).
  After cloning the repo: `git submodule update --init contracts/lib/forge-std contracts/lib/openzeppelin-contracts`.
- `foundry.toml`: solc 0.8.39, evm_version prague, optimizer 200 runs, fuzz 1,024 runs. The default profile excludes
  `test/fork/**`; the `fork` profile runs only those.

## Commands
- `forge build` · `forge test` (offline, no fork)
- Fork test (Base, reads `BASE_RPC_URL` from the repo-root `.env`; the URL is never printed):
  `set -a && . ../.env && set +a && FOUNDRY_PROFILE=fork forge test -vv`
