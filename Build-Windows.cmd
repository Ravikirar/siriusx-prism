@echo off
rem Builds the SiriusX Prism installer, portable ZIP and checksums into dist\release.
rem Makes no AI provider calls. Needs Python 3.12/3.13 and Inno Setup 6.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build-windows.ps1 %*
echo.
pause
