# Gapguard contracts (F04)

Foundry project for the band registry, the session-aware oracle, the replay feed and the CRE report receiver.
Spec `docs/specs/F04.md`, plan `docs/specs/F04-plan.md`.

## Diagnostics (F04 §5)
| Item | Value | Evidence |
|---|---|---|
| MockKeystoneForwarder, robinhood-testnet | `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885` | CLI JSON = docs directory; 4,579 bytes code, "MockKeystoneForwarder 1.0.0", block 162,335,205 (2026-12-07T23:30:53Z) |
| KeystoneForwarder, robinhood-testnet | `0x8E6E6A1f2B2D4dF503bfd67951CF28F27BF3AF19` | CLI JSON = docs directory; 8,591 bytes code, "KeystoneForwarder 1.0.0", same block |
| Chain selector, robinhood-testnet | `2032988798112970440` | `research/spike/data/cre_supported_chains.json` (`cre workflow supported-chains --output json`, CLI v1.42.0, 2026-12-04); not on the docs page |
| evm_version | `osaka` (cancun, prague, osaka all accepted) | `py/scripts/diag_rh_evm.py`, block 162,335,394; 0xfe control reverts |
| solc | `0.8.39` | `latestRelease` of binaries.soliditylang.org, 2026-12-07 |

Sources: `contracts/script/diag/ForwarderDirectory.md`; diag output in `py/data/raw/diag/{cre_forwarder,rh_evm}.txt` (gitignored).
Run: `cd py && uv run python scripts/diag_cre_forwarder.py` (D1 gate + D3) and `uv run python scripts/diag_rh_evm.py` (D2).
