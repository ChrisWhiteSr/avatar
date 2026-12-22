# Start the speech worker at boot, without anyone signing in. Run once as administrator.
$ErrorActionPreference = "Stop"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$PSScriptRoot\start-speech.cmd`"" -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtStartup
$who = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "AvatarSpeech" -Description "Speech for the talking avatar" -Action $action -Trigger $trigger -Principal $who -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "AvatarSpeech"
