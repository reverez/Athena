param(
    [ValidateSet('control','qwen')][string]$Model='control',
    [ValidateSet(4096,16384,32768,65536,131072)][int]$Context=4096,
    [ValidateRange(1,65535)][int]$Port=18080,
    [switch]$Diagnostic
)
Write-Error -ErrorAction Continue 'The historical InferSSD cache trial is retired. For supervised Qwen via Strata, use .\hermeslab.ps1 start --model qwen --context 4096. For Gemma, use .\scripts\Start-LabServer.ps1 -Model control from the canonical checkout.'
exit 2
