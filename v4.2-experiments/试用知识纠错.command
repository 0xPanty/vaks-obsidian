#!/bin/zsh
set -eu
cd -- "${0:A:h}"
umask 077
if [[ ! -x .venv/bin/python ]]; then
  print "缺少本机共用的 Python 环境。仍可直接打开 打开验收.html 查看结果。"
  exit 1
fi
exec .venv/bin/python -B -m lab.workbench42 --serve
