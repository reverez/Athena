param([ValidateRange(1,15)][int]$Minutes=10)

Write-Error -ErrorAction Continue 'The historical InferSSD Qwen diagnostic is retired. For supervised Qwen via Strata, use .\hermeslab.ps1 start --model qwen --context 4096 and .\hermeslab.ps1 status from the canonical checkout.'
exit 2
