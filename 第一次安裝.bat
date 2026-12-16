@echo off
rem First-time install for people who do not use an AI assistant: double-click this.
rem Same as telling the AI "help me set up": installs uv and muse-cli, creates the
rem desktop icon, then opens the window, whose welcome screen walks through adding
rem an account (login). After this, just use the desktop icon.
rem
rem setup exit codes: 0 = ready; 2 = installed but something is in the way (e.g. an
rem antivirus blocked muse-cli.exe) -> open the window with --check-pc, which explains
rem it in plain words; 1 = not installed -> keep this console open to read why.
rem
rem Pure ASCII on purpose: all the Chinese messages come from tools\kit.ps1.

cd /d "%~dp0"

rem Started from a PowerShell 7 window, PSModulePath points at PowerShell 7 modules
rem and Windows PowerShell 5.1 then fails to load its own; clear it so 5.1 uses its defaults.
set PSModulePath=

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\kit.ps1" setup
if errorlevel 2 goto problems
if errorlevel 1 goto failed

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\kit.ps1" app
timeout /t 10 >nul 2>&1
exit /b 0

:problems
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\kit.ps1" app --check-pc
pause
exit /b 2

:failed
pause
exit /b 1
