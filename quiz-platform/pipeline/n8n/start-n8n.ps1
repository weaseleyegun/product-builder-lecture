# n8n 을 이 PC 안(127.0.0.1:5678)에서만 띄운다. 비밀값은 .dev.vars 에서 환경변수로만 넘기고 출력하지 않는다.
#   powershell -ExecutionPolicy Bypass -File pipeline\n8n\start-n8n.ps1
$ErrorActionPreference = 'Stop'
$repo = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$vars = Join-Path $repo '.dev.vars'
foreach ($line in Get-Content -Encoding UTF8 $vars) {
    if ($line -match '^\s*(PIPELINE_TOKEN|DISCORD_WEBHOOK_URL)\s*=\s*(.+?)\s*$') {
        Set-Item -Path ("env:" + $Matches[1]) -Value ($Matches[2].Trim('"').Trim("'"))
    }
}
$env:N8N_HOST = '127.0.0.1'
$env:N8N_LISTEN_ADDRESS = '127.0.0.1'
$env:N8N_PORT = '5678'
$env:N8N_PROTOCOL = 'http'
$env:N8N_SECURE_COOKIE = 'false'              # http://127.0.0.1 로만 접속하므로
$env:N8N_DIAGNOSTICS_ENABLED = 'false'        # 텔레메트리 끔
$env:N8N_PERSONALIZATION_ENABLED = 'false'
$env:N8N_VERSION_NOTIFICATIONS_ENABLED = 'false'
$env:N8N_BLOCK_ENV_ACCESS_IN_NODE = 'false'   # 워크플로가 $env.PIPELINE_TOKEN / DISCORD_WEBHOOK_URL 을 읽는다(워크플로 JSON 에 비밀값을 넣지 않기 위해)
$env:GENERIC_TIMEZONE = 'Asia/Seoul'
$env:TZ = 'Asia/Seoul'
& n8n start
