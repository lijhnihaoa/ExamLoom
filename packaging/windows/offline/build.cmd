@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0source\packaging\windows\build.ps1" -DepsDir "%~dp0deps" -OutputDir "%~dp0Output"
exit /b %errorlevel%
