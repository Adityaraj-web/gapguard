// SPDX-License-Identifier: MIT
// Local-fork helper for diag_path_independence.sh: an exact-in sell straight into a v3-style (CL) pool.
pragma solidity ^0.8.20;

interface IERC20 {
    function transfer(address, uint256) external returns (bool);
}

interface IPool {
    function token0() external view returns (address);
    function swap(address recipient, bool zeroForOne, int256 amountSpecified, uint160 sqrtPriceLimitX96, bytes calldata data)
        external returns (int256, int256);
}

contract Swapper {
    uint160 constant MIN_SQRT = 4295128740;
    uint160 constant MAX_SQRT = 1461446703485210103287273052203988822378723970341;

    function sell(address pool, address tokenIn, uint256 amountIn, address recipient) external returns (uint256) {
        bool z = IPool(pool).token0() == tokenIn;
        (int256 a0, int256 a1) = IPool(pool).swap(recipient, z, int256(amountIn), z ? MIN_SQRT : MAX_SQRT, abi.encode(tokenIn));
        return uint256(-(z ? a1 : a0));
    }

    function uniswapV3SwapCallback(int256 a0, int256 a1, bytes calldata data) external {
        address t = abi.decode(data, (address));
        require(IERC20(t).transfer(msg.sender, uint256(a0 > 0 ? a0 : a1)), "pay");
    }
}
