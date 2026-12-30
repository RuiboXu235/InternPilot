param([string]$Morning="09:00",[string]$Evening="18:00",[switch]$Remove)
$ErrorActionPreference="Stop"
$name="InternPilot-2027"
if($Remove){Unregister-ScheduledTask -TaskName $name -Confirm;exit}
$python=Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if(!(Test-Path $python)){throw "Run Start.cmd first"}
$action=New-ScheduledTaskAction -Execute $python -WorkingDirectory $PSScriptRoot -Argument 'engine.py'
$triggers=@($Morning,$Evening)|ForEach-Object { New-ScheduledTaskTrigger -Daily -At ([datetime]::ParseExact($_,"HH:mm",$null)) }
$settings=New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $triggers -Settings $settings -Force
