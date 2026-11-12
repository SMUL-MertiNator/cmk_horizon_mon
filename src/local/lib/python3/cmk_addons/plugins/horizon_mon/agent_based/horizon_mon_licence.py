#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_licence.py - Horizon licence usage check
# Version 0.2.0 - Checkmk 2.4 and 2.5 / agent-based API v2
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/
#   horizon_mon_licence.py
#
# The PowerShell plugin supplies the horizon_mon_licence section:
#
#   metric|current|highest
#
# Empty values mean "not available", not zero. The usage endpoint does
# not provide a licence limit. If a limit is configured in the check
# parameters, current concurrent connections are evaluated against it.

from typing import NamedTuple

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
)


# Order and labels for service output. Metric names use a dedicated prefix
# so they do not collide with metrics from other Horizon services.
LICENCE_METRICS = (
    ("total_concurrent_connections", "Total concurrent connections"),
    ("total_named_users", "Total named users"),
    ("total_concurrent_sessions", "Total concurrent sessions"),
    ("concurrent_full_vm_sessions", "Full VM sessions"),
    ("concurrent_unmanaged_vm_sessions", "Unmanaged VM sessions"),
    ("concurrent_application_sessions", "Application sessions"),
    ("concurrent_collaborative_sessions", "Collaborative sessions"),
    ("total_collaborators", "Total collaborators"),
)


class UsageValues(NamedTuple):
    current: int | None
    highest: int | None


class LicenceSection(NamedTuple):
    values: dict[str, UsageValues]
    errors: list[str]


def _parse_value(value: str) -> int | None:
    """Convert a non-negative integer; an empty field means unavailable."""
    value = value.strip()
    if not value:
        return None

    parsed = int(value)
    if parsed < 0:
        raise ValueError("negative value")
    return parsed


def parse_horizon_mon_licence(string_table: StringTable) -> LicenceSection:
    values: dict[str, UsageValues] = {}
    errors: list[str] = []
    known_metrics = {name for name, _label in LICENCE_METRICS}

    for row in string_table:
        if not row:
            continue

        name = row[0].strip()

        if name == "ERROR":
            message = "|".join(row[1:]).strip() or "No error message provided"
            errors.append(f"Horizon API error: {message}")
            continue

        if name == "metric":
            continue

        # Ignore new API metrics until they are explicitly supported.
        if name not in known_metrics:
            continue

        if name in values:
            errors.append(f"Duplicate metric: {name}")
            continue

        # A trailing empty field may be omitted by the input parser.
        if len(row) not in (2, 3):
            errors.append(f"Invalid number of fields for {name}")
            continue

        current_text = row[1]
        highest_text = row[2] if len(row) == 3 else ""

        try:
            values[name] = UsageValues(
                current=_parse_value(current_text),
                highest=_parse_value(highest_text),
            )
        except ValueError:
            errors.append(f"Invalid numeric value for {name}")

    return LicenceSection(values=values, errors=errors)


def discover_horizon_mon_licence(
    section: LicenceSection,
) -> DiscoveryResult:
    # Discover the service even for an ERROR section so that it can
    # report the API error instead of silently disappearing.
    yield Service()


def check_horizon_mon_licence(
    params: dict,
    section: LicenceSection,
) -> CheckResult:
    # Report API and parsing errors before evaluating any metrics.
    if section.errors:
        yield Result(
            state=State.UNKNOWN,
            summary="; ".join(section.errors),
        )
        return

    if not section.values:
        yield Result(
            state=State.UNKNOWN,
            summary="No licence usage data received",
        )
        return

    # No licence count in the effective parameters means no thresholds.
    # The warning percentage defaults to 90 if a count is configured.
    license_count = params.get("license_count")
    warn_percent = params.get("warn_percent", 90)

        # Export the configured limit and warning boundary as separate
    # time-series metrics. No rule means no limit and no threshold
    # metrics; the API usage metrics are still reported.
    if license_count is not None:
        yield Metric(
            "horizon_licence_connection_limit",
            license_count,
        )
        yield Metric(
            "horizon_licence_connection_warn",
            license_count * warn_percent / 100,
        )

    missing_current = []

    for name, label in LICENCE_METRICS:
        usage = section.values.get(name)

        if usage is None or usage.current is None:
            missing_current.append(label)
            continue

        highest_text = (
            str(usage.highest)
            if usage.highest is not None
            else "not available"
        )

        state = State.OK
        threshold_text = ""

        # Only the current total concurrent connections are evaluated.
        if name == "total_concurrent_connections":
            if license_count is None:
                threshold_text = " (no licence limit configured)"
            else:
                # Integer arithmetic avoids rounding at the warning boundary.
                if usage.current > license_count:
                    state = State.CRIT
                elif usage.current * 100 >= license_count * warn_percent:
                    state = State.WARN

                threshold_text = (
                    f" (licence limit: {license_count}, "
                    f"WARN: {warn_percent}%, "
                    f"CRIT: above {license_count})"
                )

        yield Result(
            state=state,
            summary=(
                f"{label}: {usage.current} "
                f"(highest: {highest_text})"
                f"{threshold_text}"
            ),
        )

        yield Metric(
            f"horizon_licence_{name}_current",
            usage.current,
        )

        # An unavailable highest value is not equivalent to zero.
        if usage.highest is not None:
            yield Metric(
                f"horizon_licence_{name}_highest",
                usage.highest,
            )

    if missing_current:
        yield Result(
            state=State.UNKNOWN,
            summary="Current value unavailable: " + ", ".join(missing_current),
        )



agent_section_horizon_mon_licence = AgentSection(
    name="horizon_mon_licence",
    parse_function=parse_horizon_mon_licence,
)


check_plugin_horizon_mon_licence = CheckPlugin(
    name="horizon_mon_licence",
    service_name="hv-Licence",
    discovery_function=discover_horizon_mon_licence,
    check_function=check_horizon_mon_licence,
    check_ruleset_name="horizon_mon_licence",
    check_default_parameters={},
)
