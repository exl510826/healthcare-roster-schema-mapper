$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $repoRoot '.local\launcher.pid'
if (-not (Test-Path -LiteralPath $pidFile)) { Write-Host 'No managed launcher PID is recorded.'; return }
$launcherId = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
$processes = @(Get-CimInstance Win32_Process)
$launcher = $processes | Where-Object ProcessId -eq $launcherId
if (-not $launcher) { Write-Host 'The recorded launcher is already stopped.'; return }
if ($launcher.CommandLine -notlike '*start-local.ps1*' -or $launcher.CommandLine -notlike "*$repoRoot*") {
    throw 'Recorded PID does not belong to this workspace launcher; refusing to stop it.'
}
$owned = @($launcherId)
do {
    $children = @($processes | Where-Object { $_.ParentProcessId -in $owned -and $_.ProcessId -notin $owned } | Select-Object -ExpandProperty ProcessId)
    $owned += $children
} while ($children.Count -gt 0)
[array]::Reverse($owned)
foreach ($ownedId in $owned) { Stop-Process -Id $ownedId -ErrorAction SilentlyContinue }
Write-Host 'Stopped this workspace launcher and its app processes.'
