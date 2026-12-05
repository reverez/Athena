param([int]$Port=18080,[int]$Seed=1729,[ValidateRange(1,6)][int]$Level=2,[ValidateRange(1,30)][int]$Cases=3,[int]$TimeoutSec=180)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$uri="http://127.0.0.1:$Port/v1"
$id=@((Invoke-RestMethod "$uri/models" -TimeoutSec 10).data)[0].id
$rng=[Random]::new($Seed)
$results=@()
for($i=0;$i -lt $Cases;$i++){
 $start=$rng.Next(1,20);$expected=$start;$steps=@()
 for($j=0;$j -lt ($Level*2);$j++){
  $n=$rng.Next(2,9);if($rng.Next(0,2) -eq 0){$steps+="add $n";$expected+=$n}else{$steps+="multiply by $n";$expected*=$n}
 }
 $prompt="Start at $start. Apply these operations in order: "+($steps -join '; ')+'. Return only the final integer.'
 $body=@{model=$id;messages=@(@{role='user';content=$prompt});temperature=0;max_tokens=1024;stream=$false}
 $timer=[Diagnostics.Stopwatch]::StartNew()
 try{
  $r=Invoke-RestMethod "$uri/chat/completions" -Method Post -ContentType 'application/json' -Body ($body|ConvertTo-Json -Depth 8 -Compress) -TimeoutSec $TimeoutSec
  $timer.Stop();$answer=[string]$r.choices[0].message.content
  $results+=@{case=$i;prompt=$prompt;expected=$expected;answer=$answer;passed=($answer.Trim() -eq [string]$expected);seconds=$timer.Elapsed.TotalSeconds;usage=$r.usage;timings=$r.timings;finish_reason=$r.choices[0].finish_reason}
 }catch{$timer.Stop();$results+=@{case=$i;prompt=$prompt;expected=$expected;passed=$false;seconds=$timer.Elapsed.TotalSeconds;error=$_.Exception.Message}}
}
$record=@{schema=1;timestamp=(Get-Date -Format o);model=$id;seed=$Seed;level=$Level;domain='compositional-arithmetic';cases=$Cases;passed=@($results|Where-Object {$_.passed}).Count;results=$results}
$path=Join-Path $root ('experiments\rief-arithmetic-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.json')
$record|ConvertTo-Json -Depth 15|Set-Content $path -Encoding UTF8
$record|ConvertTo-Json -Depth 15
