param([ValidateRange(1,15)][int]$Minutes=10)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$deadline=(Get-Date).AddMinutes(6)
while(!(Test-Path config\qwen-verification.json)){
 if((Get-Date) -ge $deadline){throw 'Verification receipt not available within bounded wait'}
 Start-Sleep -Seconds 3
}
& .\scripts\Get-LabStatus.ps1 -Diagnostic -RequireReady
if((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB -lt 13){throw "Cache trial requires 13 GiB free"}
$stamp=Get-Date -Format yyyyMMdd-HHmmss
$out=Join-Path $root "logs\qwen-cachetrial-$stamp.stdout.log"
$err=Join-Path $root "logs\qwen-cachetrial-$stamp.stderr.log"
$telemetry=Join-Path $root "logs\qwen-cachetrial-$stamp.resources.jsonl"
$launcher=Join-Path $root 'scripts\Start-QwenCacheTrial.ps1'
$args="-NoProfile -File ""$launcher"" -Model qwen -Context 4096 -Diagnostic"
$p=Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $args -WorkingDirectory $root -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
Write-Output "Diagnostic launcher PID $($p.Id); stdout $out"
$deadline=(Get-Date).AddMinutes($Minutes)
$low=0
try{
 while(!$p.HasExited -and (Get-Date) -lt $deadline){
  $mem=Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
  $available=$mem.AvailableBytes/1GB
  $gpu=(& nvidia-smi --query-gpu=memory.used,memory.free,temperature.gpu --format=csv,noheader,nounits|Out-String).Trim()
  $r=@{timestamp=(Get-Date -Format o);availableGiB=[math]::Round($available,3);pagesOutputPerSec=$mem.PagesOutputPersec;gpu=$gpu}
  $line=($r|ConvertTo-Json -Compress)+[Environment]::NewLine; $written=$false; for($attempt=0;$attempt -lt 5;$attempt++){try{[IO.File]::AppendAllText($telemetry,$line);$written=$true;break}catch [IO.IOException]{Start-Sleep -Milliseconds 150}}; if(!$written){Write-Warning "Telemetry write skipped; memory safety monitoring continues"}
  if($available -lt 2){$low++}else{$low=0}
  if($low -ge 3){throw 'Safety stop: available physical RAM below 2 GiB for three samples'}
  Start-Sleep -Seconds 3
  $p.Refresh()
 }
 if($p.HasExited){Write-Output "Launcher exited $($p.ExitCode)"}else{Write-Output 'Diagnostic time limit reached'}
}finally{
 $p.Refresh()
 if(!$p.HasExited){& taskkill.exe /PID $p.Id /T /F | Out-String | Write-Output}
}


