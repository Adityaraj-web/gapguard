// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Vm} from "forge-std/Vm.sol";
import {Window} from "../../src/lib/Types.sol";

/// Builds Windows from py/schedule/closures_upcoming.json (F02), exactly as F09/F07 will:
/// closureId = yyyymmdd of d_prev; freezeStart/resumeAt/crossEndsAt = freeze_utc/resume_utc/cross_ends_utc (unix s).
library Schedule {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    string internal constant PATH = "../py/schedule/closures_upcoming.json";

    function load() internal view returns (Window[] memory ws) {
        string memory j = vm.readFile(PATH);
        uint256 n;
        while (vm.keyExistsJson(j, _key(n, ""))) ++n;
        ws = new Window[](n);
        for (uint256 i; i < n; ++i) {
            ws[i] = Window(
                closureId(vm.parseJsonString(j, _key(i, ".d_prev"))),
                isoToUnix(vm.parseJsonString(j, _key(i, ".freeze_utc"))),
                isoToUnix(vm.parseJsonString(j, _key(i, ".resume_utc"))),
                isoToUnix(vm.parseJsonString(j, _key(i, ".cross_ends_utc")))
            );
        }
    }

    function _key(uint256 i, string memory field) private pure returns (string memory) {
        return string.concat(".closures[", vm.toString(i), "]", field);
    }

    function find(Window[] memory ws, uint64 id) internal pure returns (Window memory w, uint256 index) {
        for (uint256 i; i < ws.length; ++i) {
            if (ws[i].closureId == id) return (ws[i], i);
        }
        revert("closure not in schedule");
    }

    /// "2026-12-11" -> 20261211
    function closureId(string memory d) internal pure returns (uint64) {
        bytes memory b = bytes(d);
        require(b.length == 10, "d_prev");
        return uint64(_num(b, 0, 4) * 10_000 + _num(b, 5, 2) * 100 + _num(b, 8, 2));
    }

    /// "YYYY-MM-DDTHH:MM:SSZ" (UTC) -> unix seconds
    function isoToUnix(string memory s) internal pure returns (uint64) {
        bytes memory b = bytes(s);
        require(b.length == 20 && b[10] == "T" && b[19] == "Z", "iso");
        uint256 y = _num(b, 0, 4);
        uint256 m = _num(b, 5, 2);
        uint256 d = _num(b, 8, 2);
        return uint64(_days(y, m, d) * 86_400 + _num(b, 11, 2) * 3600 + _num(b, 14, 2) * 60 + _num(b, 17, 2));
    }

    /// Days since 1970-01-01 (H. Hinnant's days_from_civil), for years >= 1970.
    function _days(uint256 y, uint256 m, uint256 d) private pure returns (uint256) {
        if (m <= 2) y -= 1;
        uint256 era = y / 400;
        uint256 yoe = y - era * 400;
        uint256 mp = m > 2 ? m - 3 : m + 9;
        uint256 doy = (153 * mp + 2) / 5 + d - 1;
        uint256 doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
        return era * 146_097 + doe - 719_468;
    }

    function _num(bytes memory b, uint256 off, uint256 len) private pure returns (uint256 v) {
        for (uint256 i; i < len; ++i) {
            uint8 c = uint8(b[off + i]);
            require(c >= 48 && c <= 57, "digit");
            v = v * 10 + (c - 48);
        }
    }
}
