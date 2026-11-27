' Incentive Automation - Hidden Background Runner
' Starts run_server.bat in a hidden window that survives RDP disconnection
Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
strPath = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = strPath
WshShell.Run "cmd.exe /c """ & strPath & "\run_server.bat""", 0, False

