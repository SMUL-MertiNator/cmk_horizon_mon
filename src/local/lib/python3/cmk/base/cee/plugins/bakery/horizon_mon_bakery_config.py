#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_bakery_config.py - Checkmk Bakery configuration (agent deployment)
# Version 0.2.2 - Checkmk 2.4 and 2.5 / Bakery API v1 (classic path)
#
# File:
#   local/lib/python3/cmk/base/cee/plugins/bakery/horizon_mon_bakery_config.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.
#
# Role in the chain:
#   Bakery rule (rulesets/horizon_mon_bakery_rule.py)
#     -> this file: delivers the plugin and writes the .cfg (JSON)
#     -> horizon_mon_pool_usage.ps1 reads the .cfg and writes the sections
#     -> agent_based/*.py parse and check them -> rulesets/*.py, graphing/*.py

import json
from pathlib import Path
from typing import Any, Dict

from cmk.base.plugins.bakery.bakery_api.v1 import (
    OS,
    FileGenerator,
    Plugin,
    PluginConfig,
    register,
)


# Called by the Bakery for every host to which the rule "Horizon monitoring
# agent (Windows)" applies. conf is the value of that rule.
def get_horizon_mon_files(conf: Dict[str, Any]) -> FileGenerator:
    deploy = conf.get("deploy")
    if not deploy:
        return

    # deploy is a tuple: ("disabled", None) or ("enabled", {...})
    mode, params = deploy

    if mode != "enabled":
        return

    # Copies the PowerShell plugin from share/check_mk/agents/windows/plugins
    # into the baked agent.
    yield Plugin(
        base_os=OS.WINDOWS,
        source=Path("horizon_mon_pool_usage.ps1"),
    )

    # "uag" is a nested block in the rule. If it is missing, the UAG feature
    # is off and its sub-options are not evaluated.
    uag = params.get("uag")
    collect_uag = uag is not None
    uag = uag or {}

    # Rule key -> JSON key in the .cfg -> PowerShell variable:
    #
    #   horizon_server             HorizonServer             $HorizonServer
    #   domain                     Domain                    $Domain
    #   gmsa_name                  GMSAName                  $GMSAName
    #   collect_already_used       CollectAlreadyUsed        $CollectAlreadyUsed
    #   collect_unreachable        CollectUnreachable        $CollectUnreachable
    #   collect_maintenance        CollectMaintenance        $CollectMaintenance
    #   collect_licence            CollectLicence            $CollectLicence
    #   uag (whole block)          CollectUag                $CollectUag
    #   uag.blast_connections      UagBlastConnections       $UagCollectBlast
    #   uag.pcoip_connections      UagPcoipConnections       $UagCollectPcoip
    #   uag.certificate_health     UagCertificateHealth      $UagCollectCert
    #   uag.unrecognized_requests  UagUnrecognizedRequests   $UagCollectUnrec
    #
    # Optional rule elements exist only if enabled, so "key in params" gives
    # the boolean. When you add or rename a key, change the rule, this dict
    # and the PowerShell plugin together (rollout checklist, chapter 10).
    # An old .cfg without a new key stays valid: PowerShell reads a missing
    # key as False.
    config_dict = {
        "HorizonServer": params["horizon_server"],
        "Domain": params["domain"],
        "GMSAName": params["gmsa_name"],
        "CollectAlreadyUsed": "collect_already_used" in params,
        "CollectUnreachable": "collect_unreachable" in params,
        "CollectMaintenance": "collect_maintenance" in params,
        "CollectLicence": "collect_licence" in params,
        "CollectUag": collect_uag,
        "UagBlastConnections": collect_uag and "blast_connections" in uag,
        "UagPcoipConnections": collect_uag and "pcoip_connections" in uag,
        "UagCertificateHealth": collect_uag and "certificate_health" in uag,
        "UagUnrecognizedRequests": collect_uag and "unrecognized_requests" in uag,
    }

    config_content = json.dumps(config_dict, indent=2)

    # Written to the config directory of the agent (MK_CONFDIR on the host).
    # The PowerShell plugin reads this file name; do not rename it alone.
    yield PluginConfig(
        base_os=OS.WINDOWS,
        lines=config_content.splitlines(),
        target=Path("horizon_mon_pool_usage.cfg"),
    )


# The name must equal name="horizon_mon" of AgentConfig in
# rulesets/horizon_mon_bakery_rule.py. This binds the rule to this function.
register.bakery_plugin(
    name="horizon_mon",
    files_function=get_horizon_mon_files,
)
