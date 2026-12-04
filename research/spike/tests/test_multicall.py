from pathlib import Path

from eth_abi import encode

from spike.chain import multicall as M

FX = Path(__file__).parent / "fixtures"


def test_encode_decode_roundtrip():
    calls = [M.Call("0x" + "11" * 20, "getBlockNumber()", [], [], ["uint256"]),
             M.Call("0x" + "22" * 20, "balanceOf(address)", ["address"], ["0x" + "33" * 20], ["uint256"])]
    data = M.encode_aggregate3(calls)
    assert data.startswith("0x82ad56cb")  # aggregate3 selector
    ret = encode(["(bool,bytes)[]"], [[(True, encode(["uint256"], [7])), (False, b"")]])
    out = M.decode_aggregate3("0x" + ret.hex(), calls)
    assert out == [(7,), None]


def test_decode_real_blob():
    blob = (FX / "multicall_aggregate3_return.hex").read_text().strip()
    calls = [M.Call(M.MULTICALL3, "getBlockNumber()", [], [], ["uint256"]),
             M.Call(M.MULTICALL3, "getCurrentBlockTimestamp()", [], [], ["uint256"])]
    bn, ts = M.decode_aggregate3(blob, calls)
    assert bn == (48664029,)
    assert ts[0] > 1_700_000_000


def test_chunking_halves_on_error():
    seen = []

    def runner(chunk):
        seen.append(len(chunk))
        if len(chunk) > 3:
            raise M.ChunkTooLarge("too big")
        return [(i,) for i in chunk]

    out, size = M.run_chunked(list(range(10)), runner, size=8)
    assert out == [(i,) for i in range(10)]
    assert size == 2 and seen[0] == 8
