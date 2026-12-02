"""Wise client tests using a fake session. No network, no credentials.

Covers the parts that decide whether a sync degrades gracefully or falls over:
403-on-SCA vs 403-on-permission, 429 retry behaviour, and cursor pagination.
See tests/README.md.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import wise_analytics_client as W  # noqa: E402

fails: list[str] = []


def check(label, cond, extra=""):
    if not cond:
        fails.append(f"{label}  {extra}")


class FakeResp:
    def __init__(self, status, body=None, headers=None, text=""):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self.text = text or (json.dumps(body) if body is not None else "")

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append((url, dict(params or {}), dict(headers or {})))
        return self.responses.pop(0)


# ── URL versioning + auth header ────────────────────────────────────────────
session = FakeSession([FakeResp(200, [{"id": 1}])])
W.WiseClient("tok", session=session, api_version="2026Q3").list_profiles()
url, params, headers = session.calls[0]
check("version in URL path", url == "https://api.wise.com/2026Q3/profiles", url)
check("bearer header", headers["Authorization"] == "Bearer tok")
check("correlation id is a uuid", len(headers.get("X-External-Correlation-Id", "")) == 36)

# ── 403 on an SCA endpoint is its own exception type ────────────────────────
session = FakeSession([FakeResp(403, None, {"x-trace-id": "abc123"}, text="forbidden")])
try:
    W.WiseClient("tok", session=session).get_balance_statement(
        1, 2, currency="EUR", interval_start="a", interval_end="b"
    )
    check("SCA 403 raises", False, "no exception")
except W.WiseScaRequired as exc:
    check("SCA error carries trace id", "abc123" in str(exc), str(exc))
except Exception as exc:
    check("SCA exception type", False, type(exc).__name__)

# ── 403 elsewhere is NOT classified as SCA ──────────────────────────────────
session = FakeSession([FakeResp(403, None, {}, text="nope")])
try:
    W.WiseClient("tok", session=session).list_profiles()
    check("plain 403 raises", False)
except W.WiseScaRequired:
    check("plain 403 not misclassified as SCA", False)
except W.WiseError:
    pass

# ── 401 ─────────────────────────────────────────────────────────────────────
session = FakeSession([FakeResp(401, None, {}, text="unauthorized")])
try:
    W.WiseClient("tok", session=session).list_profiles()
    check("401 raises auth error", False)
except W.WiseAuthError:
    pass

# ── 429 retries and honours Retry-After ─────────────────────────────────────
slept: list[float] = []
original_sleep = W.time.sleep
W.time.sleep = lambda seconds: slept.append(seconds)
session = FakeSession([FakeResp(429, None, {"Retry-After": "2"}), FakeResp(200, [{"id": 9}])])
out = W.WiseClient("tok", session=session).list_profiles()
W.time.sleep = original_sleep
check("429 retried then succeeded", out == [{"id": 9}], out)
check("Retry-After honoured", slept == [2.0], slept)

# ── Cursor pagination terminates, and can't loop on a repeated cursor ───────
session = FakeSession([
    FakeResp(200, {"activities": [{"id": "a"}], "cursor": "C1"}),
    FakeResp(200, {"activities": [{"id": "b"}], "cursor": "C1"}),
])
acts = list(W.WiseClient("tok", session=session).iter_activities(1))
check("pagination + loop guard", [a["id"] for a in acts] == ["a", "b"], acts)

session = FakeSession([FakeResp(200, {"activities": [], "cursor": None})])
list(W.WiseClient("tok", session=session).iter_activities(7, since="2026-01-01T00:00:00.000Z"))
check("page size capped at 100", session.calls[0][1]["size"] == 100, session.calls[0][1])
check("since passed through", session.calls[0][1]["since"] == "2026-01-01T00:00:00.000Z")

# ── SCA exemption table ─────────────────────────────────────────────────────
check("CA exempt", W.is_sca_exempt("CA"))
check("lowercase exempt", W.is_sca_exempt("ca"))
check("GB not exempt", not W.is_sca_exempt("GB"))
check("None not exempt", not W.is_sca_exempt(None))

# ── Read-only by construction ───────────────────────────────────────────────
for verb in ("post", "put", "patch", "delete"):
    check(f"client exposes no {verb}()", not hasattr(W.WiseClient, verb))

try:
    W.WiseClient("")
    check("empty token rejected", False)
except W.WiseAuthError:
    pass

print("FAILURES:" if fails else "All client assertions passed.")
for f in fails:
    print("  -", f)
sys.exit(1 if fails else 0)
