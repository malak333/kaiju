#!/usr/bin/env bash
# Records what the game sounds like, without playing it: record.sh <name> <seconds> "<console commands, separated by commas>"
# MAP and ARGS work as in shoot.sh.
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.." || exit 1
rm -f "Saved/BouncedWavFiles/$1.wav"
timeout "${LONGEST:-200}" "${UE:-/e/UE_5.9}/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$(cygpath -w "$PWD/Kaiju.uproject")" "/Game/Maps/${MAP:-L_NewYork}" -game -RenderOffscreen -ResX=640 -ResY=360 ${ARGS:-} \
	-NonRealtimeAudio -UseFixedTimeStep -FPS=60 -unattended -nosplash -ExecCmds="${3:+$3, }KaijuRecord $2 $1" -abslog="$(cygpath -w "$PWD/Saved/Logs/record_$1.log")" >/dev/null 2>&1
[ -f "Saved/BouncedWavFiles/$1.wav" ] && echo "$1 ok" || { echo "$1 FAILED"; exit 1; }
