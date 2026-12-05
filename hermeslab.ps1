# Hermes-Lab entry point: .\hermeslab.ps1 status | start | ask | chat | agent | task ... | stop
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root 'runtimes\strata-0.2.24\control\python\python.exe'
if (-not (Test-Path $python)) { Write-Error "Bundled Python not found at $python"; exit 1 }
Push-Location -LiteralPath $root
try { & $python -B -m hermeslab @args; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
