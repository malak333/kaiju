#!/bin/bash
# Runs an editor script without a window: bash Scripts/run_py.sh make_art.py
cd "$(dirname "$0")/.." || exit 1
export MSYS_NO_PATHCONV=1
Root=$(pwd -W)
Log="$Root/Saved/Logs/${1%.py}.log"
"${UE:-E:/UE_5.9}/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$Root/Kaiju.uproject" -run=pythonscript -script="$Root/Scripts/$1" \
	-unattended -nosplash -nosound -AllowCommandletRendering -abslog="$Log" > /dev/null 2>&1
grep -hE "KAIJU|LogPython: Error|LogInterchange.*Error|Material.*(error|Failed)|Shader.*error" "$Log" | sed 's/^\[[^]]*\]\[[^]]*\]//' | cut -c1-400
grep -q "KAIJU .* ready" "$Log"
