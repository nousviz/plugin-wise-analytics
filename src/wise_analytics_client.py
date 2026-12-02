"""
src/wise_analytics_client.py — HTTP client for the Wise Platform API.

Slug-prefixed per G-1: every module under src/ is loaded into the same
Python process as sibling plugins' modules, so a bare `client.py` would
collide via sys.modules.

What this module knows that the rest of the plugin doesn't:

  * Wise is calendar-versioned in the URL path (`/2026Q3/profiles`), and a
    new version ships every quarter. The version is a constructor argument,
    never a constant.
  * Rate limits are 100 req/sec and 1000 req/min. A 429 carries
    `Retry-After`; we honour it and fall back to exponential backoff.
  * Balance statements are SCA-protected and answer 403 for profiles
    registered outside US/CA/AU/NZ/SG/MY. That 403 is an expected outcome,
    not an error, so it is raised as its own exception type for the sync to
    catch and record.
  * Every response carries `x-trace-id`. It is the only useful thing to
    quote at Wise support, so it is attached to every error raised here.

Read-only by construction: this client exposes GET helpers only. There is
deliberately no post()/put() — adding money-movement calls means adding
them here, on purpose, in a version that says so.

Reference: docs-wise-api/ (vendored, gitignored) and PLAN.md.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Iterator

import requests


DEFAULT_BASE_URL = "https://api.wise.com"
DEFAULT_API_VERSION = "2026Q3"

# Wise exempts these profile-registration regions from SCA on
# balance-statement reads. Sourced from the endpoint reference banner:
# "SCA requirements apply to profiles registered outside of the following
# regions: US, AU, NZ, SG, CA, MY."
SCA_EXEMPT_COUNTRIES = frozenset({"US", "AU", "NZ", "SG", "CA", "MY"})

# Wise caps a single statement request at 469 days.
STATEMENT_MAX_WINDOW_DAYS = 469

# Activity feed page size ceiling.
ACTIVITY_MAX_PAGE_SIZE = 100

_MAX_RETRIES = 5
_BACKOFF_BASE_SECONDS = 1.0
_TIMEOUT_SECONDS = 60


class WiseError(RuntimeError):
    """Base for every Wise API failure. Carries the Wise trace id."""

    def __init__(self, message: str, *, status: int | None = None, trace_id: str | None = None):
        self.status = status
        self.trace_id = trace_id
        if trace_id:
            message = f"{message} (Wise trace id: {trace_id})"
        super().__init__(message)


class WiseAuthError(WiseError):
    """401 — the token is missing, malformed, revoked or expired."""


class WiseScaRequired(WiseError):
    """403 on an SCA-protected endpoint.

    Expected for profiles registered outside US/CA/AU/NZ/SG/MY. Satisfying
    it needs the One Time Token / SCA-over-API flow, which Wise documents
    for partner integrations, not personal tokens. The sync catches this
    and records SCA_REQUIRED rather than failing the run.
    """


class WiseRateLimited(WiseError):
    """429 that survived every retry."""


class WiseClient:
    """Read-only client for the Wise Platform API.

    Construct with `WiseClient.from_config(...)` in the sync and routes so
    the same credential-reading logic is used in both places.
    """

    def __init__(
        self,
        api_token: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        api_version: str = DEFAULT_API_VERSION,
        session: requests.Session | None = None,
    ) -> None:
        if not api_token:
            raise WiseAuthError(
                "No Wise API token configured. Save a personal API token on "
                "the Settings tab first."
            )
        self.api_token = api_token
        self.base_url = base_url.rstrip("/")
        self.api_version = api_version.strip("/")
        self._session = session or requests.Session()

    # ── Request plumbing ────────────────────────────────────────────────

    def _url(self, path: str) -> str:
        return f"{self.base_url}/{self.api_version}/{path.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Accept": "application/json",
            # Wise echoes this back and logs it on their side. Cheap, and
            # it is what support asks for when a request goes missing.
            "X-External-Correlation-Id": str(uuid.uuid4()),
        }

    def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        sca_protected: bool = False,
    ) -> Any:
        """GET with 429 backoff. Returns parsed JSON.

        `sca_protected=True` turns a 403 into WiseScaRequired instead of a
        generic error, so callers can distinguish "your region requires
        SCA" from "this token isn't allowed to do that".
        """
        url = self._url(path)
        last_exc: Exception | None = None

        for attempt in range(_MAX_RETRIES):
            resp = self._session.get(
                url,
                headers=self._headers(),
                params=params or {},
                timeout=_TIMEOUT_SECONDS,
            )
            trace_id = resp.headers.get("x-trace-id")

            if resp.status_code == 429:
                # Honour Retry-After when Wise sends it; otherwise back off
                # exponentially. Wise's limits (100/sec) are generous, so a
                # 429 here usually means a shared account, not our loop.
                delay = _retry_after_seconds(resp) or _BACKOFF_BASE_SECONDS * (2**attempt)
                last_exc = WiseRateLimited(
                    "Wise rate limit hit", status=429, trace_id=trace_id
                )
                time.sleep(delay)
                continue

            if resp.status_code == 401:
                raise WiseAuthError(
                    "Wise rejected the API token (401). It may be revoked, "
                    "mistyped, or from a different environment than the "
                    "configured base URL.",
                    status=401,
                    trace_id=trace_id,
                )

            if resp.status_code == 403:
                if sca_protected:
                    raise WiseScaRequired(
                        "Wise requires Strong Customer Authentication for this "
                        "endpoint (403). Wise exempts profiles registered in "
                        "the US, Canada, Australia, New Zealand, Singapore and "
                        "Malaysia; profiles elsewhere cannot satisfy SCA with a "
                        "personal API token.",
                        status=403,
                        trace_id=trace_id,
                    )
                raise WiseError(
                    "Wise refused the request (403). The personal API token "
                    "does not have access to this endpoint.",
                    status=403,
                    trace_id=trace_id,
                )

            if resp.status_code >= 400:
                raise WiseError(
                    f"Wise returned {resp.status_code} for {path}: "
                    f"{_short_body(resp)}",
                    status=resp.status_code,
                    trace_id=trace_id,
                )

            try:
                return resp.json()
            except ValueError as exc:
                raise WiseError(
                    f"Wise returned non-JSON for {path}: {_short_body(resp)}",
                    status=resp.status_code,
                    trace_id=trace_id,
                ) from exc

        raise last_exc or WiseRateLimited(f"Gave up on {path} after {_MAX_RETRIES} retries")

    # ── Endpoints (all PersonalToken-accepted; verified per-endpoint) ────

    def list_profiles(self) -> list[dict[str, Any]]:
        """GET /profiles — every profile the token can see."""
        return self.get("/profiles") or []

    def list_balances(
        self, profile_id: int, types: str = "STANDARD,SAVINGS"
    ) -> list[dict[str, Any]]:
        """GET /profiles/{id}/balances — `types` is required by Wise."""
        return self.get(f"/profiles/{profile_id}/balances", params={"types": types}) or []

    def get_total_funds(self, profile_id: int, currency: str) -> dict[str, Any]:
        """GET /profiles/{id}/total-funds/{currency} — net worth in one currency."""
        return self.get(f"/profiles/{profile_id}/total-funds/{currency}") or {}

    def iter_activities(
        self,
        profile_id: int,
        *,
        since: str | None = None,
        until: str | None = None,
        page_size: int = ACTIVITY_MAX_PAGE_SIZE,
    ) -> Iterator[dict[str, Any]]:
        """GET /profiles/{id}/activities — cursor-paged, yields one activity at a time.

        This is the only enumeration of money movement Wise offers: there is
        no list-transfers endpoint in 2026Q3, Preview 2026Q4 or Legacy.

        Pagination is cursor-based. The response carries `cursor`; pass it
        back as `nextCursor`. Wise returns `cursor: null` on the last page.
        """
        cursor: str | None = None
        seen_cursors: set[str] = set()

        while True:
            params: dict[str, Any] = {"size": min(page_size, ACTIVITY_MAX_PAGE_SIZE)}
            if since:
                params["since"] = since
            if until:
                params["until"] = until
            if cursor:
                params["nextCursor"] = cursor

            payload = self.get(f"/profiles/{profile_id}/activities", params=params) or {}
            for activity in payload.get("activities") or []:
                yield activity

            cursor = payload.get("cursor")
            if not cursor:
                return
            # Defensive: a repeated cursor would loop forever. Wise shouldn't
            # do this, but an infinite sync is worse than a truncated one.
            if cursor in seen_cursors:
                return
            seen_cursors.add(cursor)

    def get_transfer(self, transfer_id: int | str) -> dict[str, Any]:
        """GET /transfers/{id} — where the real rate and fee live."""
        return self.get(f"/transfers/{transfer_id}") or {}

    def get_balance_statement(
        self,
        profile_id: int,
        balance_id: int,
        *,
        currency: str,
        interval_start: str,
        interval_end: str,
        statement_type: str = "FLAT",
    ) -> dict[str, Any]:
        """GET .../balance-statements/{balanceId}/statement.json

        SCA-protected — raises WiseScaRequired on 403.

        `type=FLAT` puts transaction fees on their own line, which is the
        accounting-correct shape. `COMPACT` folds the fee into the
        transaction line.

        The caller must keep interval_end - interval_start under
        STATEMENT_MAX_WINDOW_DAYS.
        """
        return self.get(
            f"/profiles/{profile_id}/balance-statements/{balance_id}/statement.json",
            params={
                "currency": currency,
                "intervalStart": interval_start,
                "intervalEnd": interval_end,
                "type": statement_type,
            },
            sca_protected=True,
        ) or {}

    def get_rates(
        self,
        *,
        source: str | None = None,
        target: str | None = None,
        time_: str | None = None,
    ) -> list[dict[str, Any]]:
        """GET /rates — live or historical FX rates."""
        params: dict[str, Any] = {}
        if source:
            params["source"] = source
        if target:
            params["target"] = target
        if time_:
            params["time"] = time_
        return self.get("/rates", params=params) or []


# ── Helpers ─────────────────────────────────────────────────────────────────


def _retry_after_seconds(resp: requests.Response) -> float | None:
    raw = resp.headers.get("Retry-After")
    if not raw:
        return None
    try:
        # Wise sends delta-seconds. An HTTP-date is legal per RFC 9110 but
        # unused here; if it ever appears, fall through to backoff.
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return None


def _short_body(resp: requests.Response, limit: int = 300) -> str:
    """Truncated response body for error messages.

    Never includes request headers, so the bearer token cannot leak into a
    log line through this path.
    """
    try:
        body = resp.text or ""
    except Exception:
        return "<unreadable body>"
    body = " ".join(body.split())
    return body[:limit] + ("…" if len(body) > limit else "")


def is_sca_exempt(country_code: str | None) -> bool:
    """True when Wise exempts this profile's region from statement SCA."""
    return bool(country_code) and country_code.upper() in SCA_EXEMPT_COUNTRIES
