"""Create synthetic reports to test large volumes without using the API.

Run from the project root:
    python -m scripts.create_synthetic_data --rows 1000000
    python -m malfunctions analyze --data-dir data/synthetic

It uses the same steps as a real download (clean, save, and verify), but makes
no internet requests. The data is marked as "synthetic", and its results are
not openFDA results.
"""

import argparse
import random
import time
from datetime import timedelta
from pathlib import Path

from malfunctions.client import Page
from malfunctions.config import API_URL, DATA_DIR, PAGE_SIZE, AppError
from malfunctions.extract import COMPLETE, download_month, list_months, month_limits

PRODUCT_COUNT = 200
PROBLEMS = [f"Synthetic problem {number:02d}" for number in range(1, 41)]
# Known change: the last month has many more reports about this product.
CHANGED_PRODUCT = 20
EXTRA_REPORTS = 0.05  # probability of choosing this product again


class SyntheticClient:
    """Create pages of reports using the same methods as OpenFDAClient."""

    def __init__(self, month: str, rows: int, changed: bool, seed: int) -> None:
        self.month, self.rows, self.changed = month, rows, changed
        self.first_day, self.last_day = month_limits(month)
        self.rng = random.Random(f"{seed}-{month}")
        # The first products and problems are more common, as in a Pareto chart.
        self.product_weights = [1 / n for n in range(1, PRODUCT_COUNT + 1)]
        self.problem_weights = [1 / n for n in range(1, len(PROBLEMS) + 1)]
        self.position = 0

    def first_page(self, search: str, limit: int) -> Page:
        return self._page(limit)

    def next_page(self, url: str) -> Page:
        return self._page(PAGE_SIZE)

    def _page(self, limit: int) -> Page:
        end = min(self.position + limit, self.rows)
        records = [self._record(number) for number in range(self.position, end)]
        self.position = end
        next_url = f"{API_URL}?search_after={end}" if end < self.rows else None
        return Page(records, self.rows, "synthetic", next_url)

    def _record(self, number: int) -> dict:
        rng = self.rng
        days = (self.last_day - self.first_day).days + 1
        received = self.first_day + timedelta(days=number * days // self.rows)
        event = received - timedelta(days=int(rng.expovariate(1 / 40)))
        product = rng.choices(range(1, PRODUCT_COUNT + 1), self.product_weights)[0]
        if self.changed and rng.random() < EXTRA_REPORTS:
            product = CHANGED_PRODUCT
        problems = rng.choices(PROBLEMS, self.problem_weights, k=rng.choice([1, 1, 2, 3]))
        if rng.random() < 0.1:
            problems = problems * 2  # the API can also repeat problems
        return {
            "mdr_report_key": f"SYN-{self.month}-{number}",
            "event_type": "Malfunction",
            "date_received": f"{received:%Y%m%d}",
            "date_of_event": "" if rng.random() < 0.2 else f"{event:%Y%m%d}",
            "report_source_code": "Synthetic report",
            "product_problems": problems,
            "device": [{
                "device_report_product_code": f"S{product:03d}",
                "openfda": {
                    "device_name": f"Synthetic product {product:03d}",
                    "device_class": str(product % 3 + 1),
                    "medical_specialty_description": f"Specialty {product % 8 + 1}",
                },
            }],
        }


def split_rows(rows: int, month_count: int, seed: int) -> list[int]:
    """Give each month a different number of rows. The total does not change."""
    rng = random.Random(seed)
    weights = [rng.randint(85, 115) for _ in range(month_count)]
    # Give each month one row, then divide the rest using the weights.
    remaining = rows - month_count
    sizes = [1 + remaining * weight // sum(weights) for weight in weights]
    sizes[-1] += rows - sum(sizes)  # rows left over after rounding down
    return sizes


def create(data_dir: Path, rows: int, start: str, end: str, seed: int = 2026) -> int:
    """Create the reports for every month. Return the number of reports saved."""
    months = list_months(start, end)
    if rows < len(months):
        raise AppError("Use at least one row for each month")
    if data_dir.exists() and any(data_dir.iterdir()):
        raise AppError(f"The folder is not empty: {data_dir}. Use a new folder.")
    saved = 0
    for month, month_rows in zip(months, split_rows(rows, len(months), seed)):
        client = SyntheticClient(month, month_rows, month == months[-1], seed)
        state = download_month(client, data_dir, month, source="synthetic")
        if state.status != COMPLETE:
            raise AppError(f"{month}: {state.detail}")
        saved += state.rows
        print(f"{month}: {state.rows:,} reports")
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="Create synthetic malfunction reports.")
    parser.add_argument("--rows", type=int, default=100_000)
    parser.add_argument("--start", default="2024-01")
    parser.add_argument("--end", default="2024-12")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR / "synthetic")
    args = parser.parse_args()
    started = time.perf_counter()
    try:
        saved = create(args.data_dir, args.rows, args.start, args.end)
    except (AppError, OSError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Saved {saved:,} synthetic reports in {time.perf_counter() - started:.1f} seconds")


if __name__ == "__main__":
    main()
