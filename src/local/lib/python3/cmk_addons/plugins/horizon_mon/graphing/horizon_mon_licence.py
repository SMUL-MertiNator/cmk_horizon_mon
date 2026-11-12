#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_licence.py - Checkmk graphing for Horizon licence usage
# Version 0.2.0 - Checkmk 2.4 and 2.5 / cmk.graphing.v1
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
