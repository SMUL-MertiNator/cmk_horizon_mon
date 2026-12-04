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