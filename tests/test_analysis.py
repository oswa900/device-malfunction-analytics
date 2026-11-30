"""Compare the analysis with hand-calculated results and check its files."""

import csv
import json

import pytest
from fake_api import FakeSession, make_record

from malfunctions import analysis, cli, extract, report, web_export
from malfunctions.client import OpenFDAClient
from malfunctions.config import AppError
from scripts.create_synthetic_data import create


def save_months(folder, records, months, source="openfda"):
    client = OpenFDAClient("key", 1000, FakeSession(records), lambda s: None, lambda: 0.0)
    for month in months:
        state = extract.download_month(client, folder, month, source, page_size=50)
        assert state.status == "complete", state.detail


def analyze(folder):
    months = analysis.select_months(folder)
    with analysis.open_data(folder, months) as conn:
        return (months, analysis.run_queries(conn),
                analysis.run_queries(conn, "web.sql"))


def product(code, name="Pump", specialty="Surgery"):
    return [{"device_report_product_code": code, "openfda": {
        "device_name": name, "medical_specialty_description": specialty}}]


@pytest.fixture
def small(tmp_path):
    """Four reports: three in January (31 days) and one in February (29 days)."""
    records = [
        make_record(1, "20240110", product_problems=["Leak", "Leak", "Break"],
                    date_of_event="20240108", device=product("AAA")),
        make_record(2, "20240111", product_problems=["Leak"],
                    date_of_event="20240101", device=product("AAA")),
        make_record(3, "20240112", product_problems=[], date_of_event="20240120",
                    device=product("BBB", "Bed", None) * 2),
        make_record(4, "20240201", product_problems=["Break"], date_of_event="bad",
                    device=[]),
    ]
    save_months(tmp_path, records, ["2024-01", "2024-02"])
    return tmp_path


def test_results_match_hand_calculations(small):
    _, results, _ = analyze(small)
    overview = results["overview"].first()
    assert (overview["reports"], overview["product_types"]) == (4, 2)

    trend = results["monthly_trend"].rows
    assert [row[:2] for row in trend] == [("2024-01", 3), ("2024-02", 1)]
    assert [row[2] for row in trend] == pytest.approx([3 / 31, 1 / 29])

    # Report 1 repeats "Leak", but it counts once. Each problem is in 2 of 4 reports.
    assert results["top_problems"].rows == [("Break", 2, 50.0), ("Leak", 2, 50.0)]

    products = results["top_products"].rows
    assert [(row[0], row[2]) for row in products] == [
        ("AAA", 2), ("(no code)", 1), ("BBB", 1),
    ]
    assert [row[4] for row in products] == [50, 75, 100]


def test_delays_and_data_quality_match_hand_calculations(small):
    _, results, _ = analyze(small)
    january, february = results["reporting_delay"].rows
    # Valid delays are 2 and 10 days. The third event is after its report.
    assert january[1:] == pytest.approx((3, 200 / 3, 6, 9.2))
    assert february[1:] == (1, 0, None, None)
    assert results["data_quality"].first() == {
        "reports": 4, "no_product_code": 1, "no_problem": 1, "no_event_date": 0,
        "invalid_event_date": 1, "event_after_report": 1, "several_devices": 1,
        "repeated_problems": 1, "repeated_values_removed": 1,
    }
    # After the JOIN, report 1 counts twice and report 3 disappears.
    assert results["join_warning"].rows == [(4, 4)]


def make_product_months(counts, code="AAA"):
    """Create the number of reports given for each month."""
    return [
        make_record(f"{code}-{month}-{n}", f"{month.replace('-', '')}{n % 28 + 1:02d}",
                    device=product(code))
        for month, count in counts.items() for n in range(count)
    ]


@pytest.mark.parametrize("april, found", [(119, False), (120, True), (240, True)])
def test_increase_must_be_at_least_double_the_usual(tmp_path, april, found):
    # 2 reports per day in January, February, and March. April has 30 days.
    counts = {"2024-01": 62, "2024-02": 58, "2024-03": 62, "2024-04": april}
    save_months(tmp_path, make_product_months(counts), list(counts))
    rows = analyze(tmp_path)[1]["product_increases"].rows
    assert bool(rows) is found
    if found:
        assert rows[0][0] == "2024-04"
        assert rows[0][6] == pytest.approx(april / 60)


@pytest.mark.parametrize("counts, months", [
    # A month is missing, so there are not 3 consecutive months before May.
    ({"2024-01": 62, "2024-03": 62, "2024-04": 60, "2024-05": 400},
     ["2024-01", "2024-03", "2024-04", "2024-05"]),
    # Fewer than 100 reports in the 3 previous months.
    ({"2024-01": 30, "2024-02": 30, "2024-03": 30, "2024-04": 400}, None),
    # The usual value (median) is zero because two months have no reports.
    ({"2024-01": 150, "2024-02": 0, "2024-03": 0, "2024-04": 400}, None),
])
def test_unreliable_increases_are_not_reported(tmp_path, counts, months):
    save_months(tmp_path, make_product_months(counts), months or list(counts))
    assert analyze(tmp_path)[1]["product_increases"].rows == []


def test_month_without_reports_is_included_in_the_trend(tmp_path):
    records = make_product_months({"2024-01": 3, "2024-03": 2})
    save_months(tmp_path, records, ["2024-01", "2024-02", "2024-03"])
    assert [row[1] for row in analyze(tmp_path)[1]["monthly_trend"].rows] == [3, 0, 2]


def test_incomplete_or_changed_months_are_not_analyzed(small):
    state = extract.load_state(small, "2024-02")
    state.status = extract.IN_PROGRESS
    extract.save_state(small, state)
    months, results, _ = analyze(small)
    assert [m.month for m in months] == ["2024-01"]
    assert results["overview"].first()["reports"] == 3

    (extract.table_dir(small, "reports", "2024-01") / "page_00001.parquet").unlink()
    with pytest.raises(AppError, match="failed its check"):
        analysis.select_months(small)


def test_no_data_or_mixed_sources_have_clear_errors(tmp_path):
    with pytest.raises(AppError, match="no complete months"):
        analysis.select_months(tmp_path)
    records = make_product_months({"2024-01": 1, "2024-02": 1})
    save_months(tmp_path, records, ["2024-01"])
    save_months(tmp_path, records, ["2024-02"], source="synthetic")
    with pytest.raises(AppError, match="mixed"):
        analysis.select_months(tmp_path)


# Files ------------------------------------------------------------------------------

def test_report_creates_files_and_treats_api_text_as_text(tmp_path):
    record = make_record(1, device=product("=1+1", "<img src=x> | [link](http://x)"),
                         product_problems=["=HYPERLINK(1)", "$x$ <b>"])
    save_months(tmp_path / "data", [record], ["2024-01"])
    months, results, _ = analyze(tmp_path / "data")
    path = report.create_report(tmp_path / "output", months, results)

    text = path.read_text(encoding="utf-8")
    assert "<img" not in text and "[link]" not in text.replace("\\[link\\]", "")
    with open(path.parent / "top_problems.csv", encoding="utf-8-sig") as file:
        problems = [row["problem"] for row in csv.DictReader(file)]
    assert "'=HYPERLINK(1)" in problems
    for name in ("monthly_trend", "top_problems", "top_products"):
        assert (path.parent / f"{name}.png").read_bytes().startswith(b"\x89PNG")


def test_web_summary_can_be_added_up(small, tmp_path):
    months, results, web = analyze(small)
    data = web_export.build_dashboard(months, web, results)

    assert data["source"] == "openfda"
    assert [(m["id"], m["days"]) for m in data["months"]] == [("2024-01", 31), ("2024-02", 29)]
    assert sum(row[2] for row in data["reportCounts"]) == 4
    assert sum(row[3] for row in data["productCounts"]) == 3  # one has no code
    assert sum(row[3] for row in data["problemCounts"]) == 4
    quality = results["data_quality"].first()
    names = list(quality)[1:8]
    assert [sum(row[3 + i] for row in data["reportCounts"]) for i in range(7)] == [
        quality[name] for name in names
    ]
    # The median for all specialties must come from the reports, not from an average.
    assert [0, -1, 2, 6.0, 9.2] in data["delays"]

    path = tmp_path / "web" / "dashboard.json"
    assert web_export.write_dashboard(path, data) == path.stat().st_size
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == data
    assert "report_key" not in path.read_text(encoding="utf-8")


def test_commands_work_with_synthetic_data(tmp_path, capsys):
    data, output = tmp_path / "data", tmp_path / "output"
    web = tmp_path / "dashboard.json"
    assert create(data, 40_000, "2024-01", "2024-06") == 40_000
    with pytest.raises(AppError, match="not empty"):
        create(data, 100, "2024-01", "2024-06")

    assert cli.main(["status", "--data-dir", str(data)]) == 0
    assert cli.main(["analyze", "--data-dir", str(data), "--output-dir", str(output)]) == 0
    assert cli.main(["export-web", "--data-dir", str(data), "--web-file", str(web)]) == 0
    assert "Reports: 40,000" in capsys.readouterr().out
    assert "DATOS SINTÉTICOS" in (output / "synthetic" / "report.md").read_text(
        encoding="utf-8"
    )
    exported = json.loads(web.read_text(encoding="utf-8"))
    assert exported["source"] == "synthetic"
    assert [row["code"] for row in exported["expected"]["increases"]] == ["S020"]


def test_commands_without_data_or_key_return_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("malfunctions.config.load_dotenv", lambda path: None)
    monkeypatch.delenv("OPENFDA_API_KEY", raising=False)
    period = ["--start", "2024-01", "--end", "2024-01"]
    assert cli.main(["analyze", "--data-dir", str(tmp_path)]) == 1
    assert cli.main(["plan", *period]) == 1
    assert cli.main(["download", "--data-dir", str(tmp_path), *period]) == 1
    assert capsys.readouterr().err.count("Error:") == 3
