===== local/lib/python3/cmk/base/cee/plugins/bakery/horizon_mon_bakery_config.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_bakery_config.py - Checkmk Bakery configuration (agent deployment)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / Bakery API v1 (classic path)
#
# File:
#   local/lib/python3/cmk/base/cee/plugins/bakery/horizon_mon_bakery_config.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Bakery rule (rulesets/horizon_mon_bakery_rule.py)
#     -> this file: delivers the plugin and writes the .cfg (JSON)
#     -> horizon_mon_pool_usage.ps1 reads the .cfg and writes the sections
#     -> agent_based/*.py parse and check them -> rulesets/*.py, graphing/*.py

import json
from pathlib import Path
from typing import Any, Dict

from cmk.base.plugins.bakery.bakery_api.v1 import (
    OS,
    FileGenerator,
    Plugin,
    PluginConfig,
    register,
)


# Called by the Bakery for every host to which the rule "Horizon monitoring
# agent (Windows)" applies. conf is the value of that rule.
def get_horizon_mon_files(conf: Dict[str, Any]) -> FileGenerator:
    deploy = conf.get("deploy")
    if not deploy:
        return

    # deploy is a tuple: ("disabled", None) or ("enabled", {...})
    mode, params = deploy

    if mode != "enabled":
        return

    # Copies the PowerShell plugin from share/check_mk/agents/windows/plugins
    # into the baked agent.
    yield Plugin(
        base_os=OS.WINDOWS,
        source=Path("horizon_mon_pool_usage.ps1"),
    )

    # "uag" is a nested block in the rule. If it is missing, the UAG feature
    # is off and its sub-options are not evaluated.
    uag = params.get("uag")
    collect_uag = uag is not None
    uag = uag or {}

    # Rule key -> JSON key in the .cfg -> PowerShell variable:
    #
    #   horizon_server             HorizonServer             $HorizonServer
    #   domain                     Domain                    $Domain
    #   gmsa_name                  GMSAName                  $GMSAName
    #   collect_already_used       CollectAlreadyUsed        $CollectAlreadyUsed
    #   collect_unreachable        CollectUnreachable        $CollectUnreachable
    #   collect_maintenance        CollectMaintenance        $CollectMaintenance
    #   collect_licence            CollectLicence            $CollectLicence
    #   uag (whole block)          CollectUag                $CollectUag
    #   uag.blast_connections      UagBlastConnections       $UagCollectBlast
    #   uag.pcoip_connections      UagPcoipConnections       $UagCollectPcoip
    #   uag.certificate_health     UagCertificateHealth      $UagCollectCert
    #   uag.unrecognized_requests  UagUnrecognizedRequests   $UagCollectUnrec
    #
    # Optional rule elements exist only if enabled, so "key in params" gives
    # the boolean. When you add or rename a key, change the rule, this dict
    # and the PowerShell plugin together (rollout checklist, chapter 10).
    # An old .cfg without a new key stays valid: PowerShell reads a missing
    # key as False.
    config_dict = {
        "HorizonServer": params["horizon_server"],
        "Domain": params["domain"],
        "GMSAName": params["gmsa_name"],
        "CollectAlreadyUsed": "collect_already_used" in params,
        "CollectUnreachable": "collect_unreachable" in params,
        "CollectMaintenance": "collect_maintenance" in params,
        "CollectLicence": "collect_licence" in params,
        "CollectUag": collect_uag,
        "UagBlastConnections": collect_uag and "blast_connections" in uag,
        "UagPcoipConnections": collect_uag and "pcoip_connections" in uag,
        "UagCertificateHealth": collect_uag and "certificate_health" in uag,
        "UagUnrecognizedRequests": collect_uag and "unrecognized_requests" in uag,
    }

    config_content = json.dumps(config_dict, indent=2)

    # Written to the config directory of the agent (MK_CONFDIR on the host).
    # The PowerShell plugin reads this file name; do not rename it alone.
    yield PluginConfig(
        base_os=OS.WINDOWS,
        lines=config_content.splitlines(),
        target=Path("horizon_mon_pool_usage.cfg"),
    )


# The name must equal name="horizon_mon" of AgentConfig in
# rulesets/horizon_mon_bakery_rule.py. This binds the rule to this function.
register.bakery_plugin(
    name="horizon_mon",
    files_function=get_horizon_mon_files,
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_licence.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_licence.py - Horizon licence usage check
# Version 0.2.2 - Checkmk 2.4 and 2.5 / agent-based API v2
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
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_machine_states.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_machine_states.py - Checkmk agent_based check plugin (machine states)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / agent_based API v2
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
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_maintenance.py =====
```python
#!/usr/bin/env python3
# horizon_mon_maintenance.py
# Version 0.2.2 - Checkmk 2.4 and 2.5
#
# Section: horizon_mon_maintenance
# Service: hv-Maintenance
# Ruleset: horizon_mon_maintenance

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    Metric,
    Result,
    Service,
    State,
    StringTable,
)


DEFAULT_LEVELS = ("fixed", (3, 10))


def parse_horizon_mon_maintenance(string_table: StringTable):
    pools = {}
    errors = []
    header_found = False

    for row in string_table:
        if not row:
            continue

        if row[0] == "ERROR":
            errors.append("|".join(row[1:]) or "Unknown agent error")
            continue

        if row[0] == "pool":
            if row[:3] == ["pool", "count", "machines"]:
                header_found = True
            else:
                errors.append("Invalid section header")
            continue

        if len(row) < 2:
            errors.append(f"Invalid pool row: {'|'.join(row)}")
            continue

        pool = row[0]
        if not pool or pool in pools:
            errors.append(f"Empty or duplicate pool name: {pool}")
            continue

        try:
            count = int(row[1])
            if count < 0:
                raise ValueError("negative count")
        except ValueError:
            errors.append(f"Invalid count for pool {pool}: {row[1]}")
            continue

        machines = row[2] if len(row) >= 3 else ""
        pools[pool] = (count, machines)

    if not header_found and not errors:
        errors.append("Missing section header")

    return {"pools": pools, "errors": errors}


def discover_horizon_mon_maintenance(section):
    yield Service()


def check_horizon_mon_maintenance(params, section):
    errors = section["errors"]

    if errors:
        yield Result(
            state=State.UNKNOWN,
            summary="Horizon API or section error: " + "; ".join(errors),
        )
        return
    pools = section["pools"]
    total = sum(count for count, _machines in pools.values())

        levels = params.get("levels", DEFAULT_LEVELS)

    if levels is None:
        # SimpleLevels option: no thresholds.
        state = State.OK
        yield Metric("maintenance_total", total)
    else:
        try:
            mode, values = levels

            if mode == "no_levels":
                state = State.OK
                yield Metric("maintenance_total", total)

            elif mode == "fixed":
                warn, crit = values
                if (
                    not isinstance(warn, int)
                    or not isinstance(crit, int)
                    or warn < 0
                    or crit < warn
                ):
                    raise ValueError("invalid warning or critical level")

                if total >= crit:
                    state = State.CRIT
                elif total >= warn:
                    state = State.WARN
                else:
                    state = State.OK

                yield Metric("maintenance_total", total, levels=(warn, crit))

            else:
                raise ValueError(f"unsupported level mode: {mode}")

        except (TypeError, ValueError):
            yield Result(
                state=State.UNKNOWN,
                summary=f"Invalid maintenance thresholds: {levels!r}",
            )
            return

        # Thresholds apply at equality, not only above the value.
        if total >= crit:
            state = State.CRIT
        elif total >= warn:
            state = State.WARN
        else:
            state = State.OK

        yield Metric("maintenance_total", total, levels=(warn, crit))

    yield Result(
        state=state,
        summary=f"Machines in maintenance: {total}",
    )

    for pool, (count, machines) in sorted(pools.items()):
        if count > 0:
            detail = f"{pool}: {count}"
            if machines:
                detail += f" ({machines})"
            yield Result(state=State.OK, notice=detail)


agent_section_horizon_mon_maintenance = AgentSection(
    name="horizon_mon_maintenance",
    parse_function=parse_horizon_mon_maintenance,
)

check_plugin_horizon_mon_maintenance = CheckPlugin(
    name="horizon_mon_maintenance",
    service_name="hv-Maintenance",
    discovery_function=discover_horizon_mon_maintenance,
    check_function=check_horizon_mon_maintenance,
    check_default_parameters={"levels": DEFAULT_LEVELS},
    check_ruleset_name="horizon_mon_maintenance",
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_pool_usage.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_pool_usage.py - Checkmk agent_based check plugin (pools, hv-AllPools)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / agent_based API v2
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
    # hv-<PoolName> services. None of them has levels.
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
# Same section as the plugin above, one service per host. hv-AllPools
# only shows totals and metrics and has no ruleset.
check_plugin_horizon_mon_allpools = CheckPlugin(
    name="horizon_mon_allpools",
    service_name="hv-AllPools",
    sections=["horizon_mon_pool_usage"],
    discovery_function=discover_horizon_mon_allpools,
    check_function=check_horizon_mon_allpools,
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/horizon_mon_uag.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag.py - Checkmk agent_based check plugin
# Version 0.2.2 - Checkmk 2.4 and 2.5 / agent_based API v2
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
CERT_WARN_DAYS = 30
CERT_CRIT_DAYS = 7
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
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_bakery_rule.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_bakery_rule.py - Checkmk Bakery rule (web interface)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (AgentConfig)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_bakery_rule.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Start of the chain. The keys of this rule are read by
#   bakery/horizon_mon_bakery_config.py (key table there), which writes
#   them as JSON into horizon_mon_pool_usage.cfg for the PowerShell plugin.
#
# Texts:
#   Titles, help texts and error messages are English. The German texts are
#   in the .po file; each msgid must match the joined string here exactly.

from cmk.rulesets.v1 import Help, Label, Message, Title
from cmk.rulesets.v1.form_specs import (
    CascadingSingleChoice,
    CascadingSingleChoiceElement,
    DefaultValue,
    DictElement,
    Dictionary,
    FixedValue,
    String,
)
from cmk.rulesets.v1.form_specs.validators import LengthInRange
from cmk.rulesets.v1.rule_specs import AgentConfig, Topic


def _valuespec_agent_config_horizon_mon() -> Dictionary:
    return Dictionary(
        title=Title("Horizon monitoring agent (Windows)"),
        help_text=Help(
            "Enables the distribution of the Horizon monitoring agent "
            "plugin for this connection server."
        ),
        elements={
            # The choice reaches the Bakery config as a tuple:
            # ("disabled", None) or ("enabled", {<keys below>}).
            "deploy": DictElement(
                parameter_form=CascadingSingleChoice(
                    title=Title("Deploy plugin"),
                    prefill=DefaultValue("disabled"),
                    elements=[
                        CascadingSingleChoiceElement(
                            # ("disabled", None): FixedValue(None) carries no
                            # data and the Bakery config delivers nothing.
                            name="disabled",
                            title=Title("Do not deploy"),
                            parameter_form=FixedValue(
                                value=None,
                                label=Label(""),
                            ),
                        ),
                        CascadingSingleChoiceElement(
                            name="enabled",
                            title=Title("Deploy"),
                            parameter_form=Dictionary(
                                # These keys are read as params["..."] in
                                # horizon_mon_bakery_config.py. Required:
                                # horizon_server, domain, gmsa_name. The
                                # others exist only if enabled.
                                elements={
                                    # The three required strings are checked
                                    # for "not empty" (LengthInRange), so the
                                    # .cfg never holds an empty value.
                                    "horizon_server": DictElement(
                                        parameter_form=String(
                                            title=Title(
                                                "Horizon Connection Server (FQDN)"
                                            ),
                                            help_text=Help(
                                                "Fully qualified hostname of the "
                                                "Horizon Connection Server, e.g. "
                                                "horizon.my-company.com"
                                            ),
                                            custom_validate=(
                                                LengthInRange(
                                                    min_value=1,
                                                    error_msg=Message(
                                                        "The Horizon Connection "
                                                        "Server (FQDN) must not "
                                                        "be empty."
                                                    ),
                                                ),
                                            ),
                                        ),
                                        required=True,
                                    ),
                                    "domain": DictElement(
                                        parameter_form=String(
                                            title=Title(
                                                "Active Directory domain (NetBIOS)"
                                            ),
                                            help_text=Help(
                                                "NetBIOS domain name used for the "
                                                "gMSA logon, e.g. COMPANY"
                                            ),
                                            custom_validate=(
                                                LengthInRange(
                                                    min_value=1,
                                                    error_msg=Message(
                                                        "The Active Directory "
                                                        "domain must not be "
                                                        "empty."
                                                    ),
                                                ),
                                            ),
                                        ),
                                        required=True,
                                    ),
                                    "gmsa_name": DictElement(
                                        parameter_form=String(
                                            title=Title("gMSA account name"),
                                            help_text=Help(
                                                "Name of the Group Managed "
                                                "Service Account without the "
                                                "trailing dollar sign, e.g. "
                                                "Horizon_Server. The dollar "
                                                "sign is appended automatically "
                                                "by the plugin."
                                            ),
                                            custom_validate=(
                                                LengthInRange(
                                                    min_value=1,
                                                    error_msg=Message(
                                                        "The gMSA account name "
                                                        "must not be empty."
                                                    ),
                                                ),
                                            ),
                                        ),
                                          required=True,
                                    ),
                                    # Optional switches: FixedValue(True)
                                    # with required=False. The key exists only
                                    # if the option is added to the rule, so
                                    # the Bakery config tests "key in params".
                                    "collect_already_used": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect machines in state "
                                                "ALREADY_USED"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Queries the Horizon machine "
                                                "inventory and counts the "
                                                "machines per pool that are in "
                                                "state ALREADY_USED. This creates "
                                                "the service hv-AlreadyUsed. In a "
                                                "healthy environment the count "
                                                "is 0."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    "collect_unreachable": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect machines in state "
                                                "AGENT_UNREACHABLE"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Queries the Horizon machine "
                                                "inventory and counts the "
                                                "machines per pool that are in "
                                                "state AGENT_UNREACHABLE. This "
                                                "creates the service "
                                                "hv-AgentUnreachable. In a "
                                                "healthy environment the count "
                                                "is 0."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    "collect_maintenance": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect machines in state "
                                                "MAINTENANCE"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Collects machines in state "
                                                "MAINTENANCE and creates the "
                                                "service hv-Maintenance. "
                                                "Affected machines and their "
                                                "pools are shown when available."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    # Optional licence collection. The key exists only when the
                                    # option is enabled in the Bakery rule.
                                    "collect_licence": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect Horizon licence usage"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Queries Horizon licence usage through the REST API "
                                                "and creates the service hv-Licence. Configure the "
                                                "licence limit separately in the check parameters."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    # The presence of "uag" switches the UAG
                                    # feature on (CollectUag). The sub-options
                                    # switch the optional UAG values.
                                    "uag": DictElement(
                                        parameter_form=Dictionary(
                                            title=Title("Collect Unified Access Gateways (UAGs)"),
                                            help_text=Help(
                                                "Queries the Unified Access Gateways (UAGs) registered at the "
                                                "Horizon Connection Server through the Horizon REST API. Only "
                                                "UAGs that are registered at the Connection Server and visible "
                                                "in the Horizon Console are reported. One service is created "
                                                "per UAG. The gateway status and the number of active "
                                                "connections are always collected; select below which "
                                                "additional values are collected."
                                            ),
                                            elements={
                                                "blast_connections": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect Blast connections"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the number of Blast connections per UAG."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                                "pcoip_connections": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect PCoIP connections"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the number of PCoIP connections per UAG."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                                "certificate_health": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect gateway certificate health"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the certificate health reported by each "
                                                            "UAG: validity, days before expiry and the reasons why "
                                                            "a certificate is invalid."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                                "unrecognized_requests": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect unrecognized requests"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the counters for unrecognized Blast, "
                                                            "PCoIP, tunnel and XML API requests per UAG. Intended "
                                                            "for observation; no thresholds are defined for them yet."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                            },
                                        ),
                                        required=False,
                                    ),

                                },
                            ),
                        ),
                    ],
                ),
                required=True,
            ),
        },
    )
# name must match register.bakery_plugin(name="horizon_mon") in the Bakery
# config. The rule stays under the topic Windows.
rule_spec_horizon_mon = AgentConfig(
    title=Title("Horizon monitoring agent (Windows)"),
    topic=Topic.WINDOWS,
    parameter_form=_valuespec_agent_config_horizon_mon,
    name="horizon_mon",
)

```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_licence.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_licence.py - Horizon licence thresholds
# Version 0.2.2 - Checkmk 2.4 and 2.5
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/
#   horizon_mon_licence.py

from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
)
from cmk.rulesets.v1.rule_specs import (
    CheckParameters,
    CustomTopic,
    HostCondition,
)
from cmk.rulesets.v1 import Title
from cmk.rulesets.v1.form_specs.validators import NumberInRange

def _parameter_form_horizon_mon_licence() -> Dictionary:
    return Dictionary(
        title=Title("Horizon licence thresholds"),
        elements={
            "license_count": DictElement(
                parameter_form=Integer(
                    title=Title("Number of licensed concurrent connections"),
                    prefill=DefaultValue(400),
                    custom_validate=(NumberInRange(min_value=1),),
                ),
                required=False,
            ),
            "warn_percent": DictElement(
                parameter_form=Integer(
                    title=Title("Warning level (percent of licence limit)"),
                    prefill=DefaultValue(90),
                    custom_validate=(NumberInRange(min_value=1, max_value=100),),
                ),
                required=False,
            ),

        },
    )


rule_spec_horizon_mon_licence = CheckParameters(
    name="horizon_mon_licence",
    title=Title("Horizon concurrent connection licences"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_parameter_form_horizon_mon_licence,
    condition=HostCondition(),
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_machine_states_rules.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_machine_states_rules.py - Checkmk check rulesets (machine state thresholds)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_machine_states_rules.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Rulesets for hv-AlreadyUsed and hv-AgentUnreachable of agent_based/
#   horizon_mon_machine_states.py. Each rule name must equal the
#   check_ruleset_name of its CheckPlugin there. The key "levels" must
#   equal the key in _DEFAULT_PARAMETERS and in params.get("levels", ...)
#   of that file. The default levels (WARN 3, CRIT 10) live in that file
#   and apply until a rule matches.
#
# Texts:
#   Titles, help texts and labels are English. The German texts are in the
#   .po file; each msgid must match the joined string here exactly.
from cmk.rulesets.v1 import Help, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
    LevelDirection,
    SimpleLevels,
)
from cmk.rulesets.v1.form_specs.validators import NumberInRange
from cmk.rulesets.v1.rule_specs import CheckParameters, CustomTopic, HostCondition
# Shared by both rules: one element "levels" (upper levels for the total
# count over all pools). Each rule wraps the element in its own Dictionary
# to get its own help text; the element is reused through form.elements.
def _levels_form() -> Dictionary:
    return Dictionary(
        elements={
            "levels": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Upper levels for affected machines (all pools)"),
                    help_text=Help(
                        "The service changes to WARN or CRIT as soon as the total "
                        "number of affected machines reaches the configured value "
                        "(greater than or equal). Default: WARN at 3, CRIT at 10."
                    ),
                    form_spec_template=Integer(
                        # A count cannot be negative, so levels below 0 are
                        # rejected.
                        custom_validate=(NumberInRange(min_value=0),),
                    ),
                    level_direction=LevelDirection.UPPER,
                    # Prefill of the form only. The default without a rule
                    # is _DEFAULT_LEVELS in the check file (same value).
                    prefill_fixed_levels=DefaultValue((3, 10)),
                ),
                required=True,
            ),
        },
    )

def _form_already_used() -> Dictionary:
    form = _levels_form()
    return Dictionary(
        help_text=Help(
            "Thresholds for the service hv-AlreadyUsed. The levels apply to the "
            "total number of machines in state ALREADY_USED over all pools."
        ),
        elements=form.elements,
    )

def _form_unreachable() -> Dictionary:
    form = _levels_form()
    return Dictionary(
        help_text=Help(
            "Thresholds for the service hv-AgentUnreachable. The levels apply to "
            "the total number of machines in state AGENT_UNREACHABLE over all "
            "pools."
        ),
        elements=form.elements,
    )
# name must equal check_ruleset_name of check_plugin_horizon_mon_already_used
# (architecture, chapter 7). HostCondition: the services have no item.
# Both rules share the topic "Horizon Monitor".
rule_spec_horizon_mon_already_used = CheckParameters(
    name="horizon_mon_already_used",
    title=Title("Horizon machines in state ALREADY_USED"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_already_used,
    condition=HostCondition(),
)
# Same as above for check_plugin_horizon_mon_unreachable.
rule_spec_horizon_mon_unreachable = CheckParameters(
    name="horizon_mon_unreachable",
    title=Title("Horizon machines in state AGENT_UNREACHABLE"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_unreachable,
    condition=HostCondition(),
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_maintenance.py =====
```python
#!/usr/bin/env python3
# horizon_mon_maintenance.py - Maintenance thresholds
# Version 0.2.2 - Checkmk 2.4 and 2.5

from cmk.rulesets.v1 import Help, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
    LevelDirection,
    SimpleLevels,
)
from cmk.rulesets.v1.form_specs.validators import NumberInRange
from cmk.rulesets.v1.rule_specs import CheckParameters, CustomTopic, HostCondition


def _form_maintenance() -> Dictionary:
    return Dictionary(
        help_text=Help(
            "Thresholds for the service hv-Maintenance. The levels apply to "
            "the total number of machines in state MAINTENANCE over all pools."
        ),
        elements={
            "levels": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Upper levels for affected machines (all pools)"),
                    help_text=Help(
                        "The service changes to WARN or CRIT as soon as the total "
                        "number of affected machines reaches the configured value "
                        "(greater than or equal). Default: WARN at 3, CRIT at 10."
                    ),
                    form_spec_template=Integer(
                        custom_validate=(NumberInRange(min_value=0),),
                    ),
                    level_direction=LevelDirection.UPPER,
                    prefill_fixed_levels=DefaultValue((3, 10)),
                ),
                required=True,
            ),
        },
    )


rule_spec_horizon_mon_maintenance = CheckParameters(
    name="horizon_mon_maintenance",
    title=Title("Horizon maintenance machines"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_maintenance,
    condition=HostCondition(),
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_uag_rule.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag_rule.py - Checkmk check ruleset (UAG certificate, OCSP exception)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_uag_rule.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Ruleset for the services hv-UAG-<name> of agent_based/
#   horizon_mon_uag.py. The rule name must equal check_ruleset_name there
#   (horizon_mon_uag). The keys cert_levels and ignore_ocsp_failed are read
#   in that file by _cert_levels() and _ignore_ocsp_failed(). Both are
#   optional. The default of the CheckPlugin holds only cert_levels.
#
# Merging:
#   The parameters are a dictionary, so matching rules are merged key by
#   key and the first rule wins per key. A rule that holds only
#   ignore_ocsp_failed leaves the levels at their default. The help text of
#   ignore_ocsp_failed relies on this.
#
# Texts:
#   Titles, help texts and labels are English. The German texts are in the
#   .po file; each msgid must match the joined string here exactly.
from cmk.rulesets.v1 import Help, Label, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
    LevelDirection,
    SimpleLevels,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, CustomTopic, HostAndItemCondition

def _parameter_form_horizon_mon_uag() -> Dictionary:
    return Dictionary(
        title=Title("Horizon UAG certificate"),
        help_text=Help(
            "Settings for the services hv-UAG-<name>. The remaining validity "
            "of the gateway certificate can be monitored with thresholds. A "
            "certificate reported as invalid (for example OCSPSTATUS=FAILED) "
            "results in WARN. Only OCSPSTATUS=FAILED can be ignored with the "
            "option below."
        ),
        elements={
            # SimpleLevels offers "No levels" and "Fixed levels"; the check
            # receives ("no_levels", None) or ("fixed", (warn, crit)). LOWER:
            # the state changes when the remaining days fall to or below the
            # level, so CRIT (7) is smaller than WARN (30). The prefill is
            # for the form only; the default without a rule is set in the
            # CheckPlugin (same values).
            "cert_levels": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Remaining certificate validity"),
                    help_text=Help(
                        "The service changes to WARN or CRIT as soon as the "
                        "remaining validity is at or below the configured "
                        "number of days. Default: WARN at 30 days, CRIT at "
                        "7 days."
                    ),
                    form_spec_template=Integer(unit_symbol="days"),
                    level_direction=LevelDirection.LOWER,
                    prefill_fixed_levels=DefaultValue((30, 7)),
                ),
                required=False,
            ),
            # Read by _ignore_ocsp_failed(). prefill=True only sets the
            # check mark when the option is added to a rule. Without this
            # option OCSPSTATUS=FAILED gives WARN.
            "ignore_ocsp_failed": DictElement(
                parameter_form=BooleanChoice(
                    title=Title("Ignore OCSPSTATUS=FAILED"),
                    label=Label("The service stays OK if the gateway reports OCSPSTATUS=FAILED"),
                    help_text=Help(
                        "A gateway that cannot reach the OCSP responder, for "
                        "example because a firewall in the DMZ blocks the "
                        "connection, reports its certificate as invalid with "
                        "OCSPSTATUS=FAILED. By default this results in WARN. "
                        "If this option is enabled, only this reason is "
                        "ignored: the service stays OK and the summary shows "
                        "'Certificate: OCSPSTATUS=FAILED'. Any other invalid "
                        "reason still results in WARN. To apply the option to "
                        "selected hosts or gateways only, create a separate "
                        "rule that contains just this option."
                    ),
                    prefill=DefaultValue(True),
                ),
                required=False,
            ),
        },
    )
# name must equal check_ruleset_name of check_plugin_horizon_mon_uag.
# HostAndItemCondition: the service has an item (the gateway name), so a
# rule can be limited to single gateways. The item title "Gateway name" is
# shown in the rule form.
rule_spec_horizon_mon_uag = CheckParameters(
    name="horizon_mon_uag",
    title=Title("Horizon UAG certificate"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_parameter_form_horizon_mon_uag,
    condition=HostAndItemCondition(item_title=Title("Gateway name")),
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/horizon_mon_licence.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_licence.py - Checkmk graphing for Horizon licence usage
# Version 0.2.2 - Checkmk 2.4 and 2.5 / cmk.graphing.v1
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/
#   horizon_mon_licence.py
#
# The metric names must match agent_based/horizon_mon_licence.py.
# Current and highest values come from the Horizon usage API.
# The warning boundary and licence limit come from the check rule.
#
# A licence limit is the highest allowed number of connections.
# The service becomes CRIT only when this limit is exceeded.

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, Unit


UNIT_COUNT = Unit(DecimalNotation(""))


metric_horizon_licence_total_concurrent_connections_current = Metric(
    name="horizon_licence_total_concurrent_connections_current",
    title=Title("Current concurrent connections"),
    unit=UNIT_COUNT,
    color=Color.BLUE,
)

metric_horizon_licence_total_concurrent_connections_highest = Metric(
    name="horizon_licence_total_concurrent_connections_highest",
    title=Title("Horizon highest concurrent connections"),
    unit=UNIT_COUNT,
    color=Color.PURPLE,
)

metric_horizon_licence_connection_warn = Metric(
    name="horizon_licence_connection_warn",
    title=Title("Licence warning boundary"),
    unit=UNIT_COUNT,
    color=Color.ORANGE,
)

metric_horizon_licence_connection_limit = Metric(
    name="horizon_licence_connection_limit",
    title=Title("Licence limit - critical above"),
    unit=UNIT_COUNT,
    color=Color.RED,
)


# Current usage is required for this overview.
# The Horizon maximum can be unavailable. The rule-based lines are
# absent when no licence limit is configured.
graph_horizon_licence_connections = Graph(
    name="horizon_licence_connections",
    title=Title("Horizon licence connections"),
    simple_lines=[
        "horizon_licence_total_concurrent_connections_current",
        "horizon_licence_total_concurrent_connections_highest",
        "horizon_licence_connection_warn",
        "horizon_licence_connection_limit",
    ],
    optional=[
        "horizon_licence_total_concurrent_connections_highest",
        "horizon_licence_connection_warn",
        "horizon_licence_connection_limit",
    ],
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/horizon_mon_pools.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_pools.py - Checkmk graphing (metrics and graph of the pool services)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / cmk.graphing.v1
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/horizon_mon_pools.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Scope:
#   The metrics are written by the check plugin horizon_mon_pool_usage.py
#   for the services hv-<PoolName> and hv-AllPools (same metric names).
#   The graph "horizon_pool_overview" combines all five values on one scale:
#   machines, occupied machines, connected (actively used) sessions,
#   idle sessions and disconnected sessions.
#
# Relation of the values (as delivered by the Horizon API):
#   occupancy_count = num_connected_sessions + num_idle_sessions
#                     + num_disconnected_sessions
#   Idle sessions: the Horizon Client is still connected, but the session
#   is not actively used. The Horizon web console counts them as
#   "connected"; the API reports them separately.
#
# Thresholds:
#   WarningOf/CriticalOf are deliberately NOT part of the graph. With them,
#   Checkmk fell apart into single graphs for services without thresholds
#   (hv-<PoolName>). The service state of hv-AllPools still reacts to the
#   ruleset; only the threshold lines are not drawn. To be revisited.

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, Unit
# Plain number without unit text, shared by all metrics of this file.
UNIT_COUNT = Unit(DecimalNotation(""))
# Each metric name must equal the metric_name in
# agent_based/horizon_mon_pool_usage.py (check_levels calls of the pool
# service and of hv-AllPools). A name that differs there gets no title,
# unit or color from this file. The colors are fixed so that every line
# looks the same in every graph.
metric_num_machines = Metric(
    name="num_machines",
    title=Title("Machines"),
    unit=UNIT_COUNT,
    color=Color.BLUE,
)

metric_num_connected_sessions = Metric(
    name="num_connected_sessions",
    title=Title("Connected sessions"),
    unit=UNIT_COUNT,
    color=Color.GREEN,
)

metric_occupancy_count = Metric(
    name="occupancy_count",
    title=Title("Occupied machines"),
    unit=UNIT_COUNT,
    color=Color.ORANGE,
)

metric_num_disconnected_sessions = Metric(
    name="num_disconnected_sessions",
    title=Title("Disconnected sessions"),
    unit=UNIT_COUNT,
    color=Color.PURPLE,
)

metric_num_idle_sessions = Metric(
    name="num_idle_sessions",
    title=Title("Idle sessions"),
    unit=UNIT_COUNT,
    color=Color.YELLOW,
)
# One graph for all five values on one scale. The lines are drawn in the
# order given: machines, occupied machines, then the three session counts.
# The graph is used by the pool services and by hv-AllPools because they
# write the same metric names.
graph_horizon_pool_overview = Graph(
    name="horizon_pool_overview",
    title=Title("Pool machines and sessions"),
    simple_lines=[
        "num_machines",
        "occupancy_count",
        "num_connected_sessions",
        "num_idle_sessions",
        "num_disconnected_sessions",
    ],
)
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/horizon_mon_uag.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag.py - Checkmk graphing (metrics and graphs of the UAG services)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / cmk.graphing.v1
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/horizon_mon_uag.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Titles, units and colors of the metrics that agent_based/
#   horizon_mon_uag.py writes for the services hv-UAG-<name>. The metric
#   names must equal the names used there (OPTIONAL_COUNTERS and the
#   Metric(...) calls). Two graphs: connections and unrecognized requests.
#   The certificate days have a metric but no graph of their own; Checkmk
#   draws a single-metric graph for it.
from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, Unit
# Units: "days" for the remaining certificate validity, a plain number for
# all counters.
UNIT_DAYS = Unit(DecimalNotation("days"))
UNIT_COUNT = Unit(DecimalNotation(""))
# Written for valid and invalid certificates as soon as the remaining
# validity is known. Not written for the state "unknown" or if the
# certificate option is off in the Bakery rule, so the graph then has a gap.
metric_horizon_uag_cert_days = Metric(
    name="horizon_uag_cert_days",
    title=Title("UAG certificate remaining validity"),
    unit=UNIT_DAYS,
    color=Color.BLUE,
)
# Active connections as reported by the gateway. No Bakery option is needed
# for it.
metric_horizon_uag_active_connections = Metric(
    name="horizon_uag_active_connections",
    title=Title("UAG active connections"),
    unit=UNIT_COUNT,
    color=Color.BLUE,
)
# Blast, PCoIP and the four unrecognized counters below exist only if the
# matching option is on in the Bakery rule (see OPTIONAL_COUNTERS in the
# check file). The colors differ so that the lines can be told apart.
metric_horizon_uag_blast_connections = Metric(
    name="horizon_uag_blast_connections",
    title=Title("UAG Blast connections"),
    unit=UNIT_COUNT,
    color=Color.GREEN,
)

metric_horizon_uag_pcoip_connections = Metric(
    name="horizon_uag_pcoip_connections",
    title=Title("UAG PCoIP connections"),
    unit=UNIT_COUNT,
    color=Color.ORANGE,
)

metric_horizon_uag_unrecognized_blast = Metric(
    name="horizon_uag_unrecognized_blast",
    title=Title("UAG unrecognized Blast requests"),
    unit=UNIT_COUNT,
    color=Color.RED,
)

metric_horizon_uag_unrecognized_pcoip = Metric(
    name="horizon_uag_unrecognized_pcoip",
    title=Title("UAG unrecognized PCoIP requests"),
    unit=UNIT_COUNT,
    color=Color.PURPLE,
)

metric_horizon_uag_unrecognized_tunnel = Metric(
    name="horizon_uag_unrecognized_tunnel",
    title=Title("UAG unrecognized tunnel requests"),
    unit=UNIT_COUNT,
    color=Color.CYAN,
)

metric_horizon_uag_unrecognized_xmlapi = Metric(
    name="horizon_uag_unrecognized_xmlapi",
    title=Title("UAG unrecognized XML API requests"),
    unit=UNIT_COUNT,
    color=Color.YELLOW,
)
# optional names the metrics that may be missing; the graph is still shown
# without them. This is needed because Blast and PCoIP depend on Bakery
# options. The active connections are not optional.
graph_horizon_uag_connections = Graph(
    name="horizon_uag_connections",
    title=Title("UAG connections"),
    simple_lines=[
        "horizon_uag_active_connections",
        "horizon_uag_blast_connections",
        "horizon_uag_pcoip_connections",
    ],
    optional=[
        "horizon_uag_blast_connections",
        "horizon_uag_pcoip_connections",
    ],
)
# All four counters depend on the Bakery option "unrecognized requests",
# so all of them are optional.
graph_horizon_uag_unrecognized = Graph(
    name="horizon_uag_unrecognized_requests",
    title=Title("UAG unrecognized requests"),
    simple_lines=[
        "horizon_uag_unrecognized_blast",
        "horizon_uag_unrecognized_pcoip",
        "horizon_uag_unrecognized_tunnel",
        "horizon_uag_unrecognized_xmlapi",
    ],
    optional=[
        "horizon_uag_unrecognized_blast",
        "horizon_uag_unrecognized_pcoip",
        "horizon_uag_unrecognized_tunnel",
        "horizon_uag_unrecognized_xmlapi",
    ],
)
```

===== local/share/check_mk/agents/windows/plugins/horizon_mon_pool_usage.ps1 =====
```powershell
# =============================================================================
# horizon_mon_pool_usage.ps1 - Checkmk Windows agent plugin (PowerShell)
#
# Version 0.2.2 - Checkmk 2.4 and 2.5 / Omnissa Horizon REST API
#
# File:
#   local/share/check_mk/agents/windows/plugins/horizon_mon_pool_usage.ps1
#
# Tested with:
#   Omnissa Horizon 25.03 (minimum version tested). Whether the REST API
#   versions listed below are also available in earlier Horizon releases
#   has not been verified.
#
# Requires (on the Windows host):
#   PowerShell module "GMSACredential" (provides Get-GMSACredential).
#   It must be usable by the account that runs the agent. The module is
#   not part of this extension and is not delivered by the Bakery. It
#   must be installed on this host and be found in the module path of the
#   account that runs the agent (for example the system module directory
#   under System32). Without it the call fails and the outer catch writes
#   the PowerShell error text as ERROR|<text> into the pool section.
#
# REST calls used (version in the path):
#   POST  /login and /logout
#   GET   inventory/v11/desktop-pools
#   GET   monitor/v3/desktop-pools/metrics
#   GET   monitor/v1/machines/count-metrics (optional: machine states)
#   GET   inventory/v7/machines        (optional: machine state details)
#   GET   monitor/v5/gateways          (optional: UAG)
#   GET   monitor/v1/licenses/usage-metrics (optional: licence usage)
#
# Configuration:
#   horizon_mon_pool_usage.cfg (JSON, read from $env:MK_CONFDIR, created by
#   the Bakery)
#
# Sections:
#   horizon_mon_pool_usage, horizon_mon_already_used,
#   horizon_mon_unreachable, horizon_mon_uag, horizon_mon_licence
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers (0.1.3 to 0.5.x) belong to extension
#   versions up to 0.1.2. References such as "v0.1.3" or "0.5.0" in the
#   code refer to that old numbering.
#
# Role in the chain:
#   Delivered by bakery/horizon_mon_bakery_config.py together with the
#   .cfg (JSON). This plugin reads the .cfg, queries the Horizon REST API
#   and writes the sections listed above. agent_based/*.py parse them;
#   section names and column order must match the parsers.
#
# Errors:
#   A failure is written as one line "ERROR|<text>" into the affected
#   section. The check plugins show it as UNKNOWN with that text. Errors
#   before the pool output (config, login, pools, metrics) go into the
#   pool section; the optional sections report their own errors.
# =============================================================================

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# -----------------------------------------------------------------------------
# constants for machine queries
# -----------------------------------------------------------------------------
$MachineStateField = "state"        # field with the machine state (inventory/v7/machines)
$MachinesPageSize  = 500            # machines per page
$MachinesMaxPages  = 100            # safeguard against endless loops
$MaxMachineNames   = 5              # max. machine names per pool in the output
$NoPoolName        = "(no pool)"    # collective name for machines without a pool

# -----------------------------------------------------------------------------
# Read the configuration file created by the Bakery
# -----------------------------------------------------------------------------
$ConfigFileName = "horizon_mon_pool_usage.cfg"
$ConfigPath     = Join-Path $env:MK_CONFDIR $ConfigFileName

# The .cfg is JSON, written by the Bakery config. $Config.<Key> uses the
# JSON keys from the key table in bakery/horizon_mon_bakery_config.py.
# A config error is reported in the pool section only. The plugin then
# stops (exit 1) and writes no other section.
if (-not (Test-Path $ConfigPath)) {
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|Configuration file not found: $ConfigPath. Check whether the Bakery rule 'Horizon monitoring agent (Windows)' is active for this host."
    exit 1
}

try {
    $Config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
}
catch {
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|Configuration file could not be loaded as JSON: $ConfigPath"
    exit 1
}

$HorizonServer = $Config.HorizonServer
$Domain        = $Config.Domain
$GMSAName      = $Config.GMSAName

# The three required keys. The Bakery rule already rejects empty values;
# this check covers a hand-edited or damaged .cfg.
if ([string]::IsNullOrWhiteSpace($HorizonServer) -or
    [string]::IsNullOrWhiteSpace($Domain) -or
    [string]::IsNullOrWhiteSpace($GMSAName)) {
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|Configuration file incomplete: HorizonServer, Domain and GMSAName must be set in $ConfigPath."
    exit 1
}

# Optional features. A missing key evaluates to [bool]$null = False.
$CollectAlreadyUsed = [bool]$Config.CollectAlreadyUsed
$CollectUnreachable = [bool]$Config.CollectUnreachable
$CollectMaintenance = [bool]$Config.CollectMaintenance
$CollectLicence     = [bool]$Config.CollectLicence

# Optional UAG feature: main switch and four sub-options.
$CollectUag       = [bool]$Config.CollectUag
$UagCollectBlast  = [bool]$Config.UagBlastConnections
$UagCollectPcoip  = [bool]$Config.UagPcoipConnections
$UagCollectCert   = [bool]$Config.UagCertificateHealth
$UagCollectUnrec  = [bool]$Config.UagUnrecognizedRequests

$BaseUrl = "https://$HorizonServer/rest"

# Important: append the dollar sign by string concatenation so that PowerShell does
# not interpret it as a variable
$Username = $GMSAName + '$'

# -----------------------------------------------------------------------------
# Helper functions for the machine query
# -----------------------------------------------------------------------------

# Removes characters that would break the section format (sep(124)).
function ConvertTo-SafeField {
    param([string]$Value)
    return (($Value -replace '[|\r\n]+', '/').Trim())
}

# Reads all machines page by page (page/size) from inventory/v7/machines.
# More pages are requested while the header HAS_MORE_RECORDS is
# "true" or if the page was full. The JSON response is explicitly
# decoded as UTF-8.
function Get-HorizonMachineList {
    param(
        [Parameter(Mandatory = $true)][string]$BaseUrl,
        [Parameter(Mandatory = $true)][hashtable]$Headers,
        [int]$PageSize = 500,
        [int]$MaxPages = 100
    )

    $All  = New-Object 'System.Collections.Generic.List[object]'
    $Page = 1

    while ($true) {
        if ($Page -gt $MaxPages) {
            throw "Machines API: more than $MaxPages pages, aborting."
        }

        $Uri  = "$BaseUrl/inventory/v7/machines?page=$Page&size=$PageSize"
        $Resp = Invoke-WebRequest -Uri $Uri -Method GET -Headers $Headers -UseBasicParsing

        $Json  = [System.Text.Encoding]::UTF8.GetString($Resp.RawContentStream.ToArray())
        $Items = @()

        if (-not [string]::IsNullOrWhiteSpace($Json)) {
            $Parsed = $Json | ConvertFrom-Json
            if ($null -ne $Parsed) {
                if ($Parsed -is [System.Array])  { $Items = @($Parsed) }
                elseif ($null -ne $Parsed.items) { $Items = @($Parsed.items) }
                elseif ($null -ne $Parsed.data)  { $Items = @($Parsed.data) }
                else                             { $Items = @($Parsed) }
            }
        }

        foreach ($Item in $Items) {
            if ($null -ne $Item) { $All.Add($Item) }
        }

        $HasMore = ([string]$Resp.Headers['HAS_MORE_RECORDS']).Trim() -ieq 'true'

        if ($Items.Count -eq 0) { break }
        if (-not $HasMore -and $Items.Count -lt $PageSize) { break }

        $Page++
    }

    return $All.ToArray()
}

# Determines the pool name of a machine: first via pool ID, then via desktop_pool_name of the machine,
# otherwise the collective name.
function Get-MachinePoolName {
    param(
        $Machine,
        [hashtable]$PoolNameById,
        [string]$Fallback
    )

    $PoolId = [string]$Machine.desktop_pool_id
    if (-not [string]::IsNullOrWhiteSpace($PoolId) -and $PoolNameById.ContainsKey($PoolId)) {
        return $PoolNameById[$PoolId]
    }

    $Embedded = [string]$Machine.desktop_pool_name
    if (-not [string]::IsNullOrWhiteSpace($Embedded)) {
        return (ConvertTo-SafeField $Embedded)
    }

    return $Fallback
}

# Counts the machines of one state per pool and writes the section.
function Write-HorizonMachineSection {
    param(
        [Parameter(Mandatory = $true)][string]$SectionName,
        [Parameter(Mandatory = $true)][string]$StateValue,
        [object[]]$Machines,
        [object[]]$Pools,
        [hashtable]$PoolNameById,
        [string]$StateField,
        [int]$MaxNames,
        [string]$NoPool
    )

    $Counts = [ordered]@{}
    $Names  = @{}

    # Every known pool gets a line, even with count 0.
    foreach ($Pool in $Pools) {
        if ($null -eq $Pool) { continue }
        $PoolName = ConvertTo-SafeField ([string]$Pool.name)
        if ([string]::IsNullOrWhiteSpace($PoolName)) { continue }
        if (-not $Counts.Contains($PoolName)) {
            $Counts[$PoolName] = 0
            $Names[$PoolName]  = New-Object 'System.Collections.Generic.List[string]'
        }
    }

    foreach ($Machine in $Machines) {
        if ($null -eq $Machine) { continue }
        if (([string]$Machine.$StateField) -ine $StateValue) { continue }

        $PoolName = Get-MachinePoolName -Machine $Machine -PoolNameById $PoolNameById -Fallback $NoPool

        if (-not $Counts.Contains($PoolName)) {
            $Counts[$PoolName] = 0
            $Names[$PoolName]  = New-Object 'System.Collections.Generic.List[string]'
        }

        $Counts[$PoolName] = $Counts[$PoolName] + 1
        if ($Names[$PoolName].Count -lt $MaxNames) {
            $Names[$PoolName].Add((ConvertTo-SafeField ([string]$Machine.name)))
        }
    }

    Write-Host ("<<<{0}:sep(124)>>>" -f $SectionName)
    Write-Host "pool|count|machines"

    foreach ($Key in $Counts.Keys) {
        if ($Key -eq $NoPool -and $Counts[$Key] -eq 0) { continue }
        Write-Host ("{0}|{1}|{2}" -f $Key, $Counts[$Key], ($Names[$Key] -join ","))
    }
}

# -----------------------------------------------------------------------------
# Helper function for the UAG query:
# returns an empty string for $null and removes characters that would break
# the section format (sep(124)).
# -----------------------------------------------------------------------------
function ConvertTo-UagField {
    param($Value)
    if ($null -eq $Value) { return "" }
    return (([string]$Value) -replace '[|\r\n]', ' ').Trim()
}

$AccessToken  = $null
$RefreshToken = $null
$Headers      = $null

try {
    # -------------------------------------------------------------------------
    # gMSA credential
    # -------------------------------------------------------------------------
    $GMSACred = Get-GMSACredential `
        -GMSAName $GMSAName `
        -Domain   $Domain

    if ($null -eq $GMSACred) {
        throw "Get-GMSACredential delivered no credential object."
    }

    if ($null -eq $GMSACred.Password) {
        throw "Get-GMSACredential delivered a credential but no password."
    }

    $PasswordPlainText = $GMSACred.GetNetworkCredential().Password

    if ([string]::IsNullOrWhiteSpace($PasswordPlainText)) {
        throw "The gMSA credential has no valid password."
    }

    # -------------------------------------------------------------------------
    # Log in to the Horizon REST API
    # Pass UTF-8 bytes explicitly so that special characters
    # in the password are sent correctly (otherwise 400 Bad Request).
    # -------------------------------------------------------------------------
    $LoginBodyJson = [ordered]@{
        username = $Username
        domain   = $Domain
        password = $PasswordPlainText
    } | ConvertTo-Json -Compress

    $Utf8NoBom      = New-Object System.Text.UTF8Encoding($false)
    $LoginBodyBytes = $Utf8NoBom.GetBytes($LoginBodyJson)

    $LoginWebResponse = Invoke-WebRequest `
        -Uri         "$BaseUrl/login" `
        -Method      POST `
        -Headers     @{ Accept = "application/json" } `
        -ContentType "application/json; charset=utf-8" `
        -Body        $LoginBodyBytes `
        -UseBasicParsing

    $LoginResponse = $LoginWebResponse.Content | ConvertFrom-Json

    $AccessToken  = $LoginResponse.access_token
    $RefreshToken = $LoginResponse.refresh_token

    if ([string]::IsNullOrWhiteSpace($AccessToken)) {
        throw "No access token found in the login response."
    }

    if ([string]::IsNullOrWhiteSpace($RefreshToken)) {
        throw "No refresh token found in the login response."
    }

    $Headers = @{
        Authorization = "Bearer $AccessToken"
    }

    # -------------------------------------------------------------------------
    # Desktop pools query (API v11)
    # -------------------------------------------------------------------------
    $PoolsResponse = Invoke-RestMethod `
        -Uri     "$BaseUrl/inventory/v11/desktop-pools" `
        -Method  GET `
        -Headers $Headers

    if ($null -eq $PoolsResponse) {
        throw "The pools API delivered no data."
    }

    if ($PoolsResponse -is [System.Array]) {
        $Pools = @($PoolsResponse)
    }
    elseif ($null -ne $PoolsResponse.items) {
        $Pools = @($PoolsResponse.items)
    }
    elseif ($null -ne $PoolsResponse.data) {
        $Pools = @($PoolsResponse.data)
    }
    else {
        $Pools = @($PoolsResponse)
    }

    # -------------------------------------------------------------------------
    # Desktop pool metrics query (API v3)
    # -------------------------------------------------------------------------
    $MetricsResponse = Invoke-RestMethod `
        -Uri     "$BaseUrl/monitor/v3/desktop-pools/metrics" `
        -Method  GET `
        -Headers $Headers

    if ($null -eq $MetricsResponse) {
        throw "The metrics API delivered no data."
    }

    if ($MetricsResponse -is [System.Array]) {
        $Metrics = @($MetricsResponse)
    }
    elseif ($null -ne $MetricsResponse.items) {
        $Metrics = @($MetricsResponse.items)
    }
    elseif ($null -ne $MetricsResponse.data) {
        $Metrics = @($MetricsResponse.data)
    }
    else {
        $Metrics = @($MetricsResponse)
    }

    # Index the metrics by pool ID
    $MetricsById = @{}
    foreach ($Metric in $Metrics) {
        if ($null -ne $Metric -and $null -ne $Metric.id) {
            $MetricsById[[string]$Metric.id] = $Metric
        }
    }

    # -------------------------------------------------------------------------
    # Checkmk output: Pools
    # -------------------------------------------------------------------------
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "name|enabled|num_machines|num_connected_sessions|occupancy_count|num_disconnected_sessions|num_idle_sessions"

    foreach ($Pool in $Pools) {
        if ($null -eq $Pool) { continue }

        $PoolId  = [string]$Pool.id
        $Name    = $Pool.name
        $Enabled = $Pool.enabled
        $Metric  = $MetricsById[$PoolId]

        $NumMachines    = if ($null -ne $Metric -and
                              $null -ne $Metric.num_machines) {
                              $Metric.num_machines } else { "" }

        $NumConnected   = if ($null -ne $Metric -and
                              $null -ne $Metric.num_connected_sessions) {
                              $Metric.num_connected_sessions } else { "" }

        $OccupancyCount = if ($null -ne $Metric -and
                              $null -ne $Metric.occupancy_count) {
                              $Metric.occupancy_count } else { "" }

        $NumDisconnected = if ($null -ne $Metric -and
                              $null -ne $Metric.num_disconnected_sessions) {
                              $Metric.num_disconnected_sessions } else { "" }

        $NumIdle        = if ($null -ne $Metric -and
                              $null -ne $Metric.num_idle_sessions) {
                              $Metric.num_idle_sessions } else { "" }

        Write-Host "$Name|$Enabled|$NumMachines|$NumConnected|$OccupancyCount|$NumDisconnected|$NumIdle"
    }

    # -------------------------------------------------------------------------
    # Checkmk output: Optional Feature
    # -------------------------------------------------------------------------
    #
    # One section per state. The section name must equal the
    # AgentSection name in agent_based/horizon_mon_machine_states.py
    # (one parser serves both). Columns as read by the parser:
    # pool | count | machine names (comma-separated).
    if ($CollectAlreadyUsed -or $CollectUnreachable -or $CollectMaintenance) {
        try {
            # Check aggregate counts for enabled states before requesting inventory.
            $StateSpecs = @()
            if ($CollectAlreadyUsed) { $StateSpecs += @{ State='ALREADY_USED'; Group='problem_count'; Key='already_used' } }
            if ($CollectUnreachable) { $StateSpecs += @{ State='AGENT_UNREACHABLE'; Group='problem_count'; Key='agent_unreachable' } }
            if ($CollectMaintenance) { $StateSpecs += @{ State='MAINTENANCE'; Group='under_construction_count'; Key='maintenance' } }

            $CountMetrics = Invoke-RestMethod -Uri "$BaseUrl/monitor/v1/machines/count-metrics" -Method GET -Headers $Headers
            if ($null -eq $CountMetrics) { throw 'Machine count-metrics API: empty response.' }
            $StateTotals = @{}
            foreach ($Spec in $StateSpecs) {
                [long]$Total = 0
                foreach ($Category in @('virtual_center_vm_counts', 'un_managed_machine_counts')) {
                    $CategoryProp = $CountMetrics.PSObject.Properties[$Category]
                    if ($null -eq $CategoryProp -or $null -eq $CategoryProp.Value) { throw "Machine count-metrics API: missing $Category." }
                    $GroupProp = $CategoryProp.Value.PSObject.Properties[$Spec.Group]
                    if ($null -eq $GroupProp -or $null -eq $GroupProp.Value) { throw "Machine count-metrics API: missing $Category.$($Spec.Group)." }
                    $CountProp = $GroupProp.Value.PSObject.Properties[$Spec.Key]
                    if ($null -eq $CountProp -or $null -eq $CountProp.Value) { throw "Machine count-metrics API: missing $Category.$($Spec.Group).$($Spec.Key)." }
                    $Value = $CountProp.Value
                    [long]$Count = 0
                    if (($Value -isnot [int] -and $Value -isnot [long]) -or
                        -not [long]::TryParse([string]$Value, [ref]$Count) -or $Count -lt 0) {
                        throw "Machine count-metrics API: invalid count at $Category.$($Spec.Group).$($Spec.Key)."
                    }
                    if ($Count -gt ([long]::MaxValue - $Total)) { throw "Machine count-metrics API: count overflow for $($Spec.State)." }
                    $Total += $Count
                }
                $StateTotals[$Spec.State] = $Total
            }
            $NeedsInventory = $false
            foreach ($Spec in $StateSpecs) {
                if ($StateTotals[$Spec.State] -gt 0) { $NeedsInventory = $true }
            }
            $Machines = @()
            if ($NeedsInventory) {
                $Machines = @(Get-HorizonMachineList `
                    -BaseUrl $BaseUrl -Headers $Headers `
                    -PageSize $MachinesPageSize -MaxPages $MachinesMaxPages)
                foreach ($Machine in $Machines) {
                    if ($null -eq $Machine -or $null -eq $Machine.PSObject.Properties[$MachineStateField] -or
                        [string]::IsNullOrWhiteSpace([string]$Machine.$MachineStateField)) {
                        throw "Machines API: field '$MachineStateField' is missing or empty."
                    }
                }
                # Avoid publishing inconsistent results if the two snapshots differ.
                foreach ($Spec in $StateSpecs) {
                    $Found = @($Machines | Where-Object { ([string]$_.$MachineStateField) -ieq $Spec.State }).Count
                    if ($Found -ne $StateTotals[$Spec.State]) {
                        throw "Machine state $($Spec.State): count-metrics reports $($StateTotals[$Spec.State]), inventory reports $Found. States may have changed between requests."
                    }
                }
            }

            if ($Machines.Count -gt 0 -and
                $null -eq $Machines[0].PSObject.Properties[$MachineStateField]) {
                throw "Machines API: field '$MachineStateField' is missing in the response."
            }

            $PoolNameById = @{}
            foreach ($Pool in $Pools) {
                if ($null -ne $Pool -and $null -ne $Pool.id) {
                    $PoolNameById[[string]$Pool.id] = (ConvertTo-SafeField ([string]$Pool.name))
                }
            }

            if ($CollectAlreadyUsed) {
                Write-HorizonMachineSection `
                    -SectionName  "horizon_mon_already_used" `
                    -StateValue   "ALREADY_USED" `
                    -Machines     $Machines `
                    -Pools        $Pools `
                    -PoolNameById $PoolNameById `
                    -StateField   $MachineStateField `
                    -MaxNames     $MaxMachineNames `
                    -NoPool       $NoPoolName
            }

            if ($CollectUnreachable) {
                Write-HorizonMachineSection `
                    -SectionName  "horizon_mon_unreachable" `
                    -StateValue   "AGENT_UNREACHABLE" `
                    -Machines     $Machines `
                    -Pools        $Pools `
                    -PoolNameById $PoolNameById `
                    -StateField   $MachineStateField `
                    -MaxNames     $MaxMachineNames `
                    -NoPool       $NoPoolName
            }

            if ($CollectMaintenance) {
                Write-HorizonMachineSection `
                    -SectionName  "horizon_mon_maintenance" `
                    -StateValue   "MAINTENANCE" `
                    -Machines     $Machines `
                    -Pools        $Pools `
                    -PoolNameById $PoolNameById `
                    -StateField   $MachineStateField `
                    -MaxNames     $MaxMachineNames `
                    -NoPool       $NoPoolName
            }
        }
        catch {
            # Cleaned for the pipe format (CR, LF and | replaced). The same
            # text goes into every enabled machine section; the check shows
            # it as UNKNOWN "Horizon API error: <text>".

            $ErrText = ($_.Exception.Message -replace '[\r\n\|]+', ' ')
            if ($CollectAlreadyUsed) {
                Write-Host "<<<horizon_mon_already_used:sep(124)>>>"
                Write-Host "ERROR|$ErrText"
            }
            if ($CollectUnreachable) {
                Write-Host "<<<horizon_mon_unreachable:sep(124)>>>"
                Write-Host "ERROR|$ErrText"
            }
            if ($CollectMaintenance) {
            Write-Host "<<<horizon_mon_maintenance:sep(124)>>>"
            Write-Host "ERROR|$ErrText"
            }

        }
    }

    # -------------------------------------------------------------------------
    # Checkmk output: optional UAG section
    # -------------------------------------------------------------------------
    #
    # The sub-switches ($UagCollect*) only decide which values are filled
    # in. A switched-off value is written as an empty field and never left
    # out, so the column order stays fixed.
    if ($CollectUag) {
        $UagLines = New-Object System.Collections.Generic.List[string]

        try {
            $GwResponse = Invoke-RestMethod `
                -Uri     "$BaseUrl/monitor/v5/gateways" `
                -Method  GET `
                -Headers $Headers

            if     ($null -eq $GwResponse)          { $Gateways = @() }
            elseif ($GwResponse -is [System.Array]) { $Gateways = @($GwResponse) }
            elseif ($null -ne $GwResponse.items)    { $Gateways = @($GwResponse.items) }
            elseif ($null -ne $GwResponse.data)     { $Gateways = @($GwResponse.data) }
            else                                    { $Gateways = @($GwResponse) }

            foreach ($Gw in $Gateways) {
                if ($null -eq $Gw) { continue }

                $Details = $Gw.details
                $Cert    = $Gw.gateway_certificate_health

                $Blast = ""; $Pcoip = ""
                $CertValid = ""; $CertDays = ""; $CertReasons = ""
                $UnrecBlast = ""; $UnrecPcoip = ""; $UnrecTunnel = ""; $UnrecXmlapi = ""

                if ($UagCollectBlast) { $Blast = $Gw.blast_connection_count }
                if ($UagCollectPcoip) { $Pcoip = $Gw.pcoip_connection_count }

                if ($UagCollectCert) {
                    # days_before_expiry can be missing (observed with
                    # OCSPSTATUS=FAILED). The field then stays empty and no
                    # certificate metric is written. Without any health
                    # object, cert_valid is set to "unknown".
                    if ($null -ne $Cert -and $null -ne $Cert.valid) {
                        $CertValid   = $Cert.valid
                        $CertDays    = $Cert.days_before_expiry
                        $CertReasons = @($Cert.invalid_reasons) -join ','
                    }
                    else {
                        $CertValid = "unknown"
                    }
                }

                if ($UagCollectUnrec) {
                    $UnrecBlast  = $Gw.unrecognized_blast_requests_count
                    $UnrecPcoip  = $Gw.unrecognized_pcoip_requests_count
                    $UnrecTunnel = $Gw.unrecognized_tunnel_requests_count
                    $UnrecXmlapi = $Gw.unrecognized_xmlapi_requests_count
                }
                # Column order: must equal the header line written below and
                # the column list in agent_based/horizon_mon_uag.py (17
                # columns). Change all three together.
                $Fields = @(
                    $Gw.name, $Gw.status,
                    $Details.type, $Details.address, $Details.version, $Details.internal,
                    $Gw.active_connection_count, $Blast, $Pcoip,
                    $CertValid, $CertDays, $CertReasons,
                    $UnrecBlast, $UnrecPcoip, $UnrecTunnel, $UnrecXmlapi,
                    $Gw.last_updated_timestamp
                )
                $UagLines.Add((($Fields | ForEach-Object { ConvertTo-UagField $_ }) -join '|'))
            }
            # Written after the loop on purpose: an error inside the loop
            # must not leave a half section (see catch).
            Write-Host "<<<horizon_mon_uag:sep(124)>>>"
            Write-Host "name|status|type|address|version|internal|active|blast|pcoip|cert_valid|cert_days|cert_reasons|unrec_blast|unrec_pcoip|unrec_tunnel|unrec_xmlapi|last_updated"
            foreach ($Line in $UagLines) { Write-Host $Line }
        }
        catch {
            # Only the UAG section gets the error; the other sections are
            # not affected.
            Write-Host "<<<horizon_mon_uag:sep(124)>>>"
            Write-Host ("ERROR|" + (ConvertTo-UagField $_.Exception.Message))
        }
    }
    # -------------------------------------------------------------------------
    # Checkmk output: licence usage section
    # -------------------------------------------------------------------------
    #
    # One line per usage value: metric|current|highest. The line format has no
    # fixed column order for the values, so new keys can be added to
    # $LicenceKeys without changing the other columns. A value that the API
    # does not deliver is written as an empty field.
    if ($CollectLicence) {
        try {
            $LicResponse = Invoke-RestMethod `
                -Uri     "$BaseUrl/monitor/v1/licenses/usage-metrics" `
                -Method  GET `
                -Headers $Headers

            $LicenceKeys = @(
                'concurrent_application_sessions',
                'concurrent_collaborative_sessions',
                'concurrent_full_vm_sessions',
                'concurrent_unmanaged_vm_sessions',
                'total_collaborators',
                'total_concurrent_connections',
                'total_concurrent_sessions',
                'total_named_users'
            )

            $LicCurrent = $LicResponse.current_usage
            $LicHighest = $LicResponse.highest_usage
            $LicLines   = New-Object System.Collections.Generic.List[string]

            foreach ($Key in $LicenceKeys) {
                $Cur = ""; $High = ""
                # PSObject.Properties[...] returns $null for a missing key and
                # never throws, also not in strict mode.
                if ($null -ne $LicCurrent -and $null -ne $LicCurrent.PSObject.Properties[$Key]) {
                    $Cur = $LicCurrent.$Key
                }
                if ($null -ne $LicHighest -and $null -ne $LicHighest.PSObject.Properties[$Key]) {
                    $High = $LicHighest.$Key
                }
                $LicLines.Add(((@($Key, $Cur, $High) | ForEach-Object { ConvertTo-UagField $_ }) -join '|'))
            }

            # Written after the loop on purpose: an error inside the loop must
            # not leave a half section (see catch).
            Write-Host "<<<horizon_mon_licence:sep(124)>>>"
            Write-Host "metric|current|highest"
            foreach ($Line in $LicLines) { Write-Host $Line }
        }
        catch {
            # Only the licence section gets the error; the other sections are
            # not affected.
            Write-Host "<<<horizon_mon_licence:sep(124)>>>"
            Write-Host ("ERROR|" + (ConvertTo-UagField $_.Exception.Message))
        }
    }

}
# Everything before the pool output ends here (login, credential, pools
# API, metrics API). The text goes into the pool section; pool_usage.py
# shows it as UNKNOWN in hv-AllPools and in the pool services.
catch {
    # Column order: must equal the column list in
    # agent_based/horizon_mon_pool_usage.py (7 columns). A metric that the
    # API does not deliver is written as an empty field.
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|$($_.Exception.Message)"
}
finally {
    # -------------------------------------------------------------------------
    # Logout
    # -------------------------------------------------------------------------
    # Runs after success and after errors. Logout only if the login
    # succeeded (tokens are set).
    if ($AccessToken -and $RefreshToken -and $Headers) {
        try {
            $LogoutBody = @{
                refresh_token = $RefreshToken
            } | ConvertTo-Json

            Invoke-RestMethod `
                -Uri         "$BaseUrl/logout" `
                -Method      POST `
                -Headers     $Headers `
                -ContentType "application/json" `
                -Body        $LogoutBody |
                Out-Null
        }
        catch {
            # Do not write logout errors in stdout; they would disturb the Checkmk output.
        }
    }

    # Remove sensitive values from memory
    $PasswordPlainText = $null
    $GMSACred          = $null
    $AccessToken       = $null
    $RefreshToken      = $null
    $Headers           = $null
    $LoginBodyJson     = $null
    $LoginBodyBytes    = $null
    $LogoutBody        = $null
}
```

===== local/share/check_mk/locale/packages/horizon_mon/de/LC_MESSAGES/horizon_mon.po =====
```text
# horizon_mon.po - German translation (gettext source)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / catalog "multisite"
#
# File:
#   local/share/check_mk/locale/packages/horizon_mon/de/LC_MESSAGES/horizon_mon.po
#   Compile to multisite.mo in the same folder (only this file name is
#   loaded): msgfmt horizon_mon.po -o multisite.mo
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier states belong to extension versions up to 0.1.2.

msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\n"
"Language: de\n"
"Plural-Forms: nplurals=2; plural=(n != 1);\n"
"Project-Id-Version: horizon_mon 0.2.2\n"
"PO-Revision-Date: 2026-10-21 14:00+0200\n"
"Last-Translator: horizon_mon\n"
"Language-Team: German\n"
"MIME-Version: 1.0\n"
"Content-Transfer-Encoding: 8bit\n"

msgid "Horizon monitoring agent (Windows)"
msgstr "Horizon-Monitoring-Agent (Windows)"

msgid "Enables the distribution of the Horizon monitoring agent plugin for this connection server."
msgstr "Aktiviert die Verteilung des Horizon-Monitoring-Agent-Plugins für diesen Connection Server."

msgid "Deploy plugin"
msgstr "Plugin verteilen"

msgid "Do not deploy"
msgstr "Nicht verteilen"

msgid "Deploy"
msgstr "Verteilen"

msgid "Horizon Connection Server (FQDN)"
msgstr "Horizon Connection Server (FQDN)"

msgid "Fully qualified hostname of the Horizon Connection Server, e.g. horizon.my-company.com"
msgstr "Vollqualifizierter Hostname des Horizon Connection Servers, z. B. horizon.meine-firma.de"

msgid "The Horizon Connection Server (FQDN) must not be empty."
msgstr "Der Horizon Connection Server (FQDN) darf nicht leer sein."

msgid "Active Directory domain (NetBIOS)"
msgstr "Active-Directory-Domäne (NetBIOS)"

msgid "The Active Directory domain must not be empty."
msgstr "Die Active-Directory-Domäne darf nicht leer sein."

msgid "gMSA account name"
msgstr "gMSA-Kontoname"

msgid "Name of the Group Managed Service Account without the trailing dollar sign, e.g. Horizon_Server. The dollar sign is appended automatically by the plugin."
msgstr "Name des Group Managed Service Account ohne abschließendes Dollarzeichen, z. B. Horizon_Server. Das Dollarzeichen wird vom Plugin automatisch angehängt."

msgid "The gMSA account name must not be empty."
msgstr "Der gMSA-Kontoname darf nicht leer sein."

msgid "Connected sessions"
msgstr "Verbundene Sitzungen"

msgid "Collect machines in state ALREADY_USED"
msgstr "Maschinen im Status ALREADY_USED erfassen"

msgid "Collect machines in state AGENT_UNREACHABLE"
msgstr "Maschinen im Status AGENT_UNREACHABLE erfassen"

msgid "Enabled"
msgstr "Aktiviert"

msgid "Queries the Horizon machine inventory and counts the machines per pool that are in state AGENT_UNREACHABLE. This creates the service hv-AgentUnreachable. In a healthy environment the count is 0."
msgstr "Fragt das Horizon-Maschineninventar ab und zählt je Pool die Maschinen im Status AGENT_UNREACHABLE. Dadurch wird der Service hv-AgentUnreachable erzeugt. In einer fehlerfreien Umgebung ist die Anzahl 0."

msgid "Horizon machines in state ALREADY_USED"
msgstr "Horizon-Maschinen im Status ALREADY_USED"

msgid "Horizon machines in state AGENT_UNREACHABLE"
msgstr "Horizon-Maschinen im Status AGENT_UNREACHABLE"

msgid "Thresholds for the service hv-AlreadyUsed. The levels apply to the total number of machines in state ALREADY_USED over all pools."
msgstr "Schwellenwerte für den Service hv-AlreadyUsed. Die Schwellen gelten für die Gesamtzahl der Maschinen im Status ALREADY_USED über alle Pools."

msgid "Thresholds for the service hv-AgentUnreachable. The levels apply to the total number of machines in state AGENT_UNREACHABLE over all pools."
msgstr "Schwellenwerte für den Service hv-AgentUnreachable. Die Schwellen gelten für die Gesamtzahl der Maschinen im Status AGENT_UNREACHABLE über alle Pools."

msgid "Upper levels for affected machines (all pools)"
msgstr "Obere Schwellenwerte für betroffene Maschinen (alle Pools)"

msgid "The service changes to WARN or CRIT as soon as the total number of affected machines reaches the configured value (greater than or equal). Default: WARN at 3, CRIT at 10."
msgstr "Der Service wechselt auf WARN beziehungsweise CRIT, sobald die Gesamtzahl der betroffenen Maschinen den eingestellten Wert erreicht (größer oder gleich). Standard: WARN ab 3, CRIT ab 10."

msgid "Collect machines in state MAINTENANCE"
msgstr "Maschinen im Status MAINTENANCE erfassen"

msgid "Collects machines in state MAINTENANCE and creates the service hv-Maintenance. Affected machines and their pools are shown when available."
msgstr "Erfasst Maschinen im Status MAINTENANCE und erstellt den Service hv-Maintenance. Betroffene Maschinen und ihre Pools werden angezeigt, sofern diese Informationen verfügbar sind."

msgid "Horizon maintenance machines"
msgstr "Horizon-Maschinen im Wartungsmodus"

msgid "Thresholds for the service hv-Maintenance. The levels apply to the total number of machines in state MAINTENANCE over all pools."
msgstr "Schwellenwerte für den Service hv-Maintenance. Die Schwellen gelten für die Gesamtzahl der Maschinen im Status MAINTENANCE über alle Pools."

msgid "Collect Unified Access Gateways (UAGs)"
msgstr "Unified Access Gateways (UAGs) erfassen"

msgid "Queries the Unified Access Gateways (UAGs) registered at the Horizon Connection Server through the Horizon REST API. Only UAGs that are registered at the Connection Server and visible in the Horizon Console are reported. One service is created per UAG. The gateway status and the number of active connections are always collected; select below which additional values are collected."
msgstr "Fragt die am Horizon Connection Server registrierten Unified Access Gateways (UAGs) über die Horizon-REST-API ab. Berücksichtigt werden nur UAGs, die am Connection Server registriert und in der Horizon Console sichtbar sind. Pro UAG wird ein Service angelegt. Der Gateway-Status und die Anzahl aktiver Verbindungen werden immer erfasst; unten wählst du, welche zusätzlichen Werte erfasst werden."

msgid "Collect Blast connections"
msgstr "Blast-Verbindungen erfassen"

msgid "Also collects the number of Blast connections per UAG."
msgstr "Erfasst zusätzlich die Anzahl der Blast-Verbindungen je UAG."

msgid "Collect PCoIP connections"
msgstr "PCoIP-Verbindungen erfassen"

msgid "Also collects the number of PCoIP connections per UAG."
msgstr "Erfasst zusätzlich die Anzahl der PCoIP-Verbindungen je UAG."

msgid "Collect gateway certificate health"
msgstr "Zertifikatszustand des Gateways erfassen"

msgid "Also collects the certificate health reported by each UAG: validity, days before expiry and the reasons why a certificate is invalid."
msgstr "Erfasst zusätzlich den von jeder UAG gemeldeten Zertifikatszustand: Gültigkeit, verbleibende Tage bis zum Ablauf und die Gründe für ein ungültiges Zertifikat."

msgid "Collect unrecognized requests"
msgstr "Nicht erkannte Anfragen erfassen"

msgid "Also collects the counters for unrecognized Blast, PCoIP, tunnel and XML API requests per UAG. Intended for observation; no thresholds are defined for them yet."
msgstr "Erfasst zusätzlich die Zähler für nicht erkannte Blast-, PCoIP-, Tunnel- und XML-API-Anfragen je UAG. Zur Beobachtung gedacht; dafür sind noch keine Schwellenwerte definiert."

msgid "Horizon UAG certificate"
msgstr "Horizon-UAG-Zertifikat"

msgid "Horizon Monitor"
msgstr "Horizon-Monitor"

msgid "Settings for the services hv-UAG-<name>. The remaining validity of the gateway certificate can be monitored with thresholds. A certificate reported as invalid (for example OCSPSTATUS=FAILED) results in WARN. Only OCSPSTATUS=FAILED can be ignored with the option below."
msgstr "Einstellungen für die Services hv-UAG-<Name>. Die Restlaufzeit des Gateway-Zertifikats lässt sich mit Schwellenwerten überwachen. Ein als ungültig gemeldetes Zertifikat (zum Beispiel OCSPSTATUS=FAILED) führt zu WARN. Nur OCSPSTATUS=FAILED lässt sich mit der folgenden Option ignorieren."

msgid "Remaining certificate validity"
msgstr "Restlaufzeit des Zertifikats"

msgid "The service changes to WARN or CRIT as soon as the remaining validity is at or below the configured number of days. Default: WARN at 30 days, CRIT at 7 days."
msgstr "Der Service wechselt auf WARN beziehungsweise CRIT, sobald die Restlaufzeit die eingestellte Anzahl Tage erreicht oder unterschreitet. Standard: WARN bei 30 Tagen, CRIT bei 7 Tagen."

msgid "Gateway name"
msgstr "Gateway-Name"

msgid "Ignore OCSPSTATUS=FAILED"
msgstr "OCSPSTATUS=FAILED ignorieren"

msgid "The service stays OK if the gateway reports OCSPSTATUS=FAILED"
msgstr "Der Service bleibt OK, wenn das Gateway OCSPSTATUS=FAILED meldet"

msgid "A gateway that cannot reach the OCSP responder, for example because a firewall in the DMZ blocks the connection, reports its certificate as invalid with OCSPSTATUS=FAILED. By default this results in WARN. If this option is enabled, only this reason is ignored: the service stays OK and the summary shows 'Certificate: OCSPSTATUS=FAILED'. Any other invalid reason still results in WARN. To apply the option to selected hosts or gateways only, create a separate rule that contains just this option."
msgstr "Ein Gateway, das den OCSP-Responder nicht erreicht, zum Beispiel weil eine Firewall in der DMZ die Verbindung blockiert, meldet sein Zertifikat mit OCSPSTATUS=FAILED als ungültig. Standardmäßig führt das zu WARN. Ist diese Option aktiv, wird nur dieser Grund ignoriert: Der Service bleibt OK und die Summary zeigt 'Certificate: OCSPSTATUS=FAILED'. Jeder andere Ungültigkeitsgrund führt weiterhin zu WARN. Um die Option nur für ausgewählte Hosts oder Gateways zu setzen, lege eine eigene Regel an, die nur diese Option enthält."

msgid "NetBIOS domain name used for the gMSA logon, e.g. COMPANY"
msgstr "NetBIOS-Domänenname für die gMSA-Anmeldung, z. B. COMPANY"

msgid "Queries the Horizon machine inventory and counts the machines per pool that are in state ALREADY_USED. This creates the service hv-AlreadyUsed. In a healthy environment the count is 0."
msgstr "Fragt das Horizon-Maschineninventar ab und zählt je Pool die Maschinen im Status ALREADY_USED. Dadurch wird der Service hv-AlreadyUsed erzeugt. In einer fehlerfreien Umgebung ist die Anzahl 0."

msgid "UAG connections"
msgstr "UAG-Verbindungen"

msgid "UAG unrecognized requests"
msgstr "Nicht erkannte UAG-Anfragen"

msgid "Machines"
msgstr "Maschinen"

msgid "Occupied machines"
msgstr "Belegte Maschinen"

msgid "Disconnected sessions"
msgstr "Getrennte Sitzungen"

msgid "Idle sessions"
msgstr "Inaktive Sitzungen"

msgid "Pool machines and sessions"
msgstr "Pool-Maschinen und Sitzungen"

msgid "Collect Horizon licence usage"
msgstr "Horizon-Lizenznutzung erfassen"

msgid "Queries Horizon licence usage through the REST API and creates the service hv-Licence. Configure the licence limit separately in the check parameters."
msgstr "Fragt die Horizon-Lizenznutzung über die REST-API ab und erstellt den Service hv-Licence. Das Lizenzlimit wird separat in den Check-Parametern konfiguriert."

msgid "Number of licensed concurrent connections"
msgstr "Anzahl lizenzierter gleichzeitiger Verbindungen"

msgid "Warning level (percent of licence limit)"
msgstr "Warnschwelle (Prozent des Lizenzlimits)"

msgid "Current concurrent connections"
msgstr "Aktuelle gleichzeitige Verbindungen"

msgid "Horizon highest concurrent connections"
msgstr "Horizon-Höchstwert gleichzeitiger Verbindungen"

msgid "Licence warning boundary"
msgstr "Lizenz-Warngrenze"

msgid "Licence limit - critical above"
msgstr "Lizenzlimit – kritisch bei Überschreitung"

msgid "Horizon licence connections"
msgstr "Horizon-Lizenzverbindungen"

msgid "Horizon concurrent connection licences"
msgstr "Horizon-Lizenzen für gleichzeitige Verbindungen"

msgid "Horizon licence thresholds"
msgstr "Horizon-Lizenzschwellenwerte"
```

