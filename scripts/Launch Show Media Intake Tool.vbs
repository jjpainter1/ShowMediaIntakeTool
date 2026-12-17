' Starts Show Media Intake Tool without a console window (desktop shortcut target).
'
' Runs "Launch Show Media Intake Tool.ps1" hidden. That launcher writes to
' %LOCALAPPDATA%\ShowMediaIntakeTool\launcher.log and shows a message box if
' startup fails, so problems are never hidden silently.
Option Explicit

Dim fso, shell, scriptDir, installRoot, launcher, command
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
installRoot = fso.GetParentFolderName(scriptDir)
launcher = fso.BuildPath(scriptDir, "Launch Show Media Intake Tool.ps1")

If Not fso.FileExists(launcher) Then
    MsgBox "Show Media Intake Tool couldn't start because this file is missing:" & vbCrLf & vbCrLf & _
        launcher & vbCrLf & vbCrLf & _
        "Extract the release zip again, then run scripts\setup.cmd.", _
        vbCritical, "Show Media Intake Tool"
    WScript.Quit 1
End If

shell.CurrentDirectory = installRoot
command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & launcher & """"
' 0 = hidden window, False = do not wait (the launcher keeps running until the app closes).
shell.Run command, 0, False
