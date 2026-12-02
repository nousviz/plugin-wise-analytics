"""
hooks/lifecycle.py — Lifecycle hooks for the Wise plugin.

Hooks run in their own subprocesses with the credential broker available,
unlike API routes (which share the API process).

The `on_credentials_saved` probe here does real work: it calls
GET /profiles and reports back both that the token is valid AND whether
balance statements will be reachable for this account's region. That second
fact is the single biggest determinant of how much data the plugin gets, and
the operator should learn it the moment they save the token, not from an
unexplained empty panel three screens later.

Reference: docs/06-sync-and-jobs.md "Lifecycle hooks"
"""

from __future__ import annotations

import sys
from pathlib import Path

# src/ on sys.path for the slug-prefixed client (G-1).
_PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PLUGIN_ROOT / "src"))

# SDK imports are bare on purpose — the hook runner surfaces import failures
# in /system/logs?source=hook_runner with a usable stack.
from nousviz_sdk.hooks import HookContext, HookResult
from nousviz_sdk import get_credential, get_connection_field

from wise_analytics_client import (
    DEFAULT_API_VERSION,
    DEFAULT_BASE_URL,
    WiseClient,
    WiseError,
    is_sca_exempt,
)
import wise_analytics_parsers as P


PLUGIN_SLUG = "wise-analytics"


def on_credentials_saved(ctx: HookContext) -> HookResult:
    """Verify the token immediately and report what it can reach.

    A probe failure does not undo the save — the operator may be part-way
    through configuring. Return ok=False with something actionable.
    """
    try:
        client = WiseClient(
            get_credential(PLUGIN_SLUG, "api_token") or "",
            base_url=get_connection_field(PLUGIN_SLUG, "base_url") or DEFAULT_BASE_URL,
            api_version=get_connection_field(PLUGIN_SLUG, "api_version") or DEFAULT_API_VERSION,
        )
        profiles = client.list_profiles()
    except WiseError as exc:
        return HookResult(ok=False, message=f"Token saved, but Wise rejected it: {exc}")
    except Exception as exc:
        return HookResult(
            ok=False,
            message=f"Token saved but the probe failed: {exc.__class__.__name__}: {exc}",
        )

    if not profiles:
        return HookResult(
            ok=False,
            message=(
                "Token accepted but Wise returned no profiles. Check the token "
                "belongs to the business account you expect."
            ),
        )

    names = [P.profile_display_name(p) or str(p.get("id")) for p in profiles]
    blocked = [
        f"{P.profile_display_name(p) or p.get('id')} ({P.profile_country(p)})"
        for p in profiles
        if P.profile_country(p) and not is_sca_exempt(P.profile_country(p))
    ]

    message = f"Connected to Wise — {len(profiles)} profile(s): {', '.join(names)}."
    if blocked:
        message += (
            f" Balance statements will not be available for {', '.join(blocked)} — "
            "Wise requires Strong Customer Authentication outside the US, Canada, "
            "Australia, New Zealand, Singapore and Malaysia. Balances, transactions, "
            "transfers and fees all still sync."
        )
    message += " Click 'Run sync' to populate data."

    return HookResult(
        ok=True,
        message=message,
        data={"profiles": len(profiles), "sca_blocked": blocked},
    )


def on_first_run_success(ctx: HookContext) -> HookResult:
    """Fires once after the first successful sync. Non-fatal on error."""
    return HookResult(
        ok=True,
        message=(
            "First Wise sync complete. The Overview tab shows balances, cashflow "
            "and fees; the Activity tab is the transaction browser. Balance history "
            "accumulates from today onward — Wise exposes no historical-balance "
            "endpoint, so that chart fills in over time."
        ),
    )
