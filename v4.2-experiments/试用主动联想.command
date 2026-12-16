#!/bin/zsh
set -eu
cd "$(dirname "$0")"
case "$#" in
  0) open "$PWD/试用主动联想.html" ;;
  1) if [[ "$1" == "--demo" ]]; then
       .venv/bin/python -B -m lab.try_ai42
     elif [[ "$1" == "--live" ]]; then
       .venv/bin/python -B -m lab.try_ai42 --live
     elif [[ "$1" == "--check" ]]; then
       .venv/bin/python -B -m lab.show_ai42 --check
     else
       print -u2 "双击打开。--demo 重新检索，--live 接本机阅读器，--check 核对回放。"
       exit 2
     fi ;;
  *) exit 2 ;;
esac
