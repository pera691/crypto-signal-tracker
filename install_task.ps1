<#
.SYNOPSIS
  Registers the Crypto Signal Tracker as a Windows Scheduled Task.

.DESCRIPTION
  Creates a task that:
    - Runs at user logon
    - Runs hidden (no console window)
    - Auto-restarts on failure (up to 5 times, 5 min apart)
    - Logs output to tracker_output.log
    - Survives reboots

.NOTES
  Run as the current user (no admin needed for user tasks).
  After install, the tracker will run silently in the background.
#>

$TaskName  = "CryptoSignalTracker"
$WorkDir   = $PSScriptRoot
$VbsScript = Join-Path $WorkDir "run_tracker_hidden.vbs"

Write-Host "Installing scheduled task '$TaskName'..." -ForegroundColor Cyan
Write-Host "  Working dir : $WorkDir"
Write-Host "  Script      : $VbsScript"

if (-not (Test-Path $VbsScript)) {
    Write-Error "Cannot find $VbsScript - aborting."
    exit 1
}

# Remove existing task if present
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "  Removing existing task..." -ForegroundColor Yellow
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

$Action = New-ScheduledTaskAction `
    -Execute "wscript.exe" `
    -Argument "`"$VbsScript`"" `
    -WorkingDirectory $WorkDir

$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 5 `
    -RestartInterval (New-TimeSpan -Minutes 5) `
    -ExecutionTimeLimit (New-TimeSpan -Days 365) `
    -MultipleInstances IgnoreNew

$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Continuously runs the crypto signal tracker. Sends Telegram alerts on STRONG BUY." `
    -Force | Out-Null

Write-Host ""
Write-Host "Task registered successfully." -ForegroundColor Green
Write-Host ""
Write-Host "Starting the task now..." -ForegroundColor Cyan
Start-ScheduledTask -TaskName $TaskName

Start-Sleep -Seconds 3

$task = Get-ScheduledTask -TaskName $TaskName
$info = $task | Get-ScheduledTaskInfo
Write-Host ""
Write-Host "Status:" -ForegroundColor Cyan
Write-Host "  State           : $($task.State)"
Write-Host "  Last run time   : $($info.LastRunTime)"
Write-Host "  Last run result : $($info.LastTaskResult)"
Write-Host "  Next run time   : $($info.NextRunTime)"

Write-Host ""
Write-Host "Done!" -ForegroundColor Green
Write-Host ""
Write-Host "Useful commands:" -ForegroundColor Cyan
Write-Host "  View status     : Get-ScheduledTask -TaskName $TaskName"
Write-Host "  View live logs  : Get-Content tracker_output.log -Wait -Tail 30"
Write-Host "  Stop the task   : Stop-ScheduledTask -TaskName $TaskName"
Write-Host "  Start again     : Start-ScheduledTask -TaskName $TaskName"
Write-Host "  Uninstall       : .\uninstall_task.ps1"
