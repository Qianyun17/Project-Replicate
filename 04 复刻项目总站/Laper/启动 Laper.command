#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec python3 -B "04 程序源码/server.py"
