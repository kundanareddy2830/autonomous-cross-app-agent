[CmdletBinding()]
param(
    [int]$Port = 8778,
    [string]$Evidence = 'results/final-live-authoring-evidence',
    [string]$ResumeRunId,
    [switch]$ApprovePublicContentAndLocalWrites
)

$ErrorActionPreference = 'Stop'
$base = "http://127.0.0.1:$Port"
$url = 'https://www.iana.org/domains/reserved'
$goal = "Read $url and create a structured Word report and a concise PowerPoint presentation from the retrieved information. Cite the source. Independently create an Excel review schedule with sample data rows and a Markdown checklist for the reviewer."
$tools = @('extract-website','ai-synthesize','write-docx','write-pptx','write-xlsx','write-checklist','write-txt','extract-text','profile-csv','export-csv')
$cap = Invoke-RestMethod "$base/api/capabilities" -TimeoutSec 10
if ($cap.planning -ne 'configured-model' -or !$cap.hosted_synthesis -or $cap.google_connected -or $cap.google_writes_enabled) {
    throw 'Start the isolated dynamic authoring server with hosted planning, synthesis and public extraction enabled.'
}
if ($cap.operator_tools -notcontains 'extract-website') { throw 'Public extraction is unavailable' }
New-Item -ItemType Directory -Path $Evidence | Out-Null

function Save-AcceptanceRecord($name, $value) {
    ConvertTo-Json -InputObject $value -Depth 35 | Set-Content -LiteralPath (Join-Path $Evidence "$name.json") -Encoding UTF8
}
function Invoke-AcceptancePost($path, $payload) {
    try {
        Invoke-RestMethod "$base$path" -Method Post -Headers @{Origin=$base} -ContentType 'application/json' `
            -Body (ConvertTo-Json -InputObject $payload -Depth 10 -Compress) -TimeoutSec 120
    } catch {
        Save-AcceptanceRecord 'failure' @{path=$path; response=$_.ErrorDetails.Message}
        throw
    }
}

Save-AcceptanceRecord 'configuration' @{goal=$goal; source=$url; capabilities=$cap; started=[DateTimeOffset]::UtcNow.ToString('o')}
if ($ResumeRunId) {
    if ($ResumeRunId -notmatch '^[a-f0-9]{32}
if (!$run.id -or !$run.steps -or $run.unsupported) { throw 'No complete executable plan' }
if (@($run.steps | Where-Object { $_.app -notin $tools }).Count) { throw 'Unexpected tool in plan' }
foreach ($tool in @('extract-website','write-docx','write-pptx','write-xlsx','write-checklist')) {
    if ($run.steps.app -notcontains $tool) { throw "Required tool missing: $tool" }
}
$byId = @{}
foreach ($step in $run.steps) { $byId[$step.id] = $step }
foreach ($writer in @($run.steps | Where-Object { $_.app -in @('write-docx','write-pptx') })) {
    if (!@($writer.needs | Where-Object { $byId[$_].app -eq 'ai-synthesize' }).Count) {
        throw 'An authored output does not depend on synthesis'
    }
}
$run.steps | Format-Table id, app, needs, status
$interrupted = @($run.events | Where-Object { $_.event -eq 'paused-after-dispatch' }).Count -gt 0
for ($stage = 1; $stage -le 12; $stage++) {
    if (!@($run.steps | Where-Object { $_.status -eq 'needs-approval' }).Count) { break }
    if (@($run.external_actions.PSObject.Properties).Count) { throw 'Unexpected external write preview' }
    foreach ($action in $run.operator_actions.PSObject.Properties.Value) {
        if ($action.tool -ne 'extract-website' -or $action.input -ne $url) { throw 'Unexpected operator action' }
    }
    $run | Select-Object writes, operator_actions, content_disclosures | ConvertTo-Json -Depth 12
    if (!$ApprovePublicContentAndLocalWrites -and (Read-Host 'Review this stage and type APPROVE') -cne 'APPROVE') { throw 'Stage declined' }
    $interrupt = !$interrupted -and @($run.steps | Where-Object { $_.app -eq 'extract-website' -and $_.status -eq 'verified' }).Count -gt 0 `
        -and @($run.writes | Where-Object { $_.tool -notin @('write-docx','write-pptx','write-xlsx','write-checklist','write-txt','export-csv') }).Count -eq 0
    $verifiedBefore = @($run.steps | Where-Object { $_.status -eq 'verified' } | ForEach-Object id)
    Invoke-AcceptancePost '/api/approve' @{id=$run.id; digest=$run.approval_digest; authorize_operator=$true; authorize_content=$true} | Out-Null
    $run = Invoke-AcceptancePost '/api/advance' @{id=$run.id; interrupt=$interrupt}
    Save-AcceptanceRecord "stage-$stage" $run
    if ($interrupt) {
        $boundary = @($run.events | Where-Object { $_.event -eq 'paused-after-dispatch' })
        if ($boundary.Count -ne 1) { throw 'Requested interruption did not reach the post-dispatch boundary' }
        $interruptedTask = $boundary[0].task
        $interrupted = $true
        $run = Invoke-AcceptancePost '/api/advance' @{id=$run.id}
        Save-AcceptanceRecord 'resumed' $run
        if (!@($run.steps | Where-Object { $_.id -eq $interruptedTask -and $_.recovered }).Count) {
            throw 'The interrupted task was not independently reconciled'
        }
        foreach ($task in $verifiedBefore) {
            if (!@($run.steps | Where-Object { $_.id -eq $task -and $_.status -eq 'verified' }).Count) {
                throw "Previously verified task is no longer verified: $task"
            }
        }
        # The runtime resets task status during an interrupted pass. A later pass
        # may verify an unchanged task without marking preserved=true; the
        # durable charged-mutation ledger below proves there was no redispatch.
    }
}
Save-AcceptanceRecord 'final' $run
$run.steps | Format-Table id, app, status, preserved, recovered
foreach ($artifact in $run.artifacts) {
    if ($artifact.kind -ne 'file' -or $artifact.download -notlike '/api/artifact/*') { continue }
    $path = Join-Path $Evidence ([IO.Path]::GetFileName($artifact.path))
    Invoke-WebRequest "$base$($artifact.download)" -OutFile $path -UseBasicParsing
    Get-FileHash -Algorithm SHA256 $path
}
if (@($run.steps | Where-Object { $_.status -ne 'verified' }).Count -or $run.goal_checks) { throw 'Workflow remains incomplete' }
if (!$interrupted -or !@($run.steps | Where-Object { $_.recovered }).Count) { throw 'Controlled recovery was not verified' }
$dispatches = @($run.events | Where-Object { $_.event -eq 'charged' -and $_.role -eq 'mutation' })
if ($dispatches.Count -ne $run.steps.Count -or @($dispatches | Group-Object task | Where-Object Count -ne 1).Count) {
    throw 'Expected exactly one dispatched operation per task'
}
Save-AcceptanceRecord 'execution-counts' @{
    logical_dispatches = $dispatches.Count
    verified_task_outputs = @($run.steps | Where-Object status -eq 'verified').Count
    measured_verification_calls = @($run.events | Where-Object { $_.event -eq 'charged' -and $_.role -eq 'verification' }).Count
    synthesis_adapter_attempts = @($run.synthesis_attempts | Where-Object { $_ }).Count
    synthesis_attempts = @($run.synthesis_attempts | Where-Object { $_ })
}
) { throw 'ResumeRunId must be an existing 32-character run ID' }
    $run = Invoke-RestMethod "$base/api/run/$ResumeRunId" -TimeoutSec 30
    Save-AcceptanceRecord 'existing-run' $run
} else {
    $run = Invoke-AcceptancePost '/api/preview' @{goal=$goal; files=@()}
    Save-AcceptanceRecord 'preview' $run
}
if (!$run.id -or !$run.steps -or $run.unsupported) { throw 'No complete executable plan' }
if (@($run.steps | Where-Object { $_.app -notin $tools }).Count) { throw 'Unexpected tool in plan' }
foreach ($tool in @('extract-website','write-docx','write-pptx','write-xlsx','write-checklist')) {
    if ($run.steps.app -notcontains $tool) { throw "Required tool missing: $tool" }
}
$byId = @{}
foreach ($step in $run.steps) { $byId[$step.id] = $step }
foreach ($writer in @($run.steps | Where-Object { $_.app -in @('write-docx','write-pptx') })) {
    if (!@($writer.needs | Where-Object { $byId[$_].app -eq 'ai-synthesize' }).Count) {
        throw 'An authored output does not depend on synthesis'
    }
}
$run.steps | Format-Table id, app, needs, status
$interrupted = $false
for ($stage = 1; $stage -le 12; $stage++) {
    if (!@($run.steps | Where-Object { $_.status -eq 'needs-approval' }).Count) { break }
    if (@($run.external_actions.PSObject.Properties).Count) { throw 'Unexpected external write preview' }
    foreach ($action in $run.operator_actions.PSObject.Properties.Value) {
        if ($action.tool -ne 'extract-website' -or $action.input -ne $url) { throw 'Unexpected operator action' }
    }
    $run | Select-Object writes, operator_actions, content_disclosures | ConvertTo-Json -Depth 12
    if (!$ApprovePublicContentAndLocalWrites -and (Read-Host 'Review this stage and type APPROVE') -cne 'APPROVE') { throw 'Stage declined' }
    $interrupt = !$interrupted -and @($run.steps | Where-Object { $_.app -eq 'extract-website' -and $_.status -eq 'verified' }).Count -gt 0 `
        -and @($run.writes | Where-Object { $_.tool -notin @('write-docx','write-pptx','write-xlsx','write-checklist','write-txt','export-csv') }).Count -eq 0
    $verifiedBefore = @($run.steps | Where-Object { $_.status -eq 'verified' } | ForEach-Object id)
    Invoke-AcceptancePost '/api/approve' @{id=$run.id; digest=$run.approval_digest; authorize_operator=$true; authorize_content=$true} | Out-Null
    $run = Invoke-AcceptancePost '/api/advance' @{id=$run.id; interrupt=$interrupt}
    Save-AcceptanceRecord "stage-$stage" $run
    if ($interrupt) {
        $boundary = @($run.events | Where-Object { $_.event -eq 'paused-after-dispatch' })
        if ($boundary.Count -ne 1) { throw 'Requested interruption did not reach the post-dispatch boundary' }
        $interruptedTask = $boundary[0].task
        $interrupted = $true
        $run = Invoke-AcceptancePost '/api/advance' @{id=$run.id}
        Save-AcceptanceRecord 'resumed' $run
        if (!@($run.steps | Where-Object { $_.id -eq $interruptedTask -and $_.recovered }).Count) {
            throw 'The interrupted task was not independently reconciled'
        }
        foreach ($task in $verifiedBefore) {
            if (!@($run.steps | Where-Object { $_.id -eq $task -and $_.status -eq 'verified' -and $_.preserved }).Count) {
                throw "Previously verified task was not preserved: $task"
            }
        }
    }
}
Save-AcceptanceRecord 'final' $run
$run.steps | Format-Table id, app, status, preserved, recovered
foreach ($artifact in $run.artifacts) {
    if ($artifact.kind -ne 'file' -or $artifact.download -notlike '/api/artifact/*') { continue }
    $path = Join-Path $Evidence ([IO.Path]::GetFileName($artifact.path))
    Invoke-WebRequest "$base$($artifact.download)" -OutFile $path -UseBasicParsing
    Get-FileHash -Algorithm SHA256 $path
}
if (@($run.steps | Where-Object { $_.status -ne 'verified' }).Count -or $run.goal_checks) { throw 'Workflow remains incomplete' }
if (!$interrupted -or !@($run.steps | Where-Object { $_.recovered }).Count) { throw 'Controlled recovery was not verified' }
$dispatches = @($run.events | Where-Object { $_.event -eq 'charged' -and $_.role -eq 'mutation' })
if ($dispatches.Count -ne $run.steps.Count -or @($dispatches | Group-Object task | Where-Object Count -ne 1).Count) {
    throw 'Expected exactly one dispatched operation per task'
}
Save-AcceptanceRecord 'execution-counts' @{
    logical_dispatches = $dispatches.Count
    verified_task_outputs = @($run.steps | Where-Object status -eq 'verified').Count
    measured_verification_calls = @($run.events | Where-Object { $_.event -eq 'charged' -and $_.role -eq 'verification' }).Count
    synthesis_adapter_attempts = @($run.synthesis_attempts | Where-Object { $_ }).Count
    synthesis_attempts = @($run.synthesis_attempts | Where-Object { $_ })
}
