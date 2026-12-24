#!/bin/bash
# Runs all automatic tests in two halves at the same time: bash Scripts/test_all.sh
cd "$(dirname "$0")/.." || exit 1
mkdir -p Saved
cmd.exe //c "Scripts\\Test.bat Kaiju.Rules" > Saved/test_Rules.txt 2>&1 & Rules=$!
cmd.exe //c "Scripts\\Test.bat Kaiju.World" > Saved/test_World.txt 2>&1 & World=$!
wait $Rules; RulesOk=$?
wait $World; WorldOk=$?
grep -h "Result={Fail" Saved/test_Rules.txt Saved/test_World.txt
echo "$(cat Saved/test_Rules.txt Saved/test_World.txt | grep -c "Result={Success") passed, $(cat Saved/test_Rules.txt Saved/test_World.txt | grep -c "Result={Fail") failed"
[ "$RulesOk" = 0 ] && [ "$WorldOk" = 0 ] || { echo "NOT OK: see Saved/Logs/test_Kaiju.*.log"; exit 1; }
