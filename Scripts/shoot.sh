#!/usr/bin/env bash
# Takes one picture of the running game: shoot.sh <name> <seconds> "<console commands, separated by commas>"
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.." || exit 1
UE="${UE:-/e/UE_5.9}"
rm -f "Saved/Pictures/$1.png"
timeout 200 "$UE/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$(cygpath -w "$PWD/Kaiju.uproject")" /Game/Maps/L_Gym -game -RenderOffscreen -ResX=1920 -ResY=1080 \
	-UseFixedTimeStep -FPS=60 -unattended -nosplash -nosound -ExecCmds="${3:+$3, }KaijuShot $2 $1" -abslog="$(cygpath -w "$PWD/Saved/Logs/shot_$1.log")" >/dev/null 2>&1
[ -f "Saved/Pictures/$1.png" ] && echo "$1 ok" || { echo "$1 FAILED"; exit 1; }
