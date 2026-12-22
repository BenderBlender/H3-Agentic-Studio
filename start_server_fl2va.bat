@echo off
setlocal
set "TELA_ROOT=%~dp0"
set "PATH=%TELA_ROOT%bin;%PATH%"
if "%TELA_MODELS%"=="" set "TELA_MODELS=V:\Tela_Models"
if "%TELA_CACHE%"=="" set "TELA_CACHE=V:\Tela_Cache"
if "%TELA_OUTPUT_DIR%"=="" set "TELA_OUTPUT_DIR=V:\Tela_Output"
if "%TELA_EXTRA_MODELS%"=="" set "TELA_EXTRA_MODELS=M:\Models"
if not defined TELA_VRAM_BUDGET set "TELA_VRAM_BUDGET=18gb"
if not defined TELA_GPU_LIMIT set "TELA_GPU_LIMIT=80"
if /I not "%COMFYUI_MODELS%"=="off" if /I not "%COMFYUI_MODELS%"=="none" set "COMFYUI_MODELS=%TELA_EXTRA_MODELS%"
echo Starting tela serve (FL2VA INT4/W4A8 25-step + Spark + TeaCache) on http://127.0.0.1:8080 ...
"%TELA_ROOT%bin\tela.exe" serve --preset fl2va-int4 --listen 127.0.0.1:8080
pause
