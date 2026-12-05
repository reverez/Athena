param([ValidateRange(1,7200)][int]$Seconds=60,[ValidateRange(1,60)][int]$Interval=5)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$path=Join-Path $root ('logs\resources-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.jsonl')
$until=(Get-Date).AddSeconds($Seconds)
while((Get-Date) -lt $until){
 $os=Get-CimInstance Win32_OperatingSystem
 $page=Get-CimInstance Win32_PageFileUsage
 $gpu=& nvidia-smi --query-gpu=memory.used,memory.free,temperature.gpu,power.draw,utilization.gpu --format=csv,noheader,nounits
 $r=@{timestamp=(Get-Date -Format o);availableRamGiB=[math]::Round($os.FreePhysicalMemory/1MB,3);pagefileUsedMiB=($page|Measure-Object CurrentUsage -Sum).Sum;gpuCsv=[string]$gpu;diskFreeGiB=[math]::Round((Get-PSDrive C).Free/1GB,2)}
 $r|ConvertTo-Json -Compress|Add-Content $path -Encoding UTF8
 Start-Sleep -Seconds $Interval
}
'Telemetry saved: '+$path
