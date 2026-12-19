#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! python3 -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  if [ "$1" = --install ] && command -v brew >/dev/null; then
    brew install python || exit 1
    shift
  else
    echo "请安装 Python 3.11 或更新版 https://www.python.org/downloads/ ，再重新打开。"
    read -r answer
    exit 1
  fi
fi
if [ "$#" -eq 0 ]; then exec python3 -B rae.py setup; fi
python3 -B start.py "$@"
