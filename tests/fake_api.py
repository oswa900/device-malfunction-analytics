"""A small fake openFDA API. Tests use it instead of the internet."""

import json
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from malfunctions.config import API_URL


def make_record(key, received="20240115", **changes) -> dict:
    """Create a report with the same field names as the API and fictional values."""
    return {
        "mdr_report_key": str(key),
        "event_type": "Malfunction",
        "date_received": received,
        "date_of_event": "20240110",
        "report_source_code": "Manufacturer report",
        "product_problems": ["Leak", "No Flow", "Leak", "No Flow"],
        "device": [{
            "device_report_product_code": "AAA",
            "manufacturer_d_name": "PRIVATE-MANUFACTURER",
            "openfda": {
                "device_name": "Test pump", "device_class": "2",
                "medical_specialty_description": "General Hospital",
            },
        }],
        "manufacturer_contact_l_name": "PRIVATE-PERSON",
        "mdr_text": [{"text": "PRIVATE-TEXT"}],
        "patient": [{"patient_age": "PRIVATE-AGE"}],
        **changes,
    }


def make_response(status=200, content=None, headers=None, body=None) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = body if body is not None else json.dumps(content or {}).encode()
    response.headers.update(headers or {})
    return response


class FakeSession:
    """Return pages like openFDA, or the special results in "queue" first.

    Each item in the queue can be a response or an exception.
    """

    def __init__(self, records=(), queue=()):
        self.records = sorted(
            records, key=lambda r: (r["date_received"], r["mdr_report_key"])
        )
        self.queue = list(queue)
        self.last_updated = "2026-11-18"
        self.headers = {}
        self.auth = None
        self.trust_env = True
        self.calls = []

    def get(self, url, params=None, timeout=None, allow_redirects=True):
        self.calls.append({"url": url, "params": params, "redirects": allow_redirects})
        if self.queue:
            result = self.queue.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        query = params or {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        start, end = re.search(r"\[(\d+) TO (\d+)\]", query["search"]).groups()
        matches = [r for r in self.records if start <= r["date_received"] <= end]
        if not matches:
            return make_response(404, {"error": {"code": "NOT_FOUND"}})

        limit, position = int(query["limit"]), int(query.get("search_after", 0))
        page = matches[position:position + limit]
        headers = {}
        if position + limit < len(matches):
            following = urlencode({**query, "search_after": position + limit})
            headers["Link"] = f'<{API_URL}?{following}>; rel="next"'
        return make_response(200, {
            "meta": {"last_updated": self.last_updated,
                     "results": {"total": len(matches)}},
            "results": page,
        }, headers)


def month_records(month: str, count: int) -> list[dict]:
    """Create reports on different days of one month."""
    first = datetime.strptime(month, "%Y-%m")
    return [
        make_record(f"{month}-{number:05d}", f"{first + timedelta(days=number % 28):%Y%m%d}")
        for number in range(count)
    ]
