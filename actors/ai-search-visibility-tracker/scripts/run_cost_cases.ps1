# Run the three cost cases on the pushed (private) Actor at 256 MB and write cost_runs.json next to this folder.
# Usage, from the Actor folder:  powershell -ExecutionPolicy Bypass -File .\scripts\run_cost_cases.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$api = "https://api.apify.com/v2"

$token = $null
$auth = Join-Path $env:USERPROFILE ".apify\auth.json"
if (Test-Path $auth) { $token = (Get-Content $auth -Raw | ConvertFrom-Json).token }
if (-not $token) { $token = Read-Host "Paste your Apify API token (Console > Settings > API & Integrations)" }
$h = @{ Authorization = "Bearer $token" }

$me = (Invoke-RestMethod -Headers $h "$api/users/me").data.username
$actor = "$me~ai-search-visibility-tracker"
Write-Host "Actor: $actor"

$cases = @(
    @{ case = "1-prompt"; file = "1-prompt.json" },
    @{ case = "10-prompts"; file = "10-prompts.json" },
    @{ case = "50-prompts"; file = "50-prompts.json" }
)
$results = @()
foreach ($c in $cases) {
    Write-Host "Running $($c.case) ..."
    $body = Get-Content (Join-Path $root "scripts\cost_cases\$($c.file)") -Raw
    $run = (Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" -Body $body `
            "$api/acts/$actor/runs?memory=256&timeout=1800&waitForFinish=60").data
    while ($run.status -in @("READY", "RUNNING")) {
        Start-Sleep -Seconds 10
        $run = (Invoke-RestMethod -Headers $h "$api/actor-runs/$($run.id)").data
    }
    Start-Sleep -Seconds 20  # usage figures settle a few seconds after the run ends
    $run = (Invoke-RestMethod -Headers $h "$api/actor-runs/$($run.id)").data
    $summary = $null
    try { $summary = Invoke-RestMethod -Headers $h "$api/key-value-stores/$($run.defaultKeyValueStoreId)/records/OUTPUT" } catch { }
    $results += [ordered]@{
        case          = $c.case
        runId         = $run.id
        status        = $run.status
        statusMessage = $run.statusMessage
        buildNumber   = $run.buildNumber
        memoryMbytes  = $run.options.memoryMbytes
        runTimeSecs   = $run.stats.runTimeSecs
        computeUnits  = $run.stats.computeUnits
        memMaxMB      = [math]::Round($run.stats.memMaxBytes / 1MB)
        usageTotalUsd = $run.usageTotalUsd
        usage         = $run.usageUsd
        summary       = $summary
    }
    Write-Host ("  {0}: {1} s, `${2}" -f $run.status, $run.stats.runTimeSecs, $run.usageTotalUsd)
}
$out = Join-Path $root "cost_runs.json"
ConvertTo-Json -InputObject $results -Depth 10 | Set-Content $out -Encoding utf8
Write-Host "Saved $out"
