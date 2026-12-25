#!/usr/bin/env bash
# Takes one picture of the running game: shoot.sh <name> <seconds> "<console commands, separated by commas>"
# COUNT=8 EVERY=0.1 takes several, and puts them together in one sheet. WIDE=2560 HIGH=1440 makes them bigger, and MAP=L_Gym
# goes elsewhere. Commands alone mean free play. ARGS="-KaijuTitle" or ARGS="-KaijuFight=Golem,Computer,Hard" starts with that.
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.." || exit 1
UE="${UE:-/e/UE_5.9}"
rm -f "Saved/Pictures/$1.png" "Saved/Pictures/$1"_[0-9][0-9].png
COUNT="${COUNT:-1}"
timeout "${LONGEST:-200}" "$UE/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$(cygpath -w "$PWD/Kaiju.uproject")" "/Game/Maps/${MAP:-L_NewYork}" -game -RenderOffscreen -ResX="${WIDE:-1920}" -ResY="${HIGH:-1080}" ${ARGS:-} \
	-UseFixedTimeStep -FPS=60 -unattended -nosplash -nosound -ExecCmds="${3:+$3, }KaijuSeries $2 ${EVERY:-0.1} $COUNT $1" -abslog="$(cygpath -w "$PWD/Saved/Logs/shot_$1.log")" >/dev/null 2>&1
if [ "$COUNT" -gt 1 ]; then
	python - "$1" "${ACROSS:-4}" <<'PY'
import glob, sys
from PIL import Image
files = sorted(glob.glob(f"Saved/Pictures/{sys.argv[1]}_[0-9][0-9].png"))
across, wide, high = int(sys.argv[2]), 640, 360
if files:
    sheet = Image.new("RGB", (across * wide, -(-len(files) // across) * high))
    for i, file in enumerate(files):
        sheet.paste(Image.open(file).convert("RGB").resize((wide, high), Image.LANCZOS), (i % across * wide, i // across * high))
    sheet.save(f"Saved/Pictures/{sys.argv[1]}.png")
PY
fi
[ -f "Saved/Pictures/$1.png" ] && echo "$1 ok" || { echo "$1 FAILED"; exit 1; }
