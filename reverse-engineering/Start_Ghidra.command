#!/bin/bash
set -e
cd "$(dirname "$0")"
root="$PWD"
export JAVA_HOME="$root/jdk-25.0.5.1+2/Contents/Home"
export PATH="$JAVA_HOME/bin:$PATH"
export GHIDRA_MAXMEM=2G
export GHIDRA_JAVA_OPTIONS="-Duser.home=$root/settings -Djava.io.tmpdir=$root/tmp"
echo "Ghidra 12.2 | local static analysis"
echo "Use only binaries you own or have permission to analyze."
echo "Headless import/analysis passed; native Mac decompiler is not yet built."
exec "$root/ghidra_12.2_PUBLIC/ghidraRun"
