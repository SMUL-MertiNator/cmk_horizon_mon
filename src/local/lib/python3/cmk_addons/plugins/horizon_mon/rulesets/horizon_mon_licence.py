#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_licence.py - Horizon licence thresholds
# Version 0.2.0 - Checkmk 2.4 and 2.5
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
