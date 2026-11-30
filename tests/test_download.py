"""Tests for the API client, the saved fields, and interrupted downloads."""

import json
import socket
from datetime import date

import duckdb
import pytest
import requests
from fake_api import FakeSession, make_record, make_response, month_records

from malfunctions import extract
from malfunctions.client import MAX_ATTEMPTS, OpenFDAClient, RequestLimitReached
from malfunctions.config import API_URL, AppError, load_api_key
from malfunctions.transform import parse_date, transform_record

KEY = "secret-test-key"
MONTH = "2024-01"
JANUARY = (date(2024, 1, 1), date(2024, 1, 31))


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("A test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


def make_client(session, max_requests=100, waits=None, clock=lambda: 0.0):
    waits = waits if waits is not None else []
    return OpenFDAClient(KEY, max_requests, session, waits.append, clock)


def download(session, folder, max_requests=100, **options):
    client = make_client(session, max_requests)
    return extract.download_month(client, folder, MONTH, page_size=10, **options)


def read(folder, table):
    path = (folder / table / "*" / "*.parquet").as_posix()
    with duckdb.connect() as conn:
        return conn.execute(f"SELECT * FROM read_parquet('{path}') ORDER BY ALL").fetchall()


# API key and URLs -----------------------------------------------------------------

def test_key_is_only_used_for_authentication(tmp_path):
    session = FakeSession(month_records(MONTH, 25))
    download(session, tmp_path)
    assert session.auth == (KEY, "")
    assert session.trust_env is False
    assert all(call["redirects"] is False for call in session.calls)
    assert KEY not in json.dumps(session.calls)
    for path in tmp_path.rglob("*"):
        assert path.is_dir() or KEY.encode() not in path.read_bytes()


@pytest.mark.parametrize("url", [
    "https://example.com/device/event.json",
    "http://api.fda.gov/device/event.json",
    "https://api.fda.gov.example.com/device/event.json",
    "https://user@api.fda.gov/device/event.json",
    "https://api.fda.gov:444/device/event.json",
    "https://api.fda.gov/drug/event.json",
    f"{API_URL}?api_key=abc",
])
def test_unsafe_next_page_urls_are_never_requested(url):
    session = FakeSession()
    with pytest.raises(AppError):
        make_client(session).next_page(url)
    assert session.calls == []


def test_redirects_are_not_followed():
    redirect = make_response(302, {}, {"Location": "https://example.com"})
    session = FakeSession(queue=[redirect])
    with pytest.raises(AppError, match="302"):
        make_client(session).first_page("x", 1)
    assert len(session.calls) == 1


def test_missing_key_has_a_clear_error(monkeypatch):
    monkeypatch.setattr("malfunctions.config.load_dotenv", lambda path: None)
    monkeypatch.delenv("OPENFDA_API_KEY", raising=False)
    with pytest.raises(AppError, match="OPENFDA_API_KEY"):
        load_api_key()


# Retries and limits ----------------------------------------------------------------

def test_temporary_errors_are_retried():
    waits = []
    session = FakeSession(month_records(MONTH, 1), queue=[
        make_response(503), requests.Timeout(), make_response(429, headers={"Retry-After": "7"}),
    ])
    # The clock moves 1 second each time, so only retry waits are recorded.
    ticks = iter(range(100))
    client = make_client(session, waits=waits, clock=lambda: next(ticks))
    assert client.first_page(extract.build_search(MONTH), 10).total == 1
    assert waits == [2, 4, 7]


@pytest.mark.parametrize("error", [
    requests.exceptions.ChunkedEncodingError(), requests.exceptions.ContentDecodingError(),
])
def test_response_cut_halfway_is_retried(tmp_path, error):
    session = FakeSession(month_records(MONTH, 15))
    session.queue = [error]
    assert download(session, tmp_path).status == "complete"
    assert len(session.calls) == 3  # one failed request and two pages


@pytest.mark.parametrize("status", [400, 401, 403])
def test_permanent_errors_are_not_retried(status):
    error = {"error": {"code": "API_KEY_MISSING", "message": "No key"}}
    session = FakeSession(queue=[make_response(status, error)])
    with pytest.raises(AppError, match="API_KEY_MISSING"):
        make_client(session).first_page("x", 1)
    assert len(session.calls) == 1


def test_client_stops_after_too_many_errors_or_a_long_wait():
    session = FakeSession(queue=[make_response(500)] * 20)
    with pytest.raises(AppError, match="did not respond"):
        make_client(session).first_page("x", 1)
    assert len(session.calls) == MAX_ATTEMPTS

    long_wait = make_response(429, headers={"Retry-After": "3600"})
    with pytest.raises(AppError, match="3600"):
        make_client(FakeSession(queue=[long_wait])).first_page("x", 1)


def test_requests_are_spaced_and_retries_use_the_limit():
    waits = []
    session = FakeSession(month_records(MONTH, 1))
    client = make_client(session, waits=waits)
    for _ in range(3):
        client.first_page(extract.build_search(MONTH), 1)
    assert waits == [0.5, 0.5]

    session = FakeSession(queue=[make_response(500)] * 5)
    with pytest.raises(RequestLimitReached):
        make_client(session, max_requests=2).first_page("x", 1)
    assert len(session.calls) == 2


@pytest.mark.parametrize("response", [
    make_response(body=b"<html>not JSON</html>"),
    make_response(content={"results": []}),
    make_response(content=[]),
])
def test_invalid_responses_have_a_clear_error(response):
    with pytest.raises(AppError, match="invalid response|unexpected format"):
        make_client(FakeSession(queue=[response])).first_page("x", 1)


# Saved fields ------------------------------------------------------------------------

def test_repeated_problems_are_kept_once():
    report, problems = transform_record(make_record(1), *JANUARY)
    assert [row["problem"] for row in problems] == ["Leak", "No Flow"]
    assert (report["problem_count"], report["repeated_problem_count"]) == (2, 2)


def test_private_fields_are_never_saved(tmp_path):
    download(FakeSession(month_records(MONTH, 5)), tmp_path)
    saved = str(read(tmp_path, "reports")) + str(read(tmp_path, "problems"))
    assert "Test pump" in saved
    assert "PRIVATE" not in saved


@pytest.mark.parametrize("value, expected, invalid", [
    ("20240229", date(2024, 2, 29), False),
    ("20230229", None, True), ("2024-01-01", None, True),
    ("", None, False), (None, None, False),
])
def test_event_dates(value, expected, invalid):
    report, _ = transform_record(make_record(1, date_of_event=value), *JANUARY)
    assert parse_date(value) == report["date_of_event"] == expected
    assert report["event_date_invalid"] is invalid


def test_missing_optional_fields_are_empty():
    record = make_record(1, device=[], product_problems=None, report_source_code="")
    report, problems = transform_record(record, *JANUARY)
    assert problems == []
    assert (report["device_count"], report["product_code"], report["report_source"]) == (
        0, None, None,
    )


@pytest.mark.parametrize("changes", [
    {"mdr_report_key": ""}, {"date_received": "bad"},
    {"event_type": "Injury"}, {"date_received": "20240201"}, {"device": "bad"},
])
def test_unexpected_records_stop_the_month(tmp_path, changes):
    with pytest.raises(AppError):
        transform_record({**make_record(1), **changes}, *JANUARY)


# Monthly downloads ----------------------------------------------------------------------

def test_complete_download_matches_the_api_total(tmp_path):
    session = FakeSession(month_records(MONTH, 25) + month_records("2024-02", 9))
    state = download(session, tmp_path)
    assert (state.status, state.pages, state.rows) == ("complete", 3, 25)
    assert len(read(tmp_path, "reports")) == 25
    assert len(read(tmp_path, "problems")) == 50

    calls = len(session.calls)
    assert download(session, tmp_path).status == "complete"
    assert len(session.calls) == calls  # a complete month needs no more requests


def test_interrupted_download_continues_without_duplicates(tmp_path):
    records = month_records(MONTH, 45)
    with pytest.raises(RequestLimitReached):
        download(FakeSession(records), tmp_path, max_requests=2)
    assert extract.load_state(tmp_path, MONTH).pages == 2

    session = FakeSession(records)
    state = download(session, tmp_path)
    assert (state.status, state.rows) == ("complete", 45)
    assert len(session.calls) == 3  # only the pages that were missing


def test_stopping_before_saving_progress_does_not_duplicate_data(tmp_path, monkeypatch):
    records, original = month_records(MONTH, 30), extract.save_state

    def stop_on_page_2(data_dir, state):
        if state.pages == 2:
            raise KeyboardInterrupt  # the data was saved, but not the progress
        original(data_dir, state)

    monkeypatch.setattr(extract, "save_state", stop_on_page_2)
    with pytest.raises(KeyboardInterrupt):
        download(FakeSession(records), tmp_path)
    monkeypatch.setattr(extract, "save_state", original)
    assert extract.load_state(tmp_path, MONTH).pages == 1

    assert download(FakeSession(records), tmp_path).status == "complete"
    assert len(read(tmp_path, "reports")) == 30


def test_data_update_during_download_is_detected_and_restarted(tmp_path):
    records = month_records(MONTH, 30)
    with pytest.raises(RequestLimitReached):
        download(FakeSession(records), tmp_path, max_requests=1)

    session = FakeSession(records)
    session.last_updated = "2026-11-25"
    assert download(session, tmp_path).status == "mismatch"
    state = download(session, tmp_path)
    assert (state.status, state.last_updated) == ("complete", "2026-11-25")


def test_duplicate_keys_are_detected(tmp_path):
    records = month_records(MONTH, 12)
    records.append(dict(records[0]))
    state = download(FakeSession(records), tmp_path)
    assert state.status == "mismatch"
    assert "12 different keys" in state.detail


def test_missing_file_is_detected(tmp_path):
    state = download(FakeSession(month_records(MONTH, 25)), tmp_path)
    (extract.table_dir(tmp_path, "problems", MONTH) / "page_00002.parquet").unlink()
    assert "problems" in extract.verify_month(tmp_path, state)


def test_month_without_reports_is_complete(tmp_path):
    state = download(FakeSession(), tmp_path)
    assert (state.status, state.rows, state.expected_rows) == ("complete", 0, 0)


def test_real_and_synthetic_data_are_not_mixed(tmp_path):
    session = FakeSession(month_records(MONTH, 5))
    download(session, tmp_path, source="synthetic")
    with pytest.raises(AppError, match="synthetic"):
        download(session, tmp_path, source="openfda")


def test_month_lists():
    assert extract.list_months("2023-11", "2024-02") == [
        "2023-11", "2023-12", "2024-01", "2024-02",
    ]
    assert extract.month_limits("2024-02")[1] == date(2024, 2, 29)
    for start, end in (("2024-13", "2024-13"), ("2024-02", "2024-01"), ("../x", "2024-01")):
        with pytest.raises(AppError):
            extract.list_months(start, end)
