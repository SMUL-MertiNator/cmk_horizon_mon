#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_allpools_usage.py - Checkmk check ruleset (hv-AllPools)
# Version 0.1.8 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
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
# One key only. The levels are upper levels for the sum of the connected
# sessions of all pools. The pool services hv-<PoolName> have no ruleset
# on purpose (architecture, chapter 3.7).
def _parameter_form_horizon_mon_allpools() -> Dictionary:
    return Dictionary(
        title=Title("Horizon AllPools thresholds"),
        help_text=Help(
            "Configures the upper thresholds for the number of "
            "connected sessions across all Horizon pools."
        ),
        elements={
            "levels_num_connected_sessions": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Connected sessions"),
                    help_text=Help(
                        "Warning and critical thresholds for the total "
                        "number of connected sessions. This can be "
                        "linked to a concurrent connection license limit."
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