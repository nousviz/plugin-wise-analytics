"""
api/routes.py — HTTP routes for the Wise plugin.

Mounted at /api/plugins/wise-analytics/* by the plugin loader. This file must export
a `router` variable.

Every data route carries `Depends(_require_analyst)`. The middleware is the
primary gate, but this is a financial dataset — balances, counterparties and
transaction references — so it gets belt-and-braces too (G-11,
docs/09-security.md Rule 2).

Read-only: no route here calls a Wise endpoint that moves money.

Reference: docs/03-data-and-routes.md
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import Response

# SDK contract — bare imports on purpose (a try/except ImportError would
# demote a hard load failure into a silent runtime crash).
from nousviz_sdk import get_pg_conn, DictCursor, get_credential, get_connection_field, log_event

# src/ on sys.path so the slug-prefixed client is importable from here (G-1).
_PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC_DIR = os.path.join(_PLUGIN_ROOT, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from wise_analytics_client import (  # noqa: E402
    DEFAULT_API_VERSION,
    DEFAULT_BASE_URL,
    WiseClient,
    WiseError,
    is_sca_exempt,
)
import wise_analytics_parsers as P  # noqa: E402
from wise_analytics_search import build_search_query  # noqa: E402
import wise_analytics_home as H  # noqa: E402
import wise_analytics_export as X  # noqa: E402
import wise_analytics_privacy as PV  # noqa: E402


router = APIRouter()
PLUGIN_SLUG = "wise-analytics"
BASE = f"/plugins/{PLUGIN_SLUG}"


# ── Auth ────────────────────────────────────────────────────────────────────


def _require_analyst(request: Request) -> str:
    """Reject unauthenticated callers.

    The auth middleware sets `request.state.user_identity`. There is no SDK
    helper for this — reading it off the Request is the documented contract.
    """
    identity = getattr(request.state, "user_identity", None)
    if not identity:
        raise HTTPException(status_code=401, detail="Auth required")
    return identity


# ── Helpers ─────────────────────────────────────────────────────────────────


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _jsonify(value: Any) -> Any:
    """Make psycopg2 output JSON-serialisable.

    NUMERIC comes back as Decimal, which FastAPI's default encoder refuses.
    Floats are correct for display here; the authoritative values stay in
    Postgres as NUMERIC.
    """
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _jsonify(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonify(v) for v in value]
    return value


def _rows(sql: str, params: tuple | dict[str, Any] = ()) -> list[dict[str, Any]]:
    """Run a query and return JSON-safe dict rows."""
    with get_pg_conn() as conn:
        cur = DictCursor(conn.cursor())  # wrapper class, NOT cursor_factory (G-2)
        cur.execute(sql, params)
        return [_jsonify(dict(row)) for row in cur.fetchall()]


def _one(sql: str, params: tuple | dict[str, Any] = ()) -> dict[str, Any] | None:
    result = _rows(sql, params)
    return result[0] if result else None


def _state(key: str) -> dict[str, Any]:
    row = _one("SELECT value FROM wise_sync_state WHERE key = %s", (key,))
    if not row:
        return {}
    value = row.get("value")
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value) if value else {}
    except (TypeError, ValueError):
        return {}


def _record_action_run(
    *, job_id: str, status: str, duration_ms: int, detail: dict[str, Any]
) -> None:
    """Write a job_runs row so the setup-checklist predicates advance."""
    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO job_runs (
                    job_id, status, source, started_at, completed_at,
                    duration_ms, details
                )
                VALUES (%s, %s, 'manual', now(), now(), %s, %s::jsonb)
                """,
                (job_id, status, duration_ms, json.dumps(detail, default=str)),
            )
            conn.commit()
    except Exception as exc:
        log_event(
            "warning",
            f"Failed to write job_runs row for {job_id}",
            detail={"error": str(exc)},
        )


def _build_client() -> WiseClient:
    return WiseClient(
        get_credential(PLUGIN_SLUG, "api_token") or "",
        base_url=get_connection_field(PLUGIN_SLUG, "base_url") or DEFAULT_BASE_URL,
        api_version=get_connection_field(PLUGIN_SLUG, "api_version") or DEFAULT_API_VERSION,
    )


# ── Privacy mode (v0.4.0) ───────────────────────────────────────────────────
#
# See src/wise_analytics_privacy.py. The state is one row in wise_sync_state so
# the declarative SQL panels can follow the same switch. Every data route below
# asks `_privacy_salt()` and masks when it answers with a salt.


def _privacy_state() -> dict[str, Any]:
    return _state(PV.STATE_KEY)


def _privacy_salt() -> str | None:
    """The salt when privacy mode is on, else None."""
    state = _privacy_state()
    if state.get("on") is True:
        return str(state.get("salt") or "")
    return None


def _set_privacy(on: bool) -> dict[str, Any]:
    state = _privacy_state()
    value = {"on": bool(on), "salt": state.get("salt") or PV.new_salt()}
    with get_pg_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO wise_sync_state (key, value, updated_at)
            VALUES (%s, %s::jsonb, now())
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
            """,
            (PV.STATE_KEY, json.dumps(value)),
        )
        conn.commit()
    log_event("info", f"Wise privacy mode switched {'on' if on else 'off'}")
    return value


def _privacy_answer(on: bool) -> dict[str, Any]:
    return {
        "ok": True,
        "on": on,
        "level": "info",
        "toast": (
            "Privacy mode is ON. Names show as contacts, references and notes are hidden."
            if on else
            "Privacy mode is OFF. Real names, references and notes are shown."
        ),
    }


@router.get(f"{BASE}/privacy")
def privacy_get(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    return {"on": _privacy_salt() is not None}


@router.post(f"{BASE}/privacy")
def privacy_set(body: dict[str, Any] = Body(default={}), _: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Body: {"on": true|false}."""
    on = body.get("on")
    if not isinstance(on, bool):
        raise HTTPException(status_code=400, detail='Send {"on": true} or {"on": false}.')
    try:
        _set_privacy(on)
    except Exception as exc:
        log_event("error", "Could not switch Wise privacy mode", detail={"error": str(exc)})
        raise HTTPException(status_code=500, detail="Could not switch privacy mode.") from exc
    return _privacy_answer(on)


@router.post(f"{BASE}/privacy/toggle")
def privacy_toggle(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """The Settings-tab button: flips the mode and says which way it went."""
    try:
        on = _privacy_salt() is None
        _set_privacy(on)
    except Exception as exc:
        log_event("error", "Could not switch Wise privacy mode", detail={"error": str(exc)})
        return {"ok": False, "toast": f"Could not switch privacy mode: {exc}", "level": "error"}
    return _privacy_answer(on)


# ── Health ──────────────────────────────────────────────────────────────────


@router.get(f"{BASE}/health-check")
def health_check() -> dict[str, Any]:
    """Liveness + deployed-version check. Intentionally unauthenticated and
    intentionally free of account data — it reports counts, never values."""
    try:
        counts = _one(
            """
            SELECT (SELECT count(*) FROM wise_profiles)        AS profiles,
                   (SELECT count(*) FROM wise_balances)        AS balances,
                   (SELECT count(*) FROM wise_activities)      AS activities,
                   (SELECT count(*) FROM wise_transfers)       AS transfers,
                   (SELECT count(*) FROM wise_statement_lines) AS statement_lines
            """
        ) or {}
        last = _state("last_sync")
        return {
            "ok": True,
            "plugin": PLUGIN_SLUG,
            "counts": counts,
            "last_sync_at": last.get("finished_at"),
            "checked_at": _now_iso(),
        }
    except Exception as exc:
        return {"ok": False, "plugin": PLUGIN_SLUG, "error": str(exc)}


# ── Actions ─────────────────────────────────────────────────────────────────


@router.post(f"{BASE}/test-connection")
def test_connection(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Prove the token works by naming the profiles it can see.

    Also reports whether balance statements will be reachable, because that
    is the single biggest determinant of how much data the plugin gets and
    the operator should learn it here rather than from an empty panel.
    """
    started = time.time()
    try:
        profiles = _build_client().list_profiles()
    except WiseError as exc:
        duration = int((time.time() - started) * 1000)
        _record_action_run(
            job_id=f"hook:{PLUGIN_SLUG}:test_connection",
            status="error",
            duration_ms=duration,
            detail={"error": str(exc), "status": exc.status},
        )
        return {"ok": False, "toast": str(exc), "level": "error"}
    except Exception as exc:
        duration = int((time.time() - started) * 1000)
        log_event(
            "error",
            "Wise test-connection failed",
            detail={"error": str(exc), "traceback": traceback.format_exc()},
        )
        _record_action_run(
            job_id=f"hook:{PLUGIN_SLUG}:test_connection",
            status="error",
            duration_ms=duration,
            detail={"error": str(exc)},
        )
        return {"ok": False, "toast": f"Could not reach Wise: {exc}", "level": "error"}

    duration = int((time.time() - started) * 1000)
    names = []
    sca_blocked = []
    for profile in profiles:
        label = P.profile_display_name(profile) or str(profile.get("id"))
        kind = (profile.get("type") or "").title()
        names.append(f"{label} ({kind})" if kind else label)
        country = P.profile_country(profile)
        if country and not is_sca_exempt(country):
            sca_blocked.append(f"{label} — {country}")

    toast = f"Connected. {len(profiles)} profile(s): " + ", ".join(names)
    if sca_blocked:
        toast += (
            ". Balance statements are unavailable for "
            + "; ".join(sca_blocked)
            + " — Wise requires SCA outside the US, CA, AU, NZ, SG and MY. "
            "Everything else still syncs."
        )

    _record_action_run(
        job_id=f"hook:{PLUGIN_SLUG}:test_connection",
        status="success",
        duration_ms=duration,
        detail={"profiles": len(profiles), "sca_blocked": sca_blocked},
    )
    return {"ok": True, "toast": toast, "level": "warning" if sca_blocked else "info"}


@router.post(f"{BASE}/sync-now")
def sync_now(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Queue an async sync. jobs-worker claims the row.

    job_id MUST be exactly `sync:<slug>` — the worker parses the slug as
    everything after `sync:`, so any suffix breaks dispatch.
    """
    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO job_runs (job_id, status, source, started_at, details)
                VALUES (%s, 'queued', 'manual', now(), %s::jsonb)
                RETURNING id
                """,
                (f"sync:{PLUGIN_SLUG}", json.dumps({"trigger": "sync-now"})),
            )
            (run_id,) = cur.fetchone()
            conn.commit()
        return {
            "ok": True,
            "toast": "Wise sync queued. Watch progress under System → Jobs.",
            "level": "info",
            "run_id": run_id,
        }
    except Exception as exc:
        log_event("error", "Failed to queue Wise sync", detail={"error": str(exc)})
        return {"ok": False, "toast": f"Could not queue sync: {exc}", "level": "error"}


# ── Data routes ─────────────────────────────────────────────────────────────


@router.get(f"{BASE}/overview")
def overview(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Headline KPIs for the Overview dashboard."""
    totals = _one(
        """
        SELECT count(*) FILTER (WHERE type = 'STANDARD')          AS currency_count,
               count(*) FILTER (WHERE type = 'SAVINGS')           AS jar_count,
               count(DISTINCT currency)                           AS distinct_currencies
          FROM wise_balances
        """
    ) or {}

    flow = _one(
        """
        SELECT coalesce(sum(primary_amount) FILTER (WHERE direction = 'IN'), 0)  AS money_in,
               coalesce(sum(primary_amount) FILTER (WHERE direction = 'OUT'), 0) AS money_out,
               count(*)                                                          AS activity_count
          FROM wise_activities
         WHERE created_on >= now() - interval '30 days'
           AND status = 'COMPLETED'
        """
    ) or {}

    fees = _one(
        """
        SELECT coalesce(sum(fee_value), 0) AS fee_total,
               count(*)                    AS transfer_count
          FROM wise_transfers
         WHERE created_on >= now() - interval '30 days'
        """
    ) or {}

    last = _state("last_sync")
    sca_rows = _rows(
        """
        SELECT p.profile_id, p.full_name, p.country_code, s.value AS sca
          FROM wise_profiles p
     LEFT JOIN wise_sync_state s ON s.key = 'sca:' || p.profile_id::text
        """
    )
    private = _privacy_salt() is not None
    sca_blocked = [
        {
            "profile_id": None if private else row["profile_id"],
            "name": "Profile" if private else row["full_name"],
            "country": row["country_code"],
        }
        for row in sca_rows
        if isinstance(row.get("sca"), dict) and row["sca"].get("status") == "SCA_REQUIRED"
    ]

    return {
        "balances": totals,
        "cashflow_30d": flow,
        "fees_30d": fees,
        "last_sync_at": last.get("finished_at"),
        "last_sync_counts": last.get("counts", {}),
        "sca_blocked": sca_blocked,
        "statements_available": not sca_blocked,
    }


@router.get(f"{BASE}/balances")
def balances(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Current balance per currency, newest first by value."""
    rows = _rows(
        """
        SELECT b.balance_id, b.profile_id, b.currency, b.type, b.name,
               b.amount_value, b.reserved_value, b.total_worth_value,
               b.investment_state, p.full_name AS profile_name,
               r.rate AS rate_to_reporting
          FROM wise_balances b
     LEFT JOIN wise_profiles p ON p.profile_id = b.profile_id
     LEFT JOIN LATERAL (
               SELECT rate FROM wise_rates
                WHERE source_currency = b.currency
             ORDER BY rate_date DESC
                LIMIT 1
          ) r ON true
         WHERE b.visible IS NOT false
      ORDER BY b.amount_value DESC NULLS LAST
        """
    )
    if _privacy_salt() is not None:
        rows = [PV.mask_balance(row, i) for i, row in enumerate(rows)]
    return {"balances": rows, "count": len(rows)}


@router.get(f"{BASE}/balance-history")
def balance_history(
    days: int = Query(90, ge=1, le=1095),
    currency: str | None = Query(None, max_length=3),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Daily balance trend, optionally filtered to one currency."""
    if currency:
        rows = _rows(
            """
            SELECT as_of_date, currency, sum(amount_value) AS amount_value
              FROM wise_balance_history
             WHERE as_of_date >= current_date - %s::int
               AND currency = %s
          GROUP BY as_of_date, currency
          ORDER BY as_of_date
            """,
            (days, currency.upper()),
        )
    else:
        rows = _rows(
            """
            SELECT as_of_date, currency, sum(amount_value) AS amount_value
              FROM wise_balance_history
             WHERE as_of_date >= current_date - %s::int
          GROUP BY as_of_date, currency
          ORDER BY as_of_date, currency
            """,
            (days,),
        )
    return {"history": rows, "days": days}


@router.get(f"{BASE}/cashflow")
def cashflow(
    days: int = Query(90, ge=1, le=1095),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Money in / out / net per day, from the activity feed."""
    rows = _rows(
        """
        SELECT date_trunc('day', created_on)::date                              AS day,
               coalesce(sum(primary_amount) FILTER (WHERE direction = 'IN'), 0)  AS money_in,
               coalesce(sum(-primary_amount) FILTER (WHERE direction = 'OUT'), 0) AS money_out,
               coalesce(sum(primary_amount), 0)                                  AS net,
               count(*)                                                          AS activity_count
          FROM wise_activities
         WHERE created_on >= now() - (%s::int * interval '1 day')
           AND status = 'COMPLETED'
      GROUP BY 1
      ORDER BY 1
        """,
        (days,),
    )
    return {"cashflow": rows, "days": days}


@router.get(f"{BASE}/fx-exposure")
def fx_exposure(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Holdings split by currency, with a reporting-currency conversion
    where a rate has been synced."""
    reporting = (get_connection_field(PLUGIN_SLUG, "reporting_currency") or "USD").upper()
    rows = _rows(
        """
        SELECT b.currency,
               sum(b.amount_value) AS amount_value,
               max(r.rate)         AS rate,
               CASE WHEN b.currency = %s THEN sum(b.amount_value)
                    ELSE sum(b.amount_value) * max(r.rate)
               END                 AS reporting_value
          FROM wise_balances b
     LEFT JOIN LATERAL (
               SELECT rate FROM wise_rates
                WHERE source_currency = b.currency
                  AND target_currency = %s
             ORDER BY rate_date DESC
                LIMIT 1
          ) r ON true
         WHERE b.visible IS NOT false
      GROUP BY b.currency
      ORDER BY reporting_value DESC NULLS LAST
        """,
        (reporting, reporting),
    )
    return {"exposure": rows, "reporting_currency": reporting}


@router.get(f"{BASE}/activities")
def activities(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    activity_type: str | None = Query(None, max_length=64),
    status: str | None = Query(None, max_length=32),
    currency: str | None = Query(None, max_length=3),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Paginated activity browser. All filters are parameterised."""
    where = ["1=1"]
    params: list[Any] = []
    if activity_type:
        where.append("type = %s")
        params.append(activity_type)
    if status:
        where.append("status = %s")
        params.append(status)
    if currency:
        where.append("primary_currency = %s")
        params.append(currency.upper())

    clause = " AND ".join(where)

    total_row = _one(f"SELECT count(*) AS total FROM wise_activities WHERE {clause}", tuple(params))
    rows = _rows(
        f"""
        SELECT activity_id, type, status, title, description,
               primary_amount, primary_currency,
               secondary_amount, secondary_currency,
               direction, resource_type, resource_id, created_on
          FROM wise_activities
         WHERE {clause}
      ORDER BY created_on DESC NULLS LAST
         LIMIT %s OFFSET %s
        """,
        tuple(params) + (limit, offset),
    )
    salt = _privacy_salt()
    if salt is not None:
        rows = [PV.mask_activity(row, salt) for row in rows]
    return {
        "activities": rows,
        "total": (total_row or {}).get("total", 0),
        "limit": limit,
        "offset": offset,
    }


@router.get(f"{BASE}/activities/filters")
def activity_filters(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Distinct values for the activity browser's filter dropdowns."""
    return {
        "types": [r["type"] for r in _rows(
            "SELECT DISTINCT type FROM wise_activities WHERE type IS NOT NULL ORDER BY type"
        )],
        "statuses": [r["status"] for r in _rows(
            "SELECT DISTINCT status FROM wise_activities WHERE status IS NOT NULL ORDER BY status"
        )],
        "currencies": [r["primary_currency"] for r in _rows(
            "SELECT DISTINCT primary_currency FROM wise_activities "
            "WHERE primary_currency IS NOT NULL ORDER BY primary_currency"
        )],
    }


@router.get(f"{BASE}/fees")
def fees(
    months: int = Query(12, ge=1, le=60),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Wise fee spend per month per source currency."""
    rows = _rows(
        """
        SELECT date_trunc('month', created_on)::date AS month,
               source_currency                       AS currency,
               coalesce(sum(fee_value), 0)           AS fee_total,
               count(*)                              AS transfer_count,
               coalesce(sum(source_value), 0)        AS volume
          FROM wise_transfers
         WHERE created_on >= date_trunc('month', now()) - (%s::int * interval '1 month')
      GROUP BY 1, 2
      ORDER BY 1, 2
        """,
        (months,),
    )
    return {"fees": rows, "months": months}


@router.get(f"{BASE}/transfers")
def transfers(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Transfers with rate and fee, newest first."""
    rows = _rows(
        """
        SELECT transfer_id, status, reference,
               source_currency, source_value,
               target_currency, target_value,
               rate, fee_value, fee_currency,
               created_on, finished_on
          FROM wise_transfers
      ORDER BY created_on DESC NULLS LAST
         LIMIT %s OFFSET %s
        """,
        (limit, offset),
    )
    total = _one("SELECT count(*) AS total FROM wise_transfers") or {}
    salt = _privacy_salt()
    if salt is not None:
        rows = [PV.mask_transfer(row, salt) for row in rows]
    return {"transfers": rows, "total": total.get("total", 0), "limit": limit, "offset": offset}


# ── Home (v0.3.0) ───────────────────────────────────────────────────────────
#
# Built on statement lines, one row per payment: see src/wise_analytics_home.py
# for why (fee lines, the two halves of a conversion) and for the SQL.


def _reporting() -> str:
    value = (get_connection_field(PLUGIN_SLUG, "reporting_currency") or "USD").strip().upper()
    return value[:3] or "USD"


def _sca_blocked() -> list[dict[str, Any]]:
    """Profiles Wise refuses statements for. The `%%` is a literal percent
    sign: psycopg2 formats the statement even with an empty parameter tuple,
    and a single one raises IndexError (the /statements route did, on every
    call, until v0.3.0)."""
    return [
        row["value"]
        for row in _rows("SELECT key, value FROM wise_sync_state WHERE key LIKE 'sca:%%'")
        if isinstance(row.get("value"), dict) and row["value"].get("status") == "SCA_REQUIRED"
    ]


@router.get(f"{BASE}/home")
def home(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Everything the Home tab shows above the transaction list, in one call."""
    rep = _reporting()
    params: dict[str, Any] = {"rep": rep}
    salt = _privacy_salt()
    private = salt is not None
    if private:
        params["salt"] = salt
    try:
        summary = _one(H.summary_sql(private), params) or {}
        flow = _rows(H.flow_sql(private), params)
        payees = _rows(H.payees_sql(private), {**params, "top": 5})
        balance_rows = _rows(H.balances_sql(private), params)
        with get_pg_conn() as conn:           # dates are compared below, so not _jsonify'd first
            cur = DictCursor(conn.cursor())
            cur.execute(H.trend_sql(), {"days": 90})
            trend_rows = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        log_event("error", "Wise home failed",
                  detail={"error": str(exc), "traceback": traceback.format_exc()})
        raise HTTPException(status_code=500, detail="Could not load the Wise home page.") from exc

    today = datetime.now(timezone.utc).date()
    month_ago = today - timedelta(days=30)
    by_balance: dict[int, list[dict[str, Any]]] = {}
    for row in trend_rows:
        by_balance.setdefault(row["balance_id"], []).append(row)

    balances_out: list[dict[str, Any]] = []
    total = 0.0
    total_before: float | None = 0.0
    unconverted: list[str] = []
    for b in balance_rows:
        amount = b.get("amount_value")
        rate = b.get("rep_rate")
        points = by_balance.get(b["balance_id"], [])
        value = amount * rate if amount is not None and rate is not None else None
        if value is None:
            if amount:
                unconverted.append(b["currency"])
        else:
            total += value
        # A balance with no statement line at all has not moved since the
        # backfill start, so it was worth the same 30 days ago.
        before = H.value_on(points, month_ago) if points else amount
        if total_before is not None and rate is not None:
            if before is None:
                total_before = None           # the series starts inside the window
            else:
                total_before += float(before) * rate
        last = b.get("last_date")
        last_day = date.fromisoformat(str(last)[:10]) if last else None
        balances_out.append({
            # Wise's balance number identifies the account; in privacy mode
            # the page gets the card's position instead (it only needs a key).
            "balance_id": (len(balances_out) + 1 if private else b["balance_id"]),
            "currency": b["currency"], "type": b.get("type"),
            "name": (f"Jar {len(balances_out) + 1}" if private and b.get("name") else b.get("name")),
            "amount": amount, "rate": rate, "reporting_value": value,
            "trend": [{"day": p["day"].isoformat(), "value": float(p["running_balance"])} for p in points],
            "last_date": last, "last_kind": b.get("last_kind"), "last_who": b.get("last_who"),
            "idle_days": (today - last_day).days if last_day else None,
            "has_lines": bool(b.get("line_count")),
        })
    for b in balances_out:
        b["share"] = (b["reporting_value"] / total) if total and b["reporting_value"] is not None else None

    # `days` is None for a balance that holds money and has no statement line
    # at all: it has not moved since the backfill start, however long that is.
    idle = [
        {"currency": b["currency"], "amount": b["amount"], "days": b["idle_days"]}
        for b in balances_out
        if b["amount"] and (b["idle_days"] is None or b["idle_days"] >= H.IDLE_DAYS)
    ] if summary.get("movements") else []
    fx_fee, fx_amount = summary.get("fx_fee_90"), summary.get("fx_amount_90")
    blocked = _sca_blocked()
    last_sync = _state("last_sync")
    return {
        "reporting_currency": rep,
        "total": total,
        "total_30d_ago": total_before,
        "unconverted": sorted(set(unconverted)),
        "balances": balances_out,
        "last_30_days": {k: summary.get(k) for k in (
            "in_30", "out_30", "fx_30", "fees_30", "in_count", "out_count", "fx_count", "out_people")},
        "flow": flow,
        "attention": {
            "no_file": summary.get("no_file") or 0,
            "no_note": summary.get("no_note") or 0,
            "payments_12m": summary.get("out_365") or 0,
            "idle": idle,
            "idle_days": H.IDLE_DAYS,
            "fx_cost_pct": (fx_fee / fx_amount * 100) if fx_fee is not None and fx_amount else None,
        },
        "payees": payees,
        "movements": summary.get("movements") or 0,
        "movements_unconverted": summary.get("unconverted") or 0,
        "earliest": summary.get("earliest"),
        "latest": summary.get("latest"),
        "statements_available": not blocked,
        # The stored reason can be Wise's own error text; not shown in privacy mode.
        "blocked_reason": (blocked[0].get("reason") if blocked and not private else None),
        "last_sync_at": last_sync.get("finished_at"),
        "privacy": private,
    }


@router.get(f"{BASE}/transactions")
def transactions(
    q: str = Query("", max_length=200),
    kind: str | None = Query(None, max_length=8),
    currency: str | None = Query(None, max_length=3),
    flags: str | None = Query(None, max_length=64),
    days: int = Query(90, ge=0, le=365),
    who: str | None = Query(None, max_length=300),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Payments, receipts and conversions, one row each, newest first."""
    rep = _reporting()
    totals_sql, rows_sql, params = H.build_transactions_query(
        reporting=rep, q=q, kind=kind, currency=currency, flags=flags,
        days=days, who=who, limit=limit, offset=offset, privacy_salt=_privacy_salt(),
    )
    try:
        totals = _one(totals_sql, params) or {}
        rows = _rows(rows_sql, params)
        if "salt" in params:
            rows = [{**row, "balance_id": None} for row in rows]
    except Exception as exc:
        log_event("error", "Wise transactions failed",
                  detail={"error": str(exc), "traceback": traceback.format_exc()})
        raise HTTPException(status_code=500, detail="Could not load transactions.") from exc
    return {
        "rows": rows,
        "total": totals.get("total", 0),
        "net": totals.get("net", 0),
        "fees": totals.get("fees", 0),
        "unconverted": totals.get("unconverted", 0),
        "reporting_currency": rep,
        "limit": limit,
        "offset": offset,
        "privacy": "salt" in params,
    }


@router.get(f"{BASE}/export")
def export_csv(
    what: str = Query("transactions", max_length=20),
    q: str = Query("", max_length=200),
    kind: str | None = Query(None, max_length=8),
    currency: str | None = Query(None, max_length=3),
    flags: str | None = Query(None, max_length=64),
    days: int = Query(90, ge=0, le=365),
    who: str | None = Query(None, max_length=300),
    identity: str = Depends(_require_analyst),
) -> Response:
    """One CSV file, as a download. See src/wise_analytics_export.py.

    `transactions` goes through the same filter as the list on Home, so the
    file holds exactly the rows the page counts. `lines` is every balance
    line for the period. Both ask the privacy switch, as every data route
    does: with it on, the file is built from the masked rows.
    """
    if what not in X.EXPORTS:
        raise HTTPException(status_code=400, detail=f"Unknown export. Choose one of: {', '.join(X.EXPORTS)}")
    salt = _privacy_salt()
    sql, params = X.build(
        what, reporting=_reporting(), q=q, kind=kind, currency=currency, flags=flags,
        days=days, who=who, privacy_salt=salt,
    )
    try:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(sql, params)
            header = [d[0] for d in cur.description]
            rows = cur.fetchall()
    except Exception as exc:
        log_event("error", "Wise export failed",
                  detail={"what": what, "error": str(exc), "traceback": traceback.format_exc()})
        raise HTTPException(status_code=500, detail="Could not build the export.") from exc
    cut = len(rows) > X.MAX_ROWS
    rows = rows[: X.MAX_ROWS]
    name = X.filename(what, currency, days, datetime.now(timezone.utc).date(), privacy=salt is not None)
    # What left, and how much of it. Never the contents.
    log_event("info", f"Wise export: {what}, {len(rows)} rows", detail={
        "what": what, "rows": len(rows), "currency": currency or "all", "days": days,
        "filtered": bool(q or kind or flags or who), "privacy": salt is not None, "cut_short": cut,
        "by": identity if isinstance(identity, str) else None,
    })
    return Response(
        content=X.csv_text(header, rows).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
            "X-Export-Rows": str(len(rows)),
            "X-Export-Cut-Short": "1" if cut else "0",
        },
    )


# ── Search ──────────────────────────────────────────────────────────────────
#
# One query spanning all three record types, because a single payment shows up
# differently in each: the activity feed has the human-readable title, the
# transfer has the reference and fee, the statement line has the merchant name
# and payment reference. Searching one table misses the match the user typed.
#
# Matching is tsquery OR ILIKE:
#   * websearch_to_tsquery handles bare words, "quoted phrases", `or`, and
#     `-exclusion`, and — critically — never raises on malformed input.
#     to_tsquery would 500 on a stray operator, which in a search box is a
#     bug generator, not an edge case.
#   * ILIKE catches partial words ("amaz" -> "Amazon") that full-text can't,
#     since word-prefix matching alone wouldn't find mid-token fragments.
#     Without pg_trgm (the plugin role cannot CREATE EXTENSION) this half is a
#     sequential scan; fine at this plugin's row counts.

@router.get(f"{BASE}/search")
def search(
    q: str = Query("", max_length=300),
    date_from: str | None = Query(None, max_length=32),
    date_to: str | None = Query(None, max_length=32),
    amount_min: float | None = Query(None),
    amount_max: float | None = Query(None),
    currency: str | None = Query(None, max_length=3),
    direction: str | None = Query(None, max_length=8),
    sources: str | None = Query(None, max_length=64),
    sort: str = Query("relevance", max_length=16),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Search activities, transfers and statement lines in one pass.

    The SQL is built by src/wise_analytics_search.py, which is exercised directly
    against Postgres in the offline harness. This route only executes it.
    """
    # Privacy mode: the text box is not applied. Matching the real text and
    # showing masked rows would still answer "is this name in the account".
    salt = _privacy_salt()
    typed = q.strip()
    if salt is not None:
        q = ""
    count_sql, rows_sql, params = build_search_query(
        q=q,
        date_from=date_from,
        date_to=date_to,
        amount_min=amount_min,
        amount_max=amount_max,
        currency=currency,
        direction=direction,
        sources=sources,
        sort=sort,
        limit=limit,
        offset=offset,
    )

    try:
        total_row = _one(count_sql, tuple(params))
        rows = _rows(rows_sql, tuple(params + [limit, offset]))
    except Exception as exc:
        # A malformed date filter is the likely cause. Answer 400 with
        # something the user can act on rather than a 500.
        log_event("warning", "Wise search failed", detail={"error": str(exc), "q": q})
        raise HTTPException(
            status_code=400,
            detail="Could not run that search. Check any date filters are YYYY-MM-DD.",
        ) from exc

    if salt is not None:
        rows = [PV.mask_search(row, salt) for row in rows]
    return {
        "results": rows,
        "total": (total_row or {}).get("total", 0),
        "limit": limit,
        "offset": offset,
        "query": q.strip(),
        "privacy": salt is not None,
        "text_ignored": salt is not None and bool(typed),
    }


@router.get(f"{BASE}/search/facets")
def search_facets(_: str = Depends(_require_analyst)) -> dict[str, Any]:
    """Filter options plus the searchable date range, for the search UI."""
    currencies = _rows(
        """
        SELECT DISTINCT currency FROM (
            SELECT primary_currency AS currency FROM wise_activities
            UNION SELECT source_currency FROM wise_transfers
            UNION SELECT currency FROM wise_statement_lines
        ) c
        WHERE currency IS NOT NULL
        ORDER BY currency
        """
    )
    span = _one(
        """
        SELECT min(occurred_at) AS earliest, max(occurred_at) AS latest FROM (
            SELECT created_on AS occurred_at FROM wise_activities
            UNION ALL SELECT created_on FROM wise_transfers
            UNION ALL SELECT line_date FROM wise_statement_lines
        ) s
        """
    ) or {}
    counts = _one(
        """
        SELECT (SELECT count(*) FROM wise_activities)      AS activity,
               (SELECT count(*) FROM wise_transfers)       AS transfer,
               (SELECT count(*) FROM wise_statement_lines) AS statement
        """
    ) or {}
    return {
        "currencies": [row["currency"] for row in currencies],
        "directions": ["IN", "OUT"],
        "earliest": span.get("earliest"),
        "latest": span.get("latest"),
        "counts": counts,
    }


@router.get(f"{BASE}/statements")
def statements(
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    _: str = Depends(_require_analyst),
) -> dict[str, Any]:
    """Statement lines, plus an explicit availability flag.

    When SCA blocks statements the table is legitimately empty. The flag and
    reason let the UI explain that instead of rendering a blank panel.
    """
    blocked = _sca_blocked()
    rows = _rows(
        """
        SELECT s.reference_number, s.balance_id, s.currency, s.line_type,
               s.line_date, s.amount_value, s.fee_value,
               s.running_balance_value, s.exchange_rate,
               s.description, s.merchant_name, s.payment_reference
          FROM wise_statement_lines s
      ORDER BY s.line_date DESC NULLS LAST
         LIMIT %s OFFSET %s
        """,
        (limit, offset),
    )
    salt = _privacy_salt()
    if salt is not None:
        rows = [PV.mask_statement(row, salt) for row in rows]
    return {
        "lines": rows,
        "available": not blocked,
        "blocked_reason": (blocked[0].get("reason") if blocked and salt is None else None),
        "limit": limit,
        "offset": offset,
    }
