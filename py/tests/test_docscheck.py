"""F11: the number, link and launch checks. Offline; synthetic repos in tmp_path, then the committed documents."""
from __future__ import annotations

import json
import subprocess

import pytest

from gapguard import paths
from gapguard.docscheck import launch, links, run, sources, tokens


def nums(md):
    return [t.text for t in tokens.scan(md)]


# ---------------------------------------------------------------- tokens
@pytest.mark.parametrize("md,want", [
    ("cost $8.0k and $5.3k", ["$8.0k", "$5.3k"]),
    ("gap -14.9% or −14.9%", ["-14.9%", "−14.9%"]),
    ("653 closures, 1,569 users", ["653", "1,569"]),
    ("from 2015–2026", ["2015", "2026"]),
    ("48 of 51", ["48", "51"]),
    ("two of seven, twice, half", ["two", "seven", "twice", "half"]),
    ("twenty-one tests", ["twenty-one"]),
    ("a 24/5 feed at 1.05", ["24", "5", "1.05"]),
    ("$0 and 19.0 h", ["$0", "19.0"]),
    ("one auction at one price", []),          # "one" is an article here, never a result
])
def test_tokens(md, want):
    assert nums(md) == want


@pytest.mark.parametrize("md", [
    "see [the report](https://x.org/a/123) now", "F08 and D-022, O-12, F-001, PR #12, A1", "`uv run 5`",
    "```\nrun 42\n```", "https://x.org/42", "commit `c1856d5` 0xabc123", "1. first\n2. second", "## Post 3", "## 0:00–0:20 Intro", "<img src=\"a12.svg\" width=\"900\">",
])
def test_tokens_skipped(md):
    assert nums(md) == []


def test_only_the_structure_of_a_launch_heading_is_skipped():
    assert nums("## 0:00–0:20 All 653\n## Post 3: $8.0k\nPost 4") == ["653", "$8.0k", "4"]


def test_amount_in_inline_code_is_not_an_escape_hatch():
    assert nums("cost `$8.0k` and `95%`") == ["$8.0k", "95%"]


def test_link_text_is_scanned():
    assert nums("[653 closures](a.md)") == ["653"]


def test_code_block_with_an_amount_is_scanned():
    assert nums("```\nsaves $9.9k\n```") == ["$9.9k"]


# ---------------------------------------------------------------- the map
HEAD = {"cost": 8035.8859, "other": 8035.8859, "stuck": 101214.6, "n": 653, "neg": -0.149}


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "res").mkdir()
    (tmp_path / "res/h.json").write_text(json.dumps(HEAD))
    (tmp_path / "res/r.md").write_text("48 of 51 real liquidations\n| AAPL | 1.05 | 21.63% |\n| MSFT | 1.05 | 20.62% |\n")
    (tmp_path / "res/t.csv").write_text("id,token,h\nx,AMZNc,19.0427\nx,AAPLc,7.07\n")
    return tmp_path


def entry(**k):
    return {"file": "D.md", "context": "cost $8.0k", "number": "$8.0k", "source": "res/h.json", "field": "cost",
            "format": "usd_k1"} | k


def check(repo, md, entries):
    (repo / "D.md").write_text(md)
    return run.check_numbers(repo, ["D.md"], entries)


def test_mapped_number_passes(repo):
    assert check(repo, "cost $8.0k", [entry()]) == []


def test_unmapped_number_fails(repo):
    p = check(repo, "cost $8.0k over 653", [entry()])
    assert len(p) == 1 and "653" in p[0] and "no map entry" in p[0]


def test_chance_match_does_not_pass(repo):
    """653 is a real value of the source file, but nothing maps this use of it."""
    assert check(repo, "cost $8.0k, 653 people", [entry()])


def test_wrong_field_fails(repo):
    p = check(repo, "cost $8.0k", [entry(field="stuck")])
    assert any("$101.2k" in x for x in p)


def test_changed_number_fails(repo):
    p = check(repo, "cost $8.1k", [entry(context="cost $8.1k", number="$8.1k")])
    assert any("$8.1k" in x and "$8.0k" in x for x in p)


def test_stale_entry_fails(repo):
    assert any("not found" in x for x in check(repo, "nothing here", [entry()]))


def test_repeated_context_fails(repo):
    assert any("2 times" in x for x in check(repo, "cost $8.0k, cost $8.0k", [entry()]))


def test_number_repeated_inside_a_context_needs_an_index(repo):
    md = "from $8.0k to $8.0k"
    e = entry(context=md)
    assert any("nth" in x for x in check(repo, md, [e]))
    assert check(repo, md, [e | {"nth": 1}, e | {"nth": 2, "field": "other"}]) == []


def test_two_entries_for_one_number_fail(repo):
    assert any("already mapped" in x for x in check(repo, "cost $8.0k", [entry(), entry(field="other")]))


def test_context_may_span_a_line_break(repo):
    assert check(repo, "the cost\n$8.0k", [entry()]) == []


def test_missing_field_fails(repo):
    assert check(repo, "cost $8.0k", [entry(field="nope")])


def test_unknown_key_in_an_entry_fails(repo):
    assert any("typo" in x for x in check(repo, "cost $8.0k", [entry(typo=1)]))


def test_text_source(repo):
    e = entry(context="20.6%", number="20.6%", source="res/r.md", match=r"\| MSFT \| 1\.05 \| ([\d.]+)%", format="pct1")
    del e["field"]
    assert check(repo, "is 20.6% here", [e]) == []


def test_text_source_must_match_once(repo):
    e = entry(context="20.6%", number="20.6%", source="res/r.md", match=r"1\.05 \| ([\d.]+)%", format="pct1")
    del e["field"]
    assert any("matches 2" in x for x in check(repo, "is 20.6% here", [e]))


def test_csv_source(repo):
    e = entry(context="19.0 h", number="19.0", source="res/t.csv", row={"id": "x", "token": "AMZNc"}, field="h", format="dec1")
    assert check(repo, "already 19.0 h old", [e]) == []
    assert any("2 rows" in x for x in check(repo, "already 19.0 h old", [e | {"row": {"id": "x"}}]))


def test_plain_needs_a_reason_and_refuses_amounts(repo):
    e = {"file": "D.md", "context": "24 Dec", "number": "24", "plain": "date"}
    assert check(repo, "on 24 Dec", [e]) == []
    assert check(repo, "on 24 Dec", [e | {"plain": ""}])
    for bad in ("$8.0k", "95%"):
        assert any("plain" in x for x in check(repo, f"is {bad} ok", [e | {"context": bad, "number": bad}]))


@pytest.mark.parametrize("v,fmt,want", [
    (8035.88, "usd_k1", "$8.0k"), (0.0, "usd_k1", "$0"), (693.4, "usd0", "$693"), (653, "int", "653"),
    (1569, "int", "1,569"), (-14.9, "pct1", "-14.9%"), (0.0055, "frac_pct2", "0.55%"), (7, "word", "seven"),
    (19.04, "dec1", "19.0"), (0, "usd0", "$0"),
])
def test_formats(v, fmt, want):
    assert sources.fmt(v, fmt) == want


def test_zero_format_never_hides_a_small_loss():
    with pytest.raises(sources.SourceError):
        sources.fmt(0.3, "usd_k1")
    with pytest.raises(sources.SourceError):
        sources.fmt(0.3, "usd0")


# ---------------------------------------------------------------- live sources and pins
def git(repo, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def live(tmp_path):
    (tmp_path / "py/data").mkdir(parents=True)
    f = tmp_path / "py/data/x.json"
    f.write_text('{"n": 15}')
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "a")
    return tmp_path, f, git(tmp_path, "rev-parse", "HEAD")


def live_entry(**k):
    return {"file": "D.md", "context": "15 closures", "number": "15", "source": "py/data/x.json", "field": "n",
            "format": "int"} | k


def test_live_path_without_a_commit_fails(live):
    repo, _, _ = live
    assert any("commit" in x for x in check(repo, "15 closures", [live_entry()]))


def test_weekly_change_does_not_break_a_pinned_number(live):
    repo, f, sha = live
    f.write_text('{"n": 16}')
    git(repo, "commit", "-qam", "weekly")
    assert check(repo, "15 closures", [live_entry(commit=sha)]) == []


def test_unknown_commit_is_a_clear_failure(live):
    repo, _, _ = live
    assert any("history" in x for x in check(repo, "15 closures", [live_entry(commit="deadbeef")]))


# ---------------------------------------------------------------- links
def link(repo, md):
    (repo / "D.md").write_text(md)
    return links.check(repo, ["D.md"])


def test_links(repo):
    ok = "# A b\n[x](res/r.md) [y](#a-b) [z](res/r.md#L2) [w](https://example.org)"
    assert link(repo, ok) == []
    for bad in ("[x](res/none.md)", "[y](#nope)", "[z](res/r.md#L99)", "[r](../../outside.md)", "![i](none.svg)",
                '<img src="none.svg">'):
        assert link(repo, "# A b\n" + bad), bad


def test_the_other_vercel_site_is_refused(repo):
    assert any("not our site" in x for x in link(repo, "[s](https://gapguard.vercel.app/)"))
    assert link(repo, "[s](https://gapguard-six.vercel.app/)") == []


def test_own_repo_link_at_a_commit_is_checked_in_git(live):
    repo, _, sha = live
    base = f"https://github.com/Adityaraj-web/gapguard/blob/{sha}/py/data/"
    assert link(repo, f"[a]({base}x.json#L1)") == []
    assert link(repo, f"[a]({base}gone.json)")
    assert link(repo, f"[a]({base}x.json#L9)")


def test_links_in_code_are_ignored(repo):
    assert link(repo, "`[x](none.md)`\n```\n[x](none.md)\n```\n") == []


# ---------------------------------------------------------------- launch texts
def thread(*posts):
    return "# Thread\n" + "".join(f"\n## Post {i}\n\n{p}\n" for i, p in enumerate(posts, 1))


def test_thread():
    six = ["hello"] * 6
    assert launch.check_thread(thread(*six)) == []
    assert launch.check_thread(thread(*six[:5]))
    assert launch.check_thread(thread(*(["hello"] * 9)))
    assert launch.check_thread(thread(*six[:5], "x" * 280)) == []
    assert any("281" in p for p in launch.check_thread(thread(*six[:5], "x" * 281)))


def test_thread_label():
    six = ["hello"] * 5
    assert any("historical replay" in p for p in launch.check_thread(thread(*six, "cost $8.0k")))
    assert launch.check_thread(thread(*six, "historical replay: cost $8.0k")) == []


def script(words):
    return f"## 0:00–0:20 Intro\n\n> {' '.join(['word'] * words)}\n\n## 0:20–2:00 Rest\n\n> word\n"


def test_script_pace():
    assert launch.check_script(script(50)) == []
    assert any("words a minute" in p for p in launch.check_script(script(51)))
    assert launch.check_script("## 0:00–0:20 Intro\n\n> hi\n")       # does not run to 2:00


def test_spoken_words():
    assert launch.spoken_words("paid $101.2k now") == 8
    assert launch.spoken_words("653 closures") == 5


# ---------------------------------------------------------------- the committed documents
def test_committed_documents():
    assert run.check_all(paths.REPO) == []


@pytest.fixture
def docs(tmp_path):
    for f in run.FILES:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        if f not in run.POSTPONED:
            (tmp_path / f).write_text("no figures here")
    (tmp_path / run.MAP).write_text('{"entries": []}')
    return tmp_path


def test_postponed_launch_files_may_be_absent(docs):
    assert run.POSTPONED == (run.SCRIPT, run.THREAD)
    assert run.check_all(docs) == []


@pytest.mark.parametrize("f", [f for f in run.FILES if f not in run.POSTPONED])
def test_any_other_missing_document_fails(docs, f):
    (docs / f).unlink()
    assert run.check_all(docs) == [f"{f}: missing"]


def test_launch_files_are_checked_as_soon_as_they_exist(docs):
    (docs / run.THREAD).write_text(thread(*["hello"] * 5, "cost $8.0k [x](gone.md)"))
    p = run.check_all(docs)
    assert any("$8.0k has no map entry" in x for x in p)
    assert any("gone.md" in x for x in p)
    assert any("historical replay" in x for x in p)
    (docs / run.THREAD).write_text(thread(*["hello"] * 6))
    assert run.check_all(docs) == []
    (docs / run.SCRIPT).write_text("## 0:00–1:00 Intro\n\n> 653 closures\n")
    p = run.check_all(docs)
    assert any("script ends at 60 s" in x for x in p) and any("no map entry" in x for x in p)
