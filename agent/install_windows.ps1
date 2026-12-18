<#
.SYNOPSIS
  Installs the PakComply agent on Windows (BUILD_SPEC 8.9).
.DESCRIPTION
  Shows the privacy statement, copies pakcomply-agent.exe to Program Files,
  enrols the computer with a code from your IT admin, restricts the token
  folder to SYSTEM and Administrators, and creates a scheduled task that
  reports every 6 hours. Run from an elevated PowerShell next to the exe and
  agent_privacy.md.
.EXAMPLE
  .\install_windows.ps1 -Server https://pakcomply.example.pk -Code ABCD-EFGH-JKLM
.EXAMPLE
  .\install_windows.ps1 -Uninstall
#>
[CmdletBinding()]
param(
    [string]$Server,
    [string]$Code,
    [string]$OwnerEmail,
    [switch]$AcceptPrivacy,
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
$TaskName = 'PakComply Agent'
$InstallDir = Join-Path $env:ProgramFiles 'PakComply'
$DataDir = Join-Path $env:ProgramData 'PakComply'
$Exe = Join-Path $InstallDir 'pakcomply-agent.exe'

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this script from an elevated (Administrator) PowerShell.'
}

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $InstallDir, $DataDir -ErrorAction SilentlyContinue
    Write-Host 'PakComply agent removed. Ask your IT admin to retire this device in PakComply.'
    return
}
if (-not $Server -or -not $Code) { throw 'Give -Server and -Code (the enrolment code from your IT admin).' }
if (-not $Server.StartsWith('https://')) { throw 'The server address must start with https://' }

$privacy = Join-Path $PSScriptRoot 'agent_privacy.md'
if (Test-Path $privacy) { Get-Content $privacy -Encoding UTF8 | Write-Host }
if (-not $AcceptPrivacy) {
    $answer = Read-Host 'Install the PakComply agent on this computer? (yes/no)'
    if ($answer -ne 'yes') { Write-Host 'Cancelled.'; return }
}

New-Item -ItemType Directory -Force -Path $InstallDir, $DataDir | Out-Null
Copy-Item -Force (Join-Path $PSScriptRoot 'pakcomply-agent.exe') $Exe
# Only SYSTEM and Administrators may read the device token.
& icacls $DataDir /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null

$enrollArgs = @('enroll', '--server', $Server, '--code', $Code)
if ($OwnerEmail) { $enrollArgs += @('--owner-email', $OwnerEmail) }
& $Exe @enrollArgs
if ($LASTEXITCODE -ne 0) { throw 'Enrolment failed.' }

$action = New-ScheduledTaskAction -Execute $Exe -Argument 'report'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Hours 6)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$system = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $system -Force | Out-Null

& $Exe report
Write-Host "Installed. The agent reports every 6 hours (task '$TaskName')."
