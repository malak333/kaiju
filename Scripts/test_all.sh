#!/bin/bash
# Runs all automatic tests in two halves at the same time: bash Scripts/test_all.sh
cd "$(dirname "$0")/.." || exit 1
mkdir -p Saved
for Half in Rules World; do cmd.exe //c "Scripts\\Test.bat Kaiju.$Half" > "Saved/test_$Half.txt" 2>&1 & done
wait
Passed=$(cat Saved/test_Rules.txt Saved/test_World.txt | grep -c "Result={Success")
Failed=$(cat Saved/test_Rules.txt Saved/test_World.txt | grep -c "Result={Fail")
Done=$(cat Saved/test_Rules.txt Saved/test_World.txt | grep -c "TEST COMPLETE")
grep -h "Result={Fail" Saved/test_Rules.txt Saved/test_World.txt
echo "$Passed passed, $Failed failed"
[ "$Failed" = 0 ] && [ "$Done" = 2 ]
