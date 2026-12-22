#!/bin/sh
cd "$(dirname "$0")" || exit 1
find_python() (
  IFS=:
  set -f
  for dir in $PATH; do
    case "$dir" in /*) ;; *) continue ;; esac
    for name in python3 python3.14 python3.13 python3.12 python3.11; do
      exe="$dir/$name"
      [ -f "$exe" ] && [ -x "$exe" ] || continue
      if "$exe" -ISB -c 'import sys; sys.exit(sys.version_info < (3,11))' 2>/dev/null; then
        printf '%s\n' "$exe"
        exit 0
      fi
    done
  done
  exit 1
)
install=no
if [ "$1" = --install ]; then install=yes; shift; fi
if ! python=$(find_python); then
  if [ "$install" = yes ] && command -v brew >/dev/null; then
    brew install python || exit 1
    python=$(find_python) || { echo "请重开终端，确认 Python 3.11 或更新版已在 PATH 中。"; exit 1; }
  else
    echo "请检查 PATH 或安装 Python 3.11 或更新版 https://www.python.org/downloads/ ，再重新打开。"
    exit 1
  fi
fi
if [ "$#" -eq 0 ]; then exec "$python" -B "00 工作台/系统配置/rae.py" setup; fi
exec "$python" -B "00 工作台/系统配置/start.py" "$@"
