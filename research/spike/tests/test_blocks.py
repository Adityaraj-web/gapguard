import pytest

from spike.chain.blocks import BlockFinder

S = 1000           # switch block
T0 = 1_700_000_000
N = 20_000


class FakeChain:
    """2 s blocks until block S, then five blocks per whole-second timestamp (200 ms)."""
    def __init__(self):
        self.reads = 0

    def ts(self, n):
        self.reads += 1
        if n <= S:
            return T0 + 2 * n
        return T0 + 2 * S + (n - S) // 5

    def first_at_or_after(self, T):
        return next(n for n in range(N) if self.ts(n) >= T)


@pytest.fixture
def chain():
    return FakeChain()


@pytest.mark.parametrize("T", [T0, T0 + 1, T0 + 2 * S - 1, T0 + 2 * S, T0 + 2 * S + 1, T0 + 2 * S + 7, T0 + 2 * S + 2000, T0 + 500])
def test_first_block_ge_T(chain, T):
    f = BlockFinder(chain.ts, head=N - 1)
    assert f.block_at(T) == chain.first_at_or_after(T)


def test_same_second_run_returns_first(chain):
    f = BlockFinder(chain.ts, head=N - 1)
    T = T0 + 2 * S + 100
    b = f.block_at(T)
    assert chain.ts(b) == T and chain.ts(b - 1) < T
    assert chain.ts(b + 4) == T and chain.ts(b + 5) == T + 1


def test_head_ts_and_beyond(chain):
    f = BlockFinder(chain.ts, head=N - 1)
    head_ts = chain.ts(N - 1)
    assert f.block_at(head_ts) == chain.first_at_or_after(head_ts)
    with pytest.raises(ValueError):
        f.block_at(head_ts + 1)


def test_reads_are_logarithmic(chain):
    f = BlockFinder(chain.ts, head=N - 1)
    chain.reads = 0
    f.block_at(T0 + 2 * S + 3333)
    assert chain.reads < 60


def test_cache(chain, tmp_path):
    f = BlockFinder(chain.ts, head=N - 1, cache_path=tmp_path / "c.json")
    b = f.block_at(T0 + 777)
    f.save()
    g = BlockFinder(lambda n: (_ for _ in ()).throw(AssertionError("no reads")), head=N - 1, cache_path=tmp_path / "c.json")
    assert g.block_at(T0 + 777) == b
