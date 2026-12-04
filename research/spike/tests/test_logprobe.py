from spike import logprobe as LP


class FakeLogProvider:
    def __init__(self, cap):
        self.cap = cap
        self.calls = []

    def __call__(self, frm, to):
        n = to - frm + 1
        self.calls.append(n)
        if n <= self.cap:
            return LP.Attempt(True, "", 5.0, 0)
        return LP.Attempt(False, f"range too large, max {self.cap}", 5.0, 0)


def test_cap_2000():
    p = FakeLogProvider(2000)
    r = LP.probe_ranges(p, start=1_000_000, head=50_000_000, mode="from_deploy", sleep=lambda s: None)
    assert r["largest_ok"] == 2000
    assert r["exact_cap"] is True


def test_stop_after_two_errors_same_size():
    p = FakeLogProvider(50)
    r = LP.probe_ranges(p, start=0, head=10**8, mode="from_deploy", sleep=lambda s: None, search_cap=False)
    assert p.calls[:3] == [10, 100, 100]
    assert 1000 not in p.calls
    assert r["largest_ok"] == 10


def test_unlimited_provider():
    p = FakeLogProvider(10**9)
    r = LP.probe_ranges(p, start=0, head=10**8, mode="to_head", sleep=lambda s: None)
    assert r["largest_ok"] == 1_000_000 and r["exact_cap"] is False


def test_requests_needed():
    assert LP.requests_needed(1_000_000, 2000) == 500
    assert LP.requests_needed(1_000_001, 2000) == 501
