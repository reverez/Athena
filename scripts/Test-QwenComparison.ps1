param([string]$Label='cachetrial-repeat',[int]$Port=18080)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
if($Label -notmatch '^[a-zA-Z0-9-]+$'){throw 'Invalid label'}
$uri="http://127.0.0.1:$Port/v1"
$deadline=(Get-Date).AddSeconds(90)
$models=$null
do{try{$models=Invoke-RestMethod "$uri/models" -TimeoutSec 3 -ErrorAction Stop;break}catch{Start-Sleep -Seconds 3}}while((Get-Date) -lt $deadline)
if(!$models){throw 'No API readiness'}
$id=@($models.data)[0].id
$cases=@(@{prompt='What is 37 + 58? Reply only with the integer, no reasoning.';expected='95'},@{prompt='What is 37 + 58? Reply only with the integer, no reasoning.';expected='95'},@{prompt='Count from one to twenty in decimal integers separated by spaces. Output only the sequence.';expected=((1..20)-join ' ')})
$results=@()
foreach($c in $cases){
 $r=$null;$t=[Diagnostics.Stopwatch]::StartNew()
 $body=@{model=$id;messages=@(@{role='user';content=$c.prompt});temperature=0;max_tokens=64;stream=$false;chat_template_kwargs=@{enable_thinking=$false}}
 try{
 $r=Invoke-RestMethod "$uri/chat/completions" -Method Post -ContentType 'application/json' -Body ($body|ConvertTo-Json -Depth 9 -Compress) -TimeoutSec 180 -ErrorAction Stop
 $t.Stop();$a=[string]$r.choices[0].message.content
 $rec=@{prompt=$c.prompt;answer=$a;passed=($a.Trim() -eq $c.expected);seconds=$t.Elapsed.TotalSeconds;usage=$r.usage;timings=$r.timings;finish_reason=$r.choices[0].finish_reason}
 }catch{$t.Stop();$rec=@{prompt=$c.prompt;passed=$false;seconds=$t.Elapsed.TotalSeconds;error=$_.Exception.Message}}
 $results+=$rec;$rec|ConvertTo-Json -Depth 12
 @{model=$id;timestamp=(Get-Date -Format o);label=$Label;results=$results}|ConvertTo-Json -Depth 15|Set-Content "experiments\qwen-$Label.json" -Encoding UTF8
 if($rec.error){break}
}
