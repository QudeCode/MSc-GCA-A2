#!/usr/bin/env bash
# Prepara el entorno de pruebas del backend: entorno virtual, dependencias
# de desarrollo y el Chromium de Playwright.
#
# Se lanza desde cualquier sitio: bash scripts/instalar-pruebas.sh

set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$RAIZ/src/backend"
VENV="$BACKEND/.venv"

if [ ! -d "$VENV" ]; then
  echo "Creando el entorno virtual en $VENV"
  python3.10 -m venv "$VENV"
fi

echo "Instalando requirements-dev.txt"
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -r "$BACKEND/requirements-dev.txt"

echo "Descargando el Chromium de Playwright"
"$VENV/bin/python" -m playwright install chromium

echo "Listo. Activa el entorno con: source $VENV/bin/activate"
