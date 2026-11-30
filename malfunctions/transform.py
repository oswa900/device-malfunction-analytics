"""Keep only the fields needed for the analysis and write them to Parquet.

Contact details, manufacturers, patients, and free text are never saved.
"""

import os
from datetime import date, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from malfunctions.config import AppError

# One row per report
REPORT_SCHEMA = pa.schema([
    ("report_key", pa.string()),
    ("date_received", pa.date32()),
    ("date_of_event", pa.date32()),  # empty if missing or invalid
    ("event_date_invalid", pa.bool_()),  # True only if it has an invalid value
    ("product_code", pa.string()),
    ("product_name", pa.string()),
    ("specialty", pa.string()),
    ("device_class", pa.string()),
    ("report_source", pa.string()),
    ("device_count", pa.int32()),
    ("problem_count", pa.int32()),  # different problems
    ("repeated_problem_count", pa.int32()),  # extra copies that were removed
])

# One row for each different problem in a report
PROBLEM_SCHEMA = pa.schema([
    ("report_key", pa.string()),
    ("problem", pa.string()),
])


def clean_text(value) -> str | None:
    """Remove extra spaces. Return None if the value is empty or is not text."""
    if not isinstance(value, str):
        return None
    return " ".join(value.split()) or None


def parse_date(value) -> date | None:
    """Convert YYYYMMDD text, the format used by these openFDA fields."""
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        return None
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError:
        return None


def transform_record(record: dict, first_day: date, last_day: date):
    """Return one report row and its problem rows.

    An error here stops the month. Skipping a record would make the totals
    incomplete without anyone noticing.
    """
    if not isinstance(record, dict):
        raise AppError("A report has an unexpected format")
    report_key = clean_text(record.get("mdr_report_key"))
    received = parse_date(record.get("date_received"))
    if report_key is None or received is None:
        raise AppError("A report has no key or no valid date_received")
    if record.get("event_type") != "Malfunction" or not first_day <= received <= last_day:
        raise AppError(f"Report {report_key} does not match the search")

    devices = record.get("device") or []
    problems = record.get("product_problems") or []
    if not isinstance(devices, list) or not isinstance(problems, list):
        raise AppError(f"Report {report_key} has an unexpected format")
    # Use the first device to classify the report. device_count shows how many
    # reports have more than one device.
    device = devices[0] if devices and isinstance(devices[0], dict) else {}
    details = device.get("openfda")
    details = details if isinstance(details, dict) else {}

    # The API can repeat a problem in the same report. Keep each one once.
    cleaned = [text for text in map(clean_text, problems) if text]
    unique = list(dict.fromkeys(cleaned))

    event_value = record.get("date_of_event")
    event_date = parse_date(event_value)
    product_code = clean_text(device.get("device_report_product_code"))
    report = {
        "report_key": report_key,
        "date_received": received,
        "date_of_event": event_date,
        "event_date_invalid": event_date is None and event_value not in (None, ""),
        "product_code": product_code.upper() if product_code else None,
        "product_name": clean_text(details.get("device_name")),
        "specialty": clean_text(details.get("medical_specialty_description")),
        "device_class": clean_text(details.get("device_class")),
        "report_source": clean_text(record.get("report_source_code")),
        "device_count": len(devices),
        "problem_count": len(unique),
        "repeated_problem_count": len(cleaned) - len(unique),
    }
    return report, [{"report_key": report_key, "problem": text} for text in unique]


def transform_page(records: list[dict], first_day: date, last_day: date):
    """Convert one API page to two Arrow tables: reports and problems."""
    reports, problems = [], []
    for record in records:
        report, report_problems = transform_record(record, first_day, last_day)
        reports.append(report)
        problems.extend(report_problems)
    return (
        pa.Table.from_pylist(reports, schema=REPORT_SCHEMA),
        pa.Table.from_pylist(problems, schema=PROBLEM_SCHEMA),
    )


def write_parquet(table: pa.Table, path: Path) -> None:
    """Write a complete file or none, even if the program stops halfway."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        pq.write_table(table, temporary, compression="zstd")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
