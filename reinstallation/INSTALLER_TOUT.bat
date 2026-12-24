@echo off
title Dalila - reinstallation complete
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer_tout.ps1" %*
set CODE=%ERRORLEVEL%
if not defined SANS_PAUSE pause
exit /b %CODE%
