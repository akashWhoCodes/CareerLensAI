$ErrorActionPreference = "Stop"

$repoRoot = Split-Path $PSScriptRoot -Parent
$server = $null
$ownsFrontendPort = $false
$livePort = $null
$liveBaseUrl = $null
$liveDistDirName = $null
$stdoutLog = Join-Path $env:TEMP "careerlens-live-e2e-$PID.stdout.log"
$stderrLog = Join-Path $env:TEMP "careerlens-live-e2e-$PID.stderr.log"
$probeBody = Join-Path $env:TEMP "careerlens-live-e2e-$PID-probe.json"
$diagnosticLog = Join-Path $repoRoot "test-results/live-proxy-diagnostics.log"
$testEmail = $null
$testPassword = $null
$securePassword = $null
$passwordBuffer = [IntPtr]::Zero
$nextStartupExitCode = $null
$hadTuUsername = Test-Path Env:TU_USERNAME
$hadTuPassword = Test-Path Env:TU_PASSWORD
$originalTuUsername = $env:TU_USERNAME
$originalTuPassword = $env:TU_PASSWORD
$exitCode = 1

function Get-FreeLoopbackPort {
  $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
  try {
    $listener.Start()
    return [int]$listener.LocalEndpoint.Port
  } finally {
    $listener.Stop()
  }
}

function Get-LocalTestCredentials {
  $loader = @'
const {createRequire}=require("node:module");
const fromNext=createRequire(require.resolve("next"));
const {loadEnvConfig}=fromNext("@next/env");
delete process.env.TU_USERNAME;
delete process.env.TU_PASSWORD;
loadEnvConfig(process.cwd(), true, {info(){},error(){}});
process.stdout.write(JSON.stringify({username:process.env.TU_USERNAME||"",password:process.env.TU_PASSWORD||""}));
'@
  $json = ($loader | node - 2>$null | Out-String).Trim()
  if ($LASTEXITCODE -ne 0 -or -not $json) { return $null }
  try { return $json | ConvertFrom-Json } catch { return $null }
}

function Get-SafeErrorCode([string]$bodyPath) {
  try {
    $payload = Get-Content -LiteralPath $bodyPath -Raw | ConvertFrom-Json
    $code = [string]$payload.error.code
    if ($code -match '^[a-z0-9_]{1,64}$') { return $code }
  } catch { }
  return "unavailable"
}

function Write-SanitizedProxyDiagnostics {
  $diagnostics = @()
  foreach ($logPath in @($stdoutLog, $stderrLog)) {
    if (Test-Path -LiteralPath $logPath) {
      foreach ($line in (Get-Content -LiteralPath $logPath -ErrorAction SilentlyContinue)) {
        $match = [regex]::Match($line, '\[backend-proxy\]\s+(\{.*\})')
        if ($match.Success) {
          $diagnostics += $match.Groups[1].Value
        } elseif ($line -match 'Another next dev server is already running') {
          $diagnostics += '{"event":"next_server","errorCategory":"dev_server_lock"}'
        } elseif ($line -match 'EADDRINUSE') {
          $diagnostics += '{"event":"next_server","errorCategory":"port_in_use"}'
        } elseif ($line -match 'EADDRNOTAVAIL') {
          $diagnostics += '{"event":"next_server","errorCategory":"address_unavailable"}'
        } elseif ($line -match 'Failed to start server') {
          $diagnostics += '{"event":"next_server","errorCategory":"startup_failed"}'
        }
      }
    }
  }
  if ($null -ne $nextStartupExitCode) {
    $diagnostics += "{`"event`":`"next_server`",`"errorCategory`":`"process_exited`",`"exitCode`":$nextStartupExitCode}"
  }
  $diagnosticDirectory = Split-Path -Parent $diagnosticLog
  New-Item -ItemType Directory -Path $diagnosticDirectory -Force | Out-Null
  [System.IO.File]::WriteAllLines($diagnosticLog, [string[]]$diagnostics)
  if ($diagnostics.Count -eq 0) {
    Write-Host "No sanitized Next.js diagnostics were emitted. Artifact: $diagnosticLog"
    return
  }
  Write-Host "Sanitized Next.js diagnostics:"
  $diagnostics | ForEach-Object { Write-Host $_ }
  Write-Host "Sanitized diagnostic artifact: $diagnosticLog"
}

try {
  Push-Location $repoRoot

  # Next loads .env.local server-side; blank these two keys so only the test runner reads their values.
  $env:TU_USERNAME = ""
  $env:TU_PASSWORD = ""
  $env:NEXT_PUBLIC_WORKSPACE_MODE = "live"
  $livePort = Get-FreeLoopbackPort
  $liveBaseUrl = "http://127.0.0.1:$livePort"
  $liveDistDirName = ".next-live-e2e-$PID"
  $env:CAREERLENS_LIVE_BASE_URL = $liveBaseUrl
  $env:CAREERLENS_NEXT_DIST_DIR = $liveDistDirName
  Write-Host "Starting isolated live frontend on port $livePort."

  $server = Start-Process -FilePath "node" `
    -ArgumentList @("node_modules/next/dist/bin/next", "dev", "--hostname", "127.0.0.1", "--port", "$livePort") `
    -WorkingDirectory $repoRoot -WindowStyle Hidden -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog -PassThru

  $ready = $false
  for ($attempt = 0; $attempt -lt 60 -and -not $ready; $attempt++) {
    $server.Refresh()
    if ($server.HasExited) {
      $nextStartupExitCode = $server.ExitCode
      throw "The isolated live frontend exited before becoming ready."
    }
    $rootStatus = & curl.exe --silent --max-time 3 --output NUL --write-out "%{http_code}" "$liveBaseUrl/" 2>$null
    $ready = $LASTEXITCODE -eq 0 -and $rootStatus -eq "200"
    if (-not $ready) { Start-Sleep -Milliseconds 500 }
  }
  $server.Refresh()
  if (-not $ready -or $server.HasExited) {
    if ($server.HasExited) { $nextStartupExitCode = $server.ExitCode }
    throw "The isolated live frontend did not start on port $livePort."
  }
  $ownsFrontendPort = $true

  $probeUrl = "$liveBaseUrl/api/backend/api/v1/workspace"
  $probeStatus = & curl.exe --silent --max-time 10 --output $probeBody --write-out "%{http_code}" $probeUrl 2>$null
  if ($LASTEXITCODE -ne 0) { throw "Unauthenticated proxy preflight failed: method=GET url=$probeUrl status=unavailable error_code=unavailable." }
  $probeCode = Get-SafeErrorCode $probeBody
  if ($probeStatus -ne "401" -or $probeCode -ne "authentication_required") {
    throw "Unauthenticated proxy preflight failed: method=GET url=$probeUrl status=$probeStatus error_code=$probeCode."
  }
  Remove-Item -LiteralPath $probeBody -ErrorAction SilentlyContinue
  Write-Host "Unauthenticated proxy preflight returned HTTP 401 (authentication_required)."

  $credentials = Get-LocalTestCredentials
  if ($credentials) {
    $testEmail = [string]$credentials.username
    $testPassword = [string]$credentials.password
  }
  if ([string]::IsNullOrWhiteSpace($testEmail)) {
    $testEmail = Read-Host "Supabase test-user email"
  }
  if ([string]::IsNullOrWhiteSpace($testPassword)) {
    $securePassword = Read-Host "Supabase test-user password" -AsSecureString
    $passwordBuffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    $testPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordBuffer)
  }

  $env:CAREERLENS_LIVE_SERVER_READY = "1"
  $env:CAREERLENS_TEST_EMAIL = $testEmail
  $env:CAREERLENS_TEST_PASSWORD = $testPassword
  corepack pnpm exec playwright test --config playwright.live.config.ts
  $exitCode = $LASTEXITCODE
} finally {
  if ($passwordBuffer -ne [IntPtr]::Zero) {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordBuffer)
  }
  if ($securePassword) { $securePassword.Dispose() }
  Remove-Item Env:CAREERLENS_TEST_EMAIL -ErrorAction SilentlyContinue
  Remove-Item Env:CAREERLENS_TEST_PASSWORD -ErrorAction SilentlyContinue
  Remove-Item Env:NEXT_PUBLIC_WORKSPACE_MODE -ErrorAction SilentlyContinue
  Remove-Item Env:CAREERLENS_LIVE_BASE_URL -ErrorAction SilentlyContinue
  Remove-Item Env:CAREERLENS_LIVE_SERVER_READY -ErrorAction SilentlyContinue
  Remove-Item Env:CAREERLENS_NEXT_DIST_DIR -ErrorAction SilentlyContinue
  if ($server) {
    $server.Refresh()
    if (-not $server.HasExited) {
      Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
    }
  }
  if ($ownsFrontendPort -and $livePort) {
    $listenerLines = netstat.exe -ano -p tcp | Select-String ":$livePort\s+.*LISTENING\s+(\d+)$"
    foreach ($entry in $listenerLines) {
      $line = $entry.Line.Trim()
      if ($line -match '\bLISTENING\s+(\d+)$') {
        $listenerProcess = Get-Process -Id ([int]$Matches[1]) -ErrorAction SilentlyContinue
        if ($listenerProcess -and $listenerProcess.ProcessName -eq "node") {
          Stop-Process -Id $listenerProcess.Id -Force -ErrorAction SilentlyContinue
        }
      }
    }
  }
  if ($liveDistDirName) {
    $repoPath = [System.IO.Path]::GetFullPath($repoRoot).TrimEnd('\')
    $distPath = [System.IO.Path]::GetFullPath((Join-Path $repoPath $liveDistDirName))
    $repoPrefix = $repoPath + [System.IO.Path]::DirectorySeparatorChar
    if (-not $distPath.StartsWith($repoPrefix, [System.StringComparison]::OrdinalIgnoreCase) -or
        [System.IO.Path]::GetFileName($distPath) -notmatch '^\.next-live-e2e-\d+$') {
      throw "Refusing to remove an unexpected live test build directory."
    }
    $tsconfigPath = Join-Path $repoPath "tsconfig.json"
    if (Test-Path -LiteralPath $tsconfigPath) {
      $tsconfigText = [System.IO.File]::ReadAllText($tsconfigPath)
      $escapedDistName = [regex]::Escape($liveDistDirName)
      $generatedInclude = "(?m)^[ \t]*`"$escapedDistName/(?:dev/)?types/\*\*/\*\.ts`",?\r?\n"
      $tsconfigText = [regex]::Replace($tsconfigText, $generatedInclude, "")
      [System.IO.File]::WriteAllText($tsconfigPath, $tsconfigText)
    }
    $nextEnvPath = Join-Path $repoPath "next-env.d.ts"
    if (Test-Path -LiteralPath $nextEnvPath) {
      $nextEnvText = [System.IO.File]::ReadAllText($nextEnvPath)
      $nextEnvText = $nextEnvText.Replace(
        "./$liveDistDirName/types/routes.d.ts", "./.next/types/routes.d.ts"
      ).Replace(
        "./$liveDistDirName/types/root-params.d.ts", "./.next/types/root-params.d.ts"
      )
      [System.IO.File]::WriteAllText($nextEnvPath, $nextEnvText)
    }
    if (Test-Path -LiteralPath $distPath) {
      Remove-Item -LiteralPath $distPath -Recurse -Force
    }
  }
  Write-SanitizedProxyDiagnostics
  Remove-Item -LiteralPath $stdoutLog, $stderrLog, $probeBody -ErrorAction SilentlyContinue
  $testEmail = $null
  $testPassword = $null
  if ($hadTuUsername) { $env:TU_USERNAME = $originalTuUsername } else { Remove-Item Env:TU_USERNAME -ErrorAction SilentlyContinue }
  if ($hadTuPassword) { $env:TU_PASSWORD = $originalTuPassword } else { Remove-Item Env:TU_PASSWORD -ErrorAction SilentlyContinue }
  if ((Get-Location).Path -eq $repoRoot) { Pop-Location }
}

exit $exitCode
