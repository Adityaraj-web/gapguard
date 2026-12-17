// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {DemoBase} from "./DemoBase.sol";
import {BandRegistry} from "../src/BandRegistry.sol";
import {OpeningCross} from "../src/cross/OpeningCross.sol";
import {Window} from "../src/lib/Types.sol";
import {Schedule} from "../test/utils/Schedule.sol";

/// F09 T2 (docs/specs/F09-plan.md §4).
///   live: append the next 8 closures of py/schedule/closures_upcoming.json (crossEndsAt in the future) to the SHADOW
///         registry only (Q7: the demo registry keeps only demo windows, so later demo windows can always be appended).
///   demo: append one synthetic window to the demo registry: closureId in the reserved range [90000000, 99999999]
///         (never a yyyymmdd date), freezeStart in the future, crossEndsAt − resumeAt > the cross's settle buffer.
///   forge script script/Schedule.s.sol --sig "live(string)" <network> …
///   forge script script/Schedule.s.sol --sig "demo(string,(uint64,uint64,uint64,uint64))" <network> "(id,f,r,x)" …
contract ScheduleScript is DemoBase {
    uint256 internal constant LIVE_COUNT = 8;
    uint64 internal constant DEMO_MIN = 90_000_000;
    uint64 internal constant DEMO_MAX = 99_999_999;

    function live(string memory network) external {
        liveAs(network, msg.sender);
    }

    function demo(string memory network, Window memory w) external {
        demoAs(network, msg.sender, w);
    }

    function liveAs(string memory network, address deployer) public returns (uint256 added) {
        _guard(network);
        BandRegistry shadow = BandRegistry(_contract(_deployments(network), "ShadowBandRegistry"));
        Window[] memory all = Schedule.load();
        uint256 n = shadow.windowCount();
        Window memory last;
        if (n > 0) last = shadow.windowAtIndex(n - 1);
        Window[] memory buf = new Window[](LIVE_COUNT);
        uint256 seen;
        for (uint256 i; i < all.length && seen < LIVE_COUNT; ++i) {
            if (all[i].crossEndsAt <= block.timestamp) continue;
            ++seen;
            if (n > 0 && all[i].freezeStart <= last.crossEndsAt) continue; // already there
            buf[added++] = all[i];
        }
        if (added == 0) return 0;
        Window[] memory ws = new Window[](added);
        for (uint256 i; i < added; ++i) {
            ws[i] = buf[i];
        }
        vm.broadcast(deployer);
        shadow.addWindows(ws);
    }

    function demoAs(string memory network, address deployer, Window memory w) public {
        _guard(network);
        string memory d = _deployments(network);
        require(w.closureId >= DEMO_MIN && w.closureId <= DEMO_MAX,
            "Schedule: demo closureId must be in [90000000, 99999999]");
        require(w.freezeStart > block.timestamp, "Schedule: freezeStart must be in the future");
        OpeningCross cross = OpeningCross(_contract(d, "OpeningCross"));
        require(w.resumeAt > w.freezeStart && w.crossEndsAt > w.resumeAt + cross.settleBuffer(),
            "Schedule: resume window must exceed the settle buffer");
        BandRegistry reg = BandRegistry(_contract(d, "BandRegistry"));
        Window[] memory ws = new Window[](1);
        ws[0] = w;
        vm.broadcast(deployer);
        reg.addWindows(ws);
    }
}
