#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

python_bin="${PYTHON:-./venv/bin/python}"
if [[ ! -x "$python_bin" ]]; then
  echo "Python 不存在或不可执行：$python_bin" >&2
  exit 1
fi

"$python_bin" download_start.py "$@"
