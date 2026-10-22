#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_machine_states_rules.py - Checkmk check rulesets (machine state thresholds)
# Version 0.1.8 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_machine_states_rules.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Rulesets for hv-AlreadyUsed and hv-AgentUnreachable of agent_based/
#   horizon_mon_machine_states.py. Each rule name must equal the
#   check_ruleset_name of its CheckPlugin there. The key "levels" must
#   equal the key in _DEFAULT_PARAMETERS and in params.get("levels", ...)
#   of that file. The default levels (WARN 3, CRIT 10) live in that file
#   and apply until a rule matches.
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
from cmk.rulesets.v1.form_specs.validators import NumberInRange
from cmk.rulesets.v1.rule_specs import CheckParameters, CustomTopic, HostCondition
# Shared by both rules: one element "levels" (upper levels for the total
# count over all pools). Each rule wraps the element in its own Dictionary
# to get its own help text; the element is reused through form.elements.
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
                        # A count cannot be negative, so levels below 0 are
                        # rejected.
                        custom_validate=(NumberInRange(min_value=0),),
                    ),
                    level_direction=LevelDirection.UPPER,
                    # Prefill of the form only. The default without a rule
                    # is _DEFAULT_LEVELS in the check file (same value).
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
# name must equal check_ruleset_name of check_plugin_horizon_mon_already_used
# (architecture, chapter 7). HostCondition: the services have no item.
# Both rules share the topic "Horizon Monitor".
rule_spec_horizon_mon_already_used = CheckParameters(
    name="horizon_mon_already_used",
    title=Title("Horizon machines in state ALREADY_USED"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_already_used,
    condition=HostCondition(),
)
# Same as above for check_plugin_horizon_mon_unreachable.
rule_spec_horizon_mon_unreachable = CheckParameters(
    name="horizon_mon_unreachable",
    title=Title("Horizon machines in state AGENT_UNREACHABLE"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_unreachable,
    condition=HostCondition(),
)