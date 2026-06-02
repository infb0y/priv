@echo off
:: ============================================================
::  Painel Gamer Pro — Abrir Painel Admin
::  Configure ADMIN_KEY e SERVER_URL antes de usar
:: ============================================================

set ADMIN_KEY=admin123
set SERVER_URL=http://localhost:5000

echo Iniciando servidor de licencas...
start "" /B "C:\Python314\python.exe" "server\server.py"
timeout /t 2 /nobreak > nul

echo Abrindo painel admin...
start "" "C:\Python314\pythonw.exe" "server\admin_panel.py"
