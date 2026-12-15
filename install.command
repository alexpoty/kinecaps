#!/bin/bash
# KineCaps — установка (macOS). Двойной клик по файлу.
cd "$(dirname "$0")"
PY=""
for c in python3.12 python3.11 python3.10 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    v=$("$c" -c 'import sys;print(sys.version_info[0]*100+sys.version_info[1])' 2>/dev/null)
    if [ -n "$v" ] && [ "$v" -ge 310 ]; then PY="$c"; break; fi
  fi
done
if [ -z "$PY" ]; then
  echo "Нужен Python 3.10+ . Установи с https://www.python.org/downloads/macos/ и запусти этот файл снова."
  read -p "Enter для выхода"; exit 1
fi
echo "Python: $($PY --version)"
"$PY" -m venv .venv || exit 1
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt || { read -p "Ошибка установки. Enter"; exit 1; }
chmod +x run.command
echo ""
echo "Готово! Теперь запускай KineCaps двойным кликом по run.command"
read -p "Enter для выхода"
