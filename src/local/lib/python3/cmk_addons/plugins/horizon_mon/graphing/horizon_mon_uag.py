#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag.py - Checkmk graphing (metrics and graphs of the UAG services)
# Version 0.1.9 - Checkmk 2.4 and 2.5 / cmk.graphing.v1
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