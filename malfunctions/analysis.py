"""Run the SQL analysis on complete months with DuckDB.

DuckDB reads only the necessary Parquet columns. It does not need a server or to
load all the data into Python.
"""

import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import duckdb

from malfunctions.config import SQL_DIR, AppError
from malfunctions.extract import (
    COMPLETE, MonthState, load_states, month_limits, table_dir, verify_month,
)

NAME_MARKER = re.compile(r"^-- name: (\w+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Result:
    columns: list[str]
    rows: list[tuple]

    def first(self) -> dict:
        """Return the first row as a dictionary."""
        return dict(zip(self.columns, self.rows[0]))


def load_queries(file_name: str = "analysis.sql") -> dict[str, str]:
    """Split a SQL file using its "-- name:" comments."""
    text = (SQL_DIR / file_name).read_text(encoding="utf-8")
    parts = NAME_MARKER.split(text)  # [introduction, name, query, name, query, ...]
    return dict(zip(parts[1::2], parts[2::2]))


def select_months(data_dir: Path) -> list[MonthState]:
    """Return the complete months after checking their files again."""
    complete = [state for state in load_states(data_dir) if state.status == COMPLETE]
    if sum(state.rows for state in complete) == 0:
        raise AppError("There are no complete months with reports. Download data first.")
    if len({state.source for state in complete}) > 1:
        raise AppError("Real and synthetic data are mixed. Use different folders.")
    for state in complete:
        problem = verify_month(data_dir, state)
        if problem:
            raise AppError(f"{state.month} failed its check: {problem}")
    return complete


@contextmanager
def open_data(data_dir: Path, months: list[MonthState]):
    """Open DuckDB with the reports and problems views and the months table."""
    with duckdb.connect() as conn:
        for table in ("reports", "problems"):
            # List each file, so incomplete months can never be included.
            files = [
                path.as_posix()
                for state in months
                for path in sorted(table_dir(data_dir, table, state.month).glob("*.parquet"))
            ]
            conn.read_parquet(files).create_view(table)
        conn.execute("CREATE TABLE months (month_start DATE)")
        conn.executemany(
            "INSERT INTO months VALUES (?)",
            [[month_limits(state.month)[0]] for state in months],
        )
        yield conn


def run_queries(conn, file_name: str = "analysis.sql") -> dict[str, Result]:
    """Run every query in a file and return its result by name."""
    results = {}
    for name, sql in load_queries(file_name).items():
        cursor = conn.execute(sql)
        columns = [column[0] for column in cursor.description]
        results[name] = Result(columns, cursor.fetchall())
    return results
