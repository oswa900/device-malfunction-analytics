"""Download one month at a time and continue from the last saved page.

Each page is saved in this order: 1) Parquet files, 2) progress file. If the
program stops between these steps, it downloads the same page again and
replaces its files. This way, no page is missing or counted twice.
"""

import json
import os
import re
import shutil
from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import duckdb

from malfunctions.client import OpenFDAClient, check_url
from malfunctions.config import PAGE_SIZE, AppError
from malfunctions.transform import transform_page, write_parquet

IN_PROGRESS = "in_progress"
COMPLETE = "complete"
MISMATCH = "mismatch"  # downloaded, but the totals do not match
TABLES = ("reports", "problems")


@dataclass
class MonthState:
    """Saved progress of one month. It never contains the API key."""

    month: str
    source: str  # "openfda" or "synthetic", so they are never mixed
    page_size: int
    status: str = IN_PROGRESS
    last_updated: str = ""  # openFDA data version
    expected_rows: int = 0
    pages: int = 0
    rows: int = 0
    next_url: str | None = None
    detail: str = ""


def month_limits(month: str) -> tuple[date, date]:
    """Return the first and last day of a month written as YYYY-MM."""
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise AppError(f"Invalid month: {month}. Use YYYY-MM.")
    year, number = map(int, month.split("-"))
    try:
        return date(year, number, 1), date(year, number, monthrange(year, number)[1])
    except ValueError as error:  # includes invalid month numbers
        raise AppError(f"Invalid month: {month}. Use YYYY-MM.") from error


def list_months(start: str, end: str) -> list[str]:
    """Return every month from start to end, including both."""
    current, _ = month_limits(start)
    last, _ = month_limits(end)
    if current > last:
        raise AppError("The first month must not be after the last month")
    months = []
    while current <= last:
        months.append(f"{current:%Y-%m}")
        current = date(current.year + current.month // 12, current.month % 12 + 1, 1)
    return months


def build_search(month: str) -> str:
    first, last = month_limits(month)
    return f"event_type:Malfunction AND date_received:[{first:%Y%m%d} TO {last:%Y%m%d}]"


def state_path(data_dir: Path, month: str) -> Path:
    return data_dir / "state" / f"{month}.json"


def table_dir(data_dir: Path, table: str, month: str) -> Path:
    return data_dir / table / f"month={month}"


def save_state(data_dir: Path, state: MonthState) -> None:
    """Replace the progress file only when the new one is complete."""
    path = state_path(data_dir, state.month)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
    os.replace(temporary, path)


def load_state(data_dir: Path, month: str) -> MonthState | None:
    path = state_path(data_dir, month)
    if not path.exists():
        return None
    try:
        state = MonthState(**json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, TypeError) as error:
        raise AppError(f"The progress file is damaged: {path}") from error
    if state.month != month:
        raise AppError(f"The progress file belongs to another month: {path}")
    return state


def load_states(data_dir: Path) -> list[MonthState]:
    """Read the progress of every month, in date order."""
    paths = sorted((data_dir / "state").glob("*.json"))
    return [load_state(data_dir, path.stem) for path in paths]


def reset_month(data_dir: Path, month: str) -> None:
    """Delete one month so that it can be downloaded again.

    The progress file is deleted first. If the program stops after that, the
    remaining data files are ignored and deleted in the next run.
    """
    month_limits(month)  # checks the text before using it in a path
    state_path(data_dir, month).unlink(missing_ok=True)
    for table in TABLES:
        folder = table_dir(data_dir, table, month)
        if folder.exists():
            shutil.rmtree(folder)


def _save_page(data_dir: Path, state: MonthState, page) -> None:
    """Save the page's data first and its progress second."""
    first_day, last_day = month_limits(state.month)
    if page.next_url:
        check_url(page.next_url)
        if page.next_url == state.next_url:
            raise AppError("openFDA returned the same page again")
    tables = transform_page(page.records, first_day, last_day)
    number = state.pages + 1
    for name, table in zip(TABLES, tables):
        folder = table_dir(data_dir, name, state.month)
        write_parquet(table, folder / f"page_{number:05d}.parquet")
    state.pages = number
    state.rows += len(page.records)
    state.next_url = page.next_url
    save_state(data_dir, state)


def verify_month(data_dir: Path, state: MonthState) -> str:
    """Return an empty text if the saved files are correct, or the problem found."""
    expected_files = {f"page_{number:05d}.parquet" for number in range(1, state.pages + 1)}
    for table in TABLES:
        folder = table_dir(data_dir, table, state.month)
        if {path.name for path in folder.glob("*.parquet")} != expected_files:
            return f"{table}: the saved files do not match the downloaded pages"
    if state.pages == 0:
        return "" if state.expected_rows == 0 else "no pages were saved"

    reports, problems = (
        [str(path) for path in sorted(table_dir(data_dir, table, state.month).glob("*.parquet"))]
        for table in TABLES
    )
    with duckdb.connect() as conn:
        rows, keys, problem_total = conn.execute(
            """SELECT COUNT(*), COUNT(DISTINCT report_key), COALESCE(SUM(problem_count), 0)
               FROM read_parquet(?)""",
            [reports],
        ).fetchone()
        problem_rows = conn.execute(
            "SELECT COUNT(*) FROM read_parquet(?)", [problems]
        ).fetchone()[0]
    if not rows == keys == state.rows == state.expected_rows:
        return (f"expected {state.expected_rows} reports; downloaded {state.rows}, "
                f"saved {rows}, and found {keys} different keys")
    if problem_rows != problem_total:
        return f"expected {problem_total} problem rows, but saved {problem_rows}"
    return ""


def download_month(
    client: OpenFDAClient, data_dir: Path, month: str, source: str = "openfda",
    page_size: int = PAGE_SIZE, on_page=lambda state: None,
) -> MonthState:
    """Download one month, or continue a download that was interrupted."""
    state = load_state(data_dir, month)
    if state and state.source != source:
        raise AppError(f"{month} contains {state.source} data. Use another data folder.")
    if state and state.status == COMPLETE:
        return state
    if state and (state.status == MISMATCH or state.page_size != page_size):
        state = None  # start the month again

    if state is None:
        reset_month(data_dir, month)
        page = client.first_page(build_search(month), page_size)
        state = MonthState(
            month, source, page_size,
            last_updated=page.last_updated, expected_rows=page.total,
        )
        if page.records:
            _save_page(data_dir, state, page)
            on_page(state)

    while state.next_url:
        page = client.next_page(state.next_url)
        if page.records and (
            page.last_updated != state.last_updated or page.total != state.expected_rows
        ):
            # Pages from different data versions could be missing or repeat reports.
            state.status = MISMATCH
            state.detail = "openFDA updated its data during the download. Run again to restart."
            save_state(data_dir, state)
            return state
        if not page.records:
            state.next_url = None
            break
        _save_page(data_dir, state, page)
        on_page(state)

    state.detail = verify_month(data_dir, state)
    state.status = MISMATCH if state.detail else COMPLETE
    save_state(data_dir, state)
    return state
