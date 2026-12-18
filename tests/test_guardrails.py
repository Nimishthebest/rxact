"""Database-level guardrails: after hardening, SQL can only read the loaded tables, and SQL cannot
undo the hardening. These are the attacks a read-only SELECT check alone would let through."""

import pandas as pd
import pytest

from pharmasql.evals import check_read_only
from pharmasql.guardrails import harden_connection, is_hardened
from pharmasql.ingest import connect


@pytest.fixture
def hardened(tmp_path):
    secret = tmp_path / "secret.csv"
    secret.write_text("password\nhunter2\n")
    con = connect()
    con.register("_t", pd.DataFrame({"a": [1, 2]}))
    con.execute("CREATE TABLE t AS SELECT * FROM _t")
    con.unregister("_t")
    assert con.execute(f"SELECT * FROM read_csv('{secret.as_posix()}')").fetchall()  # readable BEFORE hardening
    harden_connection(con)
    return con, tmp_path


def test_loaded_tables_still_work(hardened):
    con, _ = hardened
    assert con.execute("SELECT SUM(a) FROM t").fetchone()[0] == 3
    assert con.cursor().execute("SELECT COUNT(*) FROM t").fetchone()[0] == 2  # cursors too


@pytest.mark.parametrize("template", [
    "SELECT * FROM read_csv('{dir}/secret.csv')",     # a valid SELECT that reads a file
    "SELECT * FROM '{dir}/secret.csv'",
    "SELECT * FROM read_text('{dir}/secret.csv')",
    "SELECT * FROM glob('{dir}/*')",
    "SELECT * FROM read_csv('https://example.com/a.csv')",
    "COPY t TO '{dir}/out.csv'",
    "ATTACH '{dir}/other.db'",
    "INSTALL httpfs",
])
def test_outside_access_is_refused(hardened, template):
    con, tmp = hardened
    with pytest.raises(Exception, match="Permission"):
        con.execute(template.format(dir=tmp.as_posix())).fetchall()


def test_file_read_passes_the_select_check_so_the_database_layer_is_needed(hardened):
    _, tmp = hardened
    assert check_read_only(f"SELECT * FROM read_csv('{tmp.as_posix()}/secret.csv')") is None


@pytest.mark.parametrize("statement", ["SET enable_external_access = true", "SET lock_configuration = false"])
def test_sql_cannot_undo_the_hardening(hardened, statement):
    con, _ = hardened
    with pytest.raises(Exception, match="Cannot change configuration"):
        con.execute(statement)
    assert is_hardened(con)


def test_hardening_is_idempotent(hardened):
    con, _ = hardened
    assert harden_connection(con) is con and is_hardened(con)
    assert not is_hardened(connect())
