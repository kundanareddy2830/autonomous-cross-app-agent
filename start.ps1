[CmdletBinding()]
param(
    [switch]$Install,
    [switch]$InstallAutomation,
    [int]$Port = 8765,
    [string]$Workspace,
    [string[]]$InputFile,
    [switch]$Dynamic,
    [switch]$SingleOperator,
    [ValidateRange(1, 10)][int]$PlanLimit = 1,
    [ValidateRange(0, 10)][int]$SynthesisLimit = 0,
    [string]$GoogleDirectory,
    [switch]$EnableGoogleWrites,
    [switch]$EnableGmail,
    [switch]$EnableGmailSend,
    [switch]$EnableWeb,
    [string[]]$BrowserOrigin,
    [string]$BrowserState,
    [switch]$EnableNotepad,
    [switch]$EnableManagedFiles,
    [string]$DesktopApps,
    [switch]$Accounts,
    [string]$AccountIntegrations,
    [switch]$Voice,
    [ValidateSet('whisper-large-v3-turbo','whisper-large-v3')][string]$VoiceModel = 'whisper-large-v3-turbo',
    [ValidateSet('Groq','Gemini')][string]$LLMProvider = 'Groq',
    [string]$LLMModel
)

$ErrorActionPreference = 'Stop'
if ($SingleOperator) {
    if ($Accounts -or $AccountIntegrations) { throw 'Single-operator mode uses no local accounts or integration manifest.' }
    $Dynamic = $true
    $Voice = $true
    $EnableManagedFiles = $true
    $EnableWeb = $true
    if (!$Workspace) { $Workspace = 'results/workspace-agent-dynamic' }
    if (!$GoogleDirectory) {
        $privateDirectory = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'PPAE-private/integrated-demo-01'
        if (@('profile.json', 'client.json', 'witness.key').Where({ !(Test-Path -LiteralPath (Join-Path $privateDirectory $_) -PathType Leaf) }).Count -eq 0) {
            $GoogleDirectory = $privateDirectory
        }
    }
    if ($GoogleDirectory) { $EnableGmail = $true }
    if ($EnableGmailSend -and !$EnableGoogleWrites) { throw 'Gmail sending requires Google writes to be enabled explicitly.' }
    if (!$PSBoundParameters.ContainsKey('PlanLimit')) { $PlanLimit = 7 }
    if (!$PSBoundParameters.ContainsKey('SynthesisLimit')) { $SynthesisLimit = 3 }
}
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
Push-Location $PSScriptRoot
try {
    if ($Install -or $InstallAutomation) {
        if (!(Test-Path -LiteralPath $python)) {
            py -3.13 -m venv .venv
            if ($LASTEXITCODE) { throw 'Creating the Python 3.13 environment failed.' }
        }
        $requirements = if ($InstallAutomation) { 'requirements-automation.txt' } else { 'requirements-product.lock' }
        & $python -m pip install -r $requirements
        if ($LASTEXITCODE) { throw 'Installing the pinned product dependencies failed.' }
    }
    if (!(Test-Path -LiteralPath $python)) { throw 'Run .\start.ps1 -Install first.' }
    $serverArgs = @('-m', 'backend.product.server', '--port', $Port)
    $useHosted = $Dynamic -or $InputFile
    if (!$useHosted) {
        if ($GoogleDirectory -or $EnableGoogleWrites -or $EnableGmail -or $EnableGmailSend -or $SynthesisLimit -or $EnableWeb -or $BrowserOrigin -or $BrowserState -or $EnableNotepad -or $EnableManagedFiles -or $DesktopApps -or $Accounts -or $AccountIntegrations -or $Voice) { throw 'These options require -Dynamic.' }
        if (!$Workspace) { $Workspace = 'results/workspace-agent-offline' }
        $serverArgs += @('--long-horizon')
    } else {
        if (!$Workspace) { $Workspace = if ($Accounts) { 'results/workspace-accounts' } else { 'results/workspace-agent-dynamic' } }
        if ($Dynamic) { $serverArgs += '--dynamic' }
        foreach ($name in $InputFile) { $serverArgs += @('--local-input', $name) }
        $serverArgs += @('--allow-hosted-planner', '--hosted-request-limit', $PlanLimit)
        if ($SynthesisLimit) { $serverArgs += @('--synthesis-limit', $SynthesisLimit) }
        if ($GoogleDirectory) {
            $directory = (Resolve-Path -LiteralPath $GoogleDirectory).Path
            $serverArgs += @('--google-profile', (Join-Path $directory 'profile.json'),
                             '--google-client', (Join-Path $directory 'client.json'),
                             '--google-witness-key', (Join-Path $directory 'witness.key'))
        }
        if ($EnableGoogleWrites) {
            if (!$GoogleDirectory) { throw 'Google writes require a qualified private profile.' }
            $serverArgs += '--enable-dynamic-google-writes'
        }
        if ($EnableGmail) {
            if (!$GoogleDirectory) { throw 'Gmail requires a private profile and separate consent.' }
            $serverArgs += '--enable-gmail'
        }
        if ($EnableGmailSend) { $serverArgs += '--enable-gmail-send' }
        if ($EnableWeb) { $serverArgs += '--enable-web' }
        foreach ($origin in $BrowserOrigin) { $serverArgs += @('--browser-origin', $origin) }
        if ($BrowserState) { $serverArgs += @('--browser-state', $BrowserState) }
        if ($EnableNotepad) { $serverArgs += '--enable-notepad' }
        if ($EnableManagedFiles) { $serverArgs += '--enable-managed-files' }
        if ($DesktopApps) { $serverArgs += @('--desktop-apps', $DesktopApps) }
        if ($Accounts) { $serverArgs += '--accounts' }
        if ($AccountIntegrations) { $serverArgs += @('--account-integrations', (Resolve-Path -LiteralPath $AccountIntegrations).Path) }
        if ($Voice) { $serverArgs += @('--voice', '--voice-model', $VoiceModel) }
    }
    $serverArgs += @('--data', $Workspace)
    $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    if ($listeners.Where({ $_.Port -eq $Port -and $_.Address.ToString() -in @('127.0.0.1', '0.0.0.0', '::') }).Count) {
        throw "Port $Port is already in use. Stop the previous app instance or choose another -Port."
    }
    if ($useHosted) {
        $oldKey = $env:PPAE_LLM_API_KEY
        $oldEndpoint = $env:PPAE_LLM_ENDPOINT
        $oldModel = $env:PPAE_LLM_MODEL
        $secret = if (!$oldKey) { Read-Host "$LLMProvider API key" -AsSecureString }
        try {
            if ($secret) { $env:PPAE_LLM_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password }
            if ($LLMProvider -eq 'Gemini') {
                $env:PPAE_LLM_ENDPOINT = 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
                $env:PPAE_LLM_MODEL = if ($LLMModel) { $LLMModel } else { 'gemini-2.5-flash-lite' }
            } else {
                $env:PPAE_LLM_ENDPOINT = 'https://api.groq.com/openai/v1/chat/completions'
                $env:PPAE_LLM_MODEL = if ($LLMModel) { $LLMModel } else { 'openai/gpt-oss-20b' }
            }
            & $python @serverArgs
        } finally {
            $env:PPAE_LLM_API_KEY = $oldKey
            $env:PPAE_LLM_ENDPOINT = $oldEndpoint
            $env:PPAE_LLM_MODEL = $oldModel
            if ($secret) { $secret.Dispose() }
        }
    } else {
        & $python @serverArgs
    }
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
