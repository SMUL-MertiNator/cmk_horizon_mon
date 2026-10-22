#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_machine_states_rules.py - Checkmk check rulesets (machine state thresholds)
# Version 0.2.0 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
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
```

===== local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_uag_rule.py =====
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_uag_rule.py - Checkmk check ruleset (UAG certificate, OCSP exception)
# Version 0.2.0 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (CheckParameters)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_uag_rule.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Ruleset for the services hv-UAG-<name> of agent_based/
#   horizon_mon_uag.py. The rule name must equal check_ruleset_name there
#   (horizon_mon_uag). The keys cert_levels and ignore_ocsp_failed are read
#   in that file by _cert_levels() and _ignore_ocsp_failed(). Both are
#   optional. The default of the CheckPlugin holds only cert_levels.
#
# Merging:
#   The parameters are a dictionary, so matching rules are merged key by
#   key and the first rule wins per key. A rule that holds only
#   ignore_ocsp_failed leaves the levels at their default. The help text of
#   ignore_ocsp_failed relies on this.
#
# Texts:
#   Titles, help texts and labels are English. The German texts are in the
#   .po file; each msgid must match the joined string here exactly.
from cmk.rulesets.v1 import Help, Label, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
    LevelDirection,
    SimpleLevels,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, CustomTopic, HostAndItemCondition

def _parameter_form_horizon_mon_uag() -> Dictionary:
    return Dictionary(
        title=Title("Horizon UAG certificate"),
        help_text=Help(
            "Settings for the services hv-UAG-<name>. The remaining validity "
            "of the gateway certificate can be monitored with thresholds. A "
            "certificate reported as invalid (for example OCSPSTATUS=FAILED) "
            "results in WARN. Only OCSPSTATUS=FAILED can be ignored with the "
            "option below."
        ),
        elements={
            # SimpleLevels offers "No levels" and "Fixed levels"; the check
            # receives ("no_levels", None) or ("fixed", (warn, crit)). LOWER:
            # the state changes when the remaining days fall to or below the
            # level, so CRIT (7) is smaller than WARN (30). The prefill is
            # for the form only; the default without a rule is set in the
            # CheckPlugin (same values).
            "cert_levels": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Remaining certificate validity"),
                    help_text=Help(
                        "The service changes to WARN or CRIT as soon as the "
                        "remaining validity is at or below the configured "
                        "number of days. Default: WARN at 30 days, CRIT at "
                        "7 days."
                    ),
                    form_spec_template=Integer(unit_symbol="days"),
                    level_direction=LevelDirection.LOWER,
                    prefill_fixed_levels=DefaultValue((30, 7)),
                ),
                required=False,
            ),
            # Read by _ignore_ocsp_failed(). prefill=True only sets the
            # check mark when the option is added to a rule. Without this
            # option OCSPSTATUS=FAILED gives WARN.
            "ignore_ocsp_failed": DictElement(
                parameter_form=BooleanChoice(
                    title=Title("Ignore OCSPSTATUS=FAILED"),
                    label=Label("The service stays OK if the gateway reports OCSPSTATUS=FAILED"),
                    help_text=Help(
                        "A gateway that cannot reach the OCSP responder, for "
                        "example because a firewall in the DMZ blocks the "
                        "connection, reports its certificate as invalid with "
                        "OCSPSTATUS=FAILED. By default this results in WARN. "
                        "If this option is enabled, only this reason is "
                        "ignored: the service stays OK and the summary shows "
                        "'Certificate: OCSPSTATUS=FAILED'. Any other invalid "
                        "reason still results in WARN. To apply the option to "
                        "selected hosts or gateways only, create a separate "
                        "rule that contains just this option."
                    ),
                    prefill=DefaultValue(True),
                ),
                required=False,
            ),
        },
    )
# name must equal check_ruleset_name of check_plugin_horizon_mon_uag.
# HostAndItemCondition: the service has an item (the gateway name), so a
# rule can be limited to single gateways. The item title "Gateway name" is
# shown in the rule form.
rule_spec_horizon_mon_uag = CheckParameters(
    name="horizon_mon_uag",
    title=Title("Horizon UAG certificate"),
    topic=CustomTopic(Title("Horizon Monitor")),
    parameter_form=_parameter_form_horizon_mon_uag,
    condition=HostAndItemCondition(item_title=Title("Gateway name")),
)