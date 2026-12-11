#!/bin/bash
# Abre a interface do robo no Mac/Linux. Na primeira vez, cria o ambiente e instala as dependencias.
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv/bin/python" ]; then
    echo "Preparando o ambiente pela primeira vez..."
    python3 -m venv .venv || { echo "Python 3 nao encontrado. Instale o Python 3.10+ (python.org)."; read -r; exit 1; }
fi
.venv/bin/python -m pip install -q -r requirements.txt || { echo "Falha ao instalar as dependencias."; read -r; exit 1; }
.venv/bin/python interface.py
