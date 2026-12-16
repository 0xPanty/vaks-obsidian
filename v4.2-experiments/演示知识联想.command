#!/bin/zsh
set -eu
cd "$(dirname "$0")"
.venv/bin/python -B -u -m lab.demo4
if [[ -t 0 ]]; then
    read -r "?按回车退出"
fi
