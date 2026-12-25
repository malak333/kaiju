@echo off
rem Plays the prototype in a window. Anything added after the name is passed on to Unreal.
setlocal
if "%UE%"=="" set "UE=E:\UE_5.9"
if not exist "%UE%\Engine\Binaries\Win64\UnrealEditor.exe" (
	echo Unreal Engine 5.9 is not in %UE%. Set UE to the folder it is in.
	pause
	exit /b 1
)
"%UE%\Engine\Binaries\Win64\UnrealEditor.exe" "%~dp0..\Kaiju.uproject" /Game/Maps/L_NewYork -game -windowed -ResX=1600 -ResY=900 %*
