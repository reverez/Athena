param([int]$Port=18080,[int]$Seed=4201,[ValidateRange(16,3000)][int]$Records=1024,[int]$TimeoutSec=180,[switch]$ExactAnswer)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$uri="http://127.0.0.1:$Port/v1"
$id=@((Invoke-RestMethod "$uri/models" -TimeoutSec 10).data)[0].id
$rng=[Random]::new($Seed)
$needle=$rng.Next(1,$Records+1)
$builder=[Text.StringBuilder]::new()
$expected=''
for($i=1;$i -le $Records;$i++){
 $code='R'+$rng.Next(10000000,99999999)
 if($i -eq $needle){$expected=$code}
 [void]$builder.AppendLine(('Record {0:D5} | reference {1} | status {2}' -f $i,$code,@('open','closed','pending')[$rng.Next(0,3)]))
}
$prompt="Read the following generated records. Return only the reference value for record $($needle.ToString('D5'))."+[Environment]::NewLine+$builder.ToString()+"Return the exact reference value for record $($needle.ToString('D5'))."
$body=@{model=$id;messages=@(@{role='user';content=$prompt});temperature=0;max_tokens=256;stream=$false}
if($ExactAnswer){
 $body.max_tokens=32
 $body.chat_template_kwargs=@{enable_thinking=$false}
}
$timer=[Diagnostics.Stopwatch]::StartNew()
$r=Invoke-RestMethod "$uri/chat/completions" -Method Post -ContentType 'application/json' -Body ($body|ConvertTo-Json -Depth 8 -Compress) -TimeoutSec $TimeoutSec
$timer.Stop()
$answer=[string]$r.choices[0].message.content
$record=@{schema=1;timestamp=(Get-Date -Format o);model=$id;seed=$Seed;domain='long-context-retrieval';records=$Records;needleIndex=$needle;expected=$expected;answer=$answer;passed=($answer.Trim() -eq $expected);seconds=$timer.Elapsed.TotalSeconds;usage=$r.usage;timings=$r.timings;finish_reason=$r.choices[0].finish_reason}
$path=Join-Path $root ('experiments\rief-retrieval-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.json')
$record|ConvertTo-Json -Depth 12|Set-Content $path -Encoding UTF8
$record|ConvertTo-Json -Depth 12
if($ExactAnswer -and !$record.passed){exit 1}
