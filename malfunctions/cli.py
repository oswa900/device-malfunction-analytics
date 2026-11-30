"""Command-line interface. Run: python -m malfunctions --help

Exit codes: 0 = completed, 1 = error, 2 = the download is not complete.
"""

import argparse
import math
import sys
from pathlib import Path

import duckdb

from malfunctions import analysis, extract, report, web_export
from malfunctions.client import OpenFDAClient, RequestLimitReached
from malfunctions.config import (
    DATA_DIR, DEFAULT_MAX_REQUESTS, OUTPUT_DIR, PAGE_SIZE, WEB_FILE, AppError, load_api_key,
)


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def run_plan(args) -> int:
    """Ask for each month's total before downloading. Uses one request per month."""
    months = extract.list_months(args.start, args.end)
    client = OpenFDAClient(load_api_key(), args.max_requests)
    total = requests_needed = 0
    for month in months:
        count = client.first_page(extract.build_search(month), 1).total
        total += count
        requests_needed += max(1, math.ceil(count / PAGE_SIZE))
        print(f"{month}: {count:>10,} reports")
    print(f"Total:   {total:>10,} reports, about {requests_needed:,} requests to download")
    return 0


def run_download(args) -> int:
    months = extract.list_months(args.start, args.end)
    client = OpenFDAClient(load_api_key(), args.max_requests)

    def show_progress(state):
        if state.pages % 10 == 0 or state.next_url is None:
            print(f"{state.month}: {state.rows:,} of {state.expected_rows:,} reports")

    mismatches = 0
    try:
        for month in months:
            state = extract.download_month(client, args.data_dir, month,
                                           on_page=show_progress)
            print(f"{month}: {state.status} ({state.rows:,} reports) {state.detail}")
            mismatches += state.status != extract.COMPLETE
    except RequestLimitReached as error:
        print(error)
        return 2
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue.")
        return 2
    print(f"Requests used: {client.requests_made}")
    return 2 if mismatches else 0


def run_status(args) -> int:
    states = extract.load_states(args.data_dir)
    for state in states:
        print(f"{state.month}  {state.status:<12} {state.rows:>9,} of "
              f"{state.expected_rows:>9,}  {state.source}  {state.detail}")
    complete = [state for state in states if state.status == extract.COMPLETE]
    print(f"Complete months: {len(complete)} of {len(states)} | "
          f"Reports: {sum(state.rows for state in complete):,}")
    return 0


def run_analyze(args) -> int:
    months = analysis.select_months(args.data_dir)
    with analysis.open_data(args.data_dir, months) as conn:
        results = analysis.run_queries(conn)
    path = report.create_report(args.output_dir, months, results)
    print(f"Analyzed {results['overview'].first()['reports']:,} reports "
          f"({months[0].source}) from {len(months)} complete months")
    print(f"Report: {path}")
    return 0


def run_export_web(args) -> int:
    months = analysis.select_months(args.data_dir)
    with analysis.open_data(args.data_dir, months) as conn:
        results = analysis.run_queries(conn)
        web = analysis.run_queries(conn, "web.sql")
    dashboard = web_export.build_dashboard(months, web, results)
    size = web_export.write_dashboard(args.web_file, dashboard)
    print(f"Exported {dashboard['expected']['reports']:,} summarized reports "
          f"({months[0].source}, {size / 1_000_000:.2f} MB): {args.web_file}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="malfunctions", description="Analyze openFDA device malfunction reports."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    # Options shared by several commands
    data = argparse.ArgumentParser(add_help=False)
    data.add_argument("--data-dir", type=Path, default=DATA_DIR)
    period = argparse.ArgumentParser(add_help=False)
    period.add_argument("--start", required=True, help="first month, YYYY-MM")
    period.add_argument("--end", required=True, help="last month, YYYY-MM")
    period.add_argument("--max-requests", type=_positive_int, default=DEFAULT_MAX_REQUESTS,
                        help="request limit for this run (default: %(default)s)")

    plan = commands.add_parser("plan", parents=[period],
                               help="count the reports before downloading them")
    plan.set_defaults(function=run_plan)
    download = commands.add_parser("download", parents=[data, period],
                                   help="download reports or continue a download")
    download.set_defaults(function=run_download)
    status = commands.add_parser("status", parents=[data], help="show saved progress")
    status.set_defaults(function=run_status)
    analyze = commands.add_parser("analyze", parents=[data], help="create the report")
    analyze.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    analyze.set_defaults(function=run_analyze)
    export = commands.add_parser("export-web", parents=[data],
                                 help="create the data file for the web dashboard")
    export.add_argument("--web-file", type=Path, default=WEB_FILE)
    export.set_defaults(function=run_export_web)
    return parser


def main(arguments: list[str] | None = None) -> int:
    args = build_parser().parse_args(arguments)
    try:
        return args.function(args)
    except (AppError, OSError, duckdb.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
