param([Parameter(Mandatory=$true)][ValidateSet('control','qwen')][string]$Model)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
if($Model -eq 'control'){$meta='model-gemma-4-E4B-it-qat-q4_0-gguf.json';$folder='gemma-control'}else{$meta='model-Qwen3.8-Flash-Next-GSQ-RCO-GGUF.json';$folder='qwen-flash-next'}
$m=Get-Content (Join-Path $root ('config\'+$meta)) -Raw|ConvertFrom-Json
$files=@($m.files|Where-Object {$_.rfilename -notmatch 'mmproj'})
foreach($f in $files){
 if(!$f.lfs.sha256 -or !$f.size){throw 'Missing upstream size or digest'}
 $target=Join-Path (Join-Path $root ('models\'+$folder)) ($f.rfilename.Replace('/','\'))
 New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target)|Out-Null
 if(Test-Path -LiteralPath $target){if((Get-Item $target).Length -eq $f.size -and (Get-FileHash $target -Algorithm SHA256).Hash.ToLower() -eq $f.lfs.sha256){Write-Output "Verified existing $target";continue};throw "Existing invalid file: $target"}
 $part=$target+'.partial'
 $have=0;if(Test-Path $part){$have=(Get-Item $part).Length}
 if($have -gt $f.size){throw 'Partial file larger than expected'}
 if((Get-PSDrive C).Free -lt ($f.size-$have+30GB)){throw 'Disk headroom below 30 GiB'}
 if($have -lt $f.size){
  $url='https://huggingface.co/'+$m.repo+'/resolve/'+$m.revision+'/'+$f.rfilename
  Write-Output ('Downloading '+$f.rfilename+' ('+$f.size+' bytes), existing '+$have)
  $chunkSize=256MB
  while($have -lt $f.size){
   $last=[Math]::Min([long]$f.size-1,[long]$have+$chunkSize-1)
   $chunk=$part+'.chunk'
   $hdr=$part+'.headers'
   & curl.exe --fail --location --retry 2 --connect-timeout 20 --max-time 120 --speed-limit 16384 --speed-time 20 --silent --show-error --range "$have-$last" --dump-header $hdr --output $chunk $url
   if($LASTEXITCODE -ne 0){throw "Chunk download failed: $LASTEXITCODE"}
   $cr=@(Get-Content $hdr|Where-Object {$_ -match '^content-range:'})
   $expected="bytes $have-$last/$($f.size)"
   if(!$cr.Count -or ($cr[-1] -replace '^content-range:\s*','').Trim() -ne $expected){throw 'Unexpected response range'}
   if((Get-Item $chunk).Length -ne ($last-$have+1)){throw 'Chunk length mismatch'}
   $out=[IO.File]::Open($part,[IO.FileMode]::Append,[IO.FileAccess]::Write,[IO.FileShare]::Read)
   try{$inputFile=[IO.File]::OpenRead($chunk);try{$inputFile.CopyTo($out);$out.Flush()}finally{$inputFile.Dispose()}}finally{$out.Dispose()}
   Remove-Item -LiteralPath $chunk,$hdr
   $have=(Get-Item $part).Length
   Write-Output ('Progress: '+[math]::Round(100*$have/$f.size,1)+'% ('+$have+' bytes)')
  }
 }
 if((Get-Item $part).Length -ne $f.size){throw 'File size mismatch'}
 if((Get-FileHash $part -Algorithm SHA256).Hash.ToLower() -ne $f.lfs.sha256){throw 'SHA-256 mismatch'}
 Move-Item -LiteralPath $part -Destination $target
 Write-Output ('Verified '+$target)
}



