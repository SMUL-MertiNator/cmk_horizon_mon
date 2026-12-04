# =============================================================================
# horizon_mon_pool_usage.ps1 - Checkmk Windows agent plugin (PowerShell)
#
# Version 0.2.0 - Checkmk 2.4 and 2.5 / Omnissa Horizon REST API
#
# File:
#   local/share/check_mk/agents/windows/plugins/horizon_mon_pool_usage.ps1
#
# Tested with:
#   Omnissa Horizon 25.03 (minimum version tested). Whether the REST API
#   versions listed below are also available in earlier Horizon releases
#   has not been verified.
#
# Requires (on the Windows host):
#   PowerShell module "GMSACredential" (provides Get-GMSACredential).
#   It must be usable by the account that runs the agent. The module is
#   not part of this extension and is not delivered by the Bakery. It
#   must be installed on this host and be found in the module path of the
#   account that runs the agent (for example the system module directory
#   under System32). Without it the call fails and the outer catch writes
#   the PowerShell error text as ERROR|<text> into the pool section.
#
# REST calls used (version in the path):
#   POST  /login and /logout
#   GET   inventory/v11/desktop-pools
#   GET   monitor/v3/desktop-pools/metrics
#   GET   monitor/v1/machines/count-metrics (optional: machine states)
#   GET   inventory/v7/machines        (optional: machine state details)
#   GET   monitor/v5/gateways          (optional: UAG)
#   GET   monitor/v1/licenses/usage-metrics (optional: licence usage)
#
# Configuration:
#   horizon_mon_pool_usage.cfg (JSON, read from $env:MK_CONFDIR, created by
#   the Bakery)
#
# Sections:
#   horizon_mon_pool_usage, horizon_mon_already_used,
#   horizon_mon_unreachable, horizon_mon_uag, horizon_mon_licence
#
# Version numbering:
#   As of 0.1.3, all files of the extension carry the common extension
#   version. Earlier per-file numbers (0.1.3 to 0.5.x) belong to extension
#   versions up to 0.1.2. References such as "v0.1.3" or "0.5.0" in the
#   code refer to that old numbering.
#
# Role in the chain:
#   Delivered by bakery/horizon_mon_bakery_config.py together with the
#   .cfg (JSON). This plugin reads the .cfg, queries the Horizon REST API
#   and writes the sections listed above. agent_based/*.py parse them;
#   section names and column order must match the parsers.
#
# Errors:
#   A failure is written as one line "ERROR|<text>" into the affected
#   section. The check plugins show it as UNKNOWN with that text. Errors
#   before the pool output (config, login, pools, metrics) go into the
#   pool section; the optional sections report their own errors.
# =============================================================================

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# -----------------------------------------------------------------------------
# constants for machine queries
# -----------------------------------------------------------------------------
$MachineStateField = "state"        # field with the machine state (inventory/v7/machines)
$MachinesPageSize  = 500            # machines per page
$MachinesMaxPages  = 100            # safeguard against endless loops
$MaxMachineNames   = 5              # max. machine names per pool in the output
$NoPoolName        = "(no pool)"    # collective name for machines without a pool

# -----------------------------------------------------------------------------
# Read the configuration file created by the Bakery
# -----------------------------------------------------------------------------
$ConfigFileName = "horizon_mon_pool_usage.cfg"
$ConfigPath     = Join-Path $env:MK_CONFDIR $ConfigFileName

# The .cfg is JSON, written by the Bakery config. $Config.<Key> uses the
# JSON keys from the key table in bakery/horizon_mon_bakery_config.py.
# A config error is reported in the pool section only. The plugin then
# stops (exit 1) and writes no other section.
if (-not (Test-Path $ConfigPath)) {
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|Configuration file not found: $ConfigPath. Check whether the Bakery rule 'Horizon monitoring agent (Windows)' is active for this host."
    exit 1
}

try {
    $Config = Get-Content -Path $ConfigPath -Raw | ConvertFrom-Json
}
catch {
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|Configuration file could not be loaded as JSON: $ConfigPath"
    exit 1
}

$HorizonServer = $Config.HorizonServer
$Domain        = $Config.Domain
$GMSAName      = $Config.GMSAName

# The three required keys. The Bakery rule already rejects empty values;
# this check covers a hand-edited or damaged .cfg.
if ([string]::IsNullOrWhiteSpace($HorizonServer) -or
    [string]::IsNullOrWhiteSpace($Domain) -or
    [string]::IsNullOrWhiteSpace($GMSAName)) {
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|Configuration file incomplete: HorizonServer, Domain and GMSAName must be set in $ConfigPath."
    exit 1
}

# Optional features. A missing key evaluates to [bool]$null = False.
$CollectAlreadyUsed = [bool]$Config.CollectAlreadyUsed
$CollectUnreachable = [bool]$Config.CollectUnreachable
$CollectMaintenance = [bool]$Config.CollectMaintenance
$CollectLicence     = [bool]$Config.CollectLicence

# Optional UAG feature: main switch and four sub-options.
$CollectUag       = [bool]$Config.CollectUag
$UagCollectBlast  = [bool]$Config.UagBlastConnections
$UagCollectPcoip  = [bool]$Config.UagPcoipConnections
$UagCollectCert   = [bool]$Config.UagCertificateHealth
$UagCollectUnrec  = [bool]$Config.UagUnrecognizedRequests

$BaseUrl = "https://$HorizonServer/rest"

# Important: append the dollar sign by string concatenation so that PowerShell does
# not interpret it as a variable
$Username = $GMSAName + '$'

# -----------------------------------------------------------------------------
# Helper functions for the machine query
# -----------------------------------------------------------------------------

# Removes characters that would break the section format (sep(124)).
function ConvertTo-SafeField {
    param([string]$Value)
    return (($Value -replace '[|\r\n]+', '/').Trim())
}

# Reads all machines page by page (page/size) from inventory/v7/machines.
# More pages are requested while the header HAS_MORE_RECORDS is
# "true" or if the page was full. The JSON response is explicitly
# decoded as UTF-8.
function Get-HorizonMachineList {
    param(
        [Parameter(Mandatory = $true)][string]$BaseUrl,
        [Parameter(Mandatory = $true)][hashtable]$Headers,
        [int]$PageSize = 500,
        [int]$MaxPages = 100
    )

    $All  = New-Object 'System.Collections.Generic.List[object]'
    $Page = 1

    while ($true) {
        if ($Page -gt $MaxPages) {
            throw "Machines API: more than $MaxPages pages, aborting."
        }

        $Uri  = "$BaseUrl/inventory/v7/machines?page=$Page&size=$PageSize"
        $Resp = Invoke-WebRequest -Uri $Uri -Method GET -Headers $Headers -UseBasicParsing

        $Json  = [System.Text.Encoding]::UTF8.GetString($Resp.RawContentStream.ToArray())
        $Items = @()

        if (-not [string]::IsNullOrWhiteSpace($Json)) {
            $Parsed = $Json | ConvertFrom-Json
            if ($null -ne $Parsed) {
                if ($Parsed -is [System.Array])  { $Items = @($Parsed) }
                elseif ($null -ne $Parsed.items) { $Items = @($Parsed.items) }
                elseif ($null -ne $Parsed.data)  { $Items = @($Parsed.data) }
                else                             { $Items = @($Parsed) }
            }
        }

        foreach ($Item in $Items) {
            if ($null -ne $Item) { $All.Add($Item) }
        }

        $HasMore = ([string]$Resp.Headers['HAS_MORE_RECORDS']).Trim() -ieq 'true'

        if ($Items.Count -eq 0) { break }
        if (-not $HasMore -and $Items.Count -lt $PageSize) { break }

        $Page++
    }

    return $All.ToArray()
}

# Determines the pool name of a machine: first via pool ID, then via desktop_pool_name of the machine,
# otherwise the collective name.
function Get-MachinePoolName {
    param(
        $Machine,
        [hashtable]$PoolNameById,
        [string]$Fallback
    )

    $PoolId = [string]$Machine.desktop_pool_id
    if (-not [string]::IsNullOrWhiteSpace($PoolId) -and $PoolNameById.ContainsKey($PoolId)) {
        return $PoolNameById[$PoolId]
    }

    $Embedded = [string]$Machine.desktop_pool_name
    if (-not [string]::IsNullOrWhiteSpace($Embedded)) {
        return (ConvertTo-SafeField $Embedded)
    }

    return $Fallback
}

# Counts the machines of one state per pool and writes the section.
function Write-HorizonMachineSection {
    param(
        [Parameter(Mandatory = $true)][string]$SectionName,
        [Parameter(Mandatory = $true)][string]$StateValue,
        [object[]]$Machines,
        [object[]]$Pools,
        [hashtable]$PoolNameById,
        [string]$StateField,
        [int]$MaxNames,
        [string]$NoPool
    )

    $Counts = [ordered]@{}
    $Names  = @{}

    # Every known pool gets a line, even with count 0.
    foreach ($Pool in $Pools) {
        if ($null -eq $Pool) { continue }
        $PoolName = ConvertTo-SafeField ([string]$Pool.name)
        if ([string]::IsNullOrWhiteSpace($PoolName)) { continue }
        if (-not $Counts.Contains($PoolName)) {
            $Counts[$PoolName] = 0
            $Names[$PoolName]  = New-Object 'System.Collections.Generic.List[string]'
        }
    }

    foreach ($Machine in $Machines) {
        if ($null -eq $Machine) { continue }
        if (([string]$Machine.$StateField) -ine $StateValue) { continue }

        $PoolName = Get-MachinePoolName -Machine $Machine -PoolNameById $PoolNameById -Fallback $NoPool

        if (-not $Counts.Contains($PoolName)) {
            $Counts[$PoolName] = 0
            $Names[$PoolName]  = New-Object 'System.Collections.Generic.List[string]'
        }

        $Counts[$PoolName] = $Counts[$PoolName] + 1
        if ($Names[$PoolName].Count -lt $MaxNames) {
            $Names[$PoolName].Add((ConvertTo-SafeField ([string]$Machine.name)))
        }
    }

    Write-Host ("<<<{0}:sep(124)>>>" -f $SectionName)
    Write-Host "pool|count|machines"

    foreach ($Key in $Counts.Keys) {
        if ($Key -eq $NoPool -and $Counts[$Key] -eq 0) { continue }
        Write-Host ("{0}|{1}|{2}" -f $Key, $Counts[$Key], ($Names[$Key] -join ","))
    }
}

# -----------------------------------------------------------------------------
# Helper function for the UAG query:
# returns an empty string for $null and removes characters that would break
# the section format (sep(124)).
# -----------------------------------------------------------------------------
function ConvertTo-UagField {
    param($Value)
    if ($null -eq $Value) { return "" }
    return (([string]$Value) -replace '[|\r\n]', ' ').Trim()
}

$AccessToken  = $null
$RefreshToken = $null
$Headers      = $null

try {
    # -------------------------------------------------------------------------
    # gMSA credential
    # -------------------------------------------------------------------------
    $GMSACred = Get-GMSACredential `
        -GMSAName $GMSAName `
        -Domain   $Domain

    if ($null -eq $GMSACred) {
        throw "Get-GMSACredential delivered no credential object."
    }

    if ($null -eq $GMSACred.Password) {
        throw "Get-GMSACredential delivered a credential but no password."
    }

    $PasswordPlainText = $GMSACred.GetNetworkCredential().Password

    if ([string]::IsNullOrWhiteSpace($PasswordPlainText)) {
        throw "The gMSA credential has no valid password."
    }

    # -------------------------------------------------------------------------
    # Log in to the Horizon REST API
    # Pass UTF-8 bytes explicitly so that special characters
    # in the password are sent correctly (otherwise 400 Bad Request).
    # -------------------------------------------------------------------------
    $LoginBodyJson = [ordered]@{
        username = $Username
        domain   = $Domain
        password = $PasswordPlainText
    } | ConvertTo-Json -Compress

    $Utf8NoBom      = New-Object System.Text.UTF8Encoding($false)
    $LoginBodyBytes = $Utf8NoBom.GetBytes($LoginBodyJson)

    $LoginWebResponse = Invoke-WebRequest `
        -Uri         "$BaseUrl/login" `
        -Method      POST `
        -Headers     @{ Accept = "application/json" } `
        -ContentType "application/json; charset=utf-8" `
        -Body        $LoginBodyBytes `
        -UseBasicParsing

    $LoginResponse = $LoginWebResponse.Content | ConvertFrom-Json

    $AccessToken  = $LoginResponse.access_token
    $RefreshToken = $LoginResponse.refresh_token

    if ([string]::IsNullOrWhiteSpace($AccessToken)) {
        throw "No access token found in the login response."
    }

    if ([string]::IsNullOrWhiteSpace($RefreshToken)) {
        throw "No refresh token found in the login response."
    }

    $Headers = @{
        Authorization = "Bearer $AccessToken"
    }

    # -------------------------------------------------------------------------
    # Desktop pools query (API v11)
    # -------------------------------------------------------------------------
    $PoolsResponse = Invoke-RestMethod `
        -Uri     "$BaseUrl/inventory/v11/desktop-pools" `
        -Method  GET `
        -Headers $Headers

    if ($null -eq $PoolsResponse) {
        throw "The pools API delivered no data."
    }

    if ($PoolsResponse -is [System.Array]) {
        $Pools = @($PoolsResponse)
    }
    elseif ($null -ne $PoolsResponse.items) {
        $Pools = @($PoolsResponse.items)
    }
    elseif ($null -ne $PoolsResponse.data) {
        $Pools = @($PoolsResponse.data)
    }
    else {
        $Pools = @($PoolsResponse)
    }

    # -------------------------------------------------------------------------
    # Desktop pool metrics query (API v3)
    # -------------------------------------------------------------------------
    $MetricsResponse = Invoke-RestMethod `
        -Uri     "$BaseUrl/monitor/v3/desktop-pools/metrics" `
        -Method  GET `
        -Headers $Headers

    if ($null -eq $MetricsResponse) {
        throw "The metrics API delivered no data."
    }

    if ($MetricsResponse -is [System.Array]) {
        $Metrics = @($MetricsResponse)
    }
    elseif ($null -ne $MetricsResponse.items) {
        $Metrics = @($MetricsResponse.items)
    }
    elseif ($null -ne $MetricsResponse.data) {
        $Metrics = @($MetricsResponse.data)
    }
    else {
        $Metrics = @($MetricsResponse)
    }

    # Index the metrics by pool ID
    $MetricsById = @{}
    foreach ($Metric in $Metrics) {
        if ($null -ne $Metric -and $null -ne $Metric.id) {
            $MetricsById[[string]$Metric.id] = $Metric
        }
    }

    # -------------------------------------------------------------------------
    # Checkmk output: Pools
    # -------------------------------------------------------------------------
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "name|enabled|num_machines|num_connected_sessions|occupancy_count|num_disconnected_sessions|num_idle_sessions"

    foreach ($Pool in $Pools) {
        if ($null -eq $Pool) { continue }

        $PoolId  = [string]$Pool.id
        $Name    = $Pool.name
        $Enabled = $Pool.enabled
        $Metric  = $MetricsById[$PoolId]

        $NumMachines    = if ($null -ne $Metric -and
                              $null -ne $Metric.num_machines) {
                              $Metric.num_machines } else { "" }

        $NumConnected   = if ($null -ne $Metric -and
                              $null -ne $Metric.num_connected_sessions) {
                              $Metric.num_connected_sessions } else { "" }

        $OccupancyCount = if ($null -ne $Metric -and
                              $null -ne $Metric.occupancy_count) {
                              $Metric.occupancy_count } else { "" }

        $NumDisconnected = if ($null -ne $Metric -and
                              $null -ne $Metric.num_disconnected_sessions) {
                              $Metric.num_disconnected_sessions } else { "" }

        $NumIdle        = if ($null -ne $Metric -and
                              $null -ne $Metric.num_idle_sessions) {
                              $Metric.num_idle_sessions } else { "" }

        Write-Host "$Name|$Enabled|$NumMachines|$NumConnected|$OccupancyCount|$NumDisconnected|$NumIdle"
    }

    # -------------------------------------------------------------------------
    # Checkmk output: Optional Feature
    # -------------------------------------------------------------------------
    #
    # One section per state. The section name must equal the
    # AgentSection name in agent_based/horizon_mon_machine_states.py
    # (one parser serves both). Columns as read by the parser:
    # pool | count | machine names (comma-separated).
    if ($CollectAlreadyUsed -or $CollectUnreachable -or $CollectMaintenance) {
        try {
            # Check aggregate counts for enabled states before requesting inventory.
            $StateSpecs = @()
            if ($CollectAlreadyUsed) { $StateSpecs += @{ State='ALREADY_USED'; Group='problem_count'; Key='already_used' } }
            if ($CollectUnreachable) { $StateSpecs += @{ State='AGENT_UNREACHABLE'; Group='problem_count'; Key='agent_unreachable' } }
            if ($CollectMaintenance) { $StateSpecs += @{ State='MAINTENANCE'; Group='under_construction_count'; Key='maintenance' } }

            $CountMetrics = Invoke-RestMethod -Uri "$BaseUrl/monitor/v1/machines/count-metrics" -Method GET -Headers $Headers
            if ($null -eq $CountMetrics) { throw 'Machine count-metrics API: empty response.' }
            $StateTotals = @{}
            foreach ($Spec in $StateSpecs) {
                [long]$Total = 0
                foreach ($Category in @('virtual_center_vm_counts', 'un_managed_machine_counts')) {
                    $CategoryProp = $CountMetrics.PSObject.Properties[$Category]
                    if ($null -eq $CategoryProp -or $null -eq $CategoryProp.Value) { throw "Machine count-metrics API: missing $Category." }
                    $GroupProp = $CategoryProp.Value.PSObject.Properties[$Spec.Group]
                    if ($null -eq $GroupProp -or $null -eq $GroupProp.Value) { throw "Machine count-metrics API: missing $Category.$($Spec.Group)." }
                    $CountProp = $GroupProp.Value.PSObject.Properties[$Spec.Key]
                    if ($null -eq $CountProp -or $null -eq $CountProp.Value) { throw "Machine count-metrics API: missing $Category.$($Spec.Group).$($Spec.Key)." }
                    $Value = $CountProp.Value
                    [long]$Count = 0
                    if (($Value -isnot [int] -and $Value -isnot [long]) -or
                        -not [long]::TryParse([string]$Value, [ref]$Count) -or $Count -lt 0) {
                        throw "Machine count-metrics API: invalid count at $Category.$($Spec.Group).$($Spec.Key)."
                    }
                    if ($Count -gt ([long]::MaxValue - $Total)) { throw "Machine count-metrics API: count overflow for $($Spec.State)." }
                    $Total += $Count
                }
                $StateTotals[$Spec.State] = $Total
            }
            $NeedsInventory = $false
            foreach ($Spec in $StateSpecs) {
                if ($StateTotals[$Spec.State] -gt 0) { $NeedsInventory = $true }
            }
            $Machines = @()
            if ($NeedsInventory) {
                $Machines = @(Get-HorizonMachineList `
                    -BaseUrl $BaseUrl -Headers $Headers `
                    -PageSize $MachinesPageSize -MaxPages $MachinesMaxPages)
                foreach ($Machine in $Machines) {
                    if ($null -eq $Machine -or $null -eq $Machine.PSObject.Properties[$MachineStateField] -or
                        [string]::IsNullOrWhiteSpace([string]$Machine.$MachineStateField)) {
                        throw "Machines API: field '$MachineStateField' is missing or empty."
                    }
                }
                # Avoid publishing inconsistent results if the two snapshots differ.
                foreach ($Spec in $StateSpecs) {
                    $Found = @($Machines | Where-Object { ([string]$_.$MachineStateField) -ieq $Spec.State }).Count
                    if ($Found -ne $StateTotals[$Spec.State]) {
                        throw "Machine state $($Spec.State): count-metrics reports $($StateTotals[$Spec.State]), inventory reports $Found. States may have changed between requests."
                    }
                }
            }

            if ($Machines.Count -gt 0 -and
                $null -eq $Machines[0].PSObject.Properties[$MachineStateField]) {
                throw "Machines API: field '$MachineStateField' is missing in the response."
            }

            $PoolNameById = @{}
            foreach ($Pool in $Pools) {
                if ($null -ne $Pool -and $null -ne $Pool.id) {
                    $PoolNameById[[string]$Pool.id] = (ConvertTo-SafeField ([string]$Pool.name))
                }
            }

            if ($CollectAlreadyUsed) {
                Write-HorizonMachineSection `
                    -SectionName  "horizon_mon_already_used" `
                    -StateValue   "ALREADY_USED" `
                    -Machines     $Machines `
                    -Pools        $Pools `
                    -PoolNameById $PoolNameById `
                    -StateField   $MachineStateField `
                    -MaxNames     $MaxMachineNames `
                    -NoPool       $NoPoolName
            }

            if ($CollectUnreachable) {
                Write-HorizonMachineSection `
                    -SectionName  "horizon_mon_unreachable" `
                    -StateValue   "AGENT_UNREACHABLE" `
                    -Machines     $Machines `
                    -Pools        $Pools `
                    -PoolNameById $PoolNameById `
                    -StateField   $MachineStateField `
                    -MaxNames     $MaxMachineNames `
                    -NoPool       $NoPoolName
            }

            if ($CollectMaintenance) {
                Write-HorizonMachineSection `
                    -SectionName  "horizon_mon_maintenance" `
                    -StateValue   "MAINTENANCE" `
                    -Machines     $Machines `
                    -Pools        $Pools `
                    -PoolNameById $PoolNameById `
                    -StateField   $MachineStateField `
                    -MaxNames     $MaxMachineNames `
                    -NoPool       $NoPoolName
            }
        }
        catch {
            # Cleaned for the pipe format (CR, LF and | replaced). The same
            # text goes into every enabled machine section; the check shows
            # it as UNKNOWN "Horizon API error: <text>".

            $ErrText = ($_.Exception.Message -replace '[\r\n\|]+', ' ')
            if ($CollectAlreadyUsed) {
                Write-Host "<<<horizon_mon_already_used:sep(124)>>>"
                Write-Host "ERROR|$ErrText"
            }
            if ($CollectUnreachable) {
                Write-Host "<<<horizon_mon_unreachable:sep(124)>>>"
                Write-Host "ERROR|$ErrText"
            }
            if ($CollectMaintenance) {
            Write-Host "<<<horizon_mon_maintenance:sep(124)>>>"
            Write-Host "ERROR|$ErrText"
            }

        }
    }

    # -------------------------------------------------------------------------
    # Checkmk output: optional UAG section
    # -------------------------------------------------------------------------
    #
    # The sub-switches ($UagCollect*) only decide which values are filled
    # in. A switched-off value is written as an empty field and never left
    # out, so the column order stays fixed.
    if ($CollectUag) {
        $UagLines = New-Object System.Collections.Generic.List[string]

        try {
            $GwResponse = Invoke-RestMethod `
                -Uri     "$BaseUrl/monitor/v5/gateways" `
                -Method  GET `
                -Headers $Headers

            if     ($null -eq $GwResponse)          { $Gateways = @() }
            elseif ($GwResponse -is [System.Array]) { $Gateways = @($GwResponse) }
            elseif ($null -ne $GwResponse.items)    { $Gateways = @($GwResponse.items) }
            elseif ($null -ne $GwResponse.data)     { $Gateways = @($GwResponse.data) }
            else                                    { $Gateways = @($GwResponse) }

            foreach ($Gw in $Gateways) {
                if ($null -eq $Gw) { continue }

                $Details = $Gw.details
                $Cert    = $Gw.gateway_certificate_health

                $Blast = ""; $Pcoip = ""
                $CertValid = ""; $CertDays = ""; $CertReasons = ""
                $UnrecBlast = ""; $UnrecPcoip = ""; $UnrecTunnel = ""; $UnrecXmlapi = ""

                if ($UagCollectBlast) { $Blast = $Gw.blast_connection_count }
                if ($UagCollectPcoip) { $Pcoip = $Gw.pcoip_connection_count }

                if ($UagCollectCert) {
                    # days_before_expiry can be missing (observed with
                    # OCSPSTATUS=FAILED). The field then stays empty and no
                    # certificate metric is written. Without any health
                    # object, cert_valid is set to "unknown".
                    if ($null -ne $Cert -and $null -ne $Cert.valid) {
                        $CertValid   = $Cert.valid
                        $CertDays    = $Cert.days_before_expiry
                        $CertReasons = @($Cert.invalid_reasons) -join ','
                    }
                    else {
                        $CertValid = "unknown"
                    }
                }

                if ($UagCollectUnrec) {
                    $UnrecBlast  = $Gw.unrecognized_blast_requests_count
                    $UnrecPcoip  = $Gw.unrecognized_pcoip_requests_count
                    $UnrecTunnel = $Gw.unrecognized_tunnel_requests_count
                    $UnrecXmlapi = $Gw.unrecognized_xmlapi_requests_count
                }
                # Column order: must equal the header line written below and
                # the column list in agent_based/horizon_mon_uag.py (17
                # columns). Change all three together.
                $Fields = @(
                    $Gw.name, $Gw.status,
                    $Details.type, $Details.address, $Details.version, $Details.internal,
                    $Gw.active_connection_count, $Blast, $Pcoip,
                    $CertValid, $CertDays, $CertReasons,
                    $UnrecBlast, $UnrecPcoip, $UnrecTunnel, $UnrecXmlapi,
                    $Gw.last_updated_timestamp
                )
                $UagLines.Add((($Fields | ForEach-Object { ConvertTo-UagField $_ }) -join '|'))
            }
            # Written after the loop on purpose: an error inside the loop
            # must not leave a half section (see catch).
            Write-Host "<<<horizon_mon_uag:sep(124)>>>"
            Write-Host "name|status|type|address|version|internal|active|blast|pcoip|cert_valid|cert_days|cert_reasons|unrec_blast|unrec_pcoip|unrec_tunnel|unrec_xmlapi|last_updated"
            foreach ($Line in $UagLines) { Write-Host $Line }
        }
        catch {
            # Only the UAG section gets the error; the other sections are
            # not affected.
            Write-Host "<<<horizon_mon_uag:sep(124)>>>"
            Write-Host ("ERROR|" + (ConvertTo-UagField $_.Exception.Message))
        }
    }
    # -------------------------------------------------------------------------
    # Checkmk output: licence usage section
    # -------------------------------------------------------------------------
    #
    # One line per usage value: metric|current|highest. The line format has no
    # fixed column order for the values, so new keys can be added to
    # $LicenceKeys without changing the other columns. A value that the API
    # does not deliver is written as an empty field.
    if ($CollectLicence) {
        try {
            $LicResponse = Invoke-RestMethod `
                -Uri     "$BaseUrl/monitor/v1/licenses/usage-metrics" `
                -Method  GET `
                -Headers $Headers

            $LicenceKeys = @(
                'concurrent_application_sessions',
                'concurrent_collaborative_sessions',
                'concurrent_full_vm_sessions',
                'concurrent_unmanaged_vm_sessions',
                'total_collaborators',
                'total_concurrent_connections',
                'total_concurrent_sessions',
                'total_named_users'
            )

            $LicCurrent = $LicResponse.current_usage
            $LicHighest = $LicResponse.highest_usage
            $LicLines   = New-Object System.Collections.Generic.List[string]

            foreach ($Key in $LicenceKeys) {
                $Cur = ""; $High = ""
                # PSObject.Properties[...] returns $null for a missing key and
                # never throws, also not in strict mode.
                if ($null -ne $LicCurrent -and $null -ne $LicCurrent.PSObject.Properties[$Key]) {
                    $Cur = $LicCurrent.$Key
                }
                if ($null -ne $LicHighest -and $null -ne $LicHighest.PSObject.Properties[$Key]) {
                    $High = $LicHighest.$Key
                }
                $LicLines.Add(((@($Key, $Cur, $High) | ForEach-Object { ConvertTo-UagField $_ }) -join '|'))
            }

            # Written after the loop on purpose: an error inside the loop must
            # not leave a half section (see catch).
            Write-Host "<<<horizon_mon_licence:sep(124)>>>"
            Write-Host "metric|current|highest"
            foreach ($Line in $LicLines) { Write-Host $Line }
        }
        catch {
            # Only the licence section gets the error; the other sections are
            # not affected.
            Write-Host "<<<horizon_mon_licence:sep(124)>>>"
            Write-Host ("ERROR|" + (ConvertTo-UagField $_.Exception.Message))
        }
    }

}
# Everything before the pool output ends here (login, credential, pools
# API, metrics API). The text goes into the pool section; pool_usage.py
# shows it as UNKNOWN in hv-AllPools and in the pool services.
catch {
    # Column order: must equal the column list in
    # agent_based/horizon_mon_pool_usage.py (7 columns). A metric that the
    # API does not deliver is written as an empty field.
    Write-Host "<<<horizon_mon_pool_usage:sep(124)>>>"
    Write-Host "ERROR|$($_.Exception.Message)"
}
finally {
    # -------------------------------------------------------------------------
    # Logout
    # -------------------------------------------------------------------------
    # Runs after success and after errors. Logout only if the login
    # succeeded (tokens are set).
    if ($AccessToken -and $RefreshToken -and $Headers) {
        try {
            $LogoutBody = @{
                refresh_token = $RefreshToken
            } | ConvertTo-Json

            Invoke-RestMethod `
                -Uri         "$BaseUrl/logout" `
                -Method      POST `
                -Headers     $Headers `
                -ContentType "application/json" `
                -Body        $LogoutBody |
                Out-Null
        }
        catch {
            # Do not write logout errors in stdout; they would disturb the Checkmk output.
        }
    }

    # Remove sensitive values from memory
    $PasswordPlainText = $null
    $GMSACred          = $null
    $AccessToken       = $null
    $RefreshToken      = $null
    $Headers           = $null
    $LoginBodyJson     = $null
    $LoginBodyBytes    = $null
    $LogoutBody        = $null
}