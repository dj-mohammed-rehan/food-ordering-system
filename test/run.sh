#!/bin/bash
# Build, start the server on port 8099, run both test suites, stop it.
set -u
cd "$(dirname "$0")/.." || exit 1
cp user.html admin.html index.html agents.html privacy.html terms.html public/ 2>/dev/null
gcc -O2 -Wall -Wextra server.c -o server 2>/tmp/build.log
if [ -s /tmp/build.log ]; then echo "--- compiler output ---"; cat /tmp/build.log; else echo "build: no warnings"; fi
if [ ! -x ./server ]; then echo "BUILD FAILED"; exit 1; fi
pkill -f 'food-ordering-system/server' 2>/dev/null
sleep 0.3
PORT=8099 ./server >/tmp/server.log 2>&1 &
sleep 0.8
python3 test/cancel_test.py
rc1=$?
python3 test/reject_test.py
rc2=$?
pkill -f 'food-ordering-system/server' 2>/dev/null
echo "cancel suite: $rc1   reject suite: $rc2"
exit $(( rc1 + rc2 ))
