"""Generic cursor pagination."""
from __future__ import annotations

from typing import Any, Callable, Iterator


class RepeatedCursor(RuntimeError):
    pass


class PageCapExceeded(RuntimeError):
    pass


def paginate(fetch: Callable[[Any], tuple[list, Any]], start_cursor: Any = None,
             max_pages: int = 10_000, seen: set | None = None) -> Iterator[Any]:
    """Yield items page by page. Stops when the next cursor is empty; raises on a repeated cursor."""
    cursor = start_cursor
    seen = set() if seen is None else seen
    if cursor is not None:
        seen.add(cursor)
    pages = 0
    while True:
        if pages >= max_pages:
            raise PageCapExceeded(f"more than {max_pages} pages")
        items, nxt = fetch(cursor)
        pages += 1
        yield from items
        if not nxt:
            return
        if nxt in seen:
            raise RepeatedCursor(f"cursor repeated after {pages} pages")
        seen.add(nxt)
        cursor = nxt
