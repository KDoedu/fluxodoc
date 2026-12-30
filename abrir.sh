#!/bin/sh
# Linux e macOS: sh abrir.sh
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || python3 -m venv .venv || exit 1
[ -f .venv/pronto.txt ] || { .venv/bin/python -m pip install -q -r requirements.txt && echo ok > .venv/pronto.txt; } || exit 1
if [ ! -f controle_pro.db ]; then
  printf '1 - Testar com dados de exemplo (usuario: demo, senha: demo123)\n2 - Comecar com o sistema vazio\nDigite 1 ou 2: '
  read -r op; [ "$op" = 2 ] || cp banco_exemplo.db controle_pro.db
fi
exec .venv/bin/python -m streamlit run app.py
