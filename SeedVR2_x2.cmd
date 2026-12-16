@echo off
setlocal
if "%~1"=="" (echo Drag an MP4 video onto this file. & pause & exit /b 1)
python -B "%~dp0tools\relay_video.py" "%~f1" --scale 2 --model SeedVR2
pause
