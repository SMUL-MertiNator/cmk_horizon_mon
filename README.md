# horizon_mon

Checkmk extension for monitoring an Omnissa Horizon environment: desktop pools, machine states and Unified Access Gateways (UAG).

![Version 0.2.2](https://img.shields.io/badge/version-0.2.2-blue) ![Checkmk](https://img.shields.io/badge/Checkmk-2.4%20%7C%202.5-green) ![Horizon](https://img.shields.io/badge/Omnissa%20Horizon-25.03%2B-lightgrey)

## Getting started

```bash
cd existing_repo
git remote add origin <repo-url>
git branch -M main
git push -uf origin main
```

Or clone the repository:

```bash
git clone <repo-url>
cd horizon_mon
```

## Overview

A PowerShell plugin on a Windows host queries the Horizon REST API and writes Checkmk agent sections. Python check plugins on the Checkmk server turn them into services, graphs and thresholds. The plugin and its configuration are rolled out with the Agent Bakery.

```text
Bakery rule -> Agent (plugin + .cfg) -> Horizon REST API -> check plugins -> hv-* services and graphs
```

![Pool graph](docs/images/pools-graph.png)

## What is monitored

| Service | Shows | Optional |
|---|---|---|
| `hv-<PoolName>` | Pool enabled or disabled; machines, connected, idle and disconnected sessions, occupied machines (5 metrics in one graph) | no |
| `hv-AllPools` | Sums over all pools; thresholds on occupied machines (default WARN 80 / CRIT 100) | no |
| `hv-AlreadyUsed` | Machines in state `ALREADY_USED`, total and per pool (default WARN 3 / CRIT 10) | yes |
| `hv-AgentUnreachable` | Machines in state `AGENT_UNREACHABLE`, total and per pool (default WARN 3 / CRIT 10) | yes |
| `hv-UAG-<Name>` | Gateway status, version, active, Blast and PCoIP connections, unrecognized requests, certificate validity | yes |
| `hv-Maintenance` | Machines in state `MAINTENANCE`, including pool and machine names (default WARN 3 / CRIT 10) | yes |
| `hv-Licence` | Current and highest Horizon licence usage, including concurrent connections, named users and sessions; configurable thresholds for concurrent connections | yes |


Pool services carry the service label `horizon_mon/type:pool`. A label-based view and dashboard ("Horizon pools") list all pools dynamically, including new ones.

## Requirements

- Checkmk 2.4 or 2.5 with Agent Bakery
- Windows host with the Checkmk agent and PowerShell, HTTPS access to the Horizon Connection Server
- Omnissa Horizon 25.03 or later (tested minimum)
- A gMSA that may read pools, pool metrics, machines and gateways via the REST API
- PowerShell module `GMSACredential` on the Windows host. It is not part of this extension and is not delivered by the Bakery.

## Installation

1. Install the extension package (`horizon_mon-<version>.mkp`) in Checkmk under Setup > Maintenance > Extension packages, or copy the files to `~/local` of the site (layout: Architecture, chapter 2).
2. For a manual installation, compile the translation: `msgfmt -c horizon_mon.po -o multisite.mo` (in `local/share/check_mk/locale/packages/horizon_mon/de/LC_MESSAGES/`).
3. Load the configuration: `cmk -R`.
4. Create the Bakery rule "Horizon monitoring agent (Windows)": Connection Server (FQDN), AD domain (NetBIOS), gMSA name without the trailing `$`, optional features.
5. Bake and deploy the agent, then run the service discovery on the Windows host.

The full step-by-step procedure with acceptance checks is in the rollout checklist.

## Documentation

| Document | Content |
|---|---|
| [Architecture (EN)](docs/Architecture_0.2.0_en.txt) / [DE](docs/Architektur_0.2.0_de.txt) | Files, data flow, sections, services, troubleshooting |
| [Rollout checklist](docs/Rollout_Checklist_0.2.0_en.txt) | Installation, test, update, rollback, sign-off |
| [ChangeLog](docs/ChangeLog.txt) | Changes per version |
| [ToDo](docs/ToDo.txt) | Open points |

## Known limitations

- Gateways with `OCSPSTATUS=FAILED` deliver no certificate expiry via the API. With the option "Ignore OCSPSTATUS=FAILED" their certificate is not monitored.
- Avoid the pool names `pool`, `ERROR` and `name`. The parsers treat them as header or error lines.
- The Bakery configuration uses the classic load path and Bakery API v1. Migration to API v2 is planned.
- Horizon versions below 25.03 are not verified.

## Repository layout

```text
README.md          this file
ChangeLog.txt      changes per version
docs/              architecture, rollout checklist, ToDo, images
local/             extension source (layout as on the Checkmk server)
all_files_source/          full code export per version
archived_mkps/     previous MKP packages
```

## Status and contact

Version 0.2.2, in operation on Checkmk 2.4. and Checkmk 2.5

Maintainer: `<Thomas Merten, Team IuK SMUL, thomas.merten@smul.sachsen.de>`

## Lizenz

Dieses Projekt steht unter der **GNU General Public License v2.0** (GPLv2). 

Weitere Informationen findest du in der Datei [LICENSE](LICENSE).

## AI Assistance

This extension was developed with the assistance of large language models (LLMs). All generated code and documentation were reviewed, tested, and validated by the project maintainer.
