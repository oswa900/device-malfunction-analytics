"""Create the small JSON file used by the web dashboard.

It only contains summaries. Names are saved once, and the other rows use their
position in the list. This keeps the file much smaller.
"""

import json
import os
from pathlib import Path

from malfunctions.analysis import Result
from malfunctions.config import AppError
from malfunctions.extract import MonthState, month_limits

SCHEMA_VERSION = 1


def build_dashboard(
    months: list[MonthState], web: dict[str, Result], analysis: dict[str, Result]
) -> dict:
    """Combine the query results into one dictionary."""
    month_names = [state.month for state in months]
    specialties = sorted({row[1] for row in web["report_counts"].rows})
    products = web["product_names"].rows
    problems = sorted({row[2] for row in web["problem_counts"].rows})

    # Name -> position in its list
    month_id = {name: position for position, name in enumerate(month_names)}
    specialty_id = {name: position for position, name in enumerate(specialties)}
    product_id = {row[0]: position for position, row in enumerate(products)}
    problem_id = {name: position for position, name in enumerate(problems)}

    def encode(rows, last_id):
        return [
            [month_id[month], specialty_id[specialty], last_id[item], count]
            for month, specialty, item, count in rows
        ]

    dashboard = {
        "schemaVersion": SCHEMA_VERSION,
        "source": months[0].source,
        "dataVersions": sorted({state.last_updated for state in months}),
        "months": [
            {"id": name, "days": month_limits(name)[1].day} for name in month_names
        ],
        "specialties": specialties,
        "products": [{"code": code, "name": name} for code, name in products],
        "problems": problems,
        # [month, specialty, reports, and the data quality counts]
        "reportCounts": [
            [month_id[row[0]], specialty_id[row[1]], *row[2:]]
            for row in web["report_counts"].rows
        ],
        # [month, specialty, product or problem, reports]
        "productCounts": encode(web["product_counts"].rows, product_id),
        "problemCounts": encode(web["problem_counts"].rows, problem_id),
        # [month, specialty (-1 = all), reports with valid dates, median, p90]
        "delays": [
            [month_id[month], -1 if specialty is None else specialty_id[specialty],
             covered, round(median, 1), round(p90, 1)]
            for month, specialty, covered, median, p90 in web["delays"].rows
        ],
        # SQL results that the website tests compare with their own results
        "expected": {
            "reports": analysis["overview"].first()["reports"],
            "topProblems": [list(row[:2]) for row in analysis["top_problems"].rows[:10]],
            "topProducts": [
                [row[0], row[2]] for row in analysis["top_products"].rows
                if row[0] != "(no code)"
            ][:10],
            "increases": [
                {"month": row[0], "code": row[1], "reports": row[3],
                 "timesUsual": round(row[6], 6)}
                for row in analysis["product_increases"].rows
            ],
        },
    }
    if sum(row[2] for row in dashboard["reportCounts"]) != dashboard["expected"]["reports"]:
        raise AppError("The web summary does not match the total number of reports")
    return dashboard


def write_dashboard(path: Path, dashboard: dict) -> int:
    """Write the complete file or keep the old one. Return its size in bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    # allow_nan=False prevents values that are not valid JSON.
    text = json.dumps(
        dashboard, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path.stat().st_size
