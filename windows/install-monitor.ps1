param(
    [switch] $MonitorOnly,
    [string] $PythonPath = (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe')
)

$ErrorActionPreference = 'Stop'
$taskName = 'Megabox Monitor'
$runtime = Join-Path $env:LOCALAPPDATA 'MegaboxMonitor'
$launcher = Join-Path $PSScriptRoot 'run-monitor.ps1'
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1')

function Show-TelegramSetupDialog {
    param([string] $Code)

    Add-Type -AssemblyName System.Windows.Forms
    $form = [Windows.Forms.Form]::new()
    $form.Text = 'Megabox - Telegram setup'
    $form.StartPosition = 'CenterScreen'
    $form.ClientSize = [Drawing.Size]::new(470, 185)
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    $form.TopMost = $true

    $label = [Windows.Forms.Label]::new()
    $label.SetBounds(18, 16, 430, 35)
    $field = [Windows.Forms.TextBox]::new()
    $field.SetBounds(18, 56, 430, 24)
    if ($Code) {
        $label.Text = 'Copy this code, send it to your MovieBot chat in Telegram, then click Verify.'
        $field.Text = $Code
        $field.ReadOnly = $true
        $form.Add_Shown({ $field.SelectAll() }.GetNewClosure())
    } else {
        $label.Text = 'Paste the MovieBot token from BotFather. The token is hidden.'
        $field.UseSystemPasswordChar = $true
        $chatLabel = [Windows.Forms.Label]::new()
        $chatLabel.Text = 'Numeric chat ID (optional, leave blank to use a confirmation code)'
        $chatLabel.SetBounds(18, 86, 430, 20)
        $chatBox = [Windows.Forms.TextBox]::new()
        $chatBox.SetBounds(18, 109, 430, 24)
        $form.Controls.AddRange(@($chatLabel, $chatBox))
    }
    $button = [Windows.Forms.Button]::new()
    $button.Text = if ($Code) { 'Verify' } else { 'Continue' }
    $button.SetBounds(350, 144, 98, 29)
    $button.DialogResult = 'OK'
    $form.AcceptButton = $button
    $form.Controls.AddRange(@($label, $field, $button))
    $form.ActiveControl = $field
    try {
        if (-not $Code) {
            $form.Add_FormClosing({
                param($sender, $eventArgs)
                if ($sender.DialogResult -ne [Windows.Forms.DialogResult]::OK) { return }
                if ($field.Text.Trim() -notmatch '^\d+:[A-Za-z0-9_-]+$') {
                    $label.Text = 'Paste the full token from BotFather, including the digits and colon.'
                    $eventArgs.Cancel = $true
                } elseif ($chatBox.Text.Trim() -and $chatBox.Text.Trim() -notmatch '^-?[1-9][0-9]*$') {
                    $label.Text = 'Leave chat ID blank or enter a numeric ID.'
                    $eventArgs.Cancel = $true
                }
            }.GetNewClosure())
        }
        if ($form.ShowDialog() -ne [Windows.Forms.DialogResult]::OK) { throw 'Telegram setup canceled.' }
        if (-not $Code) {
            $plainToken = ([string] $field.Text).Trim()
            $secureToken = ConvertTo-SecureString -String $plainToken -AsPlainText -Force
            @{ Chat = ([string] $chatBox.Text).Trim(); Token = $secureToken }
        }
    } finally {
        $field.Clear()
        $form.Dispose()
    }
}

$PythonPath = (Get-Command $PythonPath -CommandType Application).Source
& $PythonPath -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.9 or newer is required.' }

New-Item -ItemType Directory -Path $runtime -Force | Out-Null
$configPath = Join-Path $runtime 'config.json'
$statusPath = Join-Path $runtime 'telegram-setup-status.txt'
trap {
    if (-not $MonitorOnly) {
        $message = $_.Exception.Message
        Add-Type -AssemblyName System.Windows.Forms
        $status = Get-Content -Raw -LiteralPath $statusPath -ErrorAction SilentlyContinue
        if ($message -eq 'Telegram setup canceled.') {
            Set-Content -LiteralPath $statusPath $message
        } else {
            Add-Content -LiteralPath $statusPath "Setup stopped at script line $($_.InvocationInfo.ScriptLineNumber) ($($_.Exception.GetType().Name))."
            [void][Windows.Forms.MessageBox]::Show("Setup did not finish.`n$status", 'Megabox - Telegram setup')
        }
    }
    break
}
if ($MonitorOnly) {
    if (Test-Path -LiteralPath $configPath) { throw 'Use the existing configuration or run the interactive setup.' }
    @{ python = $PythonPath } | ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding UTF8
} else {
    Set-Content -LiteralPath $statusPath 'Waiting for chat selection and bot token.'
    $credentials = Show-TelegramSetupDialog
    $chat = $credentials.Chat
    if ($chat -and $chat -notmatch '^-?[1-9][0-9]*$') { throw 'Enter a numeric Telegram chat ID.' }
    $token = $credentials.Token

    if (-not $chat) {
        $code = 'megabox-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
        Set-Content -LiteralPath $statusPath 'Waiting for the confirmation code in Telegram.'
        Show-TelegramSetupDialog -Code $code
        Set-Content -LiteralPath $statusPath 'Checking Telegram for the confirmation code.'
        $env:MEGABOX_SETUP_CODE = $code
        $env:MEGABOX_SETUP_STATUS = $statusPath
        $env:TELEGRAM_BOT_TOKEN = [Net.NetworkCredential]::new('', $token).Password
        Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
        try {
            $chat = @'
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

status = Path(os.environ["MEGABOX_SETUP_STATUS"])

def fail(reason):
    status.write_text(reason, encoding="ascii")
    raise SystemExit(reason)

token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
try:
    request = Request(f"https://api.telegram.org/bot{token}/getUpdates", data=b"timeout=2")
    with urlopen(request, timeout=12) as response:
        updates = json.load(response)["result"]
except HTTPError as error:
    fail(f"Telegram chat lookup returned HTTP {error.code}.")
except (URLError, ValueError, KeyError, OSError):
    fail("Telegram chat lookup could not reach the Bot API.")
code = os.environ["MEGABOX_SETUP_CODE"]
chats = set()
for update in updates or []:
    message = update.get("message", {})
    if message.get("text", "").strip() == code:
        chats.add(message["chat"]["id"])
if len(chats) != 1:
    fail("Could not find the code in the bot's pending Telegram messages.")
print(chats.pop())
'@ | & $PythonPath -
            if ($LASTEXITCODE -ne 0) { throw 'Telegram chat lookup failed.' }
        } finally {
            Pop-Location
            Remove-Item Env:TELEGRAM_BOT_TOKEN,Env:MEGABOX_SETUP_CODE,Env:MEGABOX_SETUP_STATUS -ErrorAction SilentlyContinue
        }
    }

    $previous = if (Test-Path -LiteralPath $configPath) { Get-Content -Raw -LiteralPath $configPath }
    @{ chat = $chat; protectedToken = (ConvertFrom-SecureString $token); python = $PythonPath } |
        ConvertTo-Json | Set-Content -LiteralPath $configPath -Encoding UTF8

    Set-Content -LiteralPath $statusPath 'Chat selected. Testing Telegram delivery.'
    & $powershell -NoProfile -ExecutionPolicy Bypass -File $launcher -Probe
    if ($LASTEXITCODE -ne 0) {
        if ($null -ne $previous) { Set-Content -LiteralPath $configPath -Encoding UTF8 -Value $previous }
        else { Remove-Item -LiteralPath $configPath }
        Set-Content -LiteralPath $statusPath 'Telegram did not confirm delivery of the test message.'
        throw 'Telegram verification failed. The scheduled task was left as it was.'
    }
    Set-Content -LiteralPath $statusPath 'Telegram accepted the test message. Starting the monitor.'
}

$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
Import-Module (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\Modules\ScheduledTasks\ScheduledTasks.psd1')
$action = New-ScheduledTaskAction -Execute $powershell `
    -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "{0}"' -f $launcher)
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)

$current = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($current -and $current.State -eq 'Running') { Stop-ScheduledTask -InputObject $current }
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description 'Monitors Megabox and sends Telegram alerts.' -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
if (-not $MonitorOnly) {
    Set-Content -LiteralPath $statusPath 'Telegram accepted the test message and the monitor was started.'
    [void][Windows.Forms.MessageBox]::Show('The test message was sent and the monitor has started.', 'Megabox - Telegram setup')
}
Write-Host "Started $taskName. Log: $(Join-Path $runtime 'monitor.log')"
