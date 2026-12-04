from datetime import datetime, timezone

from spike import oracle, rh_testnet

UTC = timezone.utc


def test_classify_status():
    assert rh_testnet.classify(False, True, "0xd", set()) == "rejected"
    assert rh_testnet.classify(True, True, "0xd", set()) == "verified-faucet"
    assert rh_testnet.classify(True, False, "0xD", {"0xd"}) == "verified-deployer"
    assert rh_testnet.classify(True, False, "0xe", {"0xd"}) == "candidate"


def test_freeze_detection():
    t = lambda h: int(datetime(2026, 11, 21, 0, 0, tzinfo=UTC).timestamp()) + h * 3600
    # samples: (sample_ts, answer, updatedAt). Last pre-freeze update at h=0.5, frozen to h=48.2
    s = [(t(-2), 100, t(-2) - 60), (t(-1), 101, t(-1) - 30), (t(0), 102, t(0) - 10), (t(1), 103, t(0) + 1800),
         (t(10), 103, t(0) + 1800), (t(30), 103, t(0) + 1800), (t(48), 103, t(0) + 1800), (t(49), 110, t(48) + 720)]
    f = oracle.detect_freeze(s)
    assert f["start"] == t(0) + 1800 and f["end"] == t(48) + 720
    assert f["jump"] == 110 / 103 - 1
    assert f["frozen_answer"] == 103
