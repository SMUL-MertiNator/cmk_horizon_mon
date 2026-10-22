#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag.py - Checkmk agent_based check plugin
# Version 0.1.6 - Checkmk 2.4 / agent_based API v2
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_uag.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.

import time
from collections.abc import Mapping
from typing import Any

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    Metric,
    Result,
    Service,
    State,
    StringTable,
    get_value_store,
    render,
)

SECTION = "horizon_mon_uag"
ERROR_KEY = "**ERROR**"
EXPECTED_COLUMNS = 17

COLUMNS = (
    "name", "status", "type", "address", "version", "internal",
    "active", "blast", "pcoip", "cert_valid", "cert_days",
    "cert_reasons", "unrec_blast", "unrec_pcoip", "unrec_tunnel",
    "unrec_xmlapi", "last_updated",
)


CERT_WARN_DAYS = 30.0
CERT_CRIT_DAYS = 7.0
OCSP_FAILED_REASON = "OCSPSTATUS=FAILED"
CERT_CHANGE_TOLERANCE_DAYS = 2.0
STORE_EXPIRY = "cert_expiry_ts"
STORE_SINCE = "cert_tracking_since_ts"
STORE_CHANGED = "cert_change_detected_ts"

OPTIONAL_COUNTERS = (
    ("blast", "horizon_uag_blast_connections", "Blast connections"),
    ("pcoip", "horizon_uag_pcoip_connections", "PCoIP connections"),
    ("unrec_blast", "horizon_uag_unrecognized_blast", "Unrecognized Blast requests"),
    ("unrec_pcoip", "horizon_uag_unrecognized_pcoip", "Unrecognized PCoIP requests"),
    ("unrec_tunnel", "horizon_uag_unrecognized_tunnel", "Unrecognized tunnel requests"),
    ("unrec_xmlapi", "horizon_uag_unrecognized_xmlapi", "Unrecognized XML API requests"),
)

def _as_float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

def parse_horizon_mon_uag(string_table: StringTable) -> dict[str, dict[str, str]]:

    parsed: dict[str, dict[str, str]] = {}
    for row in string_table:
        fields = [str(field).strip() for field in row]

        if len(fields) == 1 and "|" in fields[0]:
            fields = [part.strip() for part in fields[0].split("|")]
        if not fields or not fields[0] or fields[0].lower() == "name":
            continue
        if fields[0].upper() == "ERROR":
            parsed[ERROR_KEY] = {
                "error": "|".join(fields[1:]) or "UAG collection failed"
            }
            continue
        if len(fields) != EXPECTED_COLUMNS:
            continue
        parsed[fields[0]] = dict(zip(COLUMNS, fields))
    return parsed

agent_section_horizon_mon_uag = AgentSection(
    name=SECTION,
    parse_function=parse_horizon_mon_uag,
)

def discover_horizon_mon_uag(section: Mapping[str, Mapping[str, str]]) -> DiscoveryResult:
    for name in section:
        if name != ERROR_KEY:
            yield Service(item=name)

def _days_text(days: float) -> str:
    return f"{days:g} day left" if days == 1 else f"{days:g} days left"

def _cert_levels(params: Mapping[str, Any]) -> tuple[float, float] | None:

    levels = params.get("cert_levels")
    if levels is None:
        return CERT_WARN_DAYS, CERT_CRIT_DAYS
    mode, value = levels
    if mode != "fixed" or value is None:
        return None
    warn, crit = value
    return float(warn), float(crit)

def _ignore_ocsp_failed(params: Mapping[str, Any]) -> bool:

    return bool(params.get("ignore_ocsp_failed", False))

def _split_reasons(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]

def _cert_tracking_details(cert_days: float, now: float) -> CheckResult:

    store = get_value_store()
    expiry_ts = now + cert_days * 86400.0

    if STORE_SINCE not in store:
        store[STORE_SINCE] = now

    previous = store.get(STORE_EXPIRY)
    if previous is not None and abs(expiry_ts - previous) > CERT_CHANGE_TOLERANCE_DAYS * 86400.0:
        store[STORE_CHANGED] = now
    store[STORE_EXPIRY] = expiry_ts

    yield Result(
        state=State.OK,
        notice=f"Certificate expires on: {render.date(expiry_ts)}",
    )

    changed_ts = store.get(STORE_CHANGED)
    if changed_ts is not None:
        yield Result(
            state=State.OK,
            notice=f"Certificate change detected: {render.datetime(changed_ts)}",
        )
    else:
        yield Result(
            state=State.OK,
            notice=(
                "Certificate change detected: none since monitoring started "
                f"({render.date(store[STORE_SINCE])})"
            ),
        )

def check_horizon_mon_uag(
    item: str,
    params: Mapping[str, Any],
    section: Mapping[str, Mapping[str, str]],
) -> CheckResult:
    gateway = section.get(item)
    if gateway is None:
        if ERROR_KEY in section:
            yield Result(state=State.UNKNOWN, summary=section[ERROR_KEY]["error"])
        return

    status = gateway["status"]
    if status.upper() == "OK":
        yield Result(state=State.OK, notice=f"Gateway status: {status}")
    elif status:
        yield Result(state=State.WARN, summary=f"Gateway status: {status}")
    else:
        yield Result(state=State.WARN, summary="Gateway status not reported")

    if gateway["type"]:
        yield Result(state=State.OK, summary=f"Type: {gateway['type']}")
    if gateway["address"]:
        yield Result(state=State.OK, summary=f"IP: {gateway['address']}")
    if gateway["version"]:
        yield Result(state=State.OK, summary=f"Version: {gateway['version']}")

    active = _as_float(gateway["active"])
    if active is not None:
        yield Result(state=State.OK, summary=f"Active connections: {active:g}")
        yield Metric("horizon_uag_active_connections", active)

    for field, metric_name, label in OPTIONAL_COUNTERS:
        number = _as_float(gateway[field])
        if number is not None:
            yield Result(state=State.OK, notice=f"{label}: {number:g}")
            yield Metric(metric_name, number)

    cert_valid = gateway["cert_valid"].lower()
    cert_days = _as_float(gateway["cert_days"])
    reasons = gateway["cert_reasons"]

    if cert_valid == "":
        return  

    if cert_valid == "unknown":
        yield Result(state=State.WARN, summary="Certificate: unknown")
    elif cert_valid in ("false", "0"):

        reason_list = _split_reasons(reasons)
        ignore = _ignore_ocsp_failed(params)
        remaining = [
            reason for reason in reason_list
            if not (ignore and reason.upper() == OCSP_FAILED_REASON)
        ]
        ocsp_ignored = ignore and len(remaining) < len(reason_list)

        if ocsp_ignored and not remaining:
            yield Result(
                state=State.OK,
                summary=f"Certificate: {OCSP_FAILED_REASON}",
            )
            yield Result(
                state=State.OK,
                notice=(
                    f"{OCSP_FAILED_REASON} is ignored by rule "
                    "(Horizon UAG certificate), the service stays OK"
                ),
            )
        else:
            if ocsp_ignored:
                yield Result(
                    state=State.OK,
                    notice=f"{OCSP_FAILED_REASON} is ignored by rule (Horizon UAG certificate)",
                )
                detail = f" ({','.join(remaining)})"
            else:
                detail = f" ({reasons})" if reasons else ""
            yield Result(state=State.WARN, summary=f"Certificate: invalid{detail}")

        if cert_days is not None:
            yield Metric("horizon_uag_cert_days", cert_days)
    elif cert_valid in ("true", "1"):
        if cert_days is None:
            yield Result(
                state=State.WARN,
                summary="Certificate: valid, expiry not reported",
            )
        else:
            yield Metric("horizon_uag_cert_days", cert_days)
            text = f"Certificate: valid, {_days_text(cert_days)}"
            levels = _cert_levels(params)
            if levels is None:
                yield Result(state=State.OK, summary=text)
            else:
                warn_days, crit_days = levels
                if cert_days <= crit_days:
                    yield Result(
                        state=State.CRIT,
                        summary=f"{text} (crit at or below {crit_days:g} days)",
                    )
                elif cert_days <= warn_days:
                    yield Result(
                        state=State.WARN,
                        summary=f"{text} (warn at or below {warn_days:g} days)",
                    )
                else:
                    yield Result(state=State.OK, summary=text)
            yield from _cert_tracking_details(cert_days, time.time())
    else:
        yield Result(
            state=State.WARN,
            summary=f"Certificate: unknown state '{cert_valid}'",
        )

check_plugin_horizon_mon_uag = CheckPlugin(
    name="horizon_mon_uag",
    sections=[SECTION],
    service_name="hv-UAG-%s",
    discovery_function=discover_horizon_mon_uag,
    check_function=check_horizon_mon_uag,
    check_default_parameters={"cert_levels": ("fixed", (CERT_WARN_DAYS, CERT_CRIT_DAYS))},
    check_ruleset_name="horizon_mon_uag",
)