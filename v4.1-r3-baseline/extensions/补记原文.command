#!/bin/zsh
emulate -L zsh
set -eu
umask 077
cd -- "${0:A:h:h}"
export PYTHONHASHSEED=0 TOKENIZERS_PARALLELISM=false
exec .venv/bin/python -B -m extensions.collect.app "$@"
