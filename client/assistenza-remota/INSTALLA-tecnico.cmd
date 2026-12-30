@echo off
net session >nul 2>&1
if errorlevel 1 (
  powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0registra-protocolli.ps1" -Tecnico
if errorlevel 1 (echo. & echo ERRORE: installazione non riuscita.) else (echo. & echo FATTO.)
pause
