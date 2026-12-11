@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0workbot.ps1" %*
exit /b %ERRORLEVEL%
