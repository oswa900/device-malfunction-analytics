"""openFDA client with speed limits, retries, and safe use of the API key."""

import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import requests

from malfunctions.config import (
    API_HOST, API_PATH, API_URL, DEFAULT_MAX_REQUESTS, SECONDS_BETWEEN_REQUESTS, AppError,
)

RETRY_STATUSES = {429, 500, 502, 503, 504}
# get() downloads the complete response, so the last two errors (a connection
# lost halfway or damaged compressed data) also happen inside get().
RETRY_ERRORS = (
    requests.ConnectionError, requests.Timeout,
    requests.exceptions.ChunkedEncodingError, requests.exceptions.ContentDecodingError,
)
MAX_ATTEMPTS = 5
MAX_WAIT_SECONDS = 120
TIMEOUT = (10, 120)  # seconds to connect and to wait for data


class RequestLimitReached(AppError):
    """This run used all its requests. It can continue later."""


@dataclass(frozen=True)
class Page:
    records: list[dict]
    total: int  # all records that match the search, not only this page
    last_updated: str
    next_url: str | None


def check_url(url: str) -> str:
    """Only allow the openFDA endpoint, because each request includes the key.

    The API gives us the URL of the next page. We check it before using it.
    """
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc, parts.path) != ("https", API_HOST, API_PATH):
        raise AppError("The next page URL does not belong to the openFDA endpoint")
    if "api_key" in parts.query.lower():
        raise AppError("The next page URL contains an API key, so it was not used")
    return url


class OpenFDAClient:
    """Make one request at a time. Tests can replace session, sleep, and clock."""

    def __init__(self, api_key: str, max_requests: int = DEFAULT_MAX_REQUESTS,
                 session=None, sleep=time.sleep, clock=time.monotonic) -> None:
        self.session = session or requests.Session()
        # Do not use credentials or proxies from the computer's environment.
        self.session.trust_env = False
        # The key is the Basic Auth username. This keeps it out of URLs and logs.
        self.session.auth = (api_key, "")
        self.session.headers["User-Agent"] = "device-malfunction-analytics/1.0"
        self.max_requests = max_requests
        self.requests_made = 0
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def first_page(self, search: str, limit: int) -> Page:
        """Request the first page, with the oldest reports first."""
        return self._get(
            API_URL, {"search": search, "sort": "date_received:asc", "limit": limit}
        )

    def next_page(self, url: str) -> Page:
        return self._get(check_url(url), None)

    def _wait_turn(self) -> None:
        """Wait if the last request was too recent."""
        if self._last_request is not None:
            elapsed = self._clock() - self._last_request
            if elapsed < SECONDS_BETWEEN_REQUESTS:
                self._sleep(SECONDS_BETWEEN_REQUESTS - elapsed)
        self._last_request = self._clock()

    def _get(self, url: str, params: dict | None) -> Page:
        problem = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if self.requests_made >= self.max_requests:  # retries also count
                raise RequestLimitReached(
                    f"Request limit reached ({self.max_requests}). Run again to continue."
                )
            self._wait_turn()
            self.requests_made += 1
            response = None
            try:
                # Do not follow redirects: they could send the key to another site.
                response = self.session.get(
                    url, params=params, timeout=TIMEOUT, allow_redirects=False
                )
            except RETRY_ERRORS as error:
                problem = type(error).__name__
            except requests.RequestException as error:
                raise AppError(f"Request failed: {type(error).__name__}") from None

            if response is not None:
                if response.status_code not in RETRY_STATUSES:
                    return self._read(response)
                problem = f"HTTP {response.status_code}"
            if attempt < MAX_ATTEMPTS:
                self._sleep(self._retry_wait(response, attempt))
        raise AppError(f"openFDA did not respond after {MAX_ATTEMPTS} attempts ({problem})")

    @staticmethod
    def _retry_wait(response, attempt: int) -> float:
        """Use the server's Retry-After time, or wait longer after each attempt."""
        retry_after = response.headers.get("Retry-After", "") if response is not None else ""
        if retry_after.isdigit():
            wait = int(retry_after)
            if wait > MAX_WAIT_SECONDS:
                # Do not ignore a long wait. Stop so the user can continue later.
                raise AppError(f"openFDA asked to wait {wait} seconds. Try again later.")
            return wait
        return min(2**attempt, MAX_WAIT_SECONDS)

    @staticmethod
    def _read(response) -> Page:
        try:
            content = response.json()
        except ValueError:
            raise AppError(
                f"openFDA returned an invalid response (HTTP {response.status_code})"
            ) from None

        error = content.get("error") if isinstance(content, dict) else None
        error = error if isinstance(error, dict) else {}
        code = error.get("code")
        if response.status_code == 404 and code == "NOT_FOUND":
            return Page([], 0, "", None)  # openFDA uses this when nothing matches
        if response.status_code != 200:
            # Errors such as 400 or 403 will not be fixed by trying again.
            message = str(error.get("message", ""))[:200]
            raise AppError(f"openFDA error (HTTP {response.status_code}): {code} {message}")

        try:
            return Page(
                records=list(content["results"]),
                total=int(content["meta"]["results"]["total"]),
                last_updated=str(content["meta"]["last_updated"]),
                next_url=response.links.get("next", {}).get("url"),
            )
        except (KeyError, TypeError, ValueError):
            raise AppError("openFDA returned data with an unexpected format") from None
