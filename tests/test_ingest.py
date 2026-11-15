"""Ingestion: every sheet/CSV becomes one table, names are normalised, nothing is lost."""

import pandas as pd

from pharmasql.ingest import to_snake


def test_to_snake():
    assert to_snake("Rx_Weekly") == "rx_weekly"
    assert to_snake("Week Ending Date") == "week_ending_date"
    assert to_snake("WeekEndingDate") == "week_ending_date"
    assert to_snake("PRSCRBR_ID") == "prscrbr_id"
    assert to_snake("Jul-2024") == "jul_2024"
    assert to_snake("2024 Q1") == "t_2024_q1"


def test_diabetes_tables_and_rows(diabetes):
    con, report = diabetes
    assert sorted(report.table_names()) == [
        "call_activity", "formulary_status", "hcp_master", "payer_plans", "product_master",
        "rx_weekly", "territory_alignment"]
    for t in report.tables:  # row counts in the DB match what was read
        assert con.execute(f'SELECT COUNT(*) FROM "{t.table}"').fetchone()[0] == t.rows
    assert report.tables[0].rows > 10_000


def test_original_column_names_are_kept(immunology):
    _, report = immunology
    rx = next(t for t in report.tables if t.table == "rx_monthly")
    assert rx.columns["trx_qty"] == "TRX_QTY"


def test_dates_and_datetimes_typed(diabetes, immunology):
    def dtype(con, table, col):
        return con.execute("SELECT data_type FROM information_schema.columns "
                           "WHERE table_name = ? AND column_name = ?", [table, col]).fetchone()[0]
    assert dtype(diabetes[0], "rx_weekly", "week_ending_date") == "DATE"
    assert dtype(immunology[0], "rx_monthly", "data_month") == "DATE"
    assert dtype(immunology[0], "formulary", "eff_to_dt") == "DATE"
    # CSV datetimes with a time part stay timestamps
    assert dtype(immunology[0], "veeva_calls_export", "call_datetime").startswith("TIMESTAMP")


def test_csv_loading(tmp_path):
    from pharmasql.ingest import connect, load_files
    p = tmp_path / "My Data.csv"
    pd.DataFrame({"Brand Name": ["A", "B"], "TRx": [1, 2]}).to_csv(p, index=False)
    con = connect()
    report = load_files([p], con)
    assert report.table_names() == ["my_data"]
    assert con.execute("SELECT SUM(trx) FROM my_data").fetchone()[0] == 3


def test_rx_integrity(diabetes):
    con, _ = diabetes
    assert con.execute("SELECT COUNT(*) FROM rx_weekly WHERE NOT (nbrx <= nrx AND nrx <= trx)").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM rx_weekly WHERE days_supply < 30 * trx").fetchone()[0] == 0


def test_formulary_history_is_well_formed(diabetes):
    con, _ = diabetes
    assert con.execute("SELECT COUNT(*) FROM formulary_status "
                       "WHERE effective_end_date < effective_start_date").fetchone()[0] == 0
    # exactly one current row (empty end date) per plan x product
    assert con.execute("SELECT MAX(n) FROM (SELECT COUNT(*) n FROM formulary_status "
                       "WHERE effective_end_date IS NULL GROUP BY plan_id, product_id)").fetchone()[0] == 1
