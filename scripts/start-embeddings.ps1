param([switch]$PullModel, [switch]$PullReasoningModel)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $repoRoot '.tooling\ollama\ollama.exe'
if (-not (Test-Path -LiteralPath $runtime)) {
    $runtime = (Get-Command ollama.exe -ErrorAction Stop).Source
}
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = Join-Path $repoRoot '.local\ollama-models'
$env:OLLAMA_NO_CLOUD = '1'
New-Item -ItemType Directory -Force -Path (Join-Path $repoRoot '.local') | Out-Null
if (-not (Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $runtime -ArgumentList 'serve' -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $repoRoot '.local\ollama.stdout.log') -RedirectStandardError (Join-Path $repoRoot '.local\ollama.stderr.log') | Out-Null
    Start-Sleep -Seconds 2
}
if ($PullModel) {
    & $runtime pull qwen3-embedding:0.6b
    if ($LASTEXITCODE -ne 0) { throw 'Model pull failed. Check the local Ollama logs.' }
}
if ($PullReasoningModel) {
    & $runtime pull qwen3:8b
    if ($LASTEXITCODE -ne 0) { throw 'Qwen3-8B pull failed. Check the local Ollama logs.' }
}
Write-Host 'Local Ollama: http://127.0.0.1:11434 (models stay in .local/ollama-models).'
