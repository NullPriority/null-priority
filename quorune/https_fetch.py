from __future__ import annotations

from collections.abc import Iterator
from http.client import HTTPResponse
from time import monotonic
import urllib.error
import urllib.parse
import urllib.request


_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class HttpsFetchPolicyError(ValueError):
    pass


class HttpsFetchBudgetExpired(TimeoutError):
    pass


class HttpsFetchBudget:
    """One cooperative elapsed-time budget shared by attempts and body reads."""

    def __init__(self, seconds: float):
        self._deadline = monotonic() + seconds

    def remaining(self) -> float:
        remaining = self._deadline - monotonic()
        if remaining <= 0:
            raise HttpsFetchBudgetExpired("The outbound request exceeded its time budget")
        return remaining

    def chunks(self, response: HTTPResponse, limit: int) -> Iterator[bytes]:
        while limit > 0:
            self.remaining()
            data = response.read1(min(limit, 256 * 1024))
            self.remaining()
            if not data:
                return
            yield data
            limit -= len(data)

    def read(self, response: HTTPResponse, limit: int) -> bytes:
        return b"".join(self.chunks(response, limit))


class _NoAutomaticRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _require_host(endpoint: str, allowed_hosts: frozenset[str], provider: str) -> None:
    try:
        parsed = urllib.parse.urlsplit(endpoint)
        if (
            parsed.scheme == "https"
            and parsed.hostname in allowed_hosts
            and parsed.username is None
            and parsed.password is None
            and parsed.port is None
        ):
            return
    except ValueError:
        pass
    raise HttpsFetchPolicyError(f"{provider} redirected outside its public HTTPS site")


def open_public_https_get(
    endpoint: str, *, headers: dict[str, str], allowed_hosts: frozenset[str], timeout: float,
    provider: str, budget: HttpsFetchBudget,
) -> HTTPResponse:
    """Open the final GET response after validating every redirect target."""
    budget.remaining()
    opener = urllib.request.build_opener(_NoAutomaticRedirects())
    visited: set[str] = set()
    for _ in range(urllib.request.HTTPRedirectHandler.max_redirections + 1):
        _require_host(endpoint, allowed_hosts, provider)
        if endpoint in visited:
            break
        visited.add(endpoint)
        request = urllib.request.Request(endpoint, headers=headers)
        try:
            response = opener.open(request, timeout=min(timeout, budget.remaining()))
        except urllib.error.HTTPError as error:
            with error:
                budget.remaining()
                if error.code not in _REDIRECT_STATUSES:
                    raise
                location = error.headers.get("Location") or error.headers.get("URI")
                if not location:
                    raise
            # Close the intermediate response without reading its body.
            try:
                endpoint = urllib.parse.urljoin(endpoint, location)
            except ValueError as exc:
                raise HttpsFetchPolicyError(f"{provider} returned an invalid redirect") from exc
        else:
            try:
                budget.remaining()
            except HttpsFetchBudgetExpired:
                response.close()
                raise
            return response
    raise HttpsFetchPolicyError(f"{provider} redirected too many times")
