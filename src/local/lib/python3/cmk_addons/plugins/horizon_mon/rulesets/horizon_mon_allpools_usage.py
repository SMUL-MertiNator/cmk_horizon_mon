#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_allpools_usage.py - Checkmk check ruleset (hv-AllPools)
# Version 0.1.6 - Checkmk 2.4 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_allpools_usage.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.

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
    HostCondition,
    CustomTopic,
)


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
                    level_direction=LevelDirection.UPPER,
                    form_spec_template=Integer(),
                    prefill_fixed_levels=DefaultValue((80, 100)),
                ),
                required=True,
            ),
        },
    )


rule_spec_horizon_mon_allpools = CheckParameters(
    name="horizon_mon_allpools",
    title=Title("Horizon AllPools connected sessions"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_parameter_form_horizon_mon_allpools,
    condition=HostCondition(),
)