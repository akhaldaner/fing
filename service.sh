#!/usr/bin/env bash
# FING: лаунчер — работает из любого каталога.
# Передаёт все аргументы в fing.py: ./service.sh — меню, ./service.sh запись.
cd "$(dirname "$0")" && exec python3 src/fing.py "$@"
