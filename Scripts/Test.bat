@echo off
rem Runs the automatic tests without opening the editor window. Give a group to run only that one: Test.bat Kaiju.Rules
setlocal
if "%UE%"=="" set "UE=E:\UE_5.9"
set "GROUP=%~1"
if "%GROUP%"=="" set "GROUP=Kaiju"
set "LOG=%~dp0..\Saved\Logs\test_%GROUP%.log"
if exist "%LOG%" del "%LOG%"
"%UE%\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "%~dp0..\Kaiju.uproject" -ExecCmds="Automation RunTests %GROUP%; Quit" -unattended -nullrhi -nosplash -nosound -nopause -abslog="%LOG%" >nul 2>&1
findstr /C:"Test Completed" /C:"TEST COMPLETE" /C:"No automation tests" "%LOG%"
findstr /C:"Result={Fail" "%LOG%" >nul && exit /b 1
findstr /C:"TEST COMPLETE. EXIT CODE: 0" "%LOG%" >nul || exit /b 1
