// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Vm} from "forge-std/Vm.sol";

/// Minimal Aave V4 views and calls used by the F05 fork tests. Signatures, struct layouts and events copied from
/// aave/aave-v4 at commit c1856d5: src/spoke/interfaces/ISpoke.sol, src/hub/interfaces/IHubBase.sol, src/spoke/AaveOracle.sol
/// (verified on-chain by gate D1, docs/notes/aave-v4-liquidation.md).
library AaveV4 {
    struct Reserve {
        address underlying;
        address hub;
        uint16 assetId;
        uint8 decimals;
        uint24 collateralRisk;
        uint8 flags;
        uint32 dynamicConfigKey;
    }

    struct DynamicReserveConfig {
        uint16 collateralFactor;
        uint32 maxLiquidationBonus;
        uint16 liquidationFee;
    }

    struct LiquidationConfig {
        uint128 targetHealthFactor;
        uint64 healthFactorForMaxBonus;
        uint16 liquidationBonusFactor;
    }

    struct UserPosition {
        uint120 drawnShares;
        uint120 premiumShares;
        int200 premiumOffsetRay;
        uint120 suppliedShares;
        uint32 dynamicConfigKey;
    }

    struct UserAccountData {
        uint256 riskPremium;
        uint256 avgCollateralFactor;
        uint256 healthFactor;
        uint256 totalCollateralValue;
        uint256 totalDebtValueRay;
        uint256 activeCollateralCount;
        uint256 borrowCount;
    }

    struct PremiumDelta {
        int256 sharesDelta;
        int256 offsetRayDelta;
        uint256 restoredPremiumRay;
    }

    /// ISpoke.LiquidationCall (c1856d5 ISpoke.sol L261-273)
    bytes32 internal constant LIQUIDATION_CALL_TOPIC = keccak256(
        "LiquidationCall(uint256,uint256,address,address,bool,uint256,uint256,(int256,int256,uint256),uint256,uint256,uint256)"
    );
    /// ISpoke.ReportDeficit (ISpoke.sol L280)
    bytes32 internal constant REPORT_DEFICIT_TOPIC =
        keccak256("ReportDeficit(uint256,address,uint256,(int256,int256,uint256))");
}

interface ISpokeV4 {
    function ORACLE() external view returns (address);
    function getLiquidationLogic() external pure returns (address);
    function getReserveCount() external view returns (uint256);
    function getReserve(uint256 reserveId) external view returns (AaveV4.Reserve memory);
    function getDynamicReserveConfig(uint256 reserveId, uint32 key)
        external
        view
        returns (AaveV4.DynamicReserveConfig memory);
    function getLiquidationConfig() external view returns (AaveV4.LiquidationConfig memory);
    function getUserPosition(uint256 reserveId, address user) external view returns (AaveV4.UserPosition memory);
    function getUserReserveStatus(uint256 reserveId, address user) external view returns (bool, bool);
    function getUserPremiumDebtRay(uint256 reserveId, address user) external view returns (uint256);
    function getUserAccountData(address user) external view returns (AaveV4.UserAccountData memory);
    function getLiquidationBonus(uint256 reserveId, address user, uint256 healthFactor) external view returns (uint256);
    function liquidationCall(
        uint256 collateralReserveId,
        uint256 debtReserveId,
        address user,
        uint256 debtToCover,
        bool receiveShares
    ) external;
}

interface IHubV4 {
    function getAssetDrawnIndex(uint256 assetId) external view returns (uint256);
    function getAddedAssets(uint256 assetId) external view returns (uint256);
    function getAddedShares(uint256 assetId) external view returns (uint256);
    function previewRemoveByShares(uint256 assetId, uint256 shares) external view returns (uint256);
}

interface IAaveOracleV4Full {
    function getReservePrice(uint256 reserveId) external view returns (uint256);
    function getReserveSource(uint256 reserveId) external view returns (address);
}

interface IPriceFeedV4 {
    function latestAnswer() external view returns (int256);
}

/// Reads contracts/test/fixtures/aave_liquidations.json (built by py/scripts/diag_aave_liquidations.py).
library LiquidationFixture {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    string internal constant PATH = "./test/fixtures/aave_liquidations.json";

    struct Tx {
        bytes32 txHash;
        uint256 blockNumber;
        address to;
        uint256 collateralReserveId;
        string apiHF;
        string apiDebt;
        uint256 debtReserveId;
    }

    function load() internal view returns (Tx[] memory txs) {
        string memory j = vm.readFile(PATH);
        uint256 n = vm.parseJsonUint(j, ".count");
        txs = new Tx[](n);
        for (uint256 i; i < n; ++i) {
            string memory k = string.concat(".liquidations[", vm.toString(i), "]");
            txs[i] = Tx(
                vm.parseJsonBytes32(j, string.concat(k, ".txHash")),
                vm.parseJsonUint(j, string.concat(k, ".block")),
                // `to` is stored only for contracts; an EOA `to` is kept as toKind + keccak(address) (owner item 5)
                vm.keyExistsJson(j, string.concat(k, ".to"))
                    ? vm.parseJsonAddress(j, string.concat(k, ".to"))
                    : address(0),
                vm.parseJsonUint(j, string.concat(k, ".collateralReserveId")),
                vm.parseJsonString(j, string.concat(k, ".apiHF")),
                vm.parseJsonString(j, string.concat(k, ".apiDebt")),
                vm.parseJsonUint(j, string.concat(k, ".debtReserveId"))
            );
        }
    }

    /// Block header of the fixture tx's block (owner amendment 1 of the D3 redesign).
    struct Header {
        uint256 number;
        uint256 timestamp;
        uint256 baseFee;
        address coinbase;
        bytes32 prevrandao;
    }

    /// One selected case: test/fixtures/aave_cases/<txHash>.json (eth_getBlockByNumber + eth_getBlockReceipts).
    struct Case {
        bytes32 txHash;
        uint256 blockNumber;
        uint256 txIndex;
        Header header;
        uint256 receiptStatus;
        bytes32[] priorHashes; // the block's earlier txs in order, type 0x7e deposit txs left out (listed in the file)
        uint256[] priorStatus; // their receipt status
        uint256[] priorGasLimit; // their gas limit (diagnostic only)
        uint256[] priorGasUsed; // their receipt gasUsed (diagnostic only)
        uint256 liquidationLogCount;
        uint256 reportDeficitCount;
    }

    function casePath(bytes32 h) internal pure returns (string memory) {
        return string.concat("./test/fixtures/aave_cases/", vm.toString(h), ".json");
    }

    function loadCase(bytes32 h) internal view returns (Case memory c) {
        string memory j = vm.readFile(casePath(h));
        c.txHash = vm.parseJsonBytes32(j, ".txHash");
        c.blockNumber = vm.parseJsonUint(j, ".block");
        c.txIndex = vm.parseJsonUint(j, ".txIndex");
        c.header = Header(
            vm.parseJsonUint(j, ".header.number"),
            vm.parseJsonUint(j, ".header.timestamp"),
            vm.parseJsonUint(j, ".header.baseFee"),
            vm.parseJsonAddress(j, ".header.coinbase"),
            vm.parseJsonBytes32(j, ".header.prevrandao")
        );
        c.receiptStatus = vm.parseJsonUint(j, ".receiptStatus");
        if (vm.parseJsonUint(j, ".priorCount") > 0) {
            c.priorHashes = vm.parseJsonBytes32Array(j, ".priorHashes");
            c.priorStatus = vm.parseJsonUintArray(j, ".priorStatus");
            c.priorGasLimit = vm.parseJsonUintArray(j, ".priorGasLimit");
            c.priorGasUsed = vm.parseJsonUintArray(j, ".priorGasUsed");
        }
        c.liquidationLogCount = vm.parseJsonUint(j, ".liquidationLogCount");
        c.reportDeficitCount = vm.parseJsonUint(j, ".reportDeficitCount");
    }

    /// keccak256(abi.encode(topics, data)) of the i-th on-chain LiquidationCall log of the case's receipt. Only the
    /// hash is committed: the topics hold the borrower address (owner decision Q1).
    function receiptLogHash(bytes32 h, uint256 i) internal view returns (bytes32) {
        return
            vm.parseJsonBytes32(vm.readFile(casePath(h)), string.concat(".liquidationLogHashes[", vm.toString(i), "]"));
    }

    /// Whether `h` is listed under `.selection.<list>` (tierA, tierAExcluded, tierB, d3).
    function inSelection(bytes32 h, string memory list) internal view returns (bool) {
        string memory j = vm.readFile(PATH);
        for (uint256 i;; ++i) {
            string memory k = string.concat(".selection.", list, "[", vm.toString(i), "]");
            if (!vm.keyExistsJson(j, k)) return false;
            if (vm.parseJsonBytes32(j, string.concat(k, ".txHash")) == h) return true;
        }
        return false;
    }

    function spoke() internal view returns (address) {
        return vm.parseJsonAddress(vm.readFile(PATH), ".spoke");
    }

    function spokeImpl() internal view returns (address) {
        return vm.parseJsonAddress(vm.readFile(PATH), ".spokeImpl");
    }
}
