#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_pool_usage.py - Checkmk agent_based check plugin (pools, hv-AllPools)
# Version 0.1.9 - Checkmk 2.4 and 2.5 / agent_based API v2
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_pool_usage.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Parses the section horizon_mon_pool_usage written by
#   horizon_mon_pool_usage.ps1 (7 columns, see the parser) and creates
#   the services hv-<PoolName> (one per pool) and hv-AllPools (sums).
#   Metric names are defined in graphing/horizon_mon_pools.py. The levels
#   of hv-AllPools come from rulesets/horizon_mon_allpools_usage.py.
#
# Errors:
#   A line "ERROR|<text>" from the PowerShell plugin is kept under
#   ERROR_KEY. A pool service whose pool is not in the section shows it
#   as UNKNOWN "Horizon API error: <text>".


from typing import Any, Mapping
from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    Result,
    Service,
    ServiceLabel,
    State,
    StringTable,
    check_levels,
)
# First-column markers of the section: "name" (any case) is the header
# line, "ERROR" is an error line. Pools with these names cannot be
# monitored (architecture, chapter 8.2).
_HEADER_MARKER = "name"
_ENABLED_TRUE = "true"
_ERROR_MARKER = "ERROR"
# Reserved key for the error text inside the parsed dict. It must never
# equal a pool name. Discovery skips it; the checks read it through
# _section_error().
ERROR_KEY = "__error__"  

def _section_error(section: Mapping[str, Mapping[str, Any]]) -> str | None:
    entry = section.get(ERROR_KEY)
    return entry["error"] if entry else None

def parse_horizon_mon_pool_usage(
    string_table: StringTable,
) -> Mapping[str, Mapping[str, Any]]:

    parsed: dict[str, dict[str, Any]] = {}
    # Column order must equal the header line of the PowerShell plugin:
    #   name | enabled | num_machines | num_connected_sessions |
    #   occupancy_count | num_disconnected_sessions | num_idle_sessions
    # Columns 6 and 7 are optional and default to 0 when missing or
    # empty. An empty or non-numeric value in columns 3 to 5 skips the
    # whole pool.
    for line in string_table:
        if not line or line[0].strip().lower() == _HEADER_MARKER:
            continue
        if line[0].strip() == _ERROR_MARKER:
            parsed[ERROR_KEY] = {"error": "|".join(line[1:]).strip() or "unknown error"}
            continue
        if len(line) < 5:
            continue

        name, enabled_raw, machines_raw, sessions_raw, occupancy_raw = line[:5]

        disconnected_raw = line[5] if len(line) > 5 and line[5] != "" else "0"
        idle_raw = line[6] if len(line) > 6 and line[6] != "" else "0"
        # PowerShell writes the boolean as "True"/"False"; compared in
        # lower case.
        try:
            parsed[name] = {
                "enabled": enabled_raw.strip().lower() == _ENABLED_TRUE,
                "num_machines": int(machines_raw),
                "num_connected_sessions": int(sessions_raw),
                "occupancy_count": int(occupancy_raw),
                "num_disconnected_sessions": int(disconnected_raw),
                "num_idle_sessions": int(idle_raw),
            }
        except ValueError:
            continue

    return parsed

agent_section_horizon_mon_pool_usage = AgentSection(
    name="horizon_mon_pool_usage",
    parse_function=parse_horizon_mon_pool_usage,
)

# ---------------------------------------------------------------------------
# Service per pool: hv-<PoolName>
# ---------------------------------------------------------------------------
def discover_horizon_mon_pool_usage(section: Mapping[str, Mapping[str, Any]]) -> DiscoveryResult:

    # discovery: skip the reserved key
    for pool_name in section:
        if pool_name == ERROR_KEY:
            continue
        yield Service(
            item=pool_name,
            labels=[ServiceLabel("horizon_mon/type", "pool")],
        )

def check_horizon_mon_pool_usage(
    item: str,
    section: Mapping[str, Mapping[str, Any]],
) -> CheckResult:

    data = section.get(item)
    if data is None:
        # The pool is not in the section. With an error line, show its
        # text. Otherwise yield nothing and let Checkmk handle the missing
        # item (vanished pool).
        error = _section_error(section)
        if error:
            yield Result(
                state=State.UNKNOWN,
                summary=f"Horizon API error: {error}",
            )
        return

    state = State.OK if data["enabled"] else State.WARN
    status_text = "enabled" if data["enabled"] else "disabled"
    yield Result(state=state, summary=f"Pool is {status_text}")
    # Five values of this pool, one metric each. The metric names are
    # defined in graphing/horizon_mon_pools.py and are the same in
    # hv-AllPools (there as sums). No levels here; only hv-AllPools has
    # levels (rule horizon_mon_allpools).
    yield from check_levels(
        data["num_machines"],
        metric_name="num_machines",
        label="Machines",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        data["num_connected_sessions"],
        metric_name="num_connected_sessions",
        label="Connected sessions",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        data["occupancy_count"],
        metric_name="occupancy_count",
        label="Occupied machines",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        data["num_disconnected_sessions"],
        metric_name="num_disconnected_sessions",
        label="Disconnected sessions",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        data["num_idle_sessions"],
        metric_name="num_idle_sessions",
        label="Idle sessions",
        render_func=lambda v: str(int(v)),
    )
# One service per pool: the item is the pool name, so the service is
# called hv-<PoolName>. sections must name the AgentSection of the pool
# parser above. No ruleset on purpose (architecture, chapter 3.7).
check_plugin_horizon_mon_pool_usage = CheckPlugin(
    name="horizon_mon_pool_usage",
    service_name="hv-%s",
    sections=["horizon_mon_pool_usage"],
    discovery_function=discover_horizon_mon_pool_usage,
    check_function=check_horizon_mon_pool_usage,
)

# ---------------------------------------------------------------------------
# Summary service all pools: hv-AllPools
# ---------------------------------------------------------------------------
def discover_horizon_mon_allpools(section: Mapping[str, Mapping[str, Any]]) -> DiscoveryResult:
    # A section that only holds an ERROR line counts too, so the service
    # exists and shows the error.
    if section:
        yield Service()

def check_horizon_mon_allpools(
    params: Mapping[str, Any],
    section: Mapping[str, Mapping[str, Any]],
) -> CheckResult:
    # Pools without the reserved error key. An error line only decides the
    # message when there is no pool at all. The sums must use pools, not
    # section, because the error entry has no pool fields.
    error = _section_error(section)
    pools = {name: pool for name, pool in section.items() if name != ERROR_KEY}

    if not pools:
        if error:
            yield Result(state=State.UNKNOWN, summary=f"Horizon API error: {error}")
        else:
            yield Result(state=State.UNKNOWN, summary="No pool data received")
        return
    # Five totals, one metric each. The metric names are the ones defined
    # in graphing/horizon_mon_pools.py and are the same as in the
    # hv-<PoolName> services. Only the connected sessions have levels
    # (rule horizon_mon_allpools); the other four have none.
    total_pools = len(pools)
    enabled_pools = sum(1 for pool in pools.values() if pool["enabled"])
    disabled_pools = total_pools - enabled_pools

    total_machines = sum(pool["num_machines"] for pool in pools.values())
    total_sessions = sum(pool["num_connected_sessions"] for pool in pools.values())
    total_occupancy = sum(pool["occupancy_count"] for pool in pools.values())
    total_disconnected = sum(
        pool["num_disconnected_sessions"] for pool in pools.values()
    )
    total_idle = sum(pool["num_idle_sessions"] for pool in pools.values())


    yield Result(
        state=State.OK,
        summary=f"{total_pools} pools ({enabled_pools} enabled, {disabled_pools} disabled)",
    )

    yield from check_levels(
        total_machines,
        metric_name="num_machines",
        label="Machines total",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        total_sessions,
        levels_upper=params.get("levels_num_connected_sessions"),
        metric_name="num_connected_sessions",
        label="Connected sessions total",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        total_occupancy,
        metric_name="occupancy_count",
        label="Occupied machines total",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        total_disconnected,
        metric_name="num_disconnected_sessions",
        label="Disconnected sessions total",
        render_func=lambda v: str(int(v)),
    )
    yield from check_levels(
        total_idle,
        metric_name="num_idle_sessions",
        label="Idle sessions total",
        render_func=lambda v: str(int(v)),
    )
# Same section as the plugin above, one service per host. The key
# levels_num_connected_sessions must equal the key in
# rulesets/horizon_mon_allpools_usage.py, and check_ruleset_name must
# equal the ruleset name there. The default (WARN 80, CRIT 100) applies
# until a rule matches.
check_plugin_horizon_mon_allpools = CheckPlugin(
    name="horizon_mon_allpools",
    service_name="hv-AllPools",
    sections=["horizon_mon_pool_usage"],
    discovery_function=discover_horizon_mon_allpools,
    check_function=check_horizon_mon_allpools,
    check_default_parameters={
        "levels_num_connected_sessions": ("fixed", (80, 100)),
    },
    check_ruleset_name="horizon_mon_allpools",
)