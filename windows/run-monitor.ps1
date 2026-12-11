param([switch] $Probe)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $env:LOCALAPPDATA 'MegaboxMonitor'
$config = Get-Content -Raw -LiteralPath (Join-Path $runtime 'config.json') | ConvertFrom-Json

$env:PYTHONUTF8 = '1'
$env:MEGABOX_BRANCH_NO = '0028'
$env:MEGABOX_LOOP_MINUTES = 'inf'
$env:MEGABOX_STATE_FILE = Join-Path $runtime 'megabox_state.json'
$env:MEGABOX_SEND_SUMMARY = '0'
$env:MEGABOX_DRY_RUN = if ($config.protectedToken) { '0' } else { '1' }
$env:MEGABOX_GITHUB_ISSUE = '0'
$env:NTFY_TOPIC = ''
$env:TELEGRAM_CHAT_ID = $config.chat
$env:TELEGRAM_BOT_TOKEN = if ($config.protectedToken) {
    Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1')
    $protected = ConvertTo-SecureString $config.protectedToken
    [Net.NetworkCredential]::new('', $protected).Password
}

Set-Location -LiteralPath $repo
try {
    if ($Probe) {
        @'
import monitor

info = monitor.tg("getWebhookInfo")
if info is None:
    raise SystemExit("Telegram could not validate the bot token.")
if info.get("url"):
    raise SystemExit("This bot already uses a Telegram webhook. Choose a bot dedicated to polling.")
if monitor.tg_send(monitor.TELEGRAM_CHAT_ID, "\u2705 Megabox monitor: Telegram delivery test") is None:
    raise SystemExit("Telegram delivery failed. Check the chat ID and open the chat with the bot first.")
'@ | & $config.python -
        exit $LASTEXITCODE
    }

    $logPath = Join-Path $runtime 'monitor.log'
    if (Test-Path -LiteralPath $logPath) {
        Move-Item -LiteralPath $logPath -Destination (Join-Path $runtime 'monitor.previous.log') -Force
    }
    $log = [IO.StreamWriter]::new($logPath, $false, [Text.UTF8Encoding]::new($false))
    $log.AutoFlush = $true
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    try {
        $ErrorActionPreference = 'Continue'
        & $config.python -u (Join-Path $repo 'monitor.py') 2>&1 | ForEach-Object { $log.WriteLine($_) }
        exit $LASTEXITCODE
    } finally {
        $log.Dispose()
    }
} finally {
    Remove-Item Env:TELEGRAM_BOT_TOKEN -ErrorAction SilentlyContinue
}
