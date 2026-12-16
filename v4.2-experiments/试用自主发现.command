#!/bin/zsh
set -eu
cd "$(dirname "$0")"
case "$#:$*" in
  0:) open "$PWD/试用自主发现.html" ;;
  1:--demo) .venv/bin/python -B -m lab.try_discovery42 ;;
  1:--live) .venv/bin/python -B -m lab.try_discovery42 --live ;;
  1:--report) .venv/bin/python -B -m lab.discovery_trial42 ;;
  1:--check) .venv/bin/python -B -m lab.show_discovery42 --check ;;
  *) print -u2 "双击打开。--demo 同批例外，--live 由本机阅读器逐轮作答，--report 对照成绩，--check 核对回放。"; exit 2 ;;
esac
