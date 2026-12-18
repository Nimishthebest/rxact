"""Database-level guardrails: the backstop under every query, whoever wrote it.

Layers of protection for SQL that runs against the user's data:
  1. prompt rules          the model is told to write one read-only SELECT        (weak: a request)
  2. check_read_only()     sqlglot: exactly one statement, and it is a query      (evals/compare.py)
  3. run_query()           time limit + row cap                                   (evals/compare.py)
  4. harden_connection()   THIS FILE: DuckDB itself refuses anything outside the loaded tables

Layer 4 exists because a pure SELECT can still reach outside the database in DuckDB:
  SELECT * FROM read_csv('C:/Users/.../secrets.csv')     reads any file
  SELECT * FROM 'https://...'                            fetches from the web
Layer 2 cannot see that (it is a valid SELECT). After hardening, DuckDB refuses file and network
access, extension installs, ATTACH and COPY, and the setting is LOCKED so SQL cannot turn it back on.

Call it AFTER the data is loaded (loading files needs file access), before any LLM-written SQL runs.
Cursors from the same connection inherit the lock.
"""

from __future__ import annotations

import duckdb

HARDENING = [
    "SET enable_external_access = false",       # no files, URLs, ATTACH, COPY, extension installs
    "SET autoinstall_known_extensions = false",
    "SET autoload_known_extensions = false",
    "SET lock_configuration = true",            # must be last: nothing above can be undone from SQL
]


def is_hardened(con: duckdb.DuckDBPyConnection) -> bool:
    locked, external = con.execute(
        "SELECT current_setting('lock_configuration'), current_setting('enable_external_access')").fetchone()
    return bool(locked) and not bool(external)


def harden_connection(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """Lock the connection down for untrusted SQL. Safe to call more than once."""
    if not is_hardened(con):
        for statement in HARDENING:
            con.execute(statement)
    return con
