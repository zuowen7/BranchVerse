"""Slice 0 probe: does this SQLite support FTS5 with the trigram tokenizer?

docs/reader-experience-v0.12.md §24 Slice 0 asks this before Search is designed, because the
answer decides whether Chinese search can use FTS5/trigram or needs the LIKE fallback. Run it
against the interpreter that serves the app, not against a different one:

    cd server && python scripts/probe_search_support.py

The queries are read from this file rather than typed on the command line: a Windows console hands
a script its arguments in the active code page, so the very Chinese strings this is testing would
arrive mangled and the probe would report a false failure.
"""

from __future__ import annotations

import sqlite3

CORPUS = "你在空荡的站台上等一列不知何时到站的车"
QUERIES = ("站台", "空荡", "不知何时")


def probe() -> int:
    connection = sqlite3.connect(":memory:")
    options = {row[0] for row in connection.execute("PRAGMA compile_options")}
    print(f"sqlite {sqlite3.sqlite_version}")
    print(f"ENABLE_FTS5: {'ENABLE_FTS5' in options}")

    if "ENABLE_FTS5" not in options:
        print("verdict: no FTS5 - Search must use the LIKE fallback")
        return 1

    try:
        connection.execute("CREATE VIRTUAL TABLE probe USING fts5(body, tokenize='trigram')")
    except sqlite3.OperationalError as exc:
        print(f"trigram tokenizer unavailable: {exc}")
        print("verdict: FTS5 without trigram cannot index Chinese - use the LIKE fallback")
        return 1

    connection.execute("INSERT INTO probe(body) VALUES (?)", (CORPUS,))
    hits = {}
    for query in QUERIES:
        count = connection.execute("SELECT count(*) FROM probe WHERE probe MATCH ?", (query,)).fetchone()[0]
        hits[query] = count
        print(f"trigram query has {count} hit(s)")

    if not all(count > 0 for count in hits.values()):
        print("verdict: FTS5 + trigram exists but does not match Chinese substrings - use LIKE")
        return 1

    print("verdict: FTS5 + trigram is available and matches Chinese substrings")
    return 0


if __name__ == "__main__":
    raise SystemExit(probe())
