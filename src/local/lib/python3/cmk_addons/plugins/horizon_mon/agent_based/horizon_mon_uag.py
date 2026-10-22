#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag.py - Checkmk agent_based check plugin
# Version 0.2.0 - Checkmk 2.4 and 2.5 / agent_based API v2
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_uag.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Parses the section horizon_mon_uag written by horizon_mon_pool_usage.ps1
#   (17 columns, see COLUMNS) and creates one service per gateway:
#   hv-UAG-<Name>. Metric names are defined in graphing/horizon_mon_uag.py.
#   The certificate levels come from rulesets/horizon_mon_uag_rule.py
#   (ruleset horizon_mon_uag, item = gateway name).
#
# Errors:
#   A line "ERROR|<text>" from the PowerShell plugin is kept under
#   ERROR_KEY. It creates no service of its own.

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
# Must equal the header <<<horizon_mon_uag:sep(124)>>> written by the
# PowerShell plugin.
SECTION = "horizon_mon_uag"
# Reserved key for the error text inside the parsed dict. It must never
# equal a gateway name. Discovery skips it.
ERROR_KEY = "__ERROR__"
# Columns per gateway line. Must equal the field list of the PowerShell
# plugin and len(COLUMNS). A line with another count is skipped.
EXPECTED_COLUMNS = 17
# Same order as the header line and the $Fields list in the PowerShell
# plugin. Change both files together.
COLUMNS = (
    "name", "status", "type", "address", "version", "internal",
    "active", "blast", "pcoip", "cert_valid", "cert_days",
    "cert_reasons", "unrec_blast", "unrec_pcoip", "unrec_tunnel",
    "unrec_xmlapi", "last_updated",
)
# Default levels for the remaining certificate validity in days (WARN at
# or below 30, CRIT at or below 7). Same values as the prefill in
# rulesets/horizon_mon_uag_rule.py.
CERT_WARN_DAYS = 30.0
CERT_CRIT_DAYS = 7.0
# Reason text of the API that the rule option ignore_ocsp_failed removes
# (architecture, chapter 6.4). Each reason is compared in upper case, so
# the case does not matter; the text itself must match exactly.
OCSP_FAILED_REASON = "OCSPSTATUS=FAILED"
# A jump of the calculated expiry date by more than this many days counts
# as a certificate change. The tolerance absorbs rounding by the API
# around the change of day.
CERT_CHANGE_TOLERANCE_DAYS = 2.0
# Keys in the value store (kept per service).
STORE_EXPIRY = "cert_expiry_ts"
STORE_SINCE = "cert_tracking_since_ts"
STORE_CHANGED = "cert_change_detected_ts"
# (column, metric name, label in the details). Written only if the field
# is filled. A field is empty if the matching option is off in the Bakery
# rule (Blast, PCoIP, unrecognized requests) or the API delivers no value.
# The metric names are defined in graphing/horizon_mon_uag.py.
OPTIONAL_COUNTERS = (
    ("blast", "horizon_uag_blast_connections", "Blast connections"),
    ("pcoip", "horizon_uag_pcoip_connections", "PCoIP connections"),
    ("unrec_blast", "horizon_uag_unrecognized_blast", "Unrecognized Blast requests"),
    ("unrec_pcoip", "horizon_uag_unrecognized_pcoip", "Unrecognized PCoIP requests"),
    ("unrec_tunnel", "horizon_uag_unrecognized_tunnel", "Unrecognized tunnel requests"),
    ("unrec_xmlapi", "horizon_uag_unrecognized_xmlapi", "Unrecognized XML API requests"),
)

def _as_float(value: str) -> float | None:
    # An empty or non-numeric field gives None: no result and no metric.
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

def parse_horizon_mon_uag(string_table: StringTable) -> dict[str, dict[str, str]]:
    parsed: dict[str, dict[str, str]] = {}
    # Result: {gateway name: {column name: value}}. All values stay strings;
    # the check converts them.
    for row in string_table:
        fields = [str(field).strip() for field in row]
        # Fallback: if the separator did not split the line, split it here.
        if len(fields) == 1 and "|" in fields[0]:
            fields = [part.strip() for part in fields[0].split("|")]
        # Skip empty lines and the header line (first column "name"). A
        # gateway called "name" cannot be monitored.
        if not fields or not fields[0] or fields[0].lower() == "name":
            continue
        # Error line. A gateway called "ERROR" (any case) would be taken for
        # one. The text is joined again because it may contain "|".
        if fields[0].upper() == "ERROR":
            parsed[ERROR_KEY] = {
                "error": "|".join(fields[1:]) or "UAG collection failed"
            }
            continue
        # Skipped without notice. If the field list of the PowerShell plugin
        # changes alone, all gateway services vanish.
        if len(fields) != EXPECTED_COLUMNS:
            continue
        parsed[fields[0]] = dict(zip(COLUMNS, fields))
    return parsed
# name must equal SECTION. sep(124) in the header makes Checkmk split the
# lines at "|".
agent_section_horizon_mon_uag = AgentSection(
    name=SECTION,
    parse_function=parse_horizon_mon_uag,
)

def discover_horizon_mon_uag(section: Mapping[str, Mapping[str, str]]) -> DiscoveryResult:
    # One service per gateway; the item is the gateway name. A section
    # with only an ERROR line creates no service (unlike the machine state
    # sections, which always create one).
    for name in section:
        if name != ERROR_KEY:
            yield Service(item=name)
# "1 day left", otherwise "N days left". {days:g} drops a trailing ".0".
def _days_text(days: float) -> str:
    return f"{days:g} day left" if days == 1 else f"{days:g} days left"
# Returns (warn, crit) in days, or None for "no levels". The ruleset
# horizon_mon_uag delivers cert_levels as ("fixed", (warn, crit)) or
# ("no_levels", None). If the key is missing, CERT_WARN_DAYS and
# CERT_CRIT_DAYS apply.
def _cert_levels(params: Mapping[str, Any]) -> tuple[float, float] | None:
    levels = params.get("cert_levels")
    if levels is None:
        return CERT_WARN_DAYS, CERT_CRIT_DAYS
    mode, value = levels
    if mode != "fixed" or value is None:
        return None
    warn, crit = value
    return float(warn), float(crit)
# Rule option ignore_ocsp_failed. A missing key counts as False. The
# default of the CheckPlugin does not contain this key, so without a rule
# OCSPSTATUS=FAILED results in WARN.
def _ignore_ocsp_failed(params: Mapping[str, Any]) -> bool:
    return bool(params.get("ignore_ocsp_failed", False))
# cert_reasons arrives as one text, joined with "," by the PowerShell
# plugin. The list lets the check remove single reasons such as
# OCSP_FAILED_REASON.
def _split_reasons(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]
# Called only for a valid certificate with a known remaining validity.
# The API delivers no issue date, so the expiry date is derived as
# "now + remaining days", kept in the value store and compared with the
# stored one. A jump of more than CERT_CHANGE_TOLERANCE_DAYS counts as a
# certificate change; the time shown is the moment Checkmk noticed it,
# not the real installation time. A swap for a certificate with (almost)
# the same expiry date stays invisible. The results are details only
# (always OK), so the tracking never changes the service state.
def _cert_tracking_details(cert_days: float, now: float) -> CheckResult:
    store = get_value_store()
    expiry_ts = now + cert_days * 86400.0
    # Start of tracking, set once. Shown as "none since monitoring started".
    if STORE_SINCE not in store:
        store[STORE_SINCE] = now
    # There is no stored value on the first run, so no change is reported then.
    previous = store.get(STORE_EXPIRY)
    if previous is not None and abs(expiry_ts - previous) > CERT_CHANGE_TOLERANCE_DAYS * 86400.0:
        store[STORE_CHANGED] = now
    # Always replaced, so after a change the new date is the baseline.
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
# item is the gateway name. params holds the ruleset horizon_mon_uag
# (cert_levels, ignore_ocsp_failed) merged with the defaults of the
# CheckPlugin. Order of the output: gateway status, base data, active
# connections, optional counters, certificate. The columns internal and
# last_updated are parsed (to keep the column positions) but not used.
def check_horizon_mon_uag(
    item: str,
    params: Mapping[str, Any],
    section: Mapping[str, Mapping[str, str]],
) -> CheckResult:
    gateway = section.get(item)
    if gateway is None:
        # The gateway is not in the section. With an error line, show its
        # text as UNKNOWN (without the prefix "Horizon API error:" used by
        # the pool and machine state checks). Without an error line yield
        # nothing and let Checkmk handle the missing item.
        if ERROR_KEY in section:
            yield Result(state=State.UNKNOWN, summary=section[ERROR_KEY]["error"])
        return
    # Gateway status as reported by the API. OK appears in the details
    # only. Any other value, or none, gives WARN. There is no rule for it.
    status = gateway["status"]
    if status.upper() == "OK":
        yield Result(state=State.OK, notice=f"Gateway status: {status}")
    elif status:
        yield Result(state=State.WARN, summary=f"Gateway status: {status}")
    else:
        yield Result(state=State.WARN, summary="Gateway status not reported")
    # Base data for the summary. Empty fields are left out.
    if gateway["type"]:
        yield Result(state=State.OK, summary=f"Type: {gateway['type']}")
    if gateway["address"]:
        yield Result(state=State.OK, summary=f"IP: {gateway['address']}")
    if gateway["version"]:
        yield Result(state=State.OK, summary=f"Version: {gateway['version']}")
    # Active connections: in the summary and as metric, deliberately
    # without levels.
    active = _as_float(gateway["active"])
    if active is not None:
        yield Result(state=State.OK, summary=f"Active connections: {active:g}")
        yield Metric("horizon_uag_active_connections", active)
    # Optional counters: details and metrics only, no levels. Only fields
    # that are filled count (see OPTIONAL_COUNTERS).
    for field, metric_name, label in OPTIONAL_COUNTERS:
        number = _as_float(gateway[field])
        if number is not None:
            yield Result(state=State.OK, notice=f"{label}: {number:g}")
            yield Metric(metric_name, number)
    # Certificate. cert_valid is empty if the certificate option is off in
    # the Bakery rule: nothing is evaluated and the summary has no
    # certificate part. The check knows true/1, false/0 and unknown;
    # any other value gives WARN.
    cert_valid = gateway["cert_valid"].lower()
    cert_days = _as_float(gateway["cert_days"])
    reasons = gateway["cert_reasons"]
    if cert_valid == "":
        return
    # "unknown" has no remaining validity, so no metric is written.
    if cert_valid == "unknown":
        yield Result(state=State.WARN, summary="Certificate: unknown")
        # Invalid certificate: always WARN, except OCSPSTATUS=FAILED when the
        # rule option ignore_ocsp_failed is on. Only that one reason is
        # removed; any other reason still gives WARN.
    elif cert_valid in ("false", "0"):

        reason_list = _split_reasons(reasons)
        ignore = _ignore_ocsp_failed(params)
        remaining = [
            reason for reason in reason_list
            if not (ignore and reason.upper() == OCSP_FAILED_REASON)
        ]
        # True only if the reason was in the list and has been removed.
        ocsp_ignored = ignore and len(remaining) < len(reason_list)
        # Only the ignored reason was present: the service stays OK and the
        # summary still names the reason. The remaining validity is NOT
        # compared with the levels in this branch. While OCSPSTATUS=FAILED
        # is ignored, the expiry of this certificate is not monitored by
        # the API (the metric and graph still exist).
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
            # Other reasons remain: the WARN lists only these. The ignored
            # reason is noted in the details.
            if ocsp_ignored:
                yield Result(
                    state=State.OK,
                    notice=f"{OCSP_FAILED_REASON} is ignored by rule (Horizon UAG certificate)",
                )
                detail = f" ({','.join(remaining)})"
            else:
                detail = f" ({reasons})" if reasons else ""
            yield Result(state=State.WARN, summary=f"Certificate: invalid{detail}")
        # Without remaining validity no metric is written and the graph has
        # a gap. No levels and no tracking in the invalid case.
        if cert_days is not None:
            yield Metric("horizon_uag_cert_days", cert_days)
    elif cert_valid in ("true", "1"):
        # Valid certificate. Without a remaining validity the check cannot
        # judge: WARN and no metric.
        if cert_days is None:
            yield Result(
                state=State.WARN,
                summary="Certificate: valid, expiry not reported",
            )
        else:
            yield Metric("horizon_uag_cert_days", cert_days)
            text = f"Certificate: valid, {_days_text(cert_days)}"
            # None means "no levels" in the rule: a valid certificate stays OK.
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
            # Expiry date and change detection, details only.
            yield from _cert_tracking_details(cert_days, time.time())
    # Any other value in cert_valid.
    else:
        yield Result(
            state=State.WARN,
            summary=f"Certificate: unknown state '{cert_valid}'",
        )
# sections must name the AgentSection above. service_name creates
# hv-UAG-<item>. check_ruleset_name must equal the name in
# rulesets/horizon_mon_uag_rule.py. The default holds only cert_levels
# (WARN at 30, CRIT at 7 days); ignore_ocsp_failed is left out on
# purpose, so hosts without a rule get WARN on OCSPSTATUS=FAILED.
check_plugin_horizon_mon_uag = CheckPlugin(
    name="horizon_mon_uag",
    sections=[SECTION],
    service_name="hv-UAG-%s",
    discovery_function=discover_horizon_mon_uag,
    check_function=check_horizon_mon_uag,
    check_default_parameters={"cert_levels": ("fixed", (CERT_WARN_DAYS, CERT_CRIT_DAYS))},
    check_ruleset_name="horizon_mon_uag",
)