#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_pools.py - Checkmk graphing (metrics and graph of the pool services)
# Version 0.2.0 - Checkmk 2.4 and 2.5 / cmk.graphing.v1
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
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, Unit, CriticalOf, WarningOf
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

graph_horizon_allpools_occupancy = Graph(
    name="horizon_allpools_occupancy",
    title=Title("Occupied machines with thresholds"),
    simple_lines=[
        "occupancy_count",
        WarningOf("occupancy_count"),
        CriticalOf("occupancy_count"),
    ],
)