' Runs the crypto tracker silently in the background.
' Output is piped to tracker_output.log so you can review it later.
' Used by Task Scheduler so no console window flashes on startup.
'
' PYTHONIOENCODING=utf-8 forces Python to write UTF-8 to stdout/stderr
' so unicode sparkline characters survive the redirection to log file.

Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\Petar\Desktop\alt"
WshShell.Run "cmd /c set PYTHONIOENCODING=utf-8 && chcp 65001 >nul && py main.py --portfolio 270 >> tracker_output.log 2>&1", 0, False
