@echo off
rem Dois cliques aqui para gerar dist\ControleVencimentos.exe
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1"
echo.
pause
