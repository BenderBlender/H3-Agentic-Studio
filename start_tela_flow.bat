@echo off
setlocal
set "TELA_HOME=%~dp0"
if "%TELA_HOME:~-1%"=="\" set "TELA_HOME=%TELA_HOME:~0,-1%"

set "TELA_MODELS=V:\Tela_Models"
set "TELA_CACHE=V:\Tela_Cache"
set "TELA_OUTPUT_DIR=V:\Tela_Output"
set "TELA_FLOW_SESSIONS_DIR=V:\Tela_Output\Sessions"
set "TELA_FLOW_CACHE_DIR=V:\Tela_Cache\Flow"
set "TELA_EXTRA_MODELS=M:\Models"
set "COMFYUI_MODELS=%TELA_EXTRA_MODELS%"
set "TEMP=V:\Tela_Cache\tmp"
set "TMP=V:\Tela_Cache\tmp"
set "TMPDIR=V:\Tela_Cache\tmp"
if not defined TELA_VRAM_BUDGET set "TELA_VRAM_BUDGET=18gb"
if not defined TELA_GPU_LIMIT set "TELA_GPU_LIMIT=80"
if not defined TELA_PORT set "TELA_PORT=7860"
set "TELA_START_PATH=/flow"
set "PATH=%TELA_HOME%\bin;%PATH%"

if not exist "V:\Tela_Cache\tmp" mkdir "V:\Tela_Cache\tmp"
if not exist "V:\Tela_Cache\Flow" mkdir "V:\Tela_Cache\Flow"
if not exist "V:\Tela_Output" mkdir "V:\Tela_Output"
if not exist "V:\Tela_Output\Sessions" mkdir "V:\Tela_Output\Sessions"

cd /d "%TELA_HOME%"
C:\Python310\python.exe "%TELA_HOME%\run_tela.py" %*
endlocal
