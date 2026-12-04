v0.2.2 - Machine states and maintenance
• Added: Separate Bakery controls and services for ALREADY_USED,
  AGENT_UNREACHABLE and MAINTENANCE, including hv-Maintenance.
• Changed: Query machine count-metrics first; query inventory once only
  when an enabled status is positive. Zero sections remain available.
• Added: Counts and up to five machine names per pool.
• Added: Configurable maintenance thresholds, default WARN 3 / CRIT 10.
• Fixed: no_levels keeps hv-Maintenance OK and retains its metric.
• Validation: positive and zero cases, no_levels and plugin validation
  confirmed by the user. Complete 0.2.2 export review remains pending.

v0.2.1 - Licence monitoring, Change
• Added: Optional licence usage collection via GET
/monitor/v1/licenses/usage-metrics and the hv-Licence service. The
Bakery checkbox controls the query and licence agent section.
• Added: A host-specific licence rule for concurrent connection limit
and warning percentage. With a limit, warning defaults to 90%; CRIT
applies only above the limit. Without a limit no threshold is applied.
• Added: Current and highest values for eight usage metrics; zero is
retained, missing values are not converted to zero. Missing current
values cause UNKNOWN; missing highest values are reported unavailable.
• Added: Licence connections graph combining current usage, Horizon
highest usage, warning boundary and configured limit when available.
• Changed: Removed the hv-AllPools occupancy threshold ruleset and
threshold graph; pool totals and the combined pool graph remain.
Existing AllPools rules do not migrate into the licence rule.
• Translation: Licence and UAG graph texts updated; obsolete AllPools
threshold translations removed and the catalogue compiled.
• Documentation: Architecture and rollout checklist updated for 0.2.1.

v0.2.0 - Change, Fix
• AllPools thresholds: the levels of hv-AllPools now apply to the
occupied machines (occupancy_count) instead of the connected sessions
(num_connected_sessions). Default WARN 80 / CRIT 100. The connected
sessions are still written as a metric, but without levels.
• Ruleset horizon_mon_allpools: rule key renamed from
levels_num_connected_sessions to levels_occupancy_count. Title is now
"Horizon AllPools occupied machines"; help texts name occupied machines
(connected, idle and disconnected sessions). The note about the
concurrent connection license limit was removed.
• Migration: _migrate_allpools takes over the value of existing rules
with the old key. Rules stored in rules.mk must be saved once in the
web interface (or the key replaced) so that the check reads them.
• Fix: the page "Parameters of this service" of hv-AllPools ended with
KeyError 'levels_num_connected_sessions' when a stored rule still held
the old key.
• Graph: new graph horizon_allpools_occupancy ("Occupied machines with
thresholds") with warning and critical line for hv-AllPools. The graph
horizon_pool_overview is unchanged and stays without threshold lines.
• Translation: horizon_mon.po updated (4 entries replaced, 11 added, 65
entries), multisite.mo recompiled.
• Documentation: architecture (German and English), rollout checklist
and ToDo list updated for 0.2.0.

v0.1.9 - Add Feature, Documentation
• Pool services: discovery sets the service label horizon_mon/type:pool
on every hv-<PoolName> service. After service discovery the label is
visible in Livestatus.
• View and dashboard: a view filtered on this label shows all pools
dynamically, including graph columns. The view is embedded as a
dashlet in the dashboard "Horizon pools". New pools appear without
changes to the view.
• Documentation: view and dashboard setup (label filter, graph columns,
time ranges) added.

v0.1.8 - ToDo item completed, Documentation, Fix
• Documentation: prerequisite PowerShell module GMSACredential
• Fix: Error summary logic agent_based/horizon_mon_pool_usage.py
• Comments: English explanatory comments and data-flow comments in all
files (Bakery configuration, check plugins, rulesets, graphing,
PowerShell plugin).
• Fix: agent_based/horizon_mon_pool_usage.py - the sums of hv-AllPools
are built over the pools without the error entry (error summary
logic).
• Headers: platform text unified to "Checkmk 2.4 and 2.5" in all
files; comment block of the PowerShell plugin header put in order;
set_platform_header.py added.
• Documentation: architecture (German and English), rollout checklist
and ToDo list rewritten for 0.1.8 (topics, graphing of pools,
ERROR-line handling, load paths per Checkmk version, verification
status, 54 .po entries, version check without __pycache__).

v0.1.7 - ToDo item completed
• PowerShell plugin: tabs replaced by spaces in the UAG certificate
  block; no functional change.
• horizon_mon_uag.py: trailing whitespace removed
• Documentation: rollout checklist updated to 0.1.7. Checkmk 2.5
  confirmed (load paths and APIs), no code change.

v0.1.6 - ToDo item completed
• Rulesets: all four check rulesets (AllPools, ALREADY_USED,
  AGENT_UNREACHABLE, UAG certificate) now share the topic
  "Horizon Monitor". Rule names and existing rules are unchanged.

v0.1.5 - ToDo item completed
• Pool section: the ERROR line of the PowerShell plugin is now evaluated.
  hv-AllPools and the pool services show the cause (UNKNOWN) instead of
  "No pool data received"

v0.1.4 - ToDo item completed
• Pool graph: one combined graph with five lines (machines, used
  machines, connected, idle, disconnected sessions)
• Language: all code comments, docstrings and visible messages changed
  from German to English; German texts only in horizon_mon.po
• Bakery rule title is now "Horizon monitoring agent (Windows)"
• Old per-file version references removed, common version in all headers
• set_version.py added

v0.1.3 – Consolidated Release (Checkmk 2.4, Horizon 25.03)
• Changed: All files of the extension now carry one common version number (0.1.3) and the standard header. Earlier per-file numbers (up to 0.5.x) are historical and belong to extension versions up to 0.1.2.
• Changed: German translation of the Bakery rule: "Deploy" is now capitalised ("Verteilen"). multisite.mo recompiled.
• Fixed: horizon_mon_uag_rule.py: shebang and coding line added, header now matches the standard.
• Fixed: Header remnants removed ("further below", "UAG options").
• Added: Documentation for 0.1.3: Architecture (German and English), Rollout checklist, ToDo list.

v0.1.2 - Add Feature
• add  UAG Monitoring GET /monitor/v5/gateways to list monitoring information related to Gateways registered in the environment

v0.1.1 - Add Feature 
• add rules to decide if allready_used and agend_unreachable desktops should be monitored

v0.1.0 - Add Feature
• add monitoring for already_used and agent_unreachable desktops

v0.0.9 - Add translation
• change to english and add german translation for titles and helptextes

v0.0.8 - Change to gMSA Account
• change to gMSA Account 
• deploy config with bakery

v0.0.7 - Core Feature
• added pool analyses

v0.0.6 - Change API inventory v1 to v11 monitor v1 to v2
• GET /inventory/v11/desktop-pools to list the desktop pools in the environment
• GET /monitor/v2/desktop-pools/metrics to list the desktop pools metrics

v0.0.5 – First Functional Build
• Added: Fully working baseline version of the extension.
• Fixed: Patched remaining blockers to ensure the extension loads and runs as intended.

v0.0.3 & v0.0.4 – Integration & Iteration
• Fixed: Resolved critical integration issues and runtime errors.
• Changed: Adjusted UI/UX elements based on initial local tests.

v0.0.2 – Core Features
• Added: Implementation of primary extension logic.
• Changed: Refactored early code structure for better stability.

v0.0.1 – Prototype & Scaffolding
• Added: Initial project setup and repository scaffolding.
• Added: Basic extension architecture and configuration files.
