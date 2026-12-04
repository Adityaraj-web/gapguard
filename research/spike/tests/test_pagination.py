import json
from pathlib import Path

import pytest

from spike.pagination import RepeatedCursor, PageCapExceeded, paginate

FX = Path(__file__).parent / "fixtures"


def fetcher(pages):
    order = [None] + [p["pageInfo"]["next"] for p in pages[:-1]]
    by_cursor = dict(zip(order, pages))
    seen = []

    def fetch(cursor):
        seen.append(cursor)
        p = by_cursor[cursor]
        return p["items"], p["pageInfo"].get("next")
    return fetch, seen


def test_stops_on_empty_next():
    pages = json.loads((FX / "pages_activities_3.json").read_text())
    fetch, seen = fetcher(pages)
    items = list(paginate(fetch))
    assert [i["user"] for i in items] == ["0xA", "0xB", "0xC", "0xA"]
    assert seen == [None, "c1", "c2"]
    assert len(set(seen)) == len(seen)


def test_empty_string_next_stops():
    calls = []

    def fetch(c):
        calls.append(c)
        return [1], ""
    assert list(paginate(fetch)) == [1]
    assert calls == [None]


def test_repeated_cursor_raises():
    pages = json.loads((FX / "pages_loop.json").read_text())
    chain = {None: pages[0], "c1": pages[1], "c2": pages[2]}

    def fetch(c):
        p = chain[c]
        return p["items"], p["pageInfo"]["next"]
    with pytest.raises(RepeatedCursor):
        list(paginate(fetch))


def test_page_cap():
    n = iter(range(100))

    def fetch(c):
        return [c], f"c{next(n)}"
    with pytest.raises(PageCapExceeded):
        list(paginate(fetch, max_pages=5))
