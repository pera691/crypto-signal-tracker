<#
.SYNOPSIS
  Removes the Crypto Signal Tracker scheduled task.
#>

$TaskName = "CryptoSignalTracker"

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $existing) {
    Write-Host "Task '$TaskName' is not installed." -ForegroundColor Yellow
    exit 0
}

Write-Host "Stopping task..." -ForegroundColor Cyan
Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue

Write-Host "Removing task..." -ForegroundColor Cyan
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false

# Kill any leftover python processes running our main.py
Get-WmiObject Win32_Process |
    Where-Object { $_.CommandLine -like "*main.py*--portfolio*" } |
    ForEach-Object {
        Write-Host "  Killing process PID $($_.ProcessId)..." -ForegroundColor Yellow
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }

Write-Host "Task '$TaskName' removed." -ForegroundColor Green
