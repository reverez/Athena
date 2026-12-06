param(
    [ValidateSet('control','qwen')][string]$Model='control',
    [ValidateSet(4096,16384,32768,65536,131072)][int]$Context=4096,
    [ValidateRange(1,65535)][int]$Port=18080,
    [switch]$Diagnostic
)
$ErrorActionPreference = 'Stop'
if ($Model -ne 'control' -or $Diagnostic) {
    Write-Error -ErrorAction Continue 'The historical InferSSD Qwen and diagnostic settings are retired. For supervised Qwen via Strata, use .\hermeslab.ps1 start --model qwen --context 4096 from the canonical checkout.'
    exit 2
}
if ($Context -notin @(4096,65536)) {
    Write-Error -ErrorAction Continue 'Supervised Gemma is verified at contexts 4096 and 65536. Pass one of those values with -Context.'
    exit 2
}

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'runtimes\strata-0.2.24\control\python\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Error -ErrorAction Continue "Bundled Python was not found at $python. Run from the canonical checkout with its installed runtime."
    exit 2
}
Write-Output "Starting supervised Gemma in the foreground at 127.0.0.1:$Port. Use Ctrl+C or .\hermeslab.ps1 stop to stop it."
Push-Location -LiteralPath $root
try {
    & $python -B -m hermeslab.daemon --model gemma-e4b --context $Context --port $Port
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
