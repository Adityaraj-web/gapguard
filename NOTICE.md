# Notice

Gapguard's own code is under the MIT license in [LICENSE](LICENSE). The files below contain material from Aave V4 and are **not** covered by it.

## Files derived from Aave V4

- **Source:** [aave/aave-v4](https://github.com/aave/aave-v4/tree/c1856d565a7b63b7c7e75a2797064eb981af15f4) at commit `c1856d565a7b63b7c7e75a2797064eb981af15f4`. Licensor: Aave Labs.
- **License:** Business Source License. The source files used here are marked `LicenseRef-BUSL`.
- **License text:** [LICENSES/aave-v4-BUSL.txt](LICENSES/aave-v4-BUSL.txt), an unchanged copy of `LICENSE` at that commit.

| File | What it contains |
|---|---|
| [contracts/src/market/LiquidationMath.sol](contracts/src/market/LiquidationMath.sol) | Line-by-line port of the liquidation maths in `LiquidationLogic.sol`, `Spoke.sol`, `SpokeUtils.sol`, `SharesMath.sol`, `WadRayMath.sol`, `PercentageMath.sol` and `MathUtils.sol` |
| [py/src/gapguard/replay/aavemath.py](py/src/gapguard/replay/aavemath.py) | Python port of `LiquidationMath.sol` |
| [web/src/lib/position.ts](web/src/lib/position.ts) | TypeScript version of its health factor formula |
| [contracts/test/utils/LiquidationPath.sol](contracts/test/utils/LiquidationPath.sol) | Repeats the branch conditions of `LiquidationLogic.sol` to label test cases |
| [contracts/test/fork/AaveLiquidationParity.fork.t.sol](contracts/test/fork/AaveLiquidationParity.fork.t.sol) | The same branch conditions, inside a test |
| [contracts/test/fork/utils/AaveV4.sol](contracts/test/fork/utils/AaveV4.sol) | Function signatures, structs and events copied from `ISpoke.sol`, `IHubBase.sol` and `AaveOracle.sol` |
| [research/spike/config/abi/spoke.json](research/spike/config/abi/spoke.json) | Part of the ABI of Aave's `ISpoke.sol` |
| [docs/notes/aave-v4-liquidation.md](docs/notes/aave-v4-liquidation.md) | The same formulas, written out with links to Aave's source lines |

`GapguardMarket.sol` is Gapguard's own code, but its compiled bytecode, including the copy deployed on Robinhood Chain testnet, contains `LiquidationMath`.

**Wrong license headers.** The four Solidity files in the table say `SPDX-License-Identifier: MIT`. For the Aave-derived material in them, this notice is right and the headers are wrong. They are tracked as O-18 and will be corrected on a separate branch.

## Other third-party material

- `contracts/lib/forge-std` and `contracts/lib/openzeppelin-contracts` are git submodules with their own licenses.
- The fonts in `web/src/fonts/` are under the SIL Open Font License. The texts are in the same folder.
- Market data in `py/data/` and `research/spike/data/` comes from public APIs and blockchains. The sources are named in [docs/CONTEXT.md](docs/CONTEXT.md).
