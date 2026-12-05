param([int]$Port=18080,[int]$TimeoutSec=120)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$uri="http://127.0.0.1:$Port/v1"
$models=Invoke-RestMethod -Uri "$uri/models" -TimeoutSec 10
$id=@($models.data)[0].id
if(!$id){throw 'Endpoint did not return a model id'}
$cases=@(
 @{name='arithmetic'; prompt='What is 37 + 58? Reply with just the integer.'; expected='95'},
 @{name='structured-json'; prompt='Output only valid JSON with exactly one key answer and its integer value equal to 12 times 7. No markdown.';expected=84}
)
$results=@()
foreach($c in $cases){
 $body=@{model=$id;messages=@(@{role='user';content=$c.prompt});temperature=0;max_tokens=128;stream=$false}
 $timer=[Diagnostics.Stopwatch]::StartNew()
 try{
  $r=Invoke-RestMethod -Uri "$uri/chat/completions" -Method Post -ContentType 'application/json' -Body ($body|ConvertTo-Json -Depth 10 -Compress) -TimeoutSec $TimeoutSec
  $timer.Stop()
  $answer=[string]$r.choices[0].message.content
  $pass=$false
  if($c.name -eq 'arithmetic'){$pass=$answer.Trim() -eq $c.expected}else{try{$j=$answer|ConvertFrom-Json;$pass=($j.answer -eq $c.expected -and @($j.PSObject.Properties).Count -eq 1)}catch{}}
  $results+=@{case=$c.name;passed=$pass;seconds=$timer.Elapsed.TotalSeconds;answer=$answer;usage=$r.usage;finish_reason=$r.choices[0].finish_reason}
 }catch{$timer.Stop();$results+=@{case=$c.name;passed=$false;seconds=$timer.Elapsed.TotalSeconds;error=$_.Exception.Message}}
}
$tool=@{type='function';function=@{name='multiply';description='Multiply two integers';parameters=@{type='object';properties=@{a=@{type='integer'};b=@{type='integer'}};required=@('a','b')}}}
$body=@{model=$id;messages=@(@{role='user';content='Call multiply with a=6 and b=7. Use the tool rather than computing the answer yourself.'});tools=@($tool);tool_choice='auto';temperature=0;max_tokens=256;stream=$false}
$timer=[Diagnostics.Stopwatch]::StartNew()
try{$r=Invoke-RestMethod -Uri "$uri/chat/completions" -Method Post -ContentType 'application/json' -Body ($body|ConvertTo-Json -Depth 15 -Compress) -TimeoutSec $TimeoutSec;$timer.Stop();$call=@($r.choices[0].message.tool_calls)[0];$argsParsed=$null;try{$argsParsed=$call.function.arguments|ConvertFrom-Json}catch{};$pass=($call.function.name -eq 'multiply' -and $argsParsed.a -eq 6 -and $argsParsed.b -eq 7);$results+=@{case='tool-call';passed=$pass;seconds=$timer.Elapsed.TotalSeconds;tool_calls=$r.choices[0].message.tool_calls;usage=$r.usage;finish_reason=$r.choices[0].finish_reason}}catch{$timer.Stop();$results+=@{case='tool-call';passed=$false;seconds=$timer.Elapsed.TotalSeconds;error=$_.Exception.Message}}
$record=@{timestamp=(Get-Date -Format o);model=$id;endpoint=$uri;results=$results}
$path=Join-Path $root ('experiments\api-smoke-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.json')
$record|ConvertTo-Json -Depth 15|Set-Content $path -Encoding UTF8
$record|ConvertTo-Json -Depth 15
