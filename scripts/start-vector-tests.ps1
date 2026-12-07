$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$logs = Join-Path $repoRoot '.local\vector-fields'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
foreach ($port in @(8011, 5181)) {
    $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.OwningProcess -gt 0 }
    if ($listener) {
        throw "Vector test port $port is occupied. Refusing to reuse any existing server."
    }
}
$env:DB_NAME = 'agent_parser_cr001_test'
$env:LOCAL_ONLY = 'true'
$env:MAPPER_BACKEND_URL = 'http://127.0.0.1:8011'
$env:PYTHONPATH = Join-Path $repoRoot 'backend'
$backendProcess = $null
$frontendProcess = $null
try {
    $backendProcess = Start-Process -FilePath (Join-Path $repoRoot 'backend\.venv\Scripts\python.exe') -ArgumentList @('-B','-m','uvicorn','tests.vector_browser:create_browser_app','--factory','--host','127.0.0.1','--port','8011') -WorkingDirectory (Join-Path $repoRoot 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs 'backend.stdout.log') -RedirectStandardError (Join-Path $logs 'backend.stderr.log')
    $ready = $false
    $deadline = (Get-Date).AddSeconds(40)
    while ((Get-Date) -lt $deadline) {
        if ($backendProcess.HasExited) { throw 'The isolated backend failed to start.' }
        try {
            $response = Invoke-WebRequest -Uri 'http://127.0.0.1:8011/api/health' -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200 -and $response.Headers['X-Mapper-Test-Database'] -eq 'agent_parser_cr001_test') { $ready = $true; break }
        } catch { }
        Start-Sleep -Milliseconds 250
    }
    if (-not $ready) { throw 'Timed out verifying the isolated database/backend identity.' }
    $frontendProcess = Start-Process -FilePath (Get-Command node.exe).Source -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5181','--strictPort') -WorkingDirectory (Join-Path $repoRoot 'ui') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs 'frontend.stdout.log') -RedirectStandardError (Join-Path $logs 'frontend.stderr.log')
    # Vite must use the UI's root/config even when this launcher runs from elsewhere.
    Set-Content -LiteralPath (Join-Path $logs 'server-pids.json') -Value (@{ backend=$backendProcess.Id; frontend=$frontendProcess.Id } | ConvertTo-Json)
    while (-not $backendProcess.HasExited -and -not $frontendProcess.HasExited) { Start-Sleep -Milliseconds 500 }
    throw 'A Vector test server stopped. Inspect .local/vector-fields logs.'
} finally {
    foreach ($child in @($frontendProcess,$backendProcess)) {
        if ($null -ne $child -and -not $child.HasExited) { Stop-Process -Id $child.Id -ErrorAction SilentlyContinue }
    }
}
