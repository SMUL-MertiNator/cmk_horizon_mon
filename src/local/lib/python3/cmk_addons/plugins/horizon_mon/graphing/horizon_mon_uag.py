#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag.py - Checkmk graphing (metrics and graphs of the UAG services)
# Version 0.1.6 - Checkmk 2.4 / cmk.graphing.v1
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/horizon_mon_uag.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, Unit

UNIT_DAYS = Unit(DecimalNotation("days"))
UNIT_COUNT = Unit(DecimalNotation(""))

metric_horizon_uag_cert_days = Metric(
    name="horizon_uag_cert_days",
    title=Title("UAG certificate remaining validity"),
    unit=UNIT_DAYS,
    color=Color.BLUE,
)

metric_horizon_uag_active_connections = Metric(
    name="horizon_uag_active_connections",
    title=Title("UAG active connections"),
    unit=UNIT_COUNT,
    color=Color.BLUE,
)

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