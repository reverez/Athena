param([string]$Prompt='What is 37 + 58? Reply with just the integer.',[int]$Port=18080,[int]$Context=65536)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$uri="http://127.0.0.1:$Port/v1"
$id=@((Invoke-RestMethod "$uri/models" -TimeoutSec 5).data)[0].id
if(!$id){throw 'Local model not found'}
$homePath=Join-Path $root 'config\hermes-home'
New-Item -ItemType Directory -Force -Path $homePath|Out-Null
$env:HERMES_HOME=$homePath
$env:HERMES_DISABLE_LAZY_INSTALLS='1'
$env:HERMES_GIT_BASH_PATH='C:\Program Files\Git\bin\bash.exe'
# Process-only credential and routing isolation; no changes to the user's environment.
Get-ChildItem Env: | Where-Object {$_.Name -match '(?i)(API_KEY|ACCESS_TOKEN|AUTH_TOKEN|BASE_URL|HERMES_INFERENCE|OPENROUTER|NOUS_PORTAL)'} | ForEach-Object {Remove-Item ("Env:"+$_.Name) -ErrorAction SilentlyContinue}
$env:OPENAI_API_KEY='local-only'
$env:OPENAI_BASE_URL=$uri
$env:HTTP_PROXY='http://127.0.0.1:1'
$env:HTTPS_PROXY='http://127.0.0.1:1'
$env:ALL_PROXY='http://127.0.0.1:1'
$env:NO_PROXY='127.0.0.1,localhost'
$cfg=@{model=@{default=$id;provider='custom';base_url=$uri;context_length=$Context;api_mode='chat_completions'};fallback_providers=@();providers=@{};agent=@{disabled_toolsets=@('web','browser','vision','image_gen','tts','delegation','mcp','cronjob','messaging')};auxiliary=@{title_generation=@{enabled=$false}}}
$cfg|ConvertTo-Json -Depth 8|Set-Content (Join-Path $homePath 'config.yaml') -Encoding UTF8
$log=Join-Path $root ('experiments\hermes-smoke-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.log')
$ErrorActionPreference='Continue'
& hermes chat --oneshot -q $Prompt --provider custom --base-url $uri --api-key local-only -m $id -t terminal -Q 2>&1 | ForEach-Object {$_.ToString()}|Tee-Object -FilePath $log
$code=$LASTEXITCODE
Write-Output "Hermes exit: $code; record: $log"
exit $code




