"""
src/wise_analytics_sync.py — Sync script for the Wise plugin.

Subclasses BaseSyncScript so every invocation gets a job_runs row,
heartbeat support and cancel-check support automatically.

Run order, and why:

  1. profiles      — everything else is keyed on a profile id, and the
                     profile's registration country decides whether
                     statements are reachable at all.
  2. balances      — current snapshot, plus a daily history row so the
                     plugin accumulates the history Wise doesn't expose.
  3. total funds   — net worth in the reporting currency.
  4. activities    — the money-movement feed, incremental on a per-profile
                     watermark. The only enumeration of transfers Wise offers.
  5. transfers     — detail fetched per-id for TRANSFER activities we haven't
                     already stored. This is where fee and rate live.
  6. statements    — accounting-grade lines, SCA-gated. A 403 here is
                     recorded and skipped, never fatal.
  7. rates         — daily close per held currency against the reporting
                     currency, for FX exposure.

Every phase is wrapped so one failing phase degrades the run to partial
rather than losing the phases that already succeeded. A sync that writes
balances but can't reach statements is far more useful than one that
writes nothing.

Filename is slug-prefixed per G-1.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

# src/ on sys.path so sibling slug-prefixed modules import cleanly no matter
# how the loader invoked this file.
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# SDK imports are bare on purpose. A try/except ImportError here would demote
# a hard load failure into a None-shaped crash later; the plugin loader
# already surfaces import errors in /system/logs?source=plugin_loader.
from nousviz_sdk.sync import BaseSyncScript
from nousviz_sdk.jobs import heartbeat, check_cancelled
from nousviz_sdk import (
    get_pg_conn,
    get_credential,
    get_connection_field,
    log_event,
)

from wise_analytics_client import (
    DEFAULT_API_VERSION,
    DEFAULT_BASE_URL,
    STATEMENT_MAX_WINDOW_DAYS,
    WiseClient,
    WiseScaRequired,
    is_sca_exempt,
)
import wise_analytics_parsers as P


PLUGIN_SLUG = "wise-analytics"

# Cap on transfer-detail lookups per run. Each is its own HTTP call, so a
# first sync over a busy account could otherwise fire thousands. The
# remainder is picked up by the next run — the query that selects them is
# "activities with no matching transfer row", which drains naturally.
MAX_TRANSFER_LOOKUPS_PER_RUN = 500


class WiseSync(BaseSyncScript):
    """One run = incremental refresh of every Wise dataset we can reach."""

    plugin_id = PLUGIN_SLUG

    def run(self, since: str | None = None) -> dict[str, Any]:
        api_token = get_credential(PLUGIN_SLUG, "api_token") or ""
        base_url = get_connection_field(PLUGIN_SLUG, "base_url") or DEFAULT_BASE_URL
        api_version = get_connection_field(PLUGIN_SLUG, "api_version") or DEFAULT_API_VERSION
        backfill_days = _int_field("backfill_days", 365)
        reporting_currency = (
            get_connection_field(PLUGIN_SLUG, "reporting_currency") or "USD"
        ).upper()

        if not api_token:
            raise RuntimeError(
                "No Wise API token configured. Save a personal API token on the "
                "Settings tab first."
            )

        client = WiseClient(api_token, base_url=base_url, api_version=api_version)

        counts: dict[str, int] = {}
        errors: list[str] = []
        sca_blocked: list[str] = []

        # ── 1. Profiles ─────────────────────────────────────────────────
        profiles = client.list_profiles()
        counts["profiles"] = self._store_profiles(profiles)
        heartbeat(progress={"phase": "profiles", "rows_written": counts["profiles"]})
        self._log("info", f"Synced {counts['profiles']} Wise profile(s)")

        if not profiles:
            raise RuntimeError(
                "Wise returned no profiles for this token. The token may belong "
                "to a different account than expected."
            )

        for profile in profiles:
            if check_cancelled():
                self._log("warning", "Sync cancelled by operator")
                return {"rows_synced": sum(counts.values()), "cancelled": True}

            profile_id = profile.get("id")
            if not profile_id:
                continue
            country = P.profile_country(profile)
            label = P.profile_display_name(profile) or str(profile_id)

            # ── 2. Balances + history ───────────────────────────────────
            balances: list[dict[str, Any]] = []
            try:
                balances = client.list_balances(profile_id)
                written = self._store_balances(profile_id, balances)
                counts["balances"] = counts.get("balances", 0) + written
                counts["balance_history"] = counts.get(
                    "balance_history", 0
                ) + self._store_balance_history(profile_id, balances)
                heartbeat(progress={"phase": "balances", "profile": label})
            except Exception as exc:
                errors.append(f"balances[{label}]: {exc}")
                self._log("error", f"Balance sync failed for {label}", {"error": str(exc)})

            # ── 3. Total funds ──────────────────────────────────────────
            try:
                funds = client.get_total_funds(profile_id, reporting_currency)
                self._set_state(
                    f"total_funds:{profile_id}",
                    {
                        "currency": reporting_currency,
                        "value": _jsonable(funds.get("totalValue") or funds.get("value")),
                        "raw": funds,
                        "checked_at": _now_iso(),
                    },
                )
            except Exception as exc:
                # Non-fatal: this is one KPI, not the dataset.
                self._log(
                    "warning",
                    f"Total funds unavailable for {label}",
                    {"error": str(exc), "currency": reporting_currency},
                )

            # ── 4. Activities ───────────────────────────────────────────
            try:
                written = self._sync_activities(
                    client, profile_id, backfill_days=backfill_days, label=label
                )
                counts["activities"] = counts.get("activities", 0) + written
            except Exception as exc:
                errors.append(f"activities[{label}]: {exc}")
                self._log("error", f"Activity sync failed for {label}", {"error": str(exc)})

            # ── 5. Transfer detail ──────────────────────────────────────
            try:
                written = self._sync_transfer_details(client, profile_id)
                counts["transfers"] = counts.get("transfers", 0) + written
            except Exception as exc:
                errors.append(f"transfers[{label}]: {exc}")
                self._log("error", f"Transfer detail failed for {label}", {"error": str(exc)})

            # ── 6. Statements (SCA-gated) ───────────────────────────────
            try:
                written, blocked = self._sync_statements(
                    client,
                    profile_id,
                    balances,
                    backfill_days=backfill_days,
                    country=country,
                    label=label,
                )
                counts["statement_lines"] = counts.get("statement_lines", 0) + written
                if blocked:
                    sca_blocked.append(label)
            except Exception as exc:
                errors.append(f"statements[{label}]: {exc}")
                self._log("error", f"Statement sync failed for {label}", {"error": str(exc)})

        # ── 7. Rates ────────────────────────────────────────────────────
        try:
            counts["rates"] = self._sync_rates(client, reporting_currency)
        except Exception as exc:
            self._log("warning", "Rate sync failed", {"error": str(exc)})

        total = sum(counts.values())
        self._set_state(
            "last_sync",
            {
                "rows_written": total,
                "counts": counts,
                "errors": errors,
                "sca_blocked_profiles": sca_blocked,
                "finished_at": _now_iso(),
            },
        )

        summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        if errors:
            self._log("warning", f"Wise sync finished with {len(errors)} phase error(s): {summary}")
        else:
            self._log("info", f"Wise sync complete: {summary}")

        return {
            "rows_synced": total,
            "counts": counts,
            "errors": errors,
            "sca_blocked_profiles": sca_blocked,
        }

    # ── Profiles ────────────────────────────────────────────────────────

    def _store_profiles(self, profiles: list[dict[str, Any]]) -> int:
        if not profiles:
            return 0
        rows = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for profile in profiles:
                profile_id = profile.get("id")
                if not profile_id:
                    continue
                cur.execute(
                    """
                    INSERT INTO wise_profiles (
                        profile_id, public_id, user_id, type, full_name,
                        business_name, email, country_code, current_state,
                        created_on, raw_data, synced_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
                    ON CONFLICT (profile_id) DO UPDATE SET
                        public_id     = EXCLUDED.public_id,
                        user_id       = EXCLUDED.user_id,
                        type          = EXCLUDED.type,
                        full_name     = EXCLUDED.full_name,
                        business_name = EXCLUDED.business_name,
                        email         = EXCLUDED.email,
                        country_code  = EXCLUDED.country_code,
                        current_state = EXCLUDED.current_state,
                        created_on    = EXCLUDED.created_on,
                        raw_data      = EXCLUDED.raw_data,
                        synced_at     = now()
                    """,
                    (
                        profile_id,
                        profile.get("publicId"),
                        profile.get("userId"),
                        profile.get("type"),
                        P.profile_display_name(profile),
                        profile.get("businessName") or profile.get("name"),
                        profile.get("email"),
                        P.profile_country(profile),
                        profile.get("currentState"),
                        P.parse_timestamp(profile.get("createdAt")),
                        json.dumps(profile, default=str),
                    ),
                )
                rows += 1
            conn.commit()
        return rows

    # ── Balances ────────────────────────────────────────────────────────

    def _store_balances(self, profile_id: int, balances: list[dict[str, Any]]) -> int:
        if not balances:
            return 0
        rows = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for bal in balances:
                balance_id = bal.get("id")
                if not balance_id:
                    continue
                amount, _ = P.money(bal.get("amount"))
                reserved, _ = P.money(bal.get("reservedAmount"))
                cash, _ = P.money(bal.get("cashAmount"))
                worth, _ = P.money(bal.get("totalWorth"))
                cur.execute(
                    """
                    INSERT INTO wise_balances (
                        balance_id, profile_id, currency, type, name,
                        investment_state, amount_value, reserved_value,
                        cash_value, total_worth_value, visible,
                        creation_time, modification_time, raw_data, synced_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
                    ON CONFLICT (balance_id) DO UPDATE SET
                        profile_id        = EXCLUDED.profile_id,
                        currency          = EXCLUDED.currency,
                        type              = EXCLUDED.type,
                        name              = EXCLUDED.name,
                        investment_state  = EXCLUDED.investment_state,
                        amount_value      = EXCLUDED.amount_value,
                        reserved_value    = EXCLUDED.reserved_value,
                        cash_value        = EXCLUDED.cash_value,
                        total_worth_value = EXCLUDED.total_worth_value,
                        visible           = EXCLUDED.visible,
                        modification_time = EXCLUDED.modification_time,
                        raw_data          = EXCLUDED.raw_data,
                        synced_at         = now()
                    """,
                    (
                        balance_id,
                        profile_id,
                        bal.get("currency"),
                        bal.get("type"),
                        bal.get("name"),
                        bal.get("investmentState"),
                        amount,
                        reserved,
                        cash,
                        worth,
                        bal.get("visible", True),
                        P.parse_timestamp(bal.get("creationTime")),
                        P.parse_timestamp(bal.get("modificationTime")),
                        json.dumps(bal, default=str),
                    ),
                )
                rows += 1
            conn.commit()
        return rows

    def _store_balance_history(self, profile_id: int, balances: list[dict[str, Any]]) -> int:
        """Snapshot today's balances.

        Wise exposes no historical-balance endpoint, so the only way to have
        a balance trend is to accumulate one. PK on (balance_id, as_of_date)
        means several syncs in a day update the same row — last write wins.
        """
        if not balances:
            return 0
        today = datetime.now(timezone.utc).date()
        rows = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for bal in balances:
                balance_id = bal.get("id")
                if not balance_id:
                    continue
                amount, _ = P.money(bal.get("amount"))
                worth, _ = P.money(bal.get("totalWorth"))
                cur.execute(
                    """
                    INSERT INTO wise_balance_history (
                        balance_id, as_of_date, profile_id, currency, type,
                        amount_value, total_worth_value, recorded_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s, now())
                    ON CONFLICT (balance_id, as_of_date) DO UPDATE SET
                        amount_value      = EXCLUDED.amount_value,
                        total_worth_value = EXCLUDED.total_worth_value,
                        recorded_at       = now()
                    """,
                    (
                        balance_id,
                        today,
                        profile_id,
                        bal.get("currency"),
                        bal.get("type"),
                        amount,
                        worth,
                    ),
                )
                rows += 1
            conn.commit()
        return rows

    # ── Activities ──────────────────────────────────────────────────────

    def _sync_activities(
        self, client: WiseClient, profile_id: int, *, backfill_days: int, label: str
    ) -> int:
        """Pull the activity feed incrementally.

        Watermark is the newest `created_on` already stored, rewound by one
        day. The rewind matters: activities mutate after creation (a transfer
        goes IN_PROGRESS → COMPLETED) and `since` filters on creation time,
        so a strict watermark would freeze rows at their first-seen status.
        """
        state_key = f"activities:{profile_id}"
        watermark = self._get_state(state_key).get("watermark")

        if watermark:
            start = P.parse_timestamp(watermark)
            start = (start - timedelta(days=1)) if start else None
        else:
            start = datetime.now(timezone.utc) - timedelta(days=backfill_days)

        since_iso = P.iso_utc(start) if start else None
        self._log(
            "info",
            f"Fetching activities for {label}",
            {"since": since_iso, "mode": "incremental" if watermark else "backfill"},
        )

        batch: list[dict[str, Any]] = []
        written = 0
        newest: datetime | None = None

        for activity in client.iter_activities(profile_id, since=since_iso):
            created = P.parse_timestamp(activity.get("createdOn"))
            if created and (newest is None or created > newest):
                newest = created

            batch.append(activity)
            if len(batch) >= 200:
                written += self._store_activities(profile_id, batch)
                batch = []
                heartbeat(progress={"phase": "activities", "rows_written": written})
                if check_cancelled():
                    self._log("warning", "Activity sync cancelled by operator")
                    return written

        if batch:
            written += self._store_activities(profile_id, batch)

        if newest:
            self._set_state(state_key, {"watermark": P.iso_utc(newest), "updated_at": _now_iso()})

        return written

    def _store_activities(self, profile_id: int, activities: list[dict[str, Any]]) -> int:
        rows = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for act in activities:
                activity_id = act.get("id")
                if not activity_id:
                    continue

                primary_raw = act.get("primaryAmount")
                secondary_raw = act.get("secondaryAmount")
                primary_value, primary_ccy = P.parse_amount(primary_raw)
                secondary_value, secondary_ccy = P.parse_amount(secondary_raw)

                resource = act.get("resource") if isinstance(act.get("resource"), dict) else {}
                resource_id = resource.get("id")

                parsed = {
                    "title": P.strip_html(act.get("title")),
                    "description": P.strip_html(act.get("description")),
                    "direction": P.direction_for(primary_value, act.get("type")),
                    "primary_currency": primary_ccy,
                    "secondary_currency": secondary_ccy,
                    "resource_type": resource.get("type"),
                    "resource_id": str(resource_id) if resource_id is not None else None,
                    "created_on": P.parse_timestamp(act.get("createdOn")),
                }

                cur.execute(
                    """
                    INSERT INTO wise_activities (
                        activity_id, profile_id, type, status, title, description,
                        primary_amount_raw, primary_amount, primary_currency,
                        secondary_amount_raw, secondary_amount, secondary_currency,
                        direction, resource_type, resource_id,
                        created_on, updated_on, search_text, raw_data, synced_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
                    ON CONFLICT (activity_id) DO UPDATE SET
                        status               = EXCLUDED.status,
                        title                = EXCLUDED.title,
                        description          = EXCLUDED.description,
                        primary_amount_raw   = EXCLUDED.primary_amount_raw,
                        primary_amount       = EXCLUDED.primary_amount,
                        primary_currency     = EXCLUDED.primary_currency,
                        secondary_amount_raw = EXCLUDED.secondary_amount_raw,
                        secondary_amount     = EXCLUDED.secondary_amount,
                        secondary_currency   = EXCLUDED.secondary_currency,
                        direction            = EXCLUDED.direction,
                        updated_on           = EXCLUDED.updated_on,
                        search_text          = EXCLUDED.search_text,
                        raw_data             = EXCLUDED.raw_data,
                        synced_at            = now()
                    """,
                    (
                        activity_id,
                        profile_id,
                        act.get("type"),
                        act.get("status"),
                        parsed["title"],
                        parsed["description"],
                        primary_raw,
                        primary_value,
                        primary_ccy,
                        secondary_raw,
                        secondary_value,
                        secondary_ccy,
                        parsed["direction"],
                        parsed["resource_type"],
                        parsed["resource_id"],
                        parsed["created_on"],
                        P.parse_timestamp(act.get("updatedOn")),
                        P.activity_search_text(act, parsed),
                        json.dumps(act, default=str),
                    ),
                )
                rows += 1
            conn.commit()
        return rows

    # ── Transfer detail ─────────────────────────────────────────────────

    def _sync_transfer_details(self, client: WiseClient, profile_id: int) -> int:
        """Fetch detail for transfers seen in activities but not yet stored.

        Capped per run. The selection is "activities referencing a transfer
        with no matching wise_transfers row", so an uncaught remainder is
        simply picked up next run rather than lost.
        """
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT DISTINCT a.resource_id
                  FROM wise_activities a
             LEFT JOIN wise_transfers t
                    -- Compare as text: resource_id is TEXT and Postgres may
                    -- evaluate the join before the regex filter, so casting it
                    -- to BIGINT here would error on a non-numeric id.
                    ON t.transfer_id::text = a.resource_id
                 WHERE a.profile_id = %s
                   AND a.resource_id ~ '^[0-9]+$'
                   AND (a.resource_type = 'TRANSFER' OR a.type = 'TRANSFER')
                   -- Re-fetch until the transfer reaches a terminal state, so
                   -- an in-flight transfer's final rate and fee get recorded.
                   AND (t.transfer_id IS NULL
                        OR t.status IS NULL
                        OR t.status NOT IN ('outgoing_payment_sent', 'cancelled', 'funds_refunded'))
              ORDER BY a.resource_id DESC
                 LIMIT %s
                """,
                (profile_id, MAX_TRANSFER_LOOKUPS_PER_RUN),
            )
            pending = [row[0] for row in cur.fetchall()]

        written = 0
        for index, transfer_id in enumerate(pending):
            if check_cancelled():
                self._log("warning", "Transfer detail sync cancelled by operator")
                break
            try:
                detail = client.get_transfer(transfer_id)
            except Exception as exc:
                # One inaccessible transfer must not sink the phase.
                self._log(
                    "warning",
                    f"Could not fetch transfer {transfer_id}",
                    {"error": str(exc)},
                )
                continue
            written += self._store_transfer(detail)
            if index % 25 == 0:
                heartbeat(progress={"phase": "transfers", "rows_written": written})

        return written

    def _store_transfer(self, detail: dict[str, Any]) -> int:
        transfer_id = detail.get("id")
        if not transfer_id:
            return 0

        details_node = detail.get("details") if isinstance(detail.get("details"), dict) else {}

        parsed = {
            "recipient_name": _recipient_name(detail),
            "created_on": P.parse_timestamp(detail.get("created")),
        }

        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO wise_transfers (
                    transfer_id, profile_id, status, reference,
                    source_currency, source_value, target_currency, target_value,
                    rate, fee_value, fee_currency, target_account_id,
                    recipient_name, quote_id, created_on, finished_on,
                    search_text, raw_data, synced_at
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
                ON CONFLICT (transfer_id) DO UPDATE SET
                    status          = EXCLUDED.status,
                    reference       = EXCLUDED.reference,
                    source_currency = EXCLUDED.source_currency,
                    source_value    = EXCLUDED.source_value,
                    target_currency = EXCLUDED.target_currency,
                    target_value    = EXCLUDED.target_value,
                    rate            = EXCLUDED.rate,
                    fee_value       = EXCLUDED.fee_value,
                    fee_currency    = EXCLUDED.fee_currency,
                    recipient_name  = EXCLUDED.recipient_name,
                    finished_on     = EXCLUDED.finished_on,
                    search_text     = EXCLUDED.search_text,
                    raw_data        = EXCLUDED.raw_data,
                    synced_at       = now()
                """,
                (
                    transfer_id,
                    detail.get("business") or detail.get("profile"),
                    detail.get("status"),
                    details_node.get("reference"),
                    detail.get("sourceCurrency"),
                    _dec(detail.get("sourceValue")),
                    detail.get("targetCurrency"),
                    _dec(detail.get("targetValue")),
                    _dec(detail.get("rate")),
                    _dec(detail.get("fee")),
                    detail.get("sourceCurrency"),
                    detail.get("targetAccount"),
                    parsed["recipient_name"],
                    str(detail.get("quoteUuid") or detail.get("quote") or "") or None,
                    parsed["created_on"],
                    P.parse_timestamp(detail.get("dateFunded") or detail.get("finished")),
                    P.transfer_search_text(detail, parsed),
                    json.dumps(detail, default=str),
                ),
            )
            conn.commit()
        return 1

    # ── Statements (SCA-gated) ──────────────────────────────────────────

    def _sync_statements(
        self,
        client: WiseClient,
        profile_id: int,
        balances: list[dict[str, Any]],
        *,
        backfill_days: int,
        country: str | None,
        label: str,
    ) -> tuple[int, bool]:
        """Pull statement lines per balance, in <=469-day windows.

        Returns (rows_written, sca_blocked).

        A 403 is a documented, expected outcome for profiles registered
        outside US/CA/AU/NZ/SG/MY. It is recorded in sync state so the UI can
        explain the empty panel, and the phase returns cleanly.
        """
        statement_type = get_connection_field(PLUGIN_SLUG, "statement_type") or "FLAT"

        if country and not is_sca_exempt(country):
            # Don't spend a request proving what Wise already documents.
            self._set_state(
                f"sca:{profile_id}",
                {
                    "status": "SCA_REQUIRED",
                    "country": country,
                    "reason": (
                        f"Wise requires SCA for balance statements on profiles "
                        f"registered in {country}. Exempt regions: US, CA, AU, "
                        f"NZ, SG, MY."
                    ),
                    "checked_at": _now_iso(),
                },
            )
            self._log(
                "info",
                f"Skipping statements for {label} — SCA required for country {country}",
            )
            return 0, True

        written = 0
        blocked = False
        now = datetime.now(timezone.utc)

        for bal in balances:
            balance_id = bal.get("id")
            currency = bal.get("currency")
            if not balance_id or not currency:
                continue

            state_key = f"statement:{balance_id}"
            state = self._get_state(state_key)
            watermark = P.parse_timestamp(state.get("watermark"))
            start = watermark - timedelta(days=1) if watermark else now - timedelta(days=backfill_days)

            for window_start, window_end in _windows(start, now, STATEMENT_MAX_WINDOW_DAYS):
                if check_cancelled():
                    return written, blocked
                try:
                    statement = client.get_balance_statement(
                        profile_id,
                        balance_id,
                        currency=currency,
                        interval_start=P.iso_utc(window_start),
                        interval_end=P.iso_utc(window_end),
                        statement_type=statement_type,
                    )
                except WiseScaRequired as exc:
                    blocked = True
                    self._set_state(
                        f"sca:{profile_id}",
                        {
                            "status": "SCA_REQUIRED",
                            "country": country,
                            "reason": str(exc),
                            "checked_at": _now_iso(),
                        },
                    )
                    self._log(
                        "info",
                        f"Statements unavailable for {label} — SCA required",
                        {"balance_id": balance_id, "currency": currency},
                    )
                    return written, blocked

                written += self._store_statement_lines(
                    profile_id, balance_id, currency, statement
                )
                heartbeat(progress={"phase": "statements", "rows_written": written})

            self._set_state(
                state_key,
                {"watermark": P.iso_utc(now), "status": "OK", "updated_at": _now_iso()},
            )

        self._set_state(
            f"sca:{profile_id}",
            {"status": "OK", "country": country, "checked_at": _now_iso()},
        )
        return written, blocked

    def _store_statement_lines(
        self,
        profile_id: int,
        balance_id: int,
        currency: str,
        statement: dict[str, Any],
    ) -> int:
        transactions = statement.get("transactions") or []
        if not transactions:
            return 0

        rows = 0
        with get_pg_conn() as conn:
            cur = conn.cursor()
            for line in transactions:
                amount, amount_ccy = P.money(line.get("amount"))
                fee, fee_ccy = P.money(line.get("totalFees"))
                running, _ = P.money(line.get("runningBalance"))
                details = line.get("details") if isinstance(line.get("details"), dict) else {}
                exchange = line.get("exchangeDetails") if isinstance(line.get("exchangeDetails"), dict) else {}
                merchant = details.get("merchant") if isinstance(details.get("merchant"), dict) else {}

                parsed = {
                    "description": P.strip_html(details.get("description")),
                    "merchant_name": merchant.get("name"),
                    "payment_reference": details.get("paymentReference") or details.get("reference"),
                    "detail_type": details.get("type"),
                    "currency": currency,
                    "amount_value": amount,
                    "fee_value": fee,
                    "line_date": P.parse_timestamp(line.get("date")),
                }

                cur.execute(
                    """
                    INSERT INTO wise_statement_lines (
                        reference_number, balance_id, profile_id, currency,
                        line_type, line_date, amount_value, amount_currency,
                        fee_value, fee_currency, running_balance_value,
                        exchange_rate, detail_type, description, merchant_name,
                        payment_reference, search_text, raw_data, synced_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
                    ON CONFLICT (balance_id, reference_number)
                        WHERE reference_number IS NOT NULL
                    DO UPDATE SET
                        line_type             = EXCLUDED.line_type,
                        line_date             = EXCLUDED.line_date,
                        amount_value          = EXCLUDED.amount_value,
                        fee_value             = EXCLUDED.fee_value,
                        running_balance_value = EXCLUDED.running_balance_value,
                        exchange_rate         = EXCLUDED.exchange_rate,
                        description           = EXCLUDED.description,
                        merchant_name         = EXCLUDED.merchant_name,
                        payment_reference     = EXCLUDED.payment_reference,
                        search_text           = EXCLUDED.search_text,
                        raw_data              = EXCLUDED.raw_data,
                        synced_at             = now()
                    """,
                    (
                        # Wise omits referenceNumber on some line types. Without
                        # a stable key those lines would duplicate on every
                        # re-sync of an overlapping window, so synthesise one
                        # from the line's own content — same line in, same key out.
                        _line_reference(line, balance_id),
                        balance_id,
                        profile_id,
                        currency,
                        line.get("type"),
                        parsed["line_date"],
                        amount,
                        amount_ccy,
                        fee,
                        fee_ccy,
                        running,
                        _dec(exchange.get("rate")),
                        parsed["detail_type"],
                        parsed["description"],
                        parsed["merchant_name"],
                        parsed["payment_reference"],
                        P.statement_search_text(line, parsed),
                        json.dumps(line, default=str),
                    ),
                )
                rows += 1
            conn.commit()
        return rows

    # ── Rates ───────────────────────────────────────────────────────────

    def _sync_rates(self, client: WiseClient, reporting_currency: str) -> int:
        """Today's rate from each held currency into the reporting currency."""
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT currency FROM wise_balances WHERE currency IS NOT NULL")
            currencies = [row[0] for row in cur.fetchall()]

        today = datetime.now(timezone.utc).date()
        rows = 0

        for source in currencies:
            if source == reporting_currency:
                continue
            try:
                payload = client.get_rates(source=source, target=reporting_currency)
            except Exception as exc:
                self._log(
                    "warning",
                    f"Rate lookup failed {source}->{reporting_currency}",
                    {"error": str(exc)},
                )
                continue

            entries = payload if isinstance(payload, list) else [payload]
            for entry in entries:
                rate = _dec(entry.get("rate"))
                if rate is None:
                    continue
                with get_pg_conn() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        """
                        INSERT INTO wise_rates (
                            source_currency, target_currency, rate_date, rate, fetched_at
                        )
                        VALUES (%s,%s,%s,%s, now())
                        ON CONFLICT (source_currency, target_currency, rate_date)
                        DO UPDATE SET rate = EXCLUDED.rate, fetched_at = now()
                        """,
                        (source, reporting_currency, today, rate),
                    )
                    conn.commit()
                rows += 1
                break  # one rate per pair per day is enough

        return rows

    # ── Sync state helpers ──────────────────────────────────────────────

    def _get_state(self, key: str) -> dict[str, Any]:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT value FROM wise_sync_state WHERE key = %s", (key,))
            row = cur.fetchone()
        if not row or not row[0]:
            return {}
        return row[0] if isinstance(row[0], dict) else json.loads(row[0])

    def _set_state(self, key: str, value: dict[str, Any]) -> None:
        with get_pg_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO wise_sync_state (key, value, updated_at)
                VALUES (%s, %s::jsonb, now())
                ON CONFLICT (key) DO UPDATE SET
                    value = EXCLUDED.value,
                    updated_at = now()
                """,
                (key, json.dumps(value, default=str)),
            )
            conn.commit()

    def _log(self, level: str, message: str, detail: dict | None = None) -> None:
        log_event(level, message, detail=detail)


# ── Module helpers ──────────────────────────────────────────────────────────


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _line_reference(line: dict[str, Any], balance_id: int) -> str:
    """Stable key for a statement line.

    Prefers Wise's own referenceNumber. When absent, hashes the line's
    content so the same line always produces the same key and the ON
    CONFLICT upsert stays idempotent across overlapping statement windows.
    """
    reference = line.get("referenceNumber")
    if reference:
        return str(reference)
    digest = hashlib.sha256(
        json.dumps({"balance_id": balance_id, "line": line}, sort_keys=True, default=str).encode()
    ).hexdigest()
    return f"sha256:{digest[:40]}"


def _recipient_name(detail: dict[str, Any]) -> str | None:
    """Best-effort recipient name from a transfer detail response.

    Wise's transfer object identifies the recipient by `targetAccount` id
    rather than by name, and the name — when present at all — has appeared
    under several keys across API versions. Recipient *accounts* live behind
    `/accounts`, which the endpoint reference marks UserToken-only, so it
    cannot be joined for the name either.

    Every path here is checked defensively and the whole thing degrades to
    None. Verify against a live response before relying on it; if the name
    turns out to live somewhere else entirely, this is the one place to fix.
    """
    for key in ("targetAccountName", "recipientName"):
        value = detail.get(key)
        if value:
            return str(value)

    for container_key in ("details", "targetAccountDetails", "recipient"):
        container = detail.get(container_key)
        if not isinstance(container, dict):
            continue
        for key in ("accountHolderName", "name", "recipientName", "fullName"):
            value = container.get(key)
            if value:
                return str(value)
    return None


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _jsonable(value: Any) -> Any:
    return float(value) if isinstance(value, Decimal) else value


def _int_field(name: str, default: int) -> int:
    raw = get_connection_field(PLUGIN_SLUG, name)
    try:
        return int(str(raw).strip()) if raw not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _windows(start: datetime, end: datetime, max_days: int):
    """Split [start, end] into chunks no longer than Wise's 469-day cap."""
    if start >= end:
        return
    cursor = start
    span = timedelta(days=max_days)
    while cursor < end:
        window_end = min(cursor + span, end)
        yield cursor, window_end
        cursor = window_end


if __name__ == "__main__":
    WiseSync().main()
