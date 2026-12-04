#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_bakery_rule.py - Checkmk Bakery rule (web interface)
# Version 0.2.0 - Checkmk 2.4 and 2.5 / cmk.rulesets.v1 (AgentConfig)
#
# File:
#   local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/horizon_mon_bakery_rule.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Start of the chain. The keys of this rule are read by
#   bakery/horizon_mon_bakery_config.py (key table there), which writes
#   them as JSON into horizon_mon_pool_usage.cfg for the PowerShell plugin.
#
# Texts:
#   Titles, help texts and error messages are English. The German texts are
#   in the .po file; each msgid must match the joined string here exactly.

from cmk.rulesets.v1 import Help, Label, Message, Title
from cmk.rulesets.v1.form_specs import (
    CascadingSingleChoice,
    CascadingSingleChoiceElement,
    DefaultValue,
    DictElement,
    Dictionary,
    FixedValue,
    String,
)
from cmk.rulesets.v1.form_specs.validators import LengthInRange
from cmk.rulesets.v1.rule_specs import AgentConfig, Topic


def _valuespec_agent_config_horizon_mon() -> Dictionary:
    return Dictionary(
        title=Title("Horizon monitoring agent (Windows)"),
        help_text=Help(
            "Enables the distribution of the Horizon monitoring agent "
            "plugin for this connection server."
        ),
        elements={
            # The choice reaches the Bakery config as a tuple:
            # ("disabled", None) or ("enabled", {<keys below>}).
            "deploy": DictElement(
                parameter_form=CascadingSingleChoice(
                    title=Title("Deploy plugin"),
                    prefill=DefaultValue("disabled"),
                    elements=[
                        CascadingSingleChoiceElement(
                            # ("disabled", None): FixedValue(None) carries no
                            # data and the Bakery config delivers nothing.
                            name="disabled",
                            title=Title("Do not deploy"),
                            parameter_form=FixedValue(
                                value=None,
                                label=Label(""),
                            ),
                        ),
                        CascadingSingleChoiceElement(
                            name="enabled",
                            title=Title("Deploy"),
                            parameter_form=Dictionary(
                                # These keys are read as params["..."] in
                                # horizon_mon_bakery_config.py. Required:
                                # horizon_server, domain, gmsa_name. The
                                # others exist only if enabled.
                                elements={
                                    # The three required strings are checked
                                    # for "not empty" (LengthInRange), so the
                                    # .cfg never holds an empty value.
                                    "horizon_server": DictElement(
                                        parameter_form=String(
                                            title=Title(
                                                "Horizon Connection Server (FQDN)"
                                            ),
                                            help_text=Help(
                                                "Fully qualified hostname of the "
                                                "Horizon Connection Server, e.g. "
                                                "horizon.my-company.com"
                                            ),
                                            custom_validate=(
                                                LengthInRange(
                                                    min_value=1,
                                                    error_msg=Message(
                                                        "The Horizon Connection "
                                                        "Server (FQDN) must not "
                                                        "be empty."
                                                    ),
                                                ),
                                            ),
                                        ),
                                        required=True,
                                    ),
                                    "domain": DictElement(
                                        parameter_form=String(
                                            title=Title(
                                                "Active Directory domain (NetBIOS)"
                                            ),
                                            help_text=Help(
                                                "NetBIOS domain name used for the "
                                                "gMSA logon, e.g. COMPANY"
                                            ),
                                            custom_validate=(
                                                LengthInRange(
                                                    min_value=1,
                                                    error_msg=Message(
                                                        "The Active Directory "
                                                        "domain must not be "
                                                        "empty."
                                                    ),
                                                ),
                                            ),
                                        ),
                                        required=True,
                                    ),
                                    "gmsa_name": DictElement(
                                        parameter_form=String(
                                            title=Title("gMSA account name"),
                                            help_text=Help(
                                                "Name of the Group Managed "
                                                "Service Account without the "
                                                "trailing dollar sign, e.g. "
                                                "Horizon_Server. The dollar "
                                                "sign is appended automatically "
                                                "by the plugin."
                                            ),
                                            custom_validate=(
                                                LengthInRange(
                                                    min_value=1,
                                                    error_msg=Message(
                                                        "The gMSA account name "
                                                        "must not be empty."
                                                    ),
                                                ),
                                            ),
                                        ),
                                          required=True,
                                    ),
                                    # Optional switches: FixedValue(True)
                                    # with required=False. The key exists only
                                    # if the option is added to the rule, so
                                    # the Bakery config tests "key in params".
                                    "collect_already_used": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect machines in state "
                                                "ALREADY_USED"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Queries the Horizon machine "
                                                "inventory and counts the "
                                                "machines per pool that are in "
                                                "state ALREADY_USED. This creates "
                                                "the service hv-AlreadyUsed. In a "
                                                "healthy environment the count "
                                                "is 0."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    "collect_unreachable": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect machines in state "
                                                "AGENT_UNREACHABLE"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Queries the Horizon machine "
                                                "inventory and counts the "
                                                "machines per pool that are in "
                                                "state AGENT_UNREACHABLE. This "
                                                "creates the service "
                                                "hv-AgentUnreachable. In a "
                                                "healthy environment the count "
                                                "is 0."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    "collect_maintenance": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title(
                                                "Collect machines in state "
                                                "MAINTENANCE"
                                            ),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Collects machines in state "
                                                "MAINTENANCE and creates the "
                                                "service hv-Maintenance. "
                                                "Affected machines and their "
                                                "pools are shown when available."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    # Optional licence collection. The key exists only when the
                                    # option is enabled in the Bakery rule.
                                    "collect_licence": DictElement(
                                        parameter_form=FixedValue(
                                            value=True,
                                            title=Title("Collect Horizon licence usage"),
                                            label=Label("Enabled"),
                                            help_text=Help(
                                                "Queries Horizon licence usage through the REST API "
                                                "and creates the service hv-Licence. Configure the "
                                                "licence limit separately in the check parameters."
                                            ),
                                        ),
                                        required=False,
                                    ),
                                    # The presence of "uag" switches the UAG
                                    # feature on (CollectUag). The sub-options
                                    # switch the optional UAG values.
                                    "uag": DictElement(
                                        parameter_form=Dictionary(
                                            title=Title("Collect Unified Access Gateways (UAGs)"),
                                            help_text=Help(
                                                "Queries the Unified Access Gateways (UAGs) registered at the "
                                                "Horizon Connection Server through the Horizon REST API. Only "
                                                "UAGs that are registered at the Connection Server and visible "
                                                "in the Horizon Console are reported. One service is created "
                                                "per UAG. The gateway status and the number of active "
                                                "connections are always collected; select below which "
                                                "additional values are collected."
                                            ),
                                            elements={
                                                "blast_connections": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect Blast connections"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the number of Blast connections per UAG."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                                "pcoip_connections": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect PCoIP connections"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the number of PCoIP connections per UAG."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                                "certificate_health": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect gateway certificate health"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the certificate health reported by each "
                                                            "UAG: validity, days before expiry and the reasons why "
                                                            "a certificate is invalid."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                                "unrecognized_requests": DictElement(
                                                    parameter_form=FixedValue(
                                                        value=True,
                                                        title=Title("Collect unrecognized requests"),
                                                        label=Label("Enabled"),
                                                        help_text=Help(
                                                            "Also collects the counters for unrecognized Blast, "
                                                            "PCoIP, tunnel and XML API requests per UAG. Intended "
                                                            "for observation; no thresholds are defined for them yet."
                                                        ),
                                                    ),
                                                    required=False,
                                                ),
                                            },
                                        ),
                                        required=False,
                                    ),

                                },
                            ),
                        ),
                    ],
                ),
                required=True,
            ),
        },
    )
# name must match register.bakery_plugin(name="horizon_mon") in the Bakery
# config. The rule stays under the topic Windows.
rule_spec_horizon_mon = AgentConfig(
    title=Title("Horizon monitoring agent (Windows)"),
    topic=Topic.WINDOWS,
    parameter_form=_valuespec_agent_config_horizon_mon,
    name="horizon_mon",
)