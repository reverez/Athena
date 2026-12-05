param([switch]$Verify,[switch]$RequireReady,[int]$Port=18080,[switch]$Diagnostic)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$meta=Get-Content (Join-Path $root 'config\model-Qwen3.8-Flash-Next-GSQ-RCO-GGUF.json') -Raw|ConvertFrom-Json
$base=Join-Path $root 'models\qwen-flash-next'
$receiptPath=Join-Path $root 'config\qwen-verification.json'
$receipt=$null
if(Test-Path $receiptPath){$receipt=Get-Content $receiptPath -Raw|ConvertFrom-Json}
$files=@();$received=0L;$total=0L
foreach($f in $meta.files){
 $path=Join-Path $base ($f.rfilename.Replace('/','\'))
 $final=Test-Path -LiteralPath $path -PathType Leaf
 $item=$null
 if($final){$item=Get-Item -LiteralPath $path}
 $bytes=0L
 if($final){$bytes=$item.Length}elseif(Test-Path -LiteralPath ($path+'.partial')){$bytes=(Get-Item -LiteralPath ($path+'.partial')).Length}
 $total+=[long]$f.size;$received+=[math]::Min([long]$bytes,[long]$f.size)
 $match=$false
 if($final -and $bytes -eq $f.size){
  if($Verify){
   $actual=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
   if($actual -ne $f.lfs.sha256){throw "SHA-256 mismatch: $($f.rfilename)"}
   $match=$true
  }elseif($receipt -and $receipt.revision -eq $meta.revision){
   $prev=@($receipt.files|Where-Object {$_.file -eq $f.rfilename})
   $match=($prev.Count -eq 1 -and $prev[0].sha256 -eq $f.lfs.sha256 -and $prev[0].bytes -eq $bytes -and $prev[0].lastWriteUtc -eq $item.LastWriteTimeUtc.ToString('o') -and $prev[0].verified)
  }
 }
 $stamp=$null;if($item){$stamp=$item.LastWriteTimeUtc.ToString('o')}
 $files+=@{file=$f.rfilename;bytes=$bytes;expectedBytes=[long]$f.size;sha256=$f.lfs.sha256;lastWriteUtc=$stamp;verified=$match}
}
$allVerified=(@($files|Where-Object {-not $_.verified}).Count -eq 0)
if($Verify -and $allVerified){@{revision=$meta.revision;repo=$meta.repo;timestamp=(Get-Date -Format o);files=$files}|ConvertTo-Json -Depth 8|Set-Content $receiptPath -Encoding UTF8}
$free=[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,2)
$listener=@(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
$min=18;if($Diagnostic){$min=12};$state=[ordered]@{timestamp=(Get-Date -Format o);receivedGB=[math]::Round($received/1e9,3);totalGB=[math]::Round($total/1e9,3);percent=[math]::Round(100*$received/$total,2);allVerified=$allVerified;availableRamGiB=$free;minimumRamGiB=$min;diskFreeGiB=[math]::Round((Get-PSDrive C).Free/1GB,2);portFree=($listener.Count -eq 0);ready=($allVerified -and $free -ge $min -and $listener.Count -eq 0);files=$files}
$state|ConvertTo-Json -Depth 8
if($RequireReady -and -not $state.ready){throw 'Qwen readiness gate not satisfied: inspect status above'}


