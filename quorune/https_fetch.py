from __future__ import annotations

from http.client import HTTPResponse
import urllib.error
import urllib.parse
import urllib.request


_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class HttpsFetchPolicyError(ValueError):
    pass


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
    provider: str,
) -> HTTPResponse:
    """Open the final GET response after validating every redirect target."""
    opener = urllib.request.build_opener(_NoAutomaticRedirects())
    visited: set[str] = set()
    for _ in range(urllib.request.HTTPRedirectHandler.max_redirections + 1):
        _require_host(endpoint, allowed_hosts, provider)
        if endpoint in visited:
            break
        visited.add(endpoint)
        request = urllib.request.Request(endpoint, headers=headers)
        try:
            return opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            with error:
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
    raise HttpsFetchPolicyError(f"{provider} redirected too many times")
