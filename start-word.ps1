[CmdletBinding()]
param(
  [switch]$CheckOnly,
  [switch]$ServicesOnly,
  [switch]$InstallStartup,
  [switch]$RemoveStartup
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$proxyDir = Join-Path $root 'proxy'
$addinDir = Join-Path $root 'add-in'
$python = Join-Path $proxyDir '.venv\Scripts\python.exe'
$envFile = Join-Path $proxyDir '.env'
$manifest = Join-Path $addinDir 'manifest.xml'
$manifestRel = Join-Path $addinDir 'manifest.xml'
$certDir = Join-Path $HOME '.office-addin-dev-certs'
$certFile = Join-Path $certDir 'localhost.crt'
$keyFile = Join-Path $certDir 'localhost.key'
$viteBin = Join-Path $addinDir 'node_modules\.bin\vite.cmd'
$manifestTool = Join-Path $addinDir 'node_modules\.bin\office-addin-manifest.cmd'
$distDir = Join-Path $addinDir 'dist'
$distTaskpane = Join-Path $distDir 'taskpane.html'
$addinId = '4cb9cb3a-c3ab-4bea-9a67-08d2c14734ff'
$failures = 0
$warnings = 0

function Write-Pass {
  param([string]$Message)
  Write-Host "[PASS] $Message" -ForegroundColor Green
}

function Write-Warn {
  param([string]$Message)
  Write-Host "[WARN] $Message" -ForegroundColor Yellow
  $script:warnings++
}

function Write-Fail {
  param([string]$Message)
  Write-Host "[FAIL] $Message" -ForegroundColor Red
  $script:failures++
}

function Test-ListeningPort {
  param([int]$Port)
  $connections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  return [bool]$connections
}

function Get-TaskpaneDistState {
  $taskpane = Join-Path $script:addinDir 'dist\taskpane.html'
  if (-not (Test-Path -LiteralPath $taskpane)) {
    return @{ Exists = $false; Stale = $false; NeedsBuild = $true; Taskpane = $taskpane }
  }
  $latest = Get-ChildItem -LiteralPath $script:addinDir -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object {
      $_.FullName -notmatch '\\(node_modules|dist)\\' -and (
        $_.FullName -match '\\src\\' -or
        $_.Name -in @('taskpane.html', 'package.json', 'package-lock.json', 'vite.config.ts', 'tsconfig.json', 'tsconfig.app.json', 'tsconfig.node.json')
      )
    } |
    Sort-Object LastWriteTimeUtc -Descending |
    Select-Object -First 1
  $taskpaneTime = (Get-Item -LiteralPath $taskpane).LastWriteTimeUtc
  $stale = [bool]($latest -and $latest.LastWriteTimeUtc -gt $taskpaneTime.AddSeconds(1))
  return @{
    Exists = $true
    Stale = $stale
    NeedsBuild = $stale
    Taskpane = $taskpane
    Latest = $latest
  }
}

function Build-TaskpaneBundle {
  Write-Host 'Building the task pane bundle for static serving (npm run build)...' -ForegroundColor Cyan
  Push-Location $script:addinDir
  & npm.cmd run build
  $buildCode = $LASTEXITCODE
  Pop-Location
  if ($buildCode -ne 0) {
    Write-Host '[FAIL] npm run build failed. Fix the build error and rerun.' -ForegroundColor Red
    return $false
  }
  if (-not (Test-Path -LiteralPath $script:distTaskpane)) {
    Write-Host "[FAIL] Build finished but $($script:distTaskpane) is missing." -ForegroundColor Red
    return $false
  }
  return $true
}

function Install-ProxyStartupTask {
  $taskName = 'Word AI Assist Proxy'
  $runPy = Join-Path $script:proxyDir 'run.py'
  $pythonw = Join-Path $script:proxyDir '.venv\Scripts\pythonw.exe'
  if (-not (Test-Path -LiteralPath $script:python)) {
    Write-Host '[FAIL] Proxy virtual environment is missing. Run .\start-word.ps1 once before installing startup.' -ForegroundColor Red
    return $false
  }
  if (-not (Test-Path -LiteralPath $runPy)) {
    Write-Host "[FAIL] Proxy launcher not found at $runPy" -ForegroundColor Red
    return $false
  }
  $certStatus = Get-CertificateStatus -CertPath $script:proxyConfig.CertFile -KeyPath $script:proxyConfig.KeyFile
  if (-not $certStatus.Ok) {
    Write-Host "[FAIL] TLS certificate is not ready: $($certStatus.Message) Run .\start-word.ps1 once first." -ForegroundColor Red
    return $false
  }

  if (Test-Path -LiteralPath $pythonw) {
    $action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$runPy`"" -WorkingDirectory $script:proxyDir
  } else {
    $psCommand = "& '$($script:python)' '$runPy'"
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
      -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -Command `"$psCommand`"" `
      -WorkingDirectory $script:proxyDir
  }
  try {
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
      -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
      -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
      -Settings $settings -Description 'Starts the local Word AI Assist proxy at Windows sign-in.' -Force | Out-Null
    Write-Host "[PASS] Registered logon task '$taskName'. The proxy starts at sign-in and on failure restarts up to 3 times." -ForegroundColor Green
    Write-Host 'Keep the venv and proxy/.env in place; run .\start-word.ps1 -RemoveStartup to remove the task.'
    return $true
  } catch {
    Write-Host "[FAIL] Could not register startup task: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'If access was denied, open PowerShell as administrator and retry -InstallStartup.'
    return $false
  }
}

function Remove-ProxyStartupTask {
  $taskName = 'Word AI Assist Proxy'
  $existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
  if (-not $existing) {
    Write-Host "No '$taskName' startup task is registered." -ForegroundColor Green
    return $true
  }
  try {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host "[PASS] Removed logon task '$taskName'." -ForegroundColor Green
    return $true
  } catch {
    Write-Host "[FAIL] Could not remove startup task: $($_.Exception.Message)" -ForegroundColor Red
    return $false
  }
}

function Read-EnvFileValue {
  param([string]$Name)
  if (Test-Path $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile -ErrorAction SilentlyContinue) {
      if ($line -match "^\s*$([regex]::Escape($Name))\s*=\s*(.*)$") {
        return $Matches[1].Trim().Trim('"').Trim("'")
      }
    }
  }
  return ''
}

function Get-ConfigValue {
  param([string]$Name, [string]$Default = '')
  $envValue = [Environment]::GetEnvironmentVariable($Name)
  if ($envValue -and $envValue.Trim().Length -gt 0) {
    return $envValue.Trim().Trim('"').Trim("'")
  }
  $fileValue = Read-EnvFileValue $Name
  if ($fileValue -and $fileValue.Trim().Length -gt 0) {
    return $fileValue.Trim()
  }
  return $Default
}

function Get-ProxyConfig {
  $port = 8787
  $portRaw = Get-ConfigValue 'PROXY_PORT' '8787'
  if (-not [int]::TryParse($portRaw, [ref]$port) -or $port -lt 1 -or $port -gt 65535) {
    throw "PROXY_PORT must be an integer between 1 and 65535 (found '$portRaw')."
  }
  $tlsMode = (Get-ConfigValue 'PROXY_TLS' 'auto').ToLowerInvariant()
  if ($tlsMode -notin @('auto', 'on', 'off')) {
    throw "PROXY_TLS must be auto, on, or off (found '$tlsMode')."
  }
  $hostValue = Get-ConfigValue 'PROXY_HOST' '127.0.0.1'
  $allowRemoteRaw = (Get-ConfigValue 'WORD_AI_ASSIST_ALLOW_REMOTE' 'off').ToLowerInvariant()
  $isLoopbackHost = $hostValue -in @('127.0.0.1', '::1', '[::1]', 'localhost') -or
    $hostValue -match '^127(?:\.\d{1,3}){3}$' -or $hostValue.ToLowerInvariant().EndsWith('.localhost')
  if (-not $isLoopbackHost -and $allowRemoteRaw -notin @('1', 'true', 'yes', 'on')) {
    throw "PROXY_HOST must be a loopback address (127.0.0.1, localhost, or ::1). Set WORD_AI_ASSIST_ALLOW_REMOTE=on only if you intentionally want network exposure (found '$hostValue')."
  }
  $healthHost = if ($hostValue -in @('127.0.0.1', '0.0.0.0', '::1', '[::1]', 'localhost')) { 'localhost' } else { $hostValue }
  $scheme = if ($tlsMode -eq 'off') { 'http' } else { 'https' }

  $certPath = Get-ConfigValue 'PROXY_SSL_CERTFILE' ''
  $keyPath = Get-ConfigValue 'PROXY_SSL_KEYFILE' ''
  if (-not $certPath) { $certPath = $certFile }
  if (-not $keyPath) { $keyPath = $keyFile }
  if (-not [System.IO.Path]::IsPathRooted($certPath)) { $certPath = Join-Path $proxyDir $certPath }
  if (-not [System.IO.Path]::IsPathRooted($keyPath)) { $keyPath = Join-Path $proxyDir $keyPath }

  return @{
    Port = $port
    TlsMode = $tlsMode
    Scheme = $scheme
    HealthUrl = "${scheme}://${healthHost}:${port}/health"
    DisplayUrl = "${scheme}://${healthHost}:${port}"
    CertFile = $certPath
    KeyFile = $keyPath
  }
}

function Get-ProxyHealth {
  try {
    return Invoke-RestMethod -Uri $script:proxyConfig.HealthUrl -TimeoutSec 3 -ErrorAction Stop
  } catch {
    return $null
  }
}

function Get-CertificateStatus {
  param([string]$CertPath, [string]$KeyPath)
  if ($script:proxyConfig.TlsMode -eq 'off') {
    return @{ Ok = $true; Message = 'PROXY_TLS=off: using HTTP, so no certificate is required.' }
  }
  if (-not (Test-Path -LiteralPath $CertPath) -or -not (Test-Path -LiteralPath $KeyPath)) {
    return @{ Ok = $false; Message = "Certificate or key file is missing ($CertPath)." }
  }
  try {
    $cert = [System.Security.Cryptography.X509Certificates.X509Certificate2]::new($CertPath)
    $now = Get-Date
    if ($now -lt $cert.NotBefore.ToLocalTime() -or $now -gt $cert.NotAfter.ToLocalTime()) {
      return @{
        Ok = $false
        Message = "Certificate is not currently valid (valid $($cert.NotBefore.ToLocalTime().ToString('yyyy-MM-dd')) to $($cert.NotAfter.ToLocalTime().ToString('yyyy-MM-dd')))."
      }
    }
    $chain = [System.Security.Cryptography.X509Certificates.X509Chain]::new()
    $chain.ChainPolicy.RevocationMode = [System.Security.Cryptography.X509Certificates.X509RevocationMode]::NoCheck
    if (-not $chain.Build($cert)) {
      $reasons = ($chain.ChainStatus | ForEach-Object { $_.StatusInformation.Trim() } | Where-Object { $_ }) -join '; '
      if (-not $reasons) { $reasons = 'certificate chain could not be validated' }
      return @{
        Ok = $false
        Message = "Certificate exists and is unexpired, but Windows does not trust its chain: $reasons."
      }
    }
    return @{ Ok = $true; Message = "valid until $($cert.NotAfter.ToLocalTime().ToString('yyyy-MM-dd')) and trusted ($($cert.Subject))" }
  } catch {
    return @{ Ok = $false; Message = "Could not read certificate: $($_.Exception.Message)" }
  }
}

function Get-ProxyProcessInfo {
  $listener = Get-NetTCPConnection -LocalPort $script:proxyConfig.Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if (-not $listener) {
    return $null
  }
  $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)" -ErrorAction SilentlyContinue
  $commandLine = if ($proc -and $proc.CommandLine) { [string]$proc.CommandLine } else { '' }
  $isWordAssist = [bool]($commandLine -match 'run\.py' -and $commandLine -match 'WordAiAssist')
  $startTime = $null
  try {
    $startTime = (Get-Process -Id $listener.OwningProcess -ErrorAction Stop).StartTime
  } catch {
    $startTime = $null
  }
  $latestSource = Get-ChildItem -LiteralPath $proxyDir -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object {
      ($_.Extension -eq '.py' -or $_.Name -eq 'requirements.txt') -and
      $_.FullName -notmatch '\\\.venv\\' -and
      $_.FullName -notmatch '\\__pycache__\\'
    } |
    Sort-Object LastWriteTimeUtc -Descending |
    Select-Object -First 1
  $stale = [bool](
    $isWordAssist -and $startTime -and $latestSource -and
    $latestSource.LastWriteTime -gt $startTime.AddSeconds(2)
  )
  return @{
    Pid = [int]$listener.OwningProcess
    ParentPid = if ($proc) { [int]$proc.ParentProcessId } else { 0 }
    CommandLine = $commandLine
    IsWordAssist = $isWordAssist
    Stale = $stale
    LatestSource = $latestSource
  }
}

function Stop-WordAssistProxy {
  param([hashtable]$Info)
  if (-not $Info -or -not $Info.IsWordAssist) {
    return $false
  }
  Stop-Process -Id $Info.Pid -Force -Confirm:$false -ErrorAction SilentlyContinue
  $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($Info.ParentPid)" -ErrorAction SilentlyContinue
  if ($parent -and $parent.Name -eq 'powershell.exe' -and
      $parent.CommandLine -match 'run\.py' -and $parent.CommandLine -match 'WordAiAssist') {
    Stop-Process -Id $parent.ProcessId -Force -Confirm:$false -ErrorAction SilentlyContinue
  }
  return $true
}

function Start-WordAssistProxy {
  Write-Host "Starting proxy in a separate PowerShell window (minimized) at $($script:proxyConfig.DisplayUrl)..." -ForegroundColor Cyan
  $proxyCommand = "& '$python' 'run.py'"
  Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', $proxyCommand) -WorkingDirectory $proxyDir -WindowStyle Minimized | Out-Null
  return Wait-ForProxy -Seconds 25
}

function Get-ProviderState {
  if ((Test-Path -LiteralPath $script:python) -and (Test-Path -LiteralPath (Join-Path $script:proxyDir 'run.py'))) {
    try {
      $raw = & $script:python (Join-Path $script:proxyDir 'run.py') --provider-status 2>$null | Out-String
      if ($LASTEXITCODE -eq 0 -and $raw.Trim().Length -gt 0) {
        $status = $raw | ConvertFrom-Json
        $base = [string]$status.base_url
        $isLocal = [bool]($base -match '^https?://(\[::1\]|localhost|127\.0\.0\.1|([a-z0-9-]+\.)?localhost)(:|\/|$)')
        return @{
          Configured = [bool]$status.configured
          Provider = [string]$status.provider
          Model = [string]$status.model
          BaseUrl = $base
          Local = $isLocal
          Source = 'saved provider configuration or OS environment variables'
        }
      }
    } catch {
      # Fall through to the file-based check below.
    }
  }
  $base = $env:API_BASE_URL
  $model = $env:API_MODEL
  $key = $env:API_KEY
  $provider = $env:API_PROVIDER
  $protocol = $env:API_PROTOCOL
  $source = 'OS environment variables'
  if (-not ($base -or $model -or $key -or $provider -or $protocol)) {
    $source = 'proxy/.env'
  }
  if (-not $base) { $base = Read-EnvFileValue 'API_BASE_URL' }
  if (-not $model) { $model = Read-EnvFileValue 'API_MODEL' }
  if (-not $key) { $key = Read-EnvFileValue 'API_KEY' }
  if (-not $provider) { $provider = Read-EnvFileValue 'API_PROVIDER' }
  if (-not $protocol) { $protocol = Read-EnvFileValue 'API_PROTOCOL' }
  if (-not $provider) { $provider = 'Custom' }
  $isLocal = [bool]($base -match '^https?://(\[::1\]|localhost|127\.0\.0\.1|([a-z0-9-]+\.)?localhost)(:|\/|$)')
  $configured = [bool]($base -and $model -and ($key -or $isLocal))
  return @{
    Configured = $configured
    Provider = $provider
    Model = $model
    BaseUrl = $base
    Local = $isLocal
    Source = $source
  }
}

function Get-WordInstall {
  $paths = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Winword.exe'
  )
  foreach ($path in $paths) {
    if (Test-Path $path) {
      $raw = (Get-ItemProperty -Path $path).'(default)'
      if ($raw) {
        $exe = $raw.Trim('"')
        if (Test-Path $exe) {
          return $exe
        }
      }
    }
  }
  foreach ($candidate in @(
    'C:\Program Files\Microsoft Office\root\Office16\WINWORD.EXE',
    'C:\Program Files (x86)\Microsoft Office\root\Office16\WINWORD.EXE'
  )) {
    if (Test-Path $candidate) {
      return $candidate
    }
  }
  return $null
}

function Wait-ForProxy {
  param([int]$Seconds = 20)
  $deadline = (Get-Date).AddSeconds($Seconds)
  do {
    $health = Get-ProxyHealth
    if ($health -and $health.status -eq 'ok') {
      return $health
    }
    Start-Sleep -Milliseconds 600
  } while ((Get-Date) -lt $deadline)
  return $null
}

try {
  $proxyConfig = Get-ProxyConfig
} catch {
  Write-Host "[FAIL] $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}

if ($InstallStartup -and $RemoveStartup) {
  Write-Host '[FAIL] Use either -InstallStartup or -RemoveStartup, not both.' -ForegroundColor Red
  exit 1
}
if ($InstallStartup) {
  if (Install-ProxyStartupTask) { exit 0 }
  exit 1
}
if ($RemoveStartup) {
  if (Remove-ProxyStartupTask) { exit 0 }
  exit 1
}

Write-Host ''
Write-Host 'Word AI Assist - preflight' -ForegroundColor Cyan
Write-Host ''

# 1. Word Desktop
$wordExe = Get-WordInstall
if ($wordExe) {
  $wordVersion = (Get-Item -LiteralPath $wordExe).VersionInfo.ProductVersion
  Write-Pass "Microsoft Word Desktop found ($wordVersion)"
} else {
  Write-Fail 'Microsoft Word Desktop was not found. Install Word 2021 or Microsoft 365.'
}

# 2. Certificates and local runtimes
$certStatus = Get-CertificateStatus -CertPath $proxyConfig.CertFile -KeyPath $proxyConfig.KeyFile
if ($certStatus.Ok) {
  Write-Pass "TLS certificate check: $($certStatus.Message)"
} else {
  Write-Fail "TLS certificate check failed: $($certStatus.Message) Fix with: cd add-in; npm install --include=dev; npm run certs:install. Or set PROXY_TLS=off for HTTP-only local testing."
}

if (Test-Path $python) {
  Write-Pass "Proxy virtual environment present ($python)"
} else {
  Write-Fail 'Proxy virtual environment missing. The launcher can create it with: python -m venv proxy\.venv; pip install -r proxy\requirements.txt'
}

if (Test-Path $viteBin) {
  Write-Pass 'Add-in Node dependencies present'
} else {
  Write-Fail 'Add-in dependencies missing. Run: cd add-in; npm install --include=dev'
}

# 3. AI provider configuration (presence only; key value is never printed)
$providerState = Get-ProviderState
if ($providerState.Configured) {
  Write-Pass "AI provider configured via $($providerState.Source): $($providerState.Provider) | model=$($providerState.Model) | base=$($providerState.BaseUrl)"
} else {
  Write-Warn 'No AI provider configured yet. Use the Connect API card in the task pane after launch (or fill API_BASE_URL, API_MODEL, API_PROTOCOL, and API_KEY in proxy/.env).'
}

# 4. Manifest schema and sideload registration
if ((Test-Path $manifest) -and (Test-Path $manifestTool)) {
  Push-Location $addinDir
  $validationOutput = & npm.cmd run validate --silent 2>&1 | Out-String
  $validationCode = $LASTEXITCODE
  Pop-Location
  if ($validationCode -eq 0) {
    Write-Pass 'manifest.xml passes office-addin-manifest validation'
  } else {
    Write-Fail "manifest.xml failed validation: $($validationOutput.Trim())"
  }
} elseif (-not (Test-Path $manifest)) {
  Write-Fail "Manifest not found at $manifest"
} else {
  Write-Warn 'office-addin-manifest is not installed; skipped schema validation'
}

$devKey = 'HKCU:\Software\Microsoft\Office\16.0\WEF\Developer'
$registeredPath = $null
if (Test-Path $devKey) {
  $props = (Get-ItemProperty -Path $devKey).PSObject.Properties | Where-Object { $_.Name -eq $addinId }
  if ($props) {
    $registeredPath = [string]$props.Value
  }
}
if ($registeredPath -and $registeredPath.Trim('"').ToLowerInvariant() -eq $manifestRel.ToLowerInvariant()) {
  Write-Pass 'Add-in is registered for Word sideloading (WEF Developer)'
} else {
  Write-Warn 'Add-in is not currently registered for this manifest path; the launcher will register it.'
}

# 5. Running services
$proxyInfo = Get-ProxyProcessInfo
$proxyRunning = [bool]$proxyInfo
$health = Get-ProxyHealth
if ($health -and $health.status -eq 'ok') {
  if ($proxyInfo -and $proxyInfo.Stale) {
    Write-Warn "Proxy at $($proxyConfig.DisplayUrl) is older than the local proxy source files; the launcher will restart it."
  } elseif ($health.provider_configured) {
    Write-Pass "Proxy is running at $($proxyConfig.DisplayUrl) with provider=$($health.provider), protocol=$($health.protocol), model=$($health.model)"
  } else {
    Write-Warn "Proxy is running at $($proxyConfig.DisplayUrl), but no AI provider is configured yet. Use the Connect API card in the pane."
  }
} elseif ($proxyRunning) {
  Write-Fail "Port $($proxyConfig.Port) is in use, but it is not a healthy Word AI Assist proxy. Stop the other process or change PROXY_PORT."
} else {
  Write-Warn 'Proxy is not running yet (the launcher starts it).'
}

if (Test-ListeningPort -Port 3000) {
  Write-Pass 'Optional Vite dev server is listening on https://localhost:3000'
} else {
  Write-Pass 'Task pane will be served by the local proxy from add-in/dist (no Vite process required)'
}
$distState = Get-TaskpaneDistState
if ($distState.Exists -and -not $distState.Stale) {
  Write-Pass "Built task pane bundle present ($($distState.Taskpane))"
} elseif ($distState.Exists) {
  Write-Warn 'Built task pane bundle is older than the add-in source; the launcher will rebuild it.'
} else {
  Write-Warn 'Built task pane bundle is missing; the launcher will run npm run build.'
}

$wordProcesses = Get-Process WINWORD -ErrorAction SilentlyContinue
if ($wordProcesses) {
  Write-Warn "Word is already running ($($wordProcesses.Count) process(es)); save your work before sideloading."
} else {
  Write-Pass 'No Word process is currently running'
}

Write-Host ''
if ($CheckOnly) {
  if ($failures -gt 0) {
    Write-Host "Preflight result: $failures failure(s), $warnings warning(s). Fix the [FAIL] items above." -ForegroundColor Red
    exit 1
  }
  Write-Host "Preflight result: ready ($warnings warning(s)). Run .\start-word.ps1 to launch." -ForegroundColor Green
  exit 0
}

# ------------------------------------------------------------------ launch mode

if ($failures -gt 0) {
  Write-Host 'Fixing prerequisites before launch...' -ForegroundColor Yellow
}

$certStatus = Get-CertificateStatus -CertPath $proxyConfig.CertFile -KeyPath $proxyConfig.KeyFile
if (-not $certStatus.Ok -and $proxyConfig.TlsMode -ne 'off') {
  Write-Host 'Installing/repairing trusted Office dev certificates...'
  Push-Location $addinDir
  & npm.cmd run certs:install
  Pop-Location
  $certStatus = Get-CertificateStatus -CertPath $proxyConfig.CertFile -KeyPath $proxyConfig.KeyFile
  if (-not $certStatus.Ok) {
    Write-Host "[FAIL] TLS certificate check still failed: $($certStatus.Message)" -ForegroundColor Red
    exit 1
  }
}

if (-not (Test-Path $python)) {
  Write-Host 'Creating proxy virtual environment...'
  Push-Location $proxyDir
  & python -m venv .venv
  if ($LASTEXITCODE -eq 0) {
    & $python -m pip install -r requirements.txt --quiet
  }
  Pop-Location
  if (-not (Test-Path $python)) {
    Write-Host '[FAIL] Could not create the proxy virtual environment.' -ForegroundColor Red
    exit 1
  }
}

if (-not (Test-Path $viteBin)) {
  Write-Host 'Installing add-in dependencies (including dev tooling)...'
  Push-Location $addinDir
  & npm.cmd install --include=dev --no-fund --no-audit
  Pop-Location
}

$distState = Get-TaskpaneDistState
if ($distState.NeedsBuild) {
  if (-not (Build-TaskpaneBundle)) {
    exit 1
  }
  Write-Host 'Task pane bundle built.' -ForegroundColor Green
}

$health = Get-ProxyHealth
$proxyInfo = Get-ProxyProcessInfo
if ($health -and $proxyInfo -and $proxyInfo.Stale) {
  Write-Host "Restarting running proxy because local proxy source files are newer than process $($proxyInfo.Pid)..." -ForegroundColor Yellow
  if (-not (Stop-WordAssistProxy -Info $proxyInfo)) {
    Write-Host "[FAIL] Port $($proxyConfig.Port) is held by a process that is not a recognized Word AI Assist proxy." -ForegroundColor Red
    exit 1
  }
  $stopDeadline = (Get-Date).AddSeconds(8)
  do {
    Start-Sleep -Milliseconds 300
  } while ((Test-ListeningPort -Port $proxyConfig.Port) -and (Get-Date) -lt $stopDeadline)
  if (Test-ListeningPort -Port $proxyConfig.Port) {
    Write-Host "[FAIL] Old proxy did not release port $($proxyConfig.Port). Stop it manually and rerun." -ForegroundColor Red
    exit 1
  }
  $health = $null
}

if ($health -and $health.provider_configured) {
  Write-Host "Using the running proxy configured for $($health.provider) / $($health.model) at $($proxyConfig.DisplayUrl)." -ForegroundColor Green
} elseif ($health) {
  Write-Host 'Using the running proxy. Use the Connect API card in the task pane when Word opens.' -ForegroundColor Yellow
} elseif (Test-ListeningPort -Port $proxyConfig.Port) {
  Write-Host "[FAIL] Port $($proxyConfig.Port) is already in use by another process. Stop it, then rerun this script." -ForegroundColor Red
  exit 1
} else {
  $health = Start-WordAssistProxy
  if (-not $health) {
    Write-Host "[FAIL] Proxy did not become healthy on $($proxyConfig.HealthUrl). Check the minimized proxy window." -ForegroundColor Red
    exit 1
  }
  if ($health.provider_configured) {
    Write-Host "Proxy is healthy: $($health.provider) | model=$($health.model) | protocol=$($health.protocol)." -ForegroundColor Green
  } else {
    Write-Host 'Proxy is healthy. Use the Connect API card in the task pane to configure your provider and API key.' -ForegroundColor Yellow
  }
}

if ($ServicesOnly) {
  Write-Host ''
  Write-Host "Task pane is served by the local proxy at $($proxyConfig.DisplayUrl)/taskpane.html." -ForegroundColor Green
  Write-Host 'In the open Word window, click "Retry" in the add-in pane (or close the pane and click Home > AI Assist > Word AI Assist).'
  Write-Host 'Keep the minimized proxy PowerShell window open while using the add-in.'
  exit 0
}

Write-Host ''
Write-Host 'Registering the manifest and launching Word...' -ForegroundColor Cyan
Push-Location $addinDir
& npm.cmd run sideload
$sideloadCode = $LASTEXITCODE
Pop-Location
if ($sideloadCode -ne 0) {
  Write-Host "[FAIL] npm run sideload exited with code $sideloadCode." -ForegroundColor Red
  exit 1
}

$paneReady = $false
try {
  $paneResponse = Invoke-WebRequest -Uri "$($proxyConfig.DisplayUrl)/taskpane.html" -UseBasicParsing -TimeoutSec 5
  $paneReady = ($paneResponse.StatusCode -eq 200)
} catch {
  $paneReady = $false
}

if ($paneReady) {
  Write-Host ''
  Write-Host 'Ready. In Word: Home > AI Assist > Word AI Assist.'
  Write-Host "Task pane UI is served at $($proxyConfig.DisplayUrl)/taskpane.html by the local proxy."
  Write-Host 'If the pane shows "Connect API", choose a provider, confirm the model and base URL, paste your API key, and click "Save & connect".'
  Write-Host 'Keep the proxy PowerShell window running while you use the pane. No Vite server is required.'
} else {
  Write-Host '[FAIL] The local proxy is not serving the built task pane at /taskpane.html. Check that add-in/dist was built and the proxy window is healthy.' -ForegroundColor Red
  exit 1
}
