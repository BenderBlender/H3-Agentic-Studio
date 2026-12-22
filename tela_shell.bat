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
echo TELA_MODELS=%TELA_MODELS%
echo TELA_CACHE=%TELA_CACHE%
echo TELA_OUTPUT_DIR=%TELA_OUTPUT_DIR%
echo COMFYUI_MODELS=%COMFYUI_MODELS%
echo.
"%TELA_ROOT%bin\tela.exe" doctor
echo.
cmd /k
