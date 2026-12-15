#!/bin/bash
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then echo "Сначала запусти install.command"; read -p "Enter"; exit 1; fi
exec ./.venv/bin/python -m kinecaps.app
