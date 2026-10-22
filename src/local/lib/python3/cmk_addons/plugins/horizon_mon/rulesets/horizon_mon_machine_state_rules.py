#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_machine_states_rules.py - Checkmk check rulesets (machine state thresholds)
# Version 0.1.7 - Checkmk 2.4 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_machine_states_rules.py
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
from cmk.rulesets.v1.form_specs.validators import NumberInRange
from cmk.rulesets.v1.rule_specs import CheckParameters, CustomTopic, HostCondition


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
                        custom_validate=(NumberInRange(min_value=0),),
                    ),
                    level_direction=LevelDirection.UPPER,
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


rule_spec_horizon_mon_already_used = CheckParameters(
    name="horizon_mon_already_used",
    title=Title("Horizon machines in state ALREADY_USED"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_already_used,
    condition=HostCondition(),
)

rule_spec_horizon_mon_unreachable = CheckParameters(
    name="horizon_mon_unreachable",
    title=Title("Horizon machines in state AGENT_UNREACHABLE"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_unreachable,
    condition=HostCondition(),
)