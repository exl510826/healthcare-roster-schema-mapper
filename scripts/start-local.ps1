param([string]$BackendFactory = 'app.main:create_app', [string]$BackendAppDir = '.')
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $repoRoot 'backend'
$uiRoot = Join-Path $repoRoot 'ui'
$pythonExe = Join-Path $backendRoot '.venv\Scripts\python.exe'
$viteEntry = Join-Path $uiRoot 'node_modules\vite\bin\vite.js'
$logRoot = Join-Path $repoRoot '.local'

if (-not (Test-Path -LiteralPath $pythonExe) -or -not (Test-Path -LiteralPath $viteEntry)) {
    throw 'Dependencies are missing. Follow the initial setup in README.md (uv sync and npm ci).'
}
if (-not (Test-Path -LiteralPath (Join-Path $backendRoot '.env'))) {
    throw 'Copy backend/.env.example to backend/.env and verify the database settings first.'
}
$nodeExe = (Get-Command node.exe -ErrorAction Stop).Source
foreach ($port in @(8000, 5173)) {
    # Windows can briefly report closed listeners with no owning process.
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.OwningProcess -gt 0 }
    if ($listener) { throw "Port $port is already in use. Stop the existing server before starting Agent-Mapper." }
}
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null

function Wait-LocalHttp([string]$Url, $Process, [bool]$AllowUnavailable = $false) {
    $deadline = (Get-Date).AddSeconds(30)
    while ((Get-Date) -lt $deadline) {
        if ($Process.HasExited) { throw "Server exited. Check logs in $logRoot." }
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return }
        } catch {
            if ($AllowUnavailable -and $_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 503) {
                Write-Warning 'Backend started, but the database is unavailable. See backend logs and README.md.'
                return
            }
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out waiting for $Url. Check logs in $logRoot."
}

$backendProcess = $null
$frontendProcess = $null
try {
    $backendProcess = Start-Process -FilePath $pythonExe -ArgumentList @('-m', 'uvicorn', $BackendFactory, '--app-dir', $BackendAppDir, '--factory', '--host', '127.0.0.1', '--port', '8000') -WorkingDirectory $backendRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logRoot 'backend.stdout.log') -RedirectStandardError (Join-Path $logRoot 'backend.stderr.log')
    Wait-LocalHttp 'http://127.0.0.1:8000/api/health' $backendProcess $true
    $frontendProcess = Start-Process -FilePath $nodeExe -ArgumentList @(('"' + $viteEntry + '"'), '--host', '127.0.0.1', '--port', '5173', '--strictPort') -WorkingDirectory $uiRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logRoot 'frontend.stdout.log') -RedirectStandardError (Join-Path $logRoot 'frontend.stderr.log')
    Wait-LocalHttp 'http://127.0.0.1:5173' $frontendProcess
    Write-Host 'Agent-Mapper is ready at http://127.0.0.1:5173'
    Write-Host 'Backend: http://127.0.0.1:8000/api/health'
    Write-Host "Logs: $logRoot | Press Ctrl+C to stop both servers."
    while (-not $backendProcess.HasExited -and -not $frontendProcess.HasExited) {
        Start-Sleep -Milliseconds 500
    }
    throw "A server stopped unexpectedly. Check logs in $logRoot."
} finally {
    foreach ($process in @($frontendProcess, $backendProcess)) {
        if ($null -ne $process -and -not $process.HasExited) { Stop-Process -Id $process.Id -ErrorAction SilentlyContinue }
    }
}
