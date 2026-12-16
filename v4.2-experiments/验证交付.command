#!/bin/zsh
set -eu
cd -- "${0:A:h}"
umask 077
if [[ ! -x .venv/bin/python ]]; then
  print "缺少本机的共用 Python 环境。静态验收页仍可打开。"
  exit 1
fi
.venv/bin/python -B -m lab.verify_precision42
print "开始在本机运行仓库内的开发回归。不会读取独立验收材料。"
.venv/bin/python -B -m lab.public_tests42
if [[ -t 0 ]]; then
  read -r "?完成。按回车退出"
fi
