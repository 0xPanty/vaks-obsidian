#!/bin/zsh -f
set -u
cd -- "${0:A:h}" || exit 1
for python in /opt/homebrew/bin/python3.11 /usr/local/bin/python3.11 /Library/Frameworks/Python.framework/Versions/3.11/bin/python3.11 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if [[ -x "$python" ]] && "$python" -I -S -B -c 'import sys;sys.exit(0 if sys.version_info >= (3,11) else 1)' 2>/dev/null; then
    "$python" -I -S -B 程序/start.py "$@"
    code=$?
    if [[ "$code" -ne 0 && -t 0 ]]; then
      read -r "?运行中断。请保留上方信息，按回车退出。"
    fi
    exit "$code"
  fi
done
echo 'VAKS 复核工具需要 Python 3.11 或更高版本。Obsidian 笔记库可以独立使用。'
if [[ -t 0 ]]; then
  read -r "?按回车退出。"
fi
exit 1
