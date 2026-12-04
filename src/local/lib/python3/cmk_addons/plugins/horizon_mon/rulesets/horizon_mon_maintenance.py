#!/usr/bin/env python3
# horizon_mon_maintenance.py - Maintenance thresholds
# Version 0.2.2 - Checkmk 2.4 and 2.5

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


def _form_maintenance() -> Dictionary:
    return Dictionary(
        help_text=Help(
            "Thresholds for the service hv-Maintenance. The levels apply to "
            "the total number of machines in state MAINTENANCE over all pools."
        ),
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


rule_spec_horizon_mon_maintenance = CheckParameters(
    name="horizon_mon_maintenance",
    title=Title("Horizon maintenance machines"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_form_maintenance,
    condition=HostCondition(),
)