# 安装每天一次的采集任务。默认 08:00，可用 -Hour / -Minute 改。
param(
    [int]$Hour = 8,
    [int]$Minute = 0
)

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Error "找不到 $Python，请先创建虚拟环境并安装依赖。"
    exit 1
}

$TaskName = "GdydTenderDaily"
$Time = "{0:D2}:{1:D2}" -f $Hour, $Minute
$Runner = Join-Path $Root "run.bat"
$Action = New-ScheduledTaskAction -Execute $Runner -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Host "已创建计划任务 $TaskName，每天 $Time 在 $Root 执行一次。"
