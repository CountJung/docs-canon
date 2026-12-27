@echo off
rem Python 3.11+ runs secret_relay.py; otherwise Windows PowerShell 5.1 runs secret_relay.ps1.
setlocal
set "RELAY_PY="
for %%P in ("py -3" "python" "python3") do if not defined RELAY_PY call :probe %%~P
if defined RELAY_PY (
  call %RELAY_PY% -I -B -X utf8 "%~dp0secret_relay.py" %*
) else (
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy RemoteSigned -File "%~dp0secret_relay.ps1" %*
)
exit /b %ERRORLEVEL%

:probe
call %* -I -c "import sys; sys.exit(sys.version_info[:2] < (3, 11))" >nul 2>nul
if %ERRORLEVEL% equ 0 set "RELAY_PY=%*"
exit /b 0
