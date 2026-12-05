param([ValidateSet('control','qwen')][string]$Model='control',[ValidateSet(4096,16384,32768,65536,131072)][int]$Context=4096,[int]$Port=18080,[switch]$Diagnostic)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$exe=@(Get-ChildItem (Join-Path $root 'runtimes') -Recurse -File -Filter inferssd.exe)
if($exe.Count -ne 1){throw 'Expected one installed InferSSD runtime'}
$pkg=Split-Path -Parent (Split-Path -Parent $exe[0].FullName)
if(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue){throw 'Requested port is already in use'}
$free=(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB
if($Model -eq 'control'){$file='models\gemma-control\gemma-4-E4B_q4_0-it.gguf';$minRam=4}else{$file='models\qwen-flash-next\IQ3_XXS\Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf';$minRam=18;$second=$file.Replace('00001-of','00002-of');if(!(Test-Path $second)){throw 'Missing verified second shard'}}
if($Diagnostic){if($Model -ne 'qwen' -or $Context -ne 4096){throw 'Diagnostic is Qwen at 4K only'};$minRam=12};if($free -lt $minRam){throw "Insufficient available RAM: $free GiB; required preflight $minRam GiB"}
$memoryArgs=@(); if($Model -eq 'qwen'){$reserve=2048;if($Diagnostic){$reserve=3072};$budget=[math]::Floor($free*1024-$reserve);if($Diagnostic){$budget=[math]::Min($budget,10240)};$memoryArgs=@('--set',"host.budget_mib=$budget",'--set',"host.headroom_mib=$reserve",'--main-gpu','0','--set','vram.reserve_mib=512')}
if(!(Test-Path $file)){throw 'Model not downloaded and verified'}
if($Model -eq 'qwen'){& (Join-Path $PSScriptRoot 'Get-LabStatus.ps1') -RequireReady -Port $Port -Diagnostic:$Diagnostic}
$state=Join-Path $root 'config\runtime-state'
New-Item -ItemType Directory -Force -Path $state|Out-Null
$env:INFERSSD_HOME=Join-Path $state 'inferssd-home'
$env:LOCALAPPDATA=Join-Path $state 'local-appdata'
$env:INFERSSD_RESOURCES=Join-Path $pkg 'engine-resources.json'
$log=Join-Path $root ('logs\'+$Model+'-'+$Context+'-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.log')
Write-Output "Starting $Model on 127.0.0.1:$Port, context $Context; log $log"
$ErrorActionPreference='Continue'; & $exe[0].FullName serve -m (Join-Path $root $file) --resources $env:INFERSSD_RESOURCES --host 127.0.0.1 --port $Port --context $Context --prompt-cache-mib 64 @memoryArgs 2>&1 | ForEach-Object { $_.ToString() } | Tee-Object -FilePath $log
exit $LASTEXITCODE







