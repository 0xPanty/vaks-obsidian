#!/bin/zsh
set -eu
cd "$(dirname "$0")"
case "$#" in
  0) open "$PWD/试用批量联想.html" ;;
  1) case "$1" in
    --demo) .venv/bin/python -B -m lab.try_batch42 --large ;;
    --updates) .venv/bin/python -B -m lab.try_batch42 ;;
    --transfer) .venv/bin/python -B -m lab.try_batch42 --transfer ;;
    --live) .venv/bin/python -B -m lab.try_batch42 --live ;;
    --check) .venv/bin/python -B -m lab.show_batch42 --check ;;
    *) print -u2 "双击试用。--demo 灯会，--updates 更正，--transfer 试录，--live 接本机阅读器，--check 核对回放。"; exit 2 ;;
    esac ;;
  *) exit 2 ;;
esac
