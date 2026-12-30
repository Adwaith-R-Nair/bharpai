"""Default-deny network access.

The agent can reach only hosts listed in the vendor registry, and the few exact
addresses the registry names on other hosts. Only over HTTPS, only with GET, with
a time limit and a size limit. Redirects are followed by
hand so every hop is checked against the same policy. A refusal raises
`Denied`, which callers record as a veto receipt.
"""

from __future__ import annotations

import hashlib
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

USER_AGENT = "sla-status-reader/0.1"
MAX_BYTES = 6_000_000
MAX_REDIRECTS = 3
RETRY_STATUS = {429, 500, 502, 503, 504}


class Denied(Exception):
    """The policy refused this request. Carries a closed reason code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class FetchFailed(Exception):
    """The request was allowed but did not produce a usable reply."""


@dataclass(frozen=True)
class Fetched:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes
    sha256: str
    elapsed_ms: int
    attempts: int


@dataclass(frozen=True)
class Policy:
    allowed_hosts: frozenset[str]
    allowed_urls: frozenset[str] = frozenset()   # one page each, on a host that is not allowed as a whole

    def check(self, url: str, method: str = "GET") -> str:
        """Return the host if the request is allowed, else raise Denied."""
        if method != "GET":
            raise Denied("METHOD_NOT_ALLOWED", method)
        if any(ch in url for ch in ("\n", "\r", " ", "\t")) or len(url) > 2048:
            raise Denied("URL_MALFORMED", url[:80])
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise Denied("SCHEME_NOT_ALLOWED", parts.scheme or "none")
        if parts.username or parts.password:
            raise Denied("USERINFO_NOT_ALLOWED", parts.hostname or "")
        try:
            port = parts.port
        except ValueError as exc:
            raise Denied("URL_MALFORMED", "port") from exc
        if port not in (None, 443):
            raise Denied("PORT_NOT_ALLOWED", str(port))
        host = (parts.hostname or "").lower()
        if host not in self.allowed_hosts and url not in self.allowed_urls:
            raise Denied("HOST_NOT_ALLOWED", host or "none")
        return host


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return None


# No redirect is followed without a fresh policy check, and no proxy is taken from the
# environment: an HTTPS_PROXY variable would otherwise put an unlisted host in the path.
_OPENER = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


def _once(url: str, timeout: float) -> tuple[int, str, bytes, str | None]:
    request = urllib.request.Request(url, method="GET", headers={
        "User-Agent": USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"})
    try:
        with _OPENER.open(request, timeout=timeout) as reply:
            body = reply.read(MAX_BYTES + 1)
            return reply.status, reply.headers.get("Content-Type", ""), body, None
    except urllib.error.HTTPError as err:
        location = err.headers.get("Location") if err.headers else None
        body = err.read(MAX_BYTES + 1) if err.code not in (301, 302, 303, 307, 308) else b""
        return err.code, (err.headers.get("Content-Type", "") if err.headers else ""), body, location


def fetch(policy: Policy, url: str, timeout: float = 20.0, retries: int = 2,
          sleep=time.sleep) -> Fetched:
    """GET `url` under `policy`. Raises Denied or FetchFailed; never returns a non-200 body."""
    started = time.monotonic()
    current = url
    attempts = 0
    for _hop in range(MAX_REDIRECTS + 1):
        policy.check(current)
        last_error = "no attempt"
        for attempt in range(retries + 1):
            attempts += 1
            try:
                status, ctype, body, location = _once(current, timeout)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = f"network error: {type(exc).__name__}"
                status = 0
            else:
                if status in (301, 302, 303, 307, 308) and location:
                    break
                if status == 200:
                    if len(body) > MAX_BYTES:
                        raise FetchFailed(f"reply larger than {MAX_BYTES} bytes")
                    return Fetched(url, current, status, ctype, body,
                                   hashlib.sha256(body).hexdigest(),
                                   int((time.monotonic() - started) * 1000), attempts)
                last_error = f"HTTP {status}"
                if status not in RETRY_STATUS:
                    raise FetchFailed(f"{last_error} from {urlsplit(current).hostname}")
            if attempt < retries:
                sleep(1.5 * (2 ** attempt))
        else:
            raise FetchFailed(f"{last_error} from {urlsplit(current).hostname} after {retries + 1} tries")
        current = urljoin(current, location)
    raise FetchFailed("too many redirects")
