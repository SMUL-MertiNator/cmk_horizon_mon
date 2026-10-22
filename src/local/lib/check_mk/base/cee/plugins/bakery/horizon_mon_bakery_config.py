#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# horizon_mon_bakery_config.py - Checkmk Bakery configuration (agent deployment)
# Version 0.1.6 - Checkmk 2.4 / Bakery API v1 (classic path)
#
# File:
#   local/lib/check_mk/base/cee/plugins/bakery/horizon_mon_bakery_config.py
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers belong to extension versions up to
#   0.1.2.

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


def get_horizon_mon_files(conf: Dict[str, Any]) -> FileGenerator:
    deploy = conf.get("deploy")
    if not deploy:
        return

    # deploy is a tuple: ("disabled", None) or ("enabled", {...})
    mode, params = deploy

    if mode != "enabled":
        return

    yield Plugin(
        base_os=OS.WINDOWS,
        source=Path("horizon_mon_pool_usage.ps1"),
    )

    uag = params.get("uag")
    collect_uag = uag is not None
    uag = uag or {}

    config_dict = {
        "HorizonServer": params["horizon_server"],
        "Domain": params["domain"],
        "GMSAName": params["gmsa_name"],
        "CollectAlreadyUsed": "collect_already_used" in params,
        "CollectUnreachable": "collect_unreachable" in params,
        "CollectUag": collect_uag,
        "UagBlastConnections": collect_uag and "blast_connections" in uag,
        "UagPcoipConnections": collect_uag and "pcoip_connections" in uag,
        "UagCertificateHealth": collect_uag and "certificate_health" in uag,
        "UagUnrecognizedRequests": collect_uag and "unrecognized_requests" in uag,
    }

    config_content = json.dumps(config_dict, indent=2)

    yield PluginConfig(
        base_os=OS.WINDOWS,
        lines=config_content.splitlines(),
        target=Path("horizon_mon_pool_usage.cfg"),
    )


register.bakery_plugin(
    name="horizon_mon",
    files_function=get_horizon_mon_files,
)