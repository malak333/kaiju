#!/bin/bash
# Builds the game code for the editor and fails if it doesn't compile: bash Scripts/build.sh && ...
cd "$(dirname "$0")/.." || exit 1
Out=$(MSYS_NO_PATHCONV=1 cmd.exe /c "$(cygpath -w "${UE:-/e/UE_5.9}")\\Engine\\Build\\BatchFiles\\Build.bat KaijuEditor Win64 Development -Project=$(cygpath -w "$PWD")\\Kaiju.uproject -WaitMutex -NoHotReloadFromIDE" 2>&1)
echo "$Out" | grep -E "error|warning C|Result:"
echo "$Out" | grep -q "Result: Succeeded"
