#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_machine_states.py - Checkmk agent_based check plugin (machine states)
# Version 0.1.9 - Checkmk 2.4 and 2.5 / agent_based API v2
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_machine_states.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Parses the sections horizon_mon_already_used and
#   horizon_mon_unreachable written by horizon_mon_pool_usage.ps1 (one
#   parser serves both) and creates the services hv-AlreadyUsed and
#   hv-AgentUnreachable. The levels come from the rulesets with the same
#   names as the check plugins.
#
# Errors:
#   A line "ERROR|<text>" in the section is kept and shown as UNKNOWN
#   "Horizon API error: <text>".

import re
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
    check_levels,
)
# First-column markers: "pool" (any case) is the header line, "ERROR" is
# an error line. Pools with these names cannot be monitored
# (architecture, chapter 8.2).
_HEADER_MARKER = "pool"
_ERROR_MARKER = "ERROR"
# Default levels for the total count (WARN 3, CRIT 10), used until a rule
# matches. The rulesets named like the check plugins can change them.
_DEFAULT_LEVELS = ("fixed", (3, 10))
_DEFAULT_PARAMETERS = {"levels": _DEFAULT_LEVELS}

Section = Mapping[str, Any]

def parse_horizon_mon_machine_state(string_table: StringTable) -> Section:
    pools: dict[str, dict[str, Any]] = {}
    error: str | None = None
    # Columns as written by the PowerShell plugin: pool | count | machines
    # (machines: comma-separated names). A line with a non-numeric count
    # is skipped. If there are several ERROR lines, the last one wins.
    for line in string_table:
        if not line:
            continue

        first = line[0].strip()

        if first == _ERROR_MARKER:
            error = "|".join(line[1:]).strip() or "unknown error"
            continue
        if first.lower() == _HEADER_MARKER:
            continue
        if len(line) < 2:
            continue

        try:
            count = int(line[1])
        except ValueError:
            continue

        machines: list[str] = []
        if len(line) > 2:
            machines = [name.strip() for name in line[2].split(",") if name.strip()]

        pools[first] = {"count": count, "machines": machines}

    return {"error": error, "pools": pools}

# One parser, two sections. The names must equal the headers
# <<<horizon_mon_already_used:sep(124)>>> and
# <<<horizon_mon_unreachable:sep(124)>>> of the PowerShell plugin. A
# section exists only if the function is switched on in the Bakery rule.
agent_section_horizon_mon_already_used = AgentSection(
    name="horizon_mon_already_used",
    parse_function=parse_horizon_mon_machine_state,
)

agent_section_horizon_mon_unreachable = AgentSection(
    name="horizon_mon_unreachable",
    parse_function=parse_horizon_mon_machine_state,
)


def discover_horizon_mon_machine_state(section: Section) -> DiscoveryResult:
    # Always one service. A section that only holds an ERROR line is
    # discovered too, so the service exists and shows the error.
    yield Service()

# One metric name per pool: <prefix>_<pool name>, every run of characters
# other than A-Z, a-z, 0-9 replaced by "_". Names that collide get a
# number (_2, _3). The pools are sorted first, so the result is the same
# for a given set of pools. <prefix>_total is reserved for the sum.
def _metric_names(prefix: str, pool_names: list[str]) -> dict[str, str]:
    names: dict[str, str] = {}
    used = {f"{prefix}_total"}

    for pool in sorted(pool_names):
        base = re.sub(r"[^A-Za-z0-9]+", "_", pool).strip("_") or "pool"
        candidate = f"{prefix}_{base}"
        counter = 2
        while candidate in used:
            candidate = f"{prefix}_{base}_{counter}"
            counter += 1
        used.add(candidate)
        names[pool] = candidate

    return names


def _check_machine_state(
    params: Mapping[str, Any],
    section: Section,
    *,
    state_name: str,
    metric_prefix: str,
) -> CheckResult:
    error = section["error"]
    if error:
        yield Result(state=State.UNKNOWN, summary=f"Horizon API error: {error}")
        return

    pools: Mapping[str, Mapping[str, Any]] = section["pools"]
    total = sum(pool["count"] for pool in pools.values())

    # Levels from the ruleset; the default applies if no rule matches.
    yield from check_levels(
        total,
        levels_upper=params.get("levels", _DEFAULT_LEVELS),
        metric_name=f"{metric_prefix}_total",
        label=f"Machines in state {state_name}",
        render_func=lambda v: str(int(v)),
    )

    # affected pools: short summary, machine name details
    affected = {name: pools[name] for name in sorted(pools) if pools[name]["count"] > 0}

    if affected:
        yield Result(
            state=State.OK,
            summary="Affected pools: "
            + ", ".join(f"{name} ({pool['count']})" for name, pool in affected.items()),
        )
        for name, pool in affected.items():
            shown = ", ".join(pool["machines"])
            if shown and pool["count"] > len(pool["machines"]):
                # If fewer names than the count arrive, "..." marks the cut.
                shown += ", ..."
            suffix = f" ({shown})" if shown else ""
            yield Result(state=State.OK, notice=f"{name}: {pool['count']}{suffix}")
    else:
        yield Result(state=State.OK, notice=f"No affected machines in {len(pools)} pools")

    # One metric per pool, even with value 0, so that the graph exists.
    metric_names = _metric_names(metric_prefix, list(pools))
    for name in sorted(pools):
        yield Metric(metric_names[name], pools[name]["count"])

# sections must name the AgentSection above. check_ruleset_name must
# equal the ruleset name (architecture, chapter 7). The unreachable
# plugin below is identical except for the state and the names.
def check_horizon_mon_already_used(params: Mapping[str, Any], section: Section) -> CheckResult:
    yield from _check_machine_state(
        params,
        section,
        state_name="ALREADY_USED",
        metric_prefix="already_used",
    )

def check_horizon_mon_unreachable(params: Mapping[str, Any], section: Section) -> CheckResult:
    yield from _check_machine_state(
        params,
        section,
        state_name="AGENT_UNREACHABLE",
        metric_prefix="unreachable",
    )

check_plugin_horizon_mon_already_used = CheckPlugin(
    name="horizon_mon_already_used",
    service_name="hv-AlreadyUsed",
    sections=["horizon_mon_already_used"],
    discovery_function=discover_horizon_mon_machine_state,
    check_function=check_horizon_mon_already_used,
    check_default_parameters=_DEFAULT_PARAMETERS,
    check_ruleset_name="horizon_mon_already_used",
)

check_plugin_horizon_mon_unreachable = CheckPlugin(
    name="horizon_mon_unreachable",
    service_name="hv-AgentUnreachable",
    sections=["horizon_mon_unreachable"],
    discovery_function=discover_horizon_mon_machine_state,
    check_function=check_horizon_mon_unreachable,
    check_default_parameters=_DEFAULT_PARAMETERS,
    check_ruleset_name="horizon_mon_unreachable",
)