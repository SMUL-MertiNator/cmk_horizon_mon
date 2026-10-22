#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_allpools_usage.py - Checkmk check ruleset (hv-AllPools)
# Version 0.2.0 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_allpools_usage.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Ruleset for the service hv-AllPools of agent_based/
#   horizon_mon_pool_usage.py. The rule name must equal check_ruleset_name
#   of the CheckPlugin there, and the key levels_num_connected_sessions must
#   equal the key read in check_horizon_mon_allpools. The default levels
#   (WARN 80, CRIT 100) live in the CheckPlugin and apply until a rule
#   matches.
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

from cmk.rulesets.v1.rule_specs import (
    CheckParameters,
    CustomTopic,
    HostCondition,
)
def _migrate_allpools(value: object) -> dict[str, object]:
    # 0.1.9: levels_num_connected_sessions was replaced by levels_occupancy_count.
    if not isinstance(value, dict):
        return {}
    params = dict(value)
    old = params.pop("levels_num_connected_sessions", None)
    if old is not None:
        # The old key can only come from a stored rule, so it wins over the default.
        params["levels_occupancy_count"] = old
    return params
# One key only. The levels are upper levels for the sum of the occupied
# machines of all pools (occupancy_count). The pool services
# hv-<PoolName> have no ruleset on purpose (architecture, chapter 3.7).
def _parameter_form_horizon_mon_allpools() -> Dictionary:
    return Dictionary(
        title=Title("Horizon AllPools thresholds"),
        help_text=Help(
            "Configures the upper thresholds for the number of "
            "occupied machines across all Horizon pools."
        ),
        migrate=_migrate_allpools,
        elements={
            "levels_occupancy_count": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Occupied sessions"),
                    help_text=Help(
                        "Warning and critical thresholds for the total "
                        "number of occupied machines over all pools. "
                        "Occupied machines include connected, idle and "
                        "disconnected sessions."
                    ),
                    # prefill_fixed_levels is the prefill of the form only.
                    # The default without a rule is set in the CheckPlugin
                    # and has the same value.
                    level_direction=LevelDirection.UPPER,
                    form_spec_template=Integer(),
                    prefill_fixed_levels=DefaultValue((80, 100)),
                ),
                required=True,
            ),
        },
    )
# name must equal check_ruleset_name of check_plugin_horizon_mon_allpools.
# HostCondition: hv-AllPools has no item, so the rule matches on the host
# only. All rules of the extension share the topic "Horizon Monitor".
rule_spec_horizon_mon_allpools = CheckParameters(
    name="horizon_mon_allpools",
    title=Title("Horizon AllPools connected sessions"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_parameter_form_horizon_mon_allpools,
    condition=HostCondition(),
)