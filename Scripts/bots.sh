#!/usr/bin/env bash
# The computer against itself, without a picture and as fast as it goes: bots.sh Normal,Normal 10
# Golem's level comes first. Writes one line for each fight to Saved/Logs/Matches.csv and sums them up. SEED=5 repeats the same
# fights, MAP=L_NewYork goes elsewhere, and CITY=1 puts blocks of buildings into a map that has none.
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.." || exit 1
UE="${UE:-/e/UE_5.9}"
Name="bots_${1:-Normal,Normal}_${SEED:-1}"
timeout "${LONGEST:-1800}" "$UE/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$(cygpath -w "$PWD/Kaiju.uproject")" "/Game/Maps/${MAP:-L_NewYork}" -game -nullrhi \
	-UseFixedTimeStep -FPS="${FPS:-60}" -unattended -nosplash -nosound -KaijuBots="${1:-Normal,Normal}" -KaijuFights="${2:-5}" -KaijuSeed="${SEED:-1}" ${CITY:+-KaijuTestCity} ${ARGS:-} \
	-abslog="$(cygpath -w "$PWD/Saved/Logs/$Name.log")" >/dev/null 2>&1
grep -h "Match: " "Saved/Logs/$Name.log" | sed 's/.*Match: //' > "Saved/Logs/$Name.csv"
python - "Saved/Logs/$Name.csv" <<'PY'
import csv, sys
from collections import Counter
rows = list(csv.reader(open(sys.argv[1])))
if not rows:
    sys.exit("No fight was finished")
mean = lambda at: sum(float(r[at]) for r in rows) / len(rows)
falls = lambda at: sum(len(r[at].split()) for r in rows) / len(rows)
print(f"{len(rows)} fights, {mean(1) / 60:.1f} minutes on average ({min(float(r[1]) for r in rows):.0f} to {max(float(r[1]) for r in rows):.0f} s), won by {dict(Counter(r[2] for r in rows))}")
print(f"Golem {rows[0][4]}: {mean(8):.0f} damage, {mean(10):.1f} buildings, falls early {falls(6):.1f} times, throws {mean(12):.0f} m, stuck {max(float(r[14]) for r in rows):.1f} s at most")
print(f"Fenrir {rows[0][5]}: {mean(9):.0f} damage, {mean(11):.1f} buildings, falls early {falls(7):.1f} times, throws {mean(13):.0f} m, stuck {max(float(r[15]) for r in rows):.1f} s at most")
PY
