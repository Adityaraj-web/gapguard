import json
import re

from gapguard import paths
from gapguard.util import sha256_file

REPORT = paths.RESULTS / "REPORT.md"


def test_report_names_same_manifest_sha_as_params_and_vectors():
    txt = REPORT.read_text()
    p = json.loads((paths.PARAMS / "band_params.json").read_text())
    v = json.loads((paths.PARAMS / "band_vectors.json").read_text())
    sha = sha256_file(paths.DATA / "manifest.json")
    assert p["data_manifest_sha256"] == v["data_manifest_sha256"] == sha and sha in txt
    assert v["params_sha256"] in txt


def test_report_states_decision_per_checkpoint_and_ends_with_o11():
    txt = REPORT.read_text()
    for k in ("freeze", "mid", "late", "resume"):
        assert re.search(rf"\| {k} \| (yes|no) \|", txt), k
    heads = re.findall(r"^## (.+)$", txt, re.M)
    assert heads[-1] == "Input to O-11 (target g vs j)"
    last = txt.split("## Input to O-11 (target g vs j)")[1].lower()
    assert "recommend" not in last.replace("no recommendation", "")
