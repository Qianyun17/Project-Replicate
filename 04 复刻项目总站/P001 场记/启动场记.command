#!/bin/bash
cd "$(dirname "$0")/04 程序源码" || exit 1
exec python3 server.py
